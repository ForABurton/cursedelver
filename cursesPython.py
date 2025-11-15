#!/usr/bin/env python3
# cursesPython.py
import curses
import inspect
import textwrap
import ast
import gc
import types
import tempfile
import subprocess
import os
import sys
import time

#####################################################################
# Small helpers
#####################################################################

def safe_repr(obj, limit=80):
    try:
        r = repr(obj)
    except:
        return "<unreprable>"
    return r if len(r) <= limit else r[:limit-3] + "..."

#####################################################################
# Type-Aware Summaries
#####################################################################

import pathlib
import dataclasses
import inspect
import types
import datetime
import enum
import functools
import re

try:
    import pandas as pd
    HAS_PANDAS = True
except Exception:
    HAS_PANDAS = False

try:
    from PIL import Image
    HAS_PIL = True
except Exception:
    HAS_PIL = False


def summarize(obj, width=80):
    """Return a short, type-aware human summary string."""
    t = type(obj)

    # Pandas
    if HAS_PANDAS:
        if isinstance(obj, pd.DataFrame):
            return f"DataFrame rows={len(obj)}, cols={len(obj.columns)}"
        if isinstance(obj, pd.Series):
            return f"Series len={len(obj)}, dtype={obj.dtype}"

    # Numpy
    try:
        import numpy as np
        if isinstance(obj, np.ndarray):
            return f"ndarray shape={obj.shape}, dtype={obj.dtype}"
    except Exception:
        pass

    # Dataclasses
    if dataclasses.is_dataclass(obj):
        return f"dataclass {t.__name__} fields={len(dataclasses.fields(obj))}"

    # attrs
    if hasattr(t, "__attrs_attrs__"):
        return f"attrs {t.__name__} fields={len(t.__attrs_attrs__)}"

    # pathlib
    if isinstance(obj, pathlib.Path):
        return f"Path '{obj}' ({'exists' if obj.exists() else 'missing'})"

    # PIL image
    if HAS_PIL and isinstance(obj, Image.Image):
        return f"PIL Image {obj.size} mode={obj.mode}"

    # Regex objects
    if isinstance(obj, re.Pattern):
        return f"Regex pattern={obj.pattern!r}"

    # datetime
    if isinstance(obj, (datetime.datetime, datetime.date, datetime.time)):
        return f"{t.__name__}: {obj.isoformat()}"

    # enum
    if isinstance(obj, enum.Enum):
        return f"Enum {obj.__class__.__name__}.{obj.name}"

    # partial functions
    if isinstance(obj, functools.partial):
        return f"partial {obj.func.__name__}(... args={len(obj.args)} kw={len(obj.keywords or {})})"

    # generators
    if inspect.isgenerator(obj):
        return f"generator {obj.gi_code.co_name} at {hex(id(obj))}"

    # frames
    if isinstance(obj, types.FrameType):
        return f"frame {obj.f_code.co_name} locals={len(obj.f_locals)}"

    # functions
    if inspect.isfunction(obj):
        try:
            sig = str(inspect.signature(obj))
        except Exception:
            sig = "(?)"
        return f"function {obj.__name__}{sig}"

    # classes
    if inspect.isclass(obj):
        return f"class {obj.__name__}"

    # modules
    if inspect.ismodule(obj):
        return f"module {obj.__name__}"

    # exceptions
    if isinstance(obj, BaseException):
        return f"{t.__name__}: {obj}"

    # fallback: shorter repr
    return safe_repr(obj, limit=width)


def list_children(obj):
    """Robust, type-aware enumeration of sub-objects."""
    out = []
    t = type(obj)

    # Dict-like
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.append((f"[{k!r}]", v))
        return out

    # Sequence-like (but avoid treating strings and bytes as sequences)
    if isinstance(obj, (list, tuple, set, frozenset)):
        for i, v in enumerate(obj):
            out.append((f"[{i}]", v))
        return out

    # Dataclass fields
    if dataclasses.is_dataclass(obj):
        for f in dataclasses.fields(obj):
            try:
                out.append((f.name, getattr(obj, f.name)))
            except Exception:
                pass
        return out

    # attrs
    if hasattr(t, "__attrs_attrs__"):
        for a in t.__attrs_attrs__:
            try:
                out.append((a.name, getattr(obj, a.name)))
            except Exception:
                pass
        return out

    # Members in __dict__
    if hasattr(obj, "__dict__"):
        for k, v in vars(obj).items():
            out.append((k, v))

    # Avoid blowing up by crawling large system objects
    safe_types = (int, float, str, bool, bytes, bytearray)
    if isinstance(obj, (types.ModuleType, type, types.FunctionType, types.MethodType, property, staticmethod, classmethod)):
        return out
    if isinstance(obj, safe_types):
        return out

    # dir()-based attributes (non-dunder)
    for k in dir(obj):
        if not (k.startswith("__") and k.endswith("__")):
            try:
                v = getattr(obj, k)
            except Exception:
                continue
            out.append((k, v))

    # Frame locals
    if isinstance(obj, types.FrameType):
        for k, v in obj.f_locals.items():
            out.append((f"(local) {k}", v))

    return out



