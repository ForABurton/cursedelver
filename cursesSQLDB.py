#!/usr/bin/env python3
import curses
import sqlite3
import pandas as pd
from typing import Optional, List

try:
    from cursesDataFrame import idf   # your existing dataframe viewer
except:
    raise ImportError("This requires your `idf` DataFrame inspector available in PATH or same folder.")

# NEW: Optional PostgreSQL support
try:
    import psycopg2
except ImportError:
    psycopg2 = None


# -------------------------------------------------------
# Node model for SQL objects
# -------------------------------------------------------
class SQLNode:
    def __init__(self, name, type, parent=None):
        self.name = name
        self.type = type       # "db" | "table" | "view"
        self.parent = parent
        self.children: List["SQLNode"] = []
        self.depth = 0

    @property
    def has_children(self):
        return len(self.children) > 0


# -------------------------------------------------------
# SQLite Loader
# -------------------------------------------------------
def load_sqlite_tree(path):
    conn = sqlite3.connect(path)
    cur = conn.cursor()

    root = SQLNode(path, "db")

    cur.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name;")
    for (name,) in cur.fetchall():
        root.children.append(SQLNode(name, "table", parent=root))

    cur.execute("SELECT name FROM sqlite_master WHERE type='view' ORDER BY name;")
    for (name,) in cur.fetchall():
        root.children.append(SQLNode(name, "view", parent=root))

    return root, conn


# -------------------------------------------------------
# NEW: PostgreSQL Loader
# -------------------------------------------------------
def load_postgres_tree(*, host="localhost", dbname=None, user=None, password=None, port=5432):
    if psycopg2 is None:
        raise ImportError("psycopg2 is required for PostgreSQL support.")

    conn = psycopg2.connect(
        host=host, dbname=dbname,
        user=user, password=password,
        port=port
    )
    cur = conn.cursor()

    root = SQLNode(dbname, "db")

    cur.execute("""
        SELECT table_name FROM information_schema.tables
        WHERE table_schema='public' ORDER BY table_name;
    """)
    for (name,) in cur.fetchall():
        root.children.append(SQLNode(name, "table", parent=root))

    cur.execute("""
        SELECT table_name FROM information_schema.views
        WHERE table_schema='public' ORDER BY table_name;
    """)
    for (name,) in cur.fetchall():
        root.children.append(SQLNode(name, "view", parent=root))

    return root, conn


# -------------------------------------------------------
# Flatten
# -------------------------------------------------------
def flatten(node):
    out = []
    def walk(n, depth):
        n.depth = depth
        out.append(n)
        for ch in n.children:
            walk(ch, depth+1)
    walk(node, 0)
    return out


# -------------------------------------------------------
# UI Rendering
# -------------------------------------------------------
def draw_tree(stdscr, flat, idx, scroll):
    h, w = stdscr.getmaxyx()
    top = int(scroll)
    view = h - 3
    start = max(0, min(top, len(flat)-view))
    end = min(start + view, len(flat))

    for row, i in enumerate(range(start, end), 1):
        n = flat[i]
        x = 2 + n.depth * 3
        prefix = "↘ " if n.has_children else "· "
        label = prefix + n.name
        attr = curses.A_REVERSE if i == idx else curses.A_NORMAL
        stdscr.addnstr(row, x, label, w-x-1, attr)

    for r in range(1+(end-start), h-1):
        stdscr.move(r, 0)
        stdscr.clrtoeol()


# -------------------------------------------------------
# Schema Viewer (supports SQLite AND PostgreSQL)
# -------------------------------------------------------
def show_schema(stdscr, conn, table):
    cur = conn.cursor()
    stdscr.clear()
    h, w = stdscr.getmaxyx()
    stdscr.addstr(1, 2, f"Schema for: {table}", curses.A_BOLD)

    try:
        # SQLite introspection first
        cur.execute(f"PRAGMA table_info('{table}');")
        rows = cur.fetchall()
        if rows:
            y = 3
            for cid, name, ctype, notnull, dflt, pk in rows:
                line = f"{name:20} {ctype:12} NOTNULL={bool(notnull)}  PK={bool(pk)}  DEFAULT={dflt}"
                stdscr.addnstr(y, 2, line, w-4)
                y += 1
            stdscr.addstr(h-1, 0, "Press any key to return.")
            stdscr.refresh()
            stdscr.getch()
            return
    except sqlite3.Error:
        pass

    # --- PostgreSQL fallback ---
    try:
        cur.execute("""
            SELECT column_name, data_type, is_nullable, column_default
            FROM information_schema.columns
            WHERE table_schema='public' AND table_name=%s
            ORDER BY ordinal_position;
        """, (table,))
        rows = cur.fetchall()
        y = 3
        for name, ctype, nullable, default in rows:
            line = f"{name:20} {ctype:12} NULL={nullable}  DEFAULT={default}"
            stdscr.addnstr(y, 2, line, w-4)
            y += 1
        stdscr.addstr(h-1, 0, "Press any key to return.")
        stdscr.refresh()
        stdscr.getch()
    except Exception as e:
        stdscr.addstr(h-2, 0, f"Schema lookup failed: {e}")
        stdscr.refresh()
        stdscr.getch()


