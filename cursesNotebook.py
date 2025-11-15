#!/usr/bin/env python3
import curses
import json
import sys
import time
import subprocess, queue, threading
import os
import tempfile
import shutil
from cursedelvermeta import DelverContextDeeplyCursedUIManagement
ui = DelverContextDeeplyCursedUIManagement()

def _encode_obj_for_display(obj):
    """
    Return a string for top-level display:
    - Use repr for simple types
    - Otherwise use a placeholder (or PICKLE if you want delve)
    """
    if obj is None:
        return None
    if isinstance(obj, (int, float, str, bool)):
        return repr(obj)
    return f"<{type(obj).__name__}>"



try:
    # Try to import or define KernelBase
    from some_module import KernelBase
except ImportError:
    KernelBase = object  # fallback if KernelBase doesn't exist

class JupyterKernel(KernelBase):
    def __init__(self, connection_file=None):
        # Only import jupyter stuff if available
        try:
            from jupyter_client import BlockingKernelClient
        except ImportError:
            raise RuntimeError("Jupyter is not available")
        
        self.client = BlockingKernelClient()
        if connection_file:
            self.client.load_connection_file(connection_file)
        self.client.start_channels()

    def run(self, code):
        msg_id = self.client.execute(code, allow_stdin=False)
        output_lines = []
        result = None
        while True:
            msg = self.client.get_iopub_msg()
            if msg['header']['msg_type'] == 'stream':
                output_lines.append(msg['content']['text'])
            elif msg['header']['msg_type'] == 'execute_result':
                result = msg['content']['data'].get('text/plain', '')
            elif msg['header']['msg_type'] == 'error':
                output_lines.append('\n'.join(msg['content']['traceback']))
            elif msg['header']['msg_type'] == 'status' and msg['content']['execution_state'] == 'idle':
                break
        return output_lines, None, result

# ============================================================
# Model
# ============================================================

class Cell:
    def __init__(self, cell_type="code", source="", metadata=None):
        self.cell_type = cell_type
        self.source = source
        self.output = []
        self.exec_time = None
        self.last_run = None
        self.result = None  # <-- add this
        self.inspector = {}

class Notebook:
    def __init__(self):
        self.cells = []
        self.active = 0

def load_ipynb(path):
    nb = Notebook()
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return nb

    for c in data.get("cells", []):
        if c.get("cell_type") not in ("code", "markdown"):
            continue
        src = "".join(c.get("source", []))
        nb.cells.append(Cell(c["cell_type"], src))
    return nb


def save_ipynb(path, nb):
    data = {
        "cells": [],
        "metadata": {},
        "nbformat": 4,
        "nbformat_minor": 5
    }

    for c in nb.cells:
        data["cells"].append({
            "cell_type": c.cell_type,
            "execution_count": None,
            "metadata": {},
            "outputs": [],
            "source": c.source.splitlines(True)
        })

    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


# ============================================================
# Kernel
# ============================================================

import subprocess, queue, threading, time
import sys
from io import StringIO
from cursedelvermeta import _encode_obj, delve_encoded