#####################################################################
# Tree Node model
#####################################################################

class Node:
    def __init__(self, label, obj, parent=None, depth=0):
        self.label = label
        self.obj = obj
        self.parent = parent
        self.depth = depth
        self.children = None
    def expand(self):
        if self.children is None:
            self.children = [Node(k,v,self,self.depth+1) for k,v in list_children(self.obj)]
        return self.children



def flatten_tree(root, *, max_nodes=100_000, breakpoint_on_limit=False):
    """
    Iterative, recursion-safe tree flattening.
    Collects ancestry information so that if max_nodes is exceeded,
    you can inspect the last processed path in a debugger.
    """
    out = []
    _sentinel = object()
    stack = [(root, _sentinel)]  # (node, iterator or sentinel)
    path = [root]
    nodes_seen = 0

    while stack:
        node, child_iter = stack[-1]

        # First time we've seen this node
        if child_iter is _sentinel:
            out.append(node)
            nodes_seen += 1

            if nodes_seen > max_nodes:
                raise RuntimeError(f"Node limit exceeded ({nodes_seen} > {max_nodes})")

            # Expand children safely
            try:
                children = node.expand()
            except Exception:
                children = []

            stack[-1] = (node, iter(children))

        try:
            child = next(stack[-1][1])
            stack.append((child, _sentinel))
            path.append(child)
        except StopIteration:
            stack.pop()
            path.pop()

    return out



#####################################################################
# AST Conversion
#####################################################################

def ast_to_node(node, label="AST", depth=0, parent=None):
    n = Node(label, node, parent, depth)
    children=[]
    for field in node._fields:
        val = getattr(node, field)
        if isinstance(val, ast.AST):
            children.append(ast_to_node(val, field, depth+1, n))
        elif isinstance(val, list):
            for i,elem in enumerate(val):
                if isinstance(elem, ast.AST):
                    children.append(ast_to_node(elem, f"{field}[{i}]", depth+1, n))
    n.children = children
    return n

#####################################################################
# Reference Graph Extraction (structure only)
#####################################################################

def collect_graph(obj, max_depth=2):
    nodes = {}
    edges = []

    def add(o, depth):
        if depth > max_depth: return
        oid = id(o)
        if oid in nodes: return
        nodes[oid] = (type(o).__name__, o)
        for neigh in gc.get_referents(o):
            if isinstance(neigh, (str, bytes, type, types.ModuleType)):
                continue
            edges.append((oid, id(neigh)))
            add(neigh, depth+1)
    add(obj, 0)
    return nodes, edges

#####################################################################
# Hot-swap Editing
#####################################################################

def edit_and_replace(stdscr, obj):
    try:
        src = inspect.getsource(obj)
    except:
        return
    src = textwrap.dedent(src)

    with tempfile.NamedTemporaryFile("w",suffix=".py",delete=False) as f:
        path = f.name
        f.write(src)

    curses.endwin()
    subprocess.call([os.getenv("EDITOR","nano"), path])

    with open(path,"r") as f:
        new_src = f.read()

    try:
        module = inspect.getmodule(obj)
        new_ast = ast.parse(new_src)
        code = compile(new_ast, path, "exec")
        ns = module.__dict__.copy()
        exec(code, ns)
        new_obj = ns.get(obj.__name__, None)
        if new_obj is not None:
            if isinstance(obj, type):
                obj.__dict__.update(new_obj.__dict__)
            elif isinstance(obj, types.FunctionType):
                obj.__code__ = new_obj.__code__
    except Exception:
        pass
    os.remove(path)

#####################################################################
# UI Rendering
#####################################################################