def open_table(stdscr, conn, name):
    """Open table or view and show its rows via DataFrame viewer."""
    driver = type(conn).__module__.split('.')[0]
    query = f'SELECT * FROM "{name}" LIMIT 10000;' if driver == "sqlite3" \
            else f'SELECT * FROM public."{name}" LIMIT 10000;'

    try:
        df = pd.read_sql_query(query, conn)
        if df.empty:
            stdscr.addstr(0, 0, f"[No rows found in {name}]")
            stdscr.refresh()
            stdscr.getch()
            return

        # --- suspend curses safely ---
        curses.def_prog_mode()   # save current tty mode
        curses.endwin()          # temporarily leave curses

        import cursedelvermeta as meta
        meta.delve(df)           # run DataFrame viewer (it will do its own wrapper)

        # --- resume curses cleanly ---
        curses.reset_prog_mode()
        curses.curs_set(0)
        stdscr.refresh()

    except Exception as e:
        curses.reset_prog_mode()
        stdscr.addstr(0, 0, f"[Error opening {name}] {e}")
        stdscr.refresh()
        stdscr.getch()


def run_query(stdscr, conn):
    curses.echo()
    h, w = stdscr.getmaxyx()
    stdscr.addstr(h-2, 0, " "*(w-1))
    stdscr.addstr(h-2, 0, "SQL> ")
    query = stdscr.getstr(h-2, 5, 500).decode("utf-8").strip()
    curses.noecho()
    if not query:
        return

    try:
        df = pd.read_sql_query(query, conn)

        curses.def_prog_mode()
        curses.endwin()

        import cursedelvermeta as meta
        meta.delve(df)

        curses.reset_prog_mode()
        curses.curs_set(0)
        stdscr.refresh()

    except Exception as e:
        stdscr.addstr(h-1, 0, f"Error: {e}")
        stdscr.refresh()
        stdscr.getch()


def send_to_array_viewer(df):
    import cursedelvermeta as meta
    import numpy as np
    meta.delve(df.to_numpy())

def send_to_graph_viewer(df):
    import cursedelvermeta as meta
    meta.delve(df)   #  graph viewer will detect adjacency format later

def send_to_scope_viewer(column):
    import cursedelvermeta as meta
    meta.delve(column)  # numeric series → oscilloscope viewer


# -------------------------------------------------------
# Main UI Loop
# -------------------------------------------------------
def tree_ui(stdscr, root, conn):
    flat = flatten(root)
    idx = 0
    scroll = 0.0

    while True:
        stdscr.clear()
        h, w = stdscr.getmaxyx()
        idx = max(0, min(idx, len(flat)-1))
        scroll += (idx - scroll) * 0.15
        draw_tree(stdscr, flat, idx, scroll)

        focus = flat[idx]
        stdscr.addstr(1, w//2, f"name: {focus.name}")
        stdscr.addstr(2, w//2, f"type: {focus.type}")
        stdscr.addstr(h-1, 0, "↑↓ select  ENTER open  i schema  / query  q quit")
        stdscr.refresh()

        k = stdscr.getch()
        if k in (ord('q'), 27): break
        elif k == curses.KEY_UP: idx -= 1
        elif k == curses.KEY_DOWN: idx += 1
        elif k in (10,13) and focus.type in ("table","view"):
            open_table(stdscr, conn, focus.name)
        elif k == ord('i') and focus.type in ("table","view"):
            show_schema(stdscr, conn, focus.name)
        elif k == ord('/'):
            run_query(stdscr, conn)


# -------------------------------------------------------
# Entry points
# -------------------------------------------------------
def main_sqlite(path):
    root, conn = load_sqlite_tree(path)
    curses.wrapper(tree_ui, root, conn)

def main_postgres():
    import sys
    if len(sys.argv) < 6:
        print("Usage:\n  sqlite:   sql_viewer.py mydb.sqlite\n  postgres: sql_viewer.py pg <host> <dbname> <user> <password> [port]")
        raise SystemExit
    host, dbname, user, password = sys.argv[2:6]
    port = int(sys.argv[6]) if len(sys.argv) >= 7 else 5432
    root, conn = load_postgres_tree(host=host, dbname=dbname, user=user, password=password, port=port)
    curses.wrapper(tree_ui, root, conn)

def delver_sql_viewer(obj, ctx=None):
    import curses

    def launch(stdscr):
        curses.endwin()
        if isinstance(obj, str):
            main_sqlite(obj)
        elif isinstance(obj, tuple) and len(obj) == 2 and obj[0] == "postgres":
            tag, params = obj
            host = params["host"]
            dbname = params["dbname"]
            user = params["user"]
            password = params["password"]
            port = params.get("port", 5432)
            main_postgres(host=host, dbname=dbname, user=user, password=password, port=port)
        curses.doupdate()
        return

    curses.wrapper(launch)
    return ctx



if __name__ == "__main__":
    import sys
    if len(sys.argv) >= 2 and sys.argv[1] == "pg":
        main_postgres()
    elif len(sys.argv) == 2:
        main_sqlite(sys.argv[1])
    else:
        print("Usage:\n  sqlite:   sql_viewer.py mydb.sqlite\n  postgres: sql_viewer.py pg <host> <dbname> <user> <password> [port]")