class Kernel:
    """
    A Python kernel for the notebook that:
      - Executes code safely
      - Captures stdout and stderr
      - Captures plots via capture_plot()
      - Encodes non-trivial results for cursedelvermeta
      - Suppresses => None for statements like print
    """

    def __init__(self):
        # Persistent Python subprocess
        self.proc = subprocess.Popen(
            [sys.executable, "-i", "-q"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, bufsize=1
        )
        self.q = queue.Queue()
        threading.Thread(target=self._reader, daemon=True).start()
        self._globals = {}


    def _reader(self):
        """Continuously read stdout/stderr into a queue."""
        for stream in (self.proc.stdout, self.proc.stderr):
            while True:
                line = stream.readline()
                if not line:
                    break
                self.q.put(("stdout" if stream==self.proc.stdout else "stderr", line))

    def run(self, code: str):
        start = time.time()

        # Extract last expression
        lines = code.strip().splitlines()
        last = lines[-1] if lines else ""

        import ast
        try:
            parsed = ast.parse(last)
            if (
                isinstance(parsed, ast.Module)
                and len(parsed.body) == 1
                and isinstance(parsed.body[0], ast.Expr)
            ):
                code = code + f"\n_ = ({last})"
        except Exception:
            pass

        # --------------------------------------------------------
        # Wrapper with inspector
        # --------------------------------------------------------
        wrapper = """
_global_ns = GLOBALS
import sys, json
from io import StringIO

_stdout, _stderr = sys.stdout, sys.stderr
sys.stdout = StringIO()
sys.stderr = StringIO()

_result_obj = None

try:
    exec(CODE, _global_ns, _global_ns)
    _result_obj = _global_ns.get("_", None)
except Exception as _e:
    print(_e, file=sys.stderr)

# restore IO
_out_text = sys.stdout.getvalue()
_err_text = sys.stderr.getvalue()
sys.stdout, sys.stderr = _stdout, _stderr

from cursedelvermeta import _encode_obj

print('__STDOUT__' + _out_text)
print('__STDERR__' + _err_text)
print('__RETURN__ ' + (_encode_obj(_result_obj) if _result_obj is not None else ""))

# inspector data
import pickle, base64
try:
    json_inspect = {k: repr(v) for k,v in _global_ns.items()}
    obj_inspect = {k: base64.b64encode(pickle.dumps(v)).decode('ascii')
                    for k,v in _global_ns.items()}
    print('__INSPECT__ ' + json.dumps(json_inspect))
    print('__INSPECTOBJ__ ' + json.dumps(obj_inspect))
except Exception:
    print('__INSPECT__ {}')
    print('__INSPECTOBJ__ {}')

print('__TOKEN__')
""".replace("CODE", repr(code)).replace("GLOBALS", repr(self._globals))

        # --------------------------------------------------------
        # Send code
        # --------------------------------------------------------
        self.proc.stdin.write(wrapper)
        self.proc.stdin.flush()

        # --------------------------------------------------------
        # Read output
        # --------------------------------------------------------
        out = []
        result_encoded = None
        inspector = None
        inspector_objects = None

        while True:
            stream, line = self.q.get()
            if "__TOKEN__" in line:
                break
            elif line.startswith("__STDOUT__"):
                out.extend(line[len("__STDOUT__"):].splitlines())
            elif line.startswith("__STDERR__"):
                out.extend(line[len("__STDERR__"):].splitlines())
            elif line.startswith("__RETURN__"):
                value = line[len("__RETURN__ "):].rstrip("\n")
                result_encoded = value if value else None
            elif line.startswith("__INSPECT__ "):
                import json
                payload = line[len("__INSPECT__ "):]
                try:
                    inspector = json.loads(payload)
                except Exception:
                    inspector = {}
            elif line.startswith("__INSPECTOBJ__ "):
                import json, base64, pickle
                payload = line[len("__INSPECTOBJ__ "):]
                try:
                    raw = json.loads(payload)
                    inspector_objects = {
                        k: pickle.loads(base64.b64decode(v))
                        for k,v in raw.items()
                    }
                except Exception:
                    inspector_objects = {}
            else:
                out.append(line.rstrip("\n"))

        elapsed = time.time() - start
        out.extend(capture_plot())

        # Persist *real* objects
        if inspector_objects is not None:
            self._globals = inspector_objects.copy()

        return out, elapsed, result_encoded, inspector, inspector_objects




# ============================================================
# Plot Capture
# ============================================================

def capture_plot():
    try:
        import matplotlib.pyplot as plt
        if not plt.get_fignums():
            return []
        tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
        plt.savefig(tmp.name)
        plt.close('all')
        if shutil.which("chafa"):
            out = subprocess.check_output(["chafa", "--size=80x24", tmp.name], text=True)
            return out.splitlines()
        else:
            return ["[image omitted: no chafa]"]
    except:
        return []

# ============================================================
# Run History
# ============================================================

history = []  # list of dicts

def record_run(cell_index, code, output, elapsed):
    history.append({
        "cell": cell_index,
        "time": time.time(),
        "elapsed": elapsed,
        "output": output,
        "code": code
    })

# ============================================================
# UI Helpers
# ============================================================
def draw_list(stdscr, nb, filename):
    stdscr.clear()
    h, w = stdscr.getmaxyx()
    stdscr.addstr(0, 0, f"Notebook: {filename}")

    row = 2
    for i, cell in enumerate(nb.cells):
        mark = ">" if i == nb.active else " "
        typ = cell.cell_type

        summary = cell.source.splitlines()[0] if cell.source.strip() else ""
        summary = summary[:w-20]

        tail = ""
        if cell.exec_time is not None:
            tail = f" (last ran {cell.exec_time:.2f}s)"

        # Inspector indicator
        if getattr(cell, "inspector", None):
            tail += " [I]"

        stdscr.addstr(row, 0, f"{mark} [{typ}] {summary}{tail}")
        row += 1

        # Render top-level result
        if getattr(cell, "result", None) is not None:
            stdscr.addstr(row, 2, f"=> {cell.result}", curses.A_BOLD)
            row += 1

        # Render stdout / plots (last line only)
        if cell.output:
            for line in cell.output[-1:]:
                if row < h - 1:
                    stdscr.addstr(row, 2, line[: w - 3])
                    row += 1

    stdscr.addstr(
        h - 1,
        0,
        "↑↓ move  e edit  Shift+Enter run  o output  I inspector  m toggle type  a add  x delete  H history d delve  s save  q quit"
    )
    stdscr.refresh()


def edit_cell(stdscr, cell):
    curses.curs_set(1)
    lines = cell.source.splitlines(True) if cell.source else [""]
    row = 0
    col = 0
    while True:
        stdscr.clear()
        h,w = stdscr.getmaxyx()
        for i,ln in enumerate(lines):
            if i<h-1:
                stdscr.addstr(i,0,ln[:w-1])
        stdscr.move(row, col)
        stdscr.refresh()
        k = stdscr.get_wch()
        if k == '\n':
            lines.insert(row+1, "")
            row += 1
            col = 0
        elif k == curses.KEY_BACKSPACE or k == '\x7f':
            if col>0:
                lines[row] = lines[row][:col-1] + lines[row][col:]
                col -= 1
            elif row>0:
                col = len(lines[row-1])
                lines[row-1] = lines[row-1] + lines[row]
                del lines[row]
                row -= 1
        elif k == curses.KEY_UP:
            if row>0:
                row -= 1
                col = min(col, len(lines[row]))
        elif k == curses.KEY_DOWN:
            if row<len(lines)-1:
                row += 1
                col = min(col, len(lines[row]))
        elif k == curses.KEY_LEFT:
            if col>0:
                col-=1
            elif row>0:
                row-=1
                col=len(lines[row])
        elif k == curses.KEY_RIGHT:
            if col<len(lines[row]):
                col+=1
            elif row<len(lines)-1:
                row+=1
                col=0
        elif k == '\x1b':  # ESC quits edit
            break
        else:
            if isinstance(k,str):
                lines[row] = lines[row][:col] + k + lines[row][col:]
                col+=1
    cell.source = "".join(lines)
    curses.curs_set(0)
    
def view_inspector(stdscr, cell):
    """
    Shows globals/locals (as captured in inspector dict).
    """
    data = cell.inspector or {}
    keys = sorted(data.keys())

    offset = 0
    curses.curs_set(0)

    while True:
        stdscr.clear()
        h, w = stdscr.getmaxyx()

        stdscr.addstr(0, 0, "Inspector: globals after last run")

        for i, k in enumerate(keys[offset : offset + (h - 3)]):
            val = data[k]
            line = f"{k} = {val}"
            stdscr.addstr(i + 2, 0, line[: w - 1])

        stdscr.addstr(h - 1, 0, "↑↓ scroll   q return")
        stdscr.refresh()

        k = stdscr.get_wch()
        if k in ('q', '\x1b'):
            return
        elif k == curses.KEY_UP and offset > 0:
            offset -= 1
        elif k == curses.KEY_DOWN and offset < max(0, len(keys) - (h - 3)):
            offset += 1


def view_output(stdscr, cell):
    offset = 0
    curses.curs_set(0)
    while True:
        stdscr.clear()
        h,w = stdscr.getmaxyx()
        for i,line in enumerate(cell.output[offset:offset+h-1]):
            stdscr.addstr(i,0,line[:w-1])
        stdscr.addstr(h-1,0,"↑↓ scroll  q return")
        stdscr.refresh()
        k = stdscr.get_wch()
        if k in ('q','\x1b'):
            return
        elif k == curses.KEY_UP and offset>0:
            offset-=1
        elif k == curses.KEY_DOWN:
            offset+=1

def view_history(stdscr):
    if not history:
        return
    idx = len(history)-1
    while True:
        stdscr.clear()
        h,w = stdscr.getmaxyx()
        entry = history[idx]
        stdscr.addstr(0,0,f"Run #{idx}, cell {entry['cell']}, {entry['elapsed']:.2f}s, {time.ctime(entry['time'])}")
        out = entry["output"]
        for i,line in enumerate(out[:h-2]):
            stdscr.addstr(i+1,0,line[:w-1])
        stdscr.addstr(h-1,0,"←→ history  q return")
        stdscr.refresh()
        k = stdscr.get_wch()
        if k in ('q','\x1b'):
            return
        elif k == curses.KEY_LEFT and idx>0:
            idx-=1
        elif k == curses.KEY_RIGHT and idx<len(history)-1:
            idx+=1

# ============================================================
# Main UI Loop
# ============================================================

def main(stdscr, filename):
    nb = load_ipynb(filename)
    kernel = Kernel()
    curses.curs_set(0)
    # Ensure at least one cell exists
    if not nb.cells:
        nb.cells.append(Cell("code", ""))
        nb.active = 0
    while True:
        draw_list(stdscr, nb, filename)
        k = stdscr.get_wch()

        if k == 'q':
            break

        elif k == curses.KEY_UP and nb.active>0:
            nb.active -= 1
        elif k == curses.KEY_DOWN and nb.active<len(nb.cells)-1:
            nb.active += 1

        elif k in ('\x0f', '\x0d', '\n'):  # Enter / Ctrl-O
            if nb.cells and nb.cells[nb.active].cell_type == "code":
                cell = nb.cells[nb.active]
                out, t, result, inspector, inspector_objects = kernel.run(cell.source)
                cell.output = out
                cell.exec_time = t
                cell.last_run = time.time()
                record_run(nb.active, cell.source, out, t)

                #cell.result = _encode_obj_for_display(result)
                try:
                    from cursedelvermeta import _decode_obj
                    decoded = _decode_obj(result) if result else None
                except Exception:
                    decoded = result

                # store decoded object (top-level value)
                cell.result = decoded

                # also store original encoded string
                cell.result_encoded = result
                cell.inspector = inspector or {}

        elif k == 'I':
            if nb.cells:
                view_inspector(stdscr, nb.cells[nb.active])

                   
        elif k == 'e':  # edit
            if nb.cells:
                edit_cell(stdscr, nb.cells[nb.active])

        elif k == curses.KEY_SRIGHT or k == '\x0c' or k == '\x1b[1;2P':
            pass

        elif k == '\r':
            pass

        elif k == '\x0d':
            pass

        elif k == '\x0f':
            pass

        elif k == '\x0e':
            pass
            
            
        # --------------------------------------------------------
        # d = delve the top-level value of the active cell
        # --------------------------------------------------------
        elif k == 'd':
            cell = nb.cells[nb.active]
            encoded = getattr(cell, "result_encoded", None)
            if not encoded:
                continue

            from cursedelvermeta import delve_encoded

            # Use the helper’s context manager safely
            ui.run(delve_encoded, encoded)

            # Redraw after return
            stdscr.clear()
            curses.curs_set(0)
            draw_list(stdscr, nb, filename)
            stdscr.refresh()



        elif k == 'o':
            if nb.cells:
                view_output(stdscr, nb.cells[nb.active])

        elif k == 'm':
            if nb.cells:
                c = nb.cells[nb.active]
                c.cell_type = "markdown" if c.cell_type=="code" else "code"

        elif k == 'a':
            nb.cells.insert(nb.active+1, Cell("code",""))
            nb.active += 1

        elif k == 'x':
            if nb.cells:
                del nb.cells[nb.active]
                nb.active = max(0, nb.active-1)

        elif k == 'H':
            view_history(stdscr)

        elif k == 's':
            curses.echo()
            h, w = stdscr.getmaxyx()
            stdscr.addstr(h - 2, 0, "Save as (ESC or blank to cancel): ")
            stdscr.clrtoeol()
            stdscr.refresh()

            # Read characters manually to detect ESC
            curses.curs_set(1)
            buf = ""
            while True:
                ch = stdscr.get_wch()
                if isinstance(ch, str):
                    if ch in ('\n', '\r'):
                        break
                    elif ch == '\x1b':  # ESC
                        buf = ""
                        break
                    elif ch in ('\b', '\x7f'):
                        buf = buf[:-1]
                        stdscr.addstr(h - 2, 33, " " * (w - 34))
                        stdscr.addstr(h - 2, 33, buf)
                        stdscr.move(h - 2, 33 + len(buf))
                    else:
                        buf += ch
                        stdscr.addstr(h - 2, 33, buf)
                        stdscr.refresh()

            curses.noecho()
            curses.curs_set(0)

            newname = buf.strip()
            if not newname:
                stdscr.addstr(h - 1, 0, "Save cancelled.".ljust(w - 1))
                stdscr.refresh()
                time.sleep(0.8)
                continue

            if not newname.endswith(".ipynb"):
                newname += ".ipynb"

            filename = newname
            save_ipynb(filename, nb)

            stdscr.addstr(h - 1, 0, f"Saved to {filename}".ljust(w - 1))
            stdscr.refresh()
            time.sleep(0.8)



# ============================================================
# Entry
# ============================================================

def delver_view_ipynb(ctx, obj):
    """Run the notebook TUI from inside Delver."""
    filename = obj  # we know it’s a string path, per predicate

    from cursedelvermeta import deeply_cursed_ui_management
    deeply_cursed_ui_management.begin_passthrough()

    try:
        import curses
        from cursesNotebook import main as notebook_main
        curses.wrapper(notebook_main, filename)
    finally:
        deeply_cursed_ui_management.end_passthrough()

    return ctx


if __name__ == "__main__":
    filename = sys.argv[1] if len(sys.argv)>1 else "notebook.ipynb"
    curses.wrapper(main, filename)