def draw_tree(stdscr, flat, idx, scroll):
    h,w = stdscr.getmaxyx()
    visible = flat[scroll:scroll+h-3]
    for i,node in enumerate(visible):
        row=i+1
        indent="  "*node.depth
        txt=f"{indent}{node.label}: {type(node.obj).__name__}"
        attr = curses.A_REVERSE if scroll+i==idx else curses.A_NORMAL
        stdscr.addnstr(row,0,txt,w-1,attr)

def draw_detail(stdscr, node):
    h, w = stdscr.getmaxyx()
    obj = node.obj

    lines = []
    lines.append(f"Label: {node.label}")
    lines.append(f"Type:  {type(obj).__name__}")
    lines.append(f"Info:  {summarize(obj, width=w-10)}")

    # Try repr (shortened)
    lines.append(f"Repr:  {safe_repr(obj, w-10)}")

    # Length-like
    if hasattr(obj, "__len__"):
        try:
            lines.append(f"Len:   {len(obj)}")
        except Exception:
            pass

    # Show signature
    if inspect.isfunction(obj):
        try:
            sig = inspect.signature(obj)
            lines.append(f"Signature: {sig}")
        except Exception:
            pass

    # Show file
    try:
        f = inspect.getsourcefile(obj) or inspect.getfile(obj)
        if f:
            lines.append(f"File: {f}")
    except Exception:
        pass

    # Source code
    try:
        src = inspect.getsource(obj)
        src = textwrap.dedent(src)
        lines.append("")
        lines.append("Source:")
        lines.extend(src.splitlines())
    except Exception:
        pass

    # Render
    for i, ln in enumerate(lines[: h-2]):
        stdscr.addnstr(i+1, 0, ln, w-1)


def draw_ast(stdscr, flat_ast, idx, scroll):
    """
    Simple text tree renderer for the AST view.
    flat_ast: flattened list of Node objects from ast_to_node()
    """
    h, w = stdscr.getmaxyx()
    if not flat_ast:
        stdscr.addstr(1, 0, "(no AST data)")
        return

    visible = flat_ast[scroll:scroll + h - 3]
    for i, node in enumerate(visible):
        row = i + 1
        indent = "  " * node.depth
        label = f"{indent}{node.label}: {type(node.obj).__name__}"
        attr = curses.A_REVERSE if scroll + i == idx else curses.A_NORMAL
        stdscr.addnstr(row, 0, label, w - 1, attr)


def draw_graph_ascii(stdscr, nodes, edges):
    """
    Minimal ASCII graph display: prints node ids and their edges.
    Only for small objects; no layout engine.
    """
    h, w = stdscr.getmaxyx()
    if not nodes:
        stdscr.addstr(1, 0, "(no graph data)")
        return

    lines = []
    for oid, (tname, obj) in list(nodes.items())[:h - 3]:
        label = safe_repr(obj, limit=40)
        lines.append(f"{oid:>10x} {tname}: {label}")

    # Draw visible region
    for i, ln in enumerate(lines[:h - 2]):
        stdscr.addnstr(i + 1, 0, ln, w - 1)


#####################################################################
# Main UI Loop
#####################################################################

def inspect_object(stdscr, ctx):
    """
    Context-integrated viewer.
    Cursor movement is local.
    Pressing ENTER 'promotes' the selected node into ctx.current,
    updating global Delve state (history, snapshots, transforms).
    """

    curses.curs_set(0)
    stdscr.nodelay(False)

    def refresh_root():
        return Node("(root)", ctx.current)

    root = refresh_root()
    flat = flatten_tree(root)
    idx = 0
    scroll = 0
    mode = "tree"

    # For AST view
    flat_ast = None
    ast_i = 0
    ast_scroll = 0

    while True:
        stdscr.clear()
        h, w = stdscr.getmaxyx()

        if mode == "tree":
            draw_tree(stdscr, flat, idx, scroll)
            stdscr.addstr(h-1, 0, "↑↓ move  ENTER select  q quit  u undo  r redo")

        elif mode == "detail":
            draw_detail(stdscr, flat[idx])
            stdscr.addstr(
                h - 1, 0,
                "u back  a ast  g graph  e edit  p promote(ctx.push)  q quit"
            )

        elif mode == "ast":
            draw_ast(stdscr, flat_ast, ast_i, ast_scroll)
            stdscr.addstr(h-1, 0, "u back")

        elif mode == "graph":
            draw_graph_ascii(stdscr, nodes, edges)
            stdscr.addstr(h-1, 0, "u back")

        stdscr.refresh()
        k = stdscr.getch()

        if k in (ord('q'), 27):
            break

        # -----------------------
        # Tree Mode
        # -----------------------
        if mode == "tree":
            if k == curses.KEY_UP:
                idx = max(0, idx - 1)

            elif k == curses.KEY_DOWN:
                idx = min(len(flat) - 1, idx + 1)

            elif k in (10, 13):  # ENTER → view detail
                mode = "detail"

            elif k == ord('u'):   # undo
                ctx.undo()
                root = refresh_root()
                flat = flatten_tree(root)
                idx = 0
                scroll = 0

            elif k == ord('r'):   # redo
                ctx.redo()
                root = refresh_root()
                flat = flatten_tree(root)
                idx = 0
                scroll = 0

            # maintain scrolling window
            if idx < scroll:
                scroll = idx
            elif idx > scroll + (h - 4):
                scroll = idx - (h - 4)

        # -----------------------
        # Detail Mode
        # -----------------------
        elif mode == "detail":
            selected_obj = flat[idx].obj

            if k == ord('u'):
                mode = "tree"

            elif k == ord('a'):  # AST view
                try:
                    src = inspect.getsource(selected_obj)
                    a = ast.parse(textwrap.dedent(src))
                    ast_root = ast_to_node(a)
                    flat_ast = flatten_tree(ast_root)
                    ast_i = 0
                    ast_scroll = 0
                    mode = "ast"
                except Exception:
                    pass

            elif k == ord('g'):  # graph view
                nodes, edges = collect_graph(selected_obj, max_depth=1)
                mode = "graph"

            elif k == ord('e'):  # edit & checkpoint
                edit_and_replace(stdscr, selected_obj)
                ctx.checkpoint(f"edit:{flat[idx].label}")
                root = refresh_root()
                flat = flatten_tree(root)

            elif k == ord('p'):  # promote → ctx.push
                ctx.push(selected_obj)
                root = refresh_root()
                flat = flatten_tree(root)
                idx = 0
                scroll = 0
                mode = "tree"

        # -----------------------
        # AST mode
        # -----------------------
        elif mode == "ast":
            if k == ord('u'):
                mode = "detail"
            if k == curses.KEY_UP:
                ast_i = max(0, ast_i - 1)
            elif k == curses.KEY_DOWN:
                ast_i = min(len(flat_ast) - 1, ast_i + 1)
            if ast_i < ast_scroll:
                ast_scroll = ast_i
            elif ast_i > ast_scroll + (h - 4):
                ast_scroll = ast_i - (h - 4)

        # -----------------------
        # Graph mode
        # -----------------------
        elif mode == "graph":
            if k == ord('u'):
                mode = "detail"


#####################################################################
# public entry
#####################################################################

    
def introspect(obj):
    ctx = CheckpointAndReplayFacilities(obj)
    curses.wrapper(inspect_object, ctx)

#####################################################################
# Snapshot & Restore
#####################################################################

import base64
import numpy as np

def _refname(obj):
    mod = getattr(obj, "__module__", None)
    qual = getattr(obj, "__qualname__", None)
    if mod and qual:
        return f"{mod}.{qual}"
    return None

def snapshot_value(obj, seen=None):
    if seen is None:
        seen = {}

    oid = id(obj)
    if oid in seen:
        return {"$ref": oid}

    # Base cases
    if obj is None or isinstance(obj, (int,float,str,bool)):
        return obj

    # Mark reference root
    seen[oid] = True

    # Numpy array
    if isinstance(obj, np.ndarray):
        return {
            "$numpy": True,
            "dtype": str(obj.dtype),
            "shape": obj.shape,
            "data": base64.b64encode(obj.tobytes()).decode("ascii")
        }

    # Containers
    if isinstance(obj, list):
        return ["$list", [snapshot_value(x,seen) for x in obj]]

    if isinstance(obj, tuple):
        return ["$tuple", [snapshot_value(x,seen) for x in obj]]

    if isinstance(obj, dict):
        return ["$dict", {k: snapshot_value(v,seen) for k,v in obj.items()}]

    # Known symbolic reference (function, class, module)
    ref = _refname(obj)
    if ref:
        return {"$refname": ref}

    # Generic object: snapshot its attribute dict
    data = {}
    if hasattr(obj,"__dict__"):
        for k,v in vars(obj).items():
            data[k] = snapshot_value(v,seen)

    return {"$object": type(obj).__name__, "id": oid, "data": data}


def restore_value(spec, ref_table=None):
    if ref_table is None:
        ref_table = {}

    # Base cases
    if isinstance(spec, (int,float,str,bool)) or spec is None:
        return spec

    if isinstance(spec, dict) and "$ref" in spec:
        return ref_table.get(spec["$ref"])

    if isinstance(spec, dict) and "$refname" in spec:
        module_name, _, attr = spec["$refname"].partition(".")
        mod = __import__(module_name)
        return getattr(mod, attr)

    if isinstance(spec, dict) and "$numpy" in spec:
        arr = np.frombuffer(base64.b64decode(spec["data"]), dtype=spec["dtype"])
        return arr.reshape(spec["shape"])

    if isinstance(spec, list) and spec[0] == "$list":
        return [restore_value(x, ref_table) for x in spec[1]]

    if isinstance(spec, list) and spec[0] == "$tuple":
        return tuple(restore_value(x, ref_table) for x in spec[1])

    if isinstance(spec, list) and spec[0] == "$dict":
        return {k: restore_value(v, ref_table) for k,v in spec[1].items()}

    # Rebuild generic object
    if isinstance(spec, dict) and "$object" in spec:
        clsname = spec["$object"]
        # Create a blank shell instance
        inst = type(clsname, (), {})()
        ref_table[id(inst)] = inst
        for k,v in spec["data"].items():
            setattr(inst, k, restore_value(v, ref_table))
        return inst

    return spec


def write_cell(cell, value):
    # Create a new function that closes over the new value
    def make_cell(v):
        def inner():
            return v
        return inner.__closure__[0]
    new_cell = make_cell(value)
    cell.cell_contents = new_cell.cell_contents


def update_closure(old_fn, new_fn):
    old_c = old_fn.__closure__
    new_c = new_fn.__closure__
    if not old_c or not new_c:
        return
    if len(old_c) != len(new_c):
        return

    # Overwrite captured cells
    for old_cell, new_cell in zip(old_c, new_c):
        try:
            old_cell.cell_contents = new_cell.cell_contents
        except Exception:
            pass


# cursedelvermeta_checkpoint.py

#import time
#from cursedelvermeta import snapshot_value, restore_value


class CheckpointAndReplayFacilities:
    """
    Maintains a timeline of snapshots representing states of a live object-world.
    Allows checkpointing, time-travel navigation, and branching.
    """

    def __init__(self, root_obj):
        # History: list of dicts:
        #   { "label": str, "t": unix_time, "snapshot": spec }
        self._timeline = []
        self._index = -1
        self._root_obj = root_obj

        # Immediately record the initial state
        self.checkpoint("initial")

    @property
    def current(self):
        """Return the current restored object root."""
        return self._root_obj

    def checkpoint(self, label=None):
        """Save a snapshot of the current world state."""
        snap = snapshot_value(self._root_obj)
        entry = {
            "label": label or f"cp{len(self._timeline)}",
            "t": time.time(),
            "snapshot": snap
        }
        # Branch history if we are not at end
        self._timeline = self._timeline[: self._index + 1]
        self._timeline.append(entry)
        self._index = len(self._timeline) - 1
        return entry

    def list_checkpoints(self):
        """Return a list of (index, label, time)."""
        return [
            (i, e["label"], time.ctime(e["t"]))
            for i, e in enumerate(self._timeline)
        ]

    def goto(self, idx_or_label):
        """Restore the state at the given checkpoint index or label."""
        if isinstance(idx_or_label, str):
            # Search by label
            for i, e in enumerate(self._timeline):
                if e["label"] == idx_or_label:
                    idx_or_label = i
                    break
            else:
                raise ValueError(f"No checkpoint labeled {idx_or_label!r}")

        i = int(idx_or_label)
        if not (0 <= i < len(self._timeline)):
            raise IndexError("Checkpoint index out of range")

        entry = self._timeline[i]
        restored = restore_value(entry["snapshot"])
        self._root_obj = restored
        self._index = i
        return restored

    def undo(self):
        """Step back in time if possible."""
        if self._index > 0:
            return self.goto(self._index - 1)
        return self._root_obj

    def redo(self):
        """Step forward in time if possible."""
        if self._index < len(self._timeline) - 1:
            return self.goto(self._index + 1)
        return self._root_obj


def delver_python_viewer(obj, ctx):
    """
    Fully integrated Delve Python viewer.
    Uses the curses tree/AST/detail viewer, but
    navigation integrates with DelveContext.
    """

    import curses

    def launch(stdscr):
        inspect_object(stdscr, ctx)

    curses.wrapper(launch)
    return ctx


