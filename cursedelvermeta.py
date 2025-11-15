import base64
import pickle
import sys
# cursedelvermeta_neighborhood.py

import inspect
from types import FunctionType, MethodType
#from cursedelvermeta import CurseDelverLens

DEBUG_DISPATCH = False

import os

DEBUG_DISPATCH = os.environ.get("DELVER_DEBUG_DISPATCH") == "1"


VIEWER_REGISTRY = []   # list of (name, predicate, viewer)

import contextlib

class DelverContextDeeplyCursedUIManagement:
    """
    Central helper for viewers that run under curses.

    Responsibilities:
      • Detect whether curses is already active.
      • Safely suspend and resume curses for nested viewers.
      • Restore terminal modes even if exceptions occur.
      • Provide a unified call pattern:  ui.run(viewer_fn, *args, **kwargs)
    """

    def __init__(self):
        self._active = False

    @staticmethod
    def is_active():
        """Return True if curses currently owns the terminal."""
        try:
            return not curses.isendwin()
        except Exception:
            return False

    def __enter__(self):
        """Save curses state (if any) before launching nested viewer."""
        self._active = self.is_active()
        if self._active:
            curses.def_prog_mode()   # save current tty modes
            curses.endwin()          # restore terminal to normal mode
        return self

    def __exit__(self, exc_type, exc, tb):
        """Restore curses state when nested viewer completes."""
        if self._active:
            curses.reset_prog_mode()  # restore saved tty modes
            curses.doupdate()
        return False  # don't suppress exceptions

    def run(self, fn, *args, **kwargs):
        """
        Safely run a curses-using callable or one that internally calls curses.wrapper.
        Example:
            ui = DelverContextDeeplyCursedUIManagement()
            ui.run(my_viewer, obj)
        """
        with self:
            try:
                # If the function already uses curses.wrapper, just call it.
                return fn(*args, **kwargs)
            except curses.error as e:
                print(f"[Curses error] {e}", file=sys.stderr)
            except KeyboardInterrupt:
                pass
            finally:
                if self._active:
                    # Ensure terminal restored even if viewer didn't
                    curses.reset_prog_mode()
                    curses.doupdate()

class CurseDelverBeautifulDayInTheObjectNeighborhood:
    """
    Produces a structured neighborhood listing around an object.
    Each entry is a (label, lens, summary) tuple.

    Viewers use this for "expand", "step into", or "follow reference".
    """

    def __init__(self, *, max_children=200):
        self.max_children = max_children

    # ------------------------------------------------------------
    # Main entry point
    # ------------------------------------------------------------
    def neighbors(self, obj):
        out = []

        # 1) Dict keys
        if isinstance(obj, dict):
            for k in list(obj.keys())[:self.max_children]:
                try:
                    lens = CurseDelverLens.key(obj, k)
                    val = lens.current
                    out.append((f"[{repr(k)}]", lens, self._summ(val)))
                except Exception:
                    pass

        # 2) List / Tuple indices
        elif isinstance(obj, (list, tuple)):
            for i in range(min(len(obj), self.max_children)):
                try:
                    lens = CurseDelverLens.index(obj, i)
                    val = lens.current
                    out.append((f"[{i}]", lens, self._summ(val)))
                except Exception:
                    pass

        # 3) Object attributes
        #    Skip methods, dunders, and class attributes unless instance-level.
        fields = set(dir(obj))
        for name in sorted(fields):
            if name.startswith("__") and name.endswith("__"):
                continue
            try:
                attr = getattr(obj, name)
            except Exception:
                continue

            if isinstance(attr, (MethodType, FunctionType)):
                continue

            try:
                lens = CurseDelverLens.attr(obj, name)
                out.append((f".{name}", lens, self._summ(attr)))
            except Exception:
                pass

        # 4) Closure variables (if the object is a function)
        if isinstance(obj, FunctionType) and obj.__closure__:
            for i, cell in enumerate(obj.__closure__):
                try:
                    val = cell.cell_contents
                except Exception:
                    continue
                label = f"<closure {i}>"
                # closures are read-only lenses → no setter
                lens = CurseDelverLens(parent=obj, getter=lambda o, idx=i: o.__closure__[idx].cell_contents)
                out.append((label, lens, self._summ(val)))

        # 5) Return sorted by label
        return sorted(out, key=lambda t: t[0])

    # ------------------------------------------------------------
    # Summaries used in viewer list render
    # ------------------------------------------------------------
    def _summ(self, x):
        try:
            s = repr(x)
        except Exception:
            s = f"<{type(x).__name__}>"
        if len(s) > 60:
            s = s[:57] + "..."
        return s



# Add to cursedelvermeta.py
import pdb
import inspect

class DelverPDBIntegration:
    """
    Integrates Delver with pdb.

    Features:
      - Adds `delve` and `d` commands inside pdb.
      - Optional auto-open locals on entering pdb.
      - Optional exception hook that auto-opens the inspector.
      - Optional global breakpoint() override.
    """

    def __init__(self, *, auto_locals=False, auto_return=False, auto_exceptions=True):
        self.auto_locals = auto_locals
        self.auto_return = auto_return
        self.auto_exceptions = auto_exceptions
        self._install_exception_hook_if_needed()

        # Make the Pdb subclass dynamically:
        parent = self

        class DelverDebugger(pdb.Pdb):
            def do_delve(self, arg):
                """
                (pdb) delve x    → inspect variable x
                (pdb) delve      → inspect caller locals
                """
                #from cursesdelvermeta import bp, bp_here
                frame = self.curframe

                if arg.strip():
                    try:
                        obj = eval(arg, frame.f_globals, frame.f_locals)
                    except Exception as e:
                        self.message(f"Error evaluating {arg!r}: {e}")
                        return
                    bp(obj)
                else:
                    bp_here()

            do_d = do_delve  # convenient alias

            def interaction(self, frame, traceback):
                super().interaction(frame, traceback)
                if parent.auto_locals:
                    #from cursesdelvermeta import bp_here
                    bp_here()

        self.Debugger = DelverDebugger

    # -------------------------------------------------------------

    def set_trace(self):
        """Manual break like pdb.set_trace()."""
        dbg = self.Debugger()
        dbg.set_trace()

    # -------------------------------------------------------------

    def activate(self):
        """
        Make Python's built-in breakpoint() use this debugger.
        Equivalent to: export PYTHONBREAKPOINT="cursedelvermeta:delver_breakpoint"
        """
        import builtins
        def delver_breakpoint():
            self.set_trace()
        builtins.breakpoint = delver_breakpoint

    # -------------------------------------------------------------

    def register(self, pdb_instance):
        """
        Inject the delve commands into an *existing* pdb instance.
        Useful for IDE-debuggers that already supply their own Pdb.
        """
        pdb_instance.do_delve = self.Debugger.do_delve
        pdb_instance.do_d = self.Debugger.do_d

    # -------------------------------------------------------------

    def _install_exception_hook_if_needed(self):
        if not self.auto_exceptions:
            return
        import sys
        old_hook = sys.excepthook
        #from cursesdelvermeta import bp_here

        def hook(exc_type, exc, tb):
            # If exception uncaught → open locals where it happened
            try:
                frame = inspect.trace()[-1].frame
                bp_here()
            except Exception:
                pass
            old_hook(exc_type, exc, tb)

        sys.excepthook = hook


class CurseDelverLens:
    """
    A pure bidirectional reference to a sub-object.
    """

    __slots__ = ("parent", "_getter", "_setter")

    def __init__(self, parent, getter, setter=None):
        self.parent = parent
        self._getter = getter
        self._setter = setter

    @property
    def current(self):
        return self._getter(self.parent)

    def replace(self, new_value):
        if self._setter is None:
            return new_value
        return self._setter(self.parent, new_value)

    def map(self, fn):
        return self.replace(fn(self.current))

    def __repr__(self):
        try:
            return f"<CurseDelverLens {repr(self.current)}>"
        except Exception:
            return f"<CurseDelverLens>"

    # ------------------------------------------------------------
    # Standard Lenses (now static constructors)
    # ------------------------------------------------------------

    @staticmethod
    def attr(obj, attr):
        """Lens into obj.attr"""
        return CurseDelverLens(
            parent=obj,
            getter=lambda o: getattr(o, attr),
            setter=lambda o, v: (setattr(o, attr, v) or o)
        )

    @staticmethod
    def key(mapping, key):
        """Lens into mapping[key]"""
        return CurseDelverLens(
            parent=mapping,
            getter=lambda m: m[key],
            setter=lambda m, v: (m.__setitem__(key, v) or m)
        )

    @staticmethod
    def index(seq, idx):
        """Lens into seq[idx]"""
        return CurseDelverLens(
            parent=seq,
            getter=lambda s: s[idx],
            setter=lambda s, v: (s.__setitem__(idx, v) or s)
        )

    @staticmethod
    def slice(seq, slc):
        """Lens into seq[slc] (slice object)"""
        return CurseDelverLens(
            parent=seq,
            getter=lambda s: s[slc],
            setter=lambda s, v: (s.__setitem__(slc, v) or s)
        )

    @staticmethod
    def for_key(parent, key):
        """
        Automatically choose the right lens.
        """
        if isinstance(key, str) and hasattr(parent, key):
            return CurseDelverLens.attr(parent, key)
        if isinstance(parent, dict):
            return CurseDelverLens.key(parent, key)
        if isinstance(parent, (list, tuple)):
            return CurseDelverLens.index(parent, key)
        raise TypeError(f"Cannot lens into {type(parent)} using key {key!r}")


class DelverBreakpointSupport:
    def __init__(self):
        pass

    def _caller_frame(self):
        import inspect
        return inspect.currentframe().f_back.f_back

    def delve_object(self, obj, *, label=None):
        """Plain: inspect obj and return possibly transformed result."""
        #from cursedelvermeta import delve
        return delve(obj)

    def delve_assign(self, obj, *, label=None):
        """
        Inspect obj and assign the chosen result back into its original name
        in the caller's local scope, if any.
        """
        frame = self._caller_frame()
        # Attempt to find the variable name pointing to obj in the caller's locals
        var_name = None
        for name, val in frame.f_locals.items():
            if val is obj:
                var_name = name
                break

        #from cursedelvermeta import delve
        result = delve(obj)

        if var_name is not None:
            frame.f_locals[var_name] = result

        return result

    def delve_locals(self, *, label=None):
        """
        Inspect the caller’s entire local namespace.
        """
        frame = self._caller_frame()
        scope_obj = dict(frame.f_locals)  # safe shallow copy
        #from cursedelvermeta import delve
        return delve(scope_obj)



def make_default_kernel():
    try:
        from jupyter_client import BlockingKernelClient
        return JupyterKernel()
    except Exception:
        return LocalReplKernel()

class DelverSession:
    def __init__(self, kernel=None):
        self.kernel = kernel or LocalReplKernel()
        self.history = []
        self.index = -1
        self.router = SelectionRouter(self)

    def run(self, code):
        return self.kernel.run(code)

    def send(self, obj, label=None, code=None):
        self.push(obj, label, code)
        return delve(obj, session=self)

    def push(self, obj, label=None, code=None):
        self.history = self.history[:self.index+1]
        self.history.append({"obj": obj, "label": label, "code": code})
        self.index += 1

    @property
    def current(self):
        return self.history[self.index]["obj"]


def _encode_obj(obj):
    """
    Serialize an object for transfer from the kernel to the UI process.
    Falls back to repr() if unpicklable.
    """
    try:
        return "PICKLE:" + base64.b64encode(
            pickle.dumps(obj, protocol=pickle.HIGHEST_PROTOCOL)
        ).decode("ascii")
    except Exception:
        return "REPR:" + repr(obj)

def _encode_obj_for_notebook(obj):
    """
    Encode object for notebook display:
    - Simple types -> str
    - Everything else -> PICKLE
    """
    if isinstance(obj, (int, float, str, bool, type(None))):
        return str(obj)
    try:
        import base64, pickle
        return "PICKLE:" + base64.b64encode(
            pickle.dumps(obj, protocol=pickle.HIGHEST_PROTOCOL)
        ).decode("ascii")
    except Exception:
        return repr(obj)


def _decode_obj(data):
    """
    Reverse _encode_obj().
    """
    if data.startswith("PICKLE:"):
        payload = data[len("PICKLE:"):]
        return pickle.loads(base64.b64decode(payload))
    if data.startswith("REPR:"):
        return data[len("REPR:"):]
    return data

_support = DelverBreakpointSupport()

def bp(obj=None, *, assign=False, locals=False, label=None):
    """
    Friendly public breakpoint inspection function.
    Usage:
        bp(x)             # inspect x
        bp(x, assign=True)# inspect x and store result back into x
        bp(locals=True)   # inspect caller's locals
        bp()              # defaults to bp(locals=True)
    """
    if locals or obj is None:
        return _support.delve_locals(label=label)
    if assign:
        return _support.delve_assign(obj, label=label)
    return _support.delve_object(obj, label=label)

# Optional named convenience exports:
bp_assign = _support.delve_assign
bp_here = _support.delve_locals



class SelectionRouter:
    """
    A universal hand-off mechanism between viewers.
    Viewers call `router.send(obj)` when the user selects something.
    """

    def __init__(self, ctx):
        self.ctx = ctx

    def send(self, obj, label=None, code=None):
        """
        Push object into history and automatically reopen the correct viewer.
        """
        self.ctx.push(obj, label=label, code=code)

        # maybe not
        #from cursedelvermeta import delve
        return delve(obj)

    def replace_current(self, obj, label=None, code=None):
        """
        Like send(), but overwrites current history entry instead of pushing.
        Useful for 'refine current selection' behaviors.
        """
        self.ctx.history[self.ctx.index]["obj"] = obj
        self.ctx.history[self.ctx.index]["label"] = label
        self.ctx.history[self.ctx.index]["code"] = code
        #from cursedelvermeta import delve
        return delve(obj)



class CurseDelverCursesShim:
    """
    A single-class, drop-in stand-in for the curses API.
    Does not use termios or any platform-specific console control.
    Provides enough behavior for navigation UIs to run unchanged.
    """

    # ---- curses-like constants ----
    A_BOLD      = 1 << 8
    A_REVERSE   = 1 << 9
    A_DIM       = 1 << 10
    A_UNDERLINE = 1 << 11

    COLOR_BLACK = 0
    COLOR_WHITE = 7

    def color_pair(self, n):
        return n << 12

    # ---- internal state ----
    _key_queue = []

    @staticmethod
    def push_key(key):
        """External UI / browser / test harness feeds keys here."""
        CurseDelverCursesShim._key_queue.append(key)

    @staticmethod
    def _pop_key():
        if CurseDelverCursesShim._key_queue:
            return CurseDelverCursesShim._key_queue.pop(0)
        return -1

    # ---- Window object ----
    class Window:
        def __init__(self, h=40, w=120):
            self.h = h
            self.w = w
            self.buffer = [[" "]*w for _ in range(h)]

        def clear(self):
            for r in range(self.h):
                for c in range(self.w):
                    self.buffer[r][c] = " "

        def getmaxyx(self):
            return (self.h, self.w)

        def addstr(self, y, x, text, attr=0):
            if 0 <= y < self.h:
                for i, ch in enumerate(text):
                    col = x + i
                    if 0 <= col < self.w:
                        self.buffer[y][col] = ch

        def addnstr(self, y, x, text, maxlen, attr=0):
            self.addstr(y, x, text[:maxlen], attr)

        def addch(self, y, x, ch):
            if 0 <= y < self.h and 0 <= x < self.w:
                self.buffer[y][x] = ch

        def refresh(self):
            import sys
            sys.stdout.write("\x1b[H")  # Move cursor home
            for row in self.buffer:
                sys.stdout.write("".join(row) + "\n")
            sys.stdout.flush()

        def keypad(self, _):
            pass

        def getch(self):
            return CurseDelverCursesShim._pop_key()

    # ---- module-level API emulation ----

    def initscr(self):
        """Start and return the window."""
        return CurseDelverCursesShim.Window()

    def wrapper(self, fn, *args, **kwargs):
        """
        Mimic curses.wrapper(fn, ...):
        initialize a window, call fn(window), then exit clean.
        """
        win = CurseDelverCursesShim.Window()
        try:
            return fn(win, *args, **kwargs)
        finally:
            pass  # nothing to restore

    def start_color(self):
        pass

    def init_pair(self, idx, fg, bg):
        pass

    def curs_set(self, _):
        pass

#!/usr/bin/env python3
"""
cursedelvermeta
Core runtime: history, copy-on-transform, return-to-IPython, and delve() dispatcher.

This module does *not* implement viewers. It orchestrates them.
"""

import time
import inspect
import traceback
from collections import deque


###############################################################################
# IPython "return selected object" bridge
###############################################################################

def return_to_ipython(obj, name_hint="sel"):
    """
    Injects an object directly into the user's IPython namespace
    with an automatically chosen variable name (sel, sel2, sel3, ...)
    """
    try:
        from IPython import get_ipython
        ip = get_ipython()
        if ip is None:
            return None
        ns = ip.user_ns

        base = name_hint
        i = 1
        name = base
        while name in ns:
            i += 1
            name = f"{base}{i}"

        ns[name] = obj
        print(f"→ Returned as `{name}` in IPython namespace")
        return name
    except Exception:
        print("Warning: Could not return object to IPython namespace.")
        return None


###############################################################################
# Transform Registry (type -> { name: fn(obj)->obj })
###############################################################################

TRANSFORMS = {}


def register_transform(type_or_tuple, name, fn):
    """
    Register a named transform for one or more types.
    Example:
        register_transform(pd.DataFrame, "normalize", normalize_fn)
    """
    if not isinstance(type_or_tuple, tuple):
        type_or_tuple = (type_or_tuple,)

    for t in type_or_tuple:
        TRANSFORMS.setdefault(t, {})[name] = fn


def get_transforms_for(obj):
    matches = {}
    for t, funcs in TRANSFORMS.items():
        if isinstance(obj, t):
            matches.update(funcs)
    return matches


def apply_transform(obj, fn):
    """
    Copy-on-write transform.
    Uses `.copy()` if available, else fallback to deepcopy.
    Executes fn on the *copy*, returns the transformed object.
    """
    try:
        if hasattr(obj, "copy"):
            base = obj.copy()
        else:
            import copy
            base = copy.deepcopy(obj)
    except Exception:
        import copy
        base = copy.deepcopy(obj)

    try:
        return fn(base)
    except Exception:
        traceback.print_exc()
        return obj


def register_viewer(name, predicate, viewer):
    """
    Register a viewer:
        name       - string identifier
        predicate  - function(obj) -> bool
        viewer     - function(ctx, obj) -> ctx
    """
    VIEWER_REGISTRY.append((name, predicate, viewer))


import time

def dispatch_viewer(ctx, obj):
    """
    Run viewer predicates in registration order and return first that matches.
    If DEBUG_DISPATCH is True, print detailed info and predicate timings.
    """
    global DEBUG_DISPATCH

    timings = []  # (viewer_name, elapsed, result, error)

    if DEBUG_DISPATCH:
        print("\n[Delver Dispatch] examining object:", type(obj).__name__)
        print(" Registered viewers:", len(VIEWER_REGISTRY))

    for idx, entry in enumerate(VIEWER_REGISTRY):
        try:
            viewer_name, predicate_fn, viewer_fn = entry
        except Exception:
            if DEBUG_DISPATCH:
                print(f"  {idx:02d}. Invalid viewer entry {entry!r}")
            continue

        t0 = time.perf_counter()
        result = None
        error = None

        try:
            result = predicate_fn(obj)
        except Exception as e:
            error = e
        t1 = time.perf_counter()

        elapsed = (t1 - t0) * 1000  # ms
        timings.append((viewer_name, elapsed, result, error))

        if DEBUG_DISPATCH:
            if error:
                print(f"  {idx:02d}. {viewer_name}: ERROR → {error} ({elapsed:.2f} ms)")
            else:
                print(f"  {idx:02d}. {viewer_name}: {result} ({elapsed:.2f} ms)")

        if result and not error:
            if DEBUG_DISPATCH:
                print(f"→ matched viewer '{viewer_name}' after {elapsed:.2f} ms")
                _print_timing_summary(timings)
            return viewer_fn(ctx, obj)

    if DEBUG_DISPATCH:
        print("→ no registered viewer matched; falling back to python viewer.")
        _print_timing_summary(timings)

    return None


def _print_timing_summary(timings, limit=10):
    """Helper: pretty-print slowest predicates for diagnostics."""
    if not timings:
        return
    print("\n  Predicate timing summary (slowest first):")
    sorted_t = sorted(timings, key=lambda t: t[1], reverse=True)
    for name, elapsed, result, error in sorted_t[:limit]:
        status = "✓" if result else "×"
        if error:
            status = "!"
        print(f"   {name:<20} {elapsed:7.2f} ms   {status}")
    print()



###############################################################################
# DelveContext: History stack + provenance + undo
###############################################################################

class DelveContext:
    """
    Maintains:
      - A stack of objects (history)
      - A transform history (human-readable)
      - A "return selection" callback that viewers call when needed
    """

    def __init__(self, root):
        self.history = deque()
        self.history.append({"obj": root, "label": "root", "code": None})
        self.index = 0

    @property
    def current(self):
        return self.history[self.index]["obj"]

    def push(self, new_obj, label=None, code=None):
        self.history = deque(list(self.history)[: self.index + 1])
        self.history.append({"obj": new_obj, "label": label, "code": code})
        self.index = len(self.history) - 1

    def back(self):
        if self.index > 0:
            self.index -= 1
        return self.current

    def forward(self):
        if self.index < len(self.history) - 1:
            self.index += 1
        return self.current

    def apply_transform(self, name, fn):
        new = apply_transform(self.current, fn)
        self.push(new, label=f"transform:{name}", code=fn.__name__)

    def return_current(self, name_hint="sel"):
        return return_to_ipython(self.current, name_hint=name_hint)


###############################################################################
# Lazy Type Detection Helpers
###############################################################################

def _has(modname):
    try: __import__(modname); return True
    except Exception: return False


def _is_ndarray(x):
    if not _has("numpy"): return False
    import numpy as np
    return isinstance(x, np.ndarray)


def _is_dataframe(x):
    if not _has("pandas"): return False
    import pandas as pd
    return isinstance(x, pd.DataFrame)


def _is_hdf5(x):
    if not _has("h5py"): return False
    import h5py
    return isinstance(x, (h5py.File, h5py.Group, h5py.Dataset))


def _is_graph(x):
    if _has("networkx"):
        import networkx as nx
        if isinstance(x, nx.Graph):
            return True
    if _has("igraph"):
        import igraph
        if isinstance(x, igraph.Graph):
            return True
    return False


def _is_timeseries(x):
    if _is_ndarray(x) and getattr(x, "ndim", 0) == 1:
        return True
    if _has("pandas"):
        import pandas as pd
        if isinstance(x, pd.Series):
            return True
    if isinstance(x, (list, tuple)) and all(isinstance(v, (int, float, complex)) for v in x):
        return True
    return False


def _is_matplotlib_figure(x):
    if not _has("matplotlib"): return False
    import matplotlib.figure
    return isinstance(x, matplotlib.figure.Figure)
    
# New style integrations.
# --- Jupyter Notebook semi-integration ------------------------------------


# ------------------------------------------------------------
# Predicate
# ------------------------------------------------------------

def is_ipynb(obj):
    """Return True if obj is a valid .ipynb path or a notebook dict."""
    if isinstance(obj, str) and obj.lower().endswith(".ipynb"):
        return os.path.exists(obj)
    if isinstance(obj, dict) and "cells" in obj and "nbformat" in obj:
        return True
    return False


# ------------------------------------------------------------
# Viewer
# ------------------------------------------------------------

def delve_ipynb(ctx, obj):
    import curses
    """
    Launch the notebook TUI inside a Delver viewer context.
    Uses the DelverContextDeeplyCursedUIManagement context manager
    to safely suspend/resume curses.
    """
    from cursesNotebook import main as notebook_main, load_ipynb

    # Normalize input
    if isinstance(obj, str) and os.path.exists(obj):
        nb_path = obj
        nb_obj = load_ipynb(nb_path)
    elif isinstance(obj, dict) and "cells" in obj:
        nb_path = "<in-memory>"
        nb_obj = obj
    else:
        raise ValueError("Unrecognized .ipynb input for Delver notebook viewer.")

    # Run the curses-based notebook viewer safely
    ui = DelverContextDeeplyCursedUIManagement()

    def launch(scr):
        notebook_main(scr, nb_path)

    ui.run(lambda: curses.wrapper(launch))

    return ctx


# ------------------------------------------------------------
# Registration
# ------------------------------------------------------------

register_viewer(
    name="ipynb_notebook",
    predicate=lambda o: is_ipynb(o),
    viewer=delve_ipynb,
)



# --- Embedding viewer integration -------------------------------------------
def is_embedding_array(obj):
    import numpy as np
    import pandas as pd
    if isinstance(obj, pd.DataFrame):
        return False
    arr = np.asarray(obj)
    return arr.ndim == 2 and arr.shape[0] >= 2

def is_npy_path(obj):
    return isinstance(obj, str) and obj.lower().endswith(".npy") and os.path.exists(obj)

def is_embedding_tuple(obj):
    if not isinstance(obj, (tuple, list)):
        return False
    if len(obj) != 2:
        return False
    X, labels = obj
    try:
        import numpy as np
        arr = np.asarray(X)
        return arr.ndim == 2 and len(labels) == arr.shape[0]
    except Exception:
        return False

def load_embedding_input(obj):
    import numpy as np
    # (X, labels)
    if is_embedding_tuple(obj):
        X, labels = obj
        return np.asarray(X), list(labels)

    # .npy file
    if is_npy_path(obj):
        X = np.load(obj)
        labels = [f"pt{i}" for i in range(len(X))]
        return X, labels

    # generic array-like
    X = np.asarray(obj)
    labels = [f"pt{i}" for i in range(len(X))]
    return X, labels


def delve_embeddings(ctx, obj):
    import curses
    from cursesEmbeddings import viewer

    X, labels = load_embedding_input(obj)

    # viewer() uses curses.wrapper internally,
    # so we normalize the terminal first and call it without nesting.
    def launch(stdscr):
        curses.endwin()
        viewer(stdscr, X, labels)
        return

    curses.wrapper(launch)
    return ctx




# --- genome / sequence viewer integration ------------------------------------
def is_sequence_record(obj):
    try:
        from cursesGenome import SequenceRecord
        return isinstance(obj, SequenceRecord)
    except Exception:
        return False

def is_sequence_path(obj):
    if not isinstance(obj, str):
        return False
    lowered = obj.lower()
    if lowered.endswith((".fa", ".fasta", ".gb", ".gbk")):
        return os.path.exists(obj)
    # heuristic: file exists + first line ">" or "LOCUS"
    if os.path.exists(obj):
        try:
            with open(obj, "r", encoding="utf-8") as f:
                first = f.readline().lstrip()
                return first.startswith(">") or first.startswith("LOCUS")
        except Exception:
            return False
    return False


def delve_genome(ctx, obj):
    import curses
    from cursesGenome import load_sequence, GenomeBrowser

    # Normalize input
    if is_sequence_record(obj):
        record = obj
    else:
        record = load_sequence(obj)

    def launch(stdscr):
        app = GenomeBrowser(stdscr, record)
        app.run()

    curses.wrapper(launch)
    return ctx


register_viewer(
    name="genome",
    predicate=lambda o: (
        is_sequence_record(o)
        or is_sequence_path(o)
    ),
    viewer=delve_genome
)

# --- Geo / Raster viewer integration -----------------------------------------
def is_geo_path(o):
    if not isinstance(o, str):
        return False
    ext = os.path.splitext(o)[1].lower()
    if ext in (".geojson", ".json", ".tif", ".tiff"):
        return os.path.exists(o)
    return False

def is_geo_list(o):
    if not isinstance(o, (list, tuple)):
        return False
    if len(o) == 0:
        return False
    return all(isinstance(x, str) and is_geo_path(x) for x in o)

def is_geo_layer(o):
    from cursesGeoViewer import Layer
    return isinstance(o, Layer)

def delve_geo(ctx, obj):
    import curses
    from cursesGeoViewer import main as geo_main

    # Normalize object → list-of-paths
    if is_geo_layer(obj):
        # Layer object → wrap into a temporary runtime viewer
        paths = [obj]
    elif is_geo_path(obj):
        paths = [obj]
    elif is_geo_list(obj):
        paths = obj
    else:
        raise ValueError("Unsupported object for Geo viewer")

    def launch(stdscr):
        # geo_main normally takes (stdscr, paths)
        geo_main(stdscr, paths)

    curses.wrapper(launch)
    return ctx


register_viewer(
    name="geo",
    predicate=lambda o: (
        is_geo_path(o)
        or is_geo_list(o)
        or is_geo_layer(o)
    ),
    viewer=delve_geo
)

# --- Graph viewer integration ------------------------------------------------
def is_graph_native(obj):
    # match: (nodes_dict, edges_list)
    if (
        isinstance(obj, tuple) and
        len(obj) == 2 and
        isinstance(obj[0], dict) and
        isinstance(obj[1], list)
    ):
        return True
    return False


def is_graph_d3(obj):
    # match a dict with "nodes" and "links"
    if not isinstance(obj, dict):
        return False
    return ("nodes" in obj) and ("links" in obj)


def is_graph_networkx(obj):
    try:
        import networkx as nx
        return isinstance(obj, nx.Graph) or isinstance(obj, nx.DiGraph) or \
               isinstance(obj, nx.MultiGraph) or isinstance(obj, nx.MultiDiGraph)
    except Exception:
        return False


def delve_graph(ctx, obj):
    import curses
    from cursesGraph import main, load_from_d3, load_from_networkx

    # -------------------------------------
    # Normalize input to (nodes, edges)
    # -------------------------------------
    nodes = None
    edges = None

    if is_graph_native(obj):
        nodes, edges = obj

    elif is_graph_d3(obj):
        nodes, edges = load_from_d3(obj)

    elif is_graph_networkx(obj):
        nodes, edges = load_from_networkx(obj)

    elif isinstance(obj, dict) and ("nodes" in obj and "edges" in obj):
        # Alternative schema
        nodes = {n: obj["nodes"][n] for n in obj["nodes"]}
        edges = obj["edges"]

    else:
        raise ValueError("Unrecognized graph format for Delver graph viewer.")

    # -------------------------------------
    # launch curses viewer
    # -------------------------------------
    def launch(scr):
        curses.endwin()
        main(scr, nodes=nodes, edges=edges)

    curses.wrapper(lambda scr: launch(scr))
    return ctx


register_viewer(
    name="graph", 
    predicate=lambda o: (
        is_graph_native(o)
        or is_graph_d3(o)
        or is_graph_networkx(o)
    ),
    viewer=delve_graph
)


# --- Hierarchical / HDF5-like viewer integration --------------------------------
def is_hdf_like(o):
    # Native Node or hierarchy
    from cursesHDF import HierarchicalFile, Node
    if isinstance(o, (HierarchicalFile, Node)):
        return True

    # Only treat dicts that look like HDF5-like trees, not arbitrary dicts
    if isinstance(o, dict):
        # heuristic: keys are strings and values are arrays, datasets, or sub-dicts
        if all(isinstance(k, str) for k in o.keys()):
            # disallow dicts that look like 3D meshes
            blocked_keys = {"vertices", "faces", "normals", "uvs"}
            if not (set(o.keys()) & blocked_keys):
                return True

    return False



def delve_hdf_like(ctx, obj):
    from cursesHDF import delver_hdf_viewer
    return delver_hdf_viewer(ctx)


register_viewer(
    name="hdf_tree",
    predicate=is_hdf_like,
    viewer=delve_hdf_like
)


# --- Matplotlib Figure / ASCII-Vector viewer integration ---------------------
def is_matplotlib_figure(obj):
    """Lightweight check for matplotlib.figure.Figure without import overhead."""
    mod = getattr(obj.__class__, "__module__", "")
    if mod.startswith("matplotlib.figure"):
        return True

    mfig = sys.modules.get("matplotlib.figure")
    if mfig is None:
        return False

    Figure = getattr(mfig, "Figure", None)
    return Figure is not None and isinstance(obj, Figure)


def is_matplotlib_axes(obj):
    """Detect matplotlib.axes.Axes objects quickly."""
    mod = getattr(obj.__class__, "__module__", "")
    if mod.startswith("matplotlib.axes"):
        return True

    maxes = sys.modules.get("matplotlib.axes")
    if maxes is None:
        return False

    Axes = getattr(maxes, "Axes", None)
    return Axes is not None and isinstance(obj, Axes)


def is_matplotlib_axes_list(obj):
    """Detect list or tuple of Axes instances without forcing matplotlib import."""
    if not isinstance(obj, (list, tuple)) or not obj:
        return False

    first_mod = getattr(obj[0].__class__, "__module__", "")
    if first_mod.startswith("matplotlib.axes"):
        return True

    maxes = sys.modules.get("matplotlib.axes")
    if maxes is None:
        return False

    Axes = getattr(maxes, "Axes", None)
    return Axes is not None and all(isinstance(a, Axes) for a in obj)


def normalize_figure(obj):
    """
    Converts Axes -> Figure or list-of-Axes -> Figure
    """
    import matplotlib.pyplot as plt

    if is_matplotlib_figure(obj):
        return obj

    if is_matplotlib_axes(obj):
        return obj.figure

    if is_matplotlib_axes_list(obj):
        # pick the parent figure of first axes
        return obj[0].figure

    # fallback: use current pyplot figure if possible
    try:
        fig = plt.gcf()
        if fig:
            return fig
    except Exception:
        pass

    raise ValueError("Unable to normalize object into a matplotlib Figure.")


def delve_matplotlib_figure(ctx, obj):
    import curses
    from cursesMatplotFig import show_figure_curses

    fig = normalize_figure(obj)

    def launch(stdscr):
        curses.endwin()      # avoid nested wrappers
        show_figure_curses(stdscr, fig)
        return

    curses.wrapper(lambda scr: launch(scr))
    return ctx


register_viewer(
    name="matplotlib_figure",
    predicate=lambda o: (
        is_matplotlib_figure(o)
        or is_matplotlib_axes(o)
        or is_matplotlib_axes_list(o)
    ),
    viewer=delve_matplotlib_figure
)

# --- 3D Mesh / Pointcloud / Voxel viewer integration --------------------------
def is_3d_file(obj):
    if not isinstance(obj, str):
        return False
    p = obj.lower()
    if not os.path.exists(obj):
        return False
    return (
        p.endswith(".obj") or
        p.endswith(".ply") or
        p.endswith(".stl") or
        #p.endswith(".npy") or
        p.endswith(".binvox")
    )

def delve_3d_viewer(ctx, obj):
    import curses
    from cursesMeshVoxel import viewer 

    def launch(stdscr):
        
        curses.endwin()
        viewer(stdscr, obj)

    curses.wrapper(launch)
    return ctx


register_viewer(
    name="3dviewer",
    predicate=lambda o: is_3d_file(o),
    viewer=delve_3d_viewer
)


# --- Netlist / SPICE / Verilog viewer integration -----------------------------

def is_netlist_graph(obj):
    try:
        from cursesNetlists import NetlistSharedGraphModel
        return isinstance(obj, NetlistSharedGraphModel)
    except Exception:
        return False

def is_netlist_text(obj):
    """
    Detect raw SPICE/Verilog netlist text, not generic short strings.
    """
    if not isinstance(obj, str):
        return False
    s = obj.strip()
    if not s:
        return False

    # If it's very short, it’s definitely not a netlist
    if len(s) < 20:
        return False

    # SPICE / Verilog cues
    if any(token in s for token in (".SUBCKT", ".MODEL", ".ENDS", "module", "endmodule")):
        return True

    # Line-based circuit descriptions (heuristic)
    lines = s.splitlines()
    if len(lines) >= 2:
        head = lines[0].lstrip()
        if head and head[0] in "RCLMQX" and any(ch.isdigit() for ch in head):
            return True

    return False

def is_netlist_path(obj):
    if not isinstance(obj, str):
        return False
    p = obj.lower()
    if p.endswith((".sp", ".spi", ".cir", ".v")) and os.path.exists(obj):
        return True
    return False

def load_netlist_into_graph(obj):
    """
    Normalize:
      • NetlistSharedGraphModel → return as-is
      • SPICE/Verilog text      → parse into graph
      • Path string             → load file then parse
    """
    from cursesNetlists import (
        NetlistSharedGraphModel,
        parse_spice_file,
        parse_verilog_structural,
        load_text_file,
        detect_format
    )

    # already a graph
    if isinstance(obj, NetlistSharedGraphModel):
        return obj

    text = None

    # text
    if isinstance(obj, str) and not os.path.exists(obj):
        text = obj

    # path
    if isinstance(obj, str) and os.path.exists(obj):
        text = load_text_file(obj)

    if text is None:
        raise ValueError("Unable to interpret object as netlist text or file.")

    fmt = detect_format(obj if os.path.exists(obj) else "text.v")

    insts = (
        parse_verilog_structural(text)
        if fmt == "verilog"
        else parse_spice_file(text)
    )

    g = NetlistSharedGraphModel()
    for inst in insts:
        g.add_component(inst["name"], inst["type"], inst["ports"], **inst["meta"])
    return g

def delve_netlist(ctx, obj):
    import curses
    from cursesNetlists import netlist_browser_curses, CursesSafeNetlistComponentConsolidation

    g = load_netlist_into_graph(obj)

    # Optional: apply safe consolidations
    try:
        CursesSafeNetlistComponentConsolidation(g).consolidate()
    except Exception:
        pass

    def launch(stdscr):
        curses.endwin()    # avoid double wrapper issues
        netlist_browser_curses(g)
        return

    curses.wrapper(lambda scr: launch(scr))
    return ctx

register_viewer(
    name="netlist",
    predicate=lambda o: (
        is_netlist_graph(o)
        or is_netlist_text(o)
        or is_netlist_path(o)
    ),
    viewer=delve_netlist
)

# --- Neural network model viewer integration ---------------------------------
def is_torch_module(obj):
    """Detect torch.nn.Module without heavy imports."""
    # Quick cheap check first
    if obj.__class__.__name__ == "Module" and obj.__class__.__module__.startswith("torch.nn"):
        return True

    # Avoid importing torch unless already loaded
    import sys
    nn_mod = sys.modules.get("torch.nn")
    if nn_mod is None:
        return False

    try:
        nn = nn_mod
        return isinstance(obj, nn.Module)
    except Exception:
        return False


def is_keras_model(obj):
    """Detect tf.keras.Model with minimal overhead."""
    # Fast name check
    mod = getattr(obj.__class__, "__module__", "")
    if "keras" in mod or mod.startswith("tensorflow.keras"):
        if obj.__class__.__name__ == "Model":
            return True

    # Lazy import only if TensorFlow is already loaded
    import sys
    tf = sys.modules.get("tensorflow")
    if tf is None:
        return False

    try:
        return isinstance(obj, tf.keras.Model)
    except Exception:
        return False


def is_hf_model(obj):
    """Ultra-light detection for Hugging Face transformers models."""
    # Avoid importing transformers unless already in memory
    modname = getattr(obj.__class__, "__module__", "")
    if modname.startswith("transformers."):
        return True

    import sys
    trans = sys.modules.get("transformers")
    if trans is None:
        return False

    try:
        PreTrainedModel = getattr(trans, "PreTrainedModel", None)
        return PreTrainedModel is not None and isinstance(obj, PreTrainedModel)
    except Exception:
        return False



def delve_neural_model(ctx, obj):
    import curses
    from cursesNeuralNetModel import view_model

    # The viewer already uses curses.wrapper internally.
    def launch(_scr):
        curses.endwin()
        view_model(obj)     # launches full model inspector UI
        return

    curses.wrapper(launch)
    return ctx


register_viewer(
    name="neural_model",
    predicate=lambda o: (
        is_torch_module(o)
        or is_keras_model(o)
        or is_hf_model(o)
    ),
    viewer=delve_neural_model
)

# --- pandas / DataFrame viewer integration -----------------------------------
def is_dataframe_obj(obj):
    import pandas as pd, numpy as np
    if isinstance(obj, pd.DataFrame):
        return True
    if isinstance(obj, np.ndarray):
        return obj.ndim <= 2      # only 1D/2D arrays
    if isinstance(obj, str):
        ext = obj.lower().rsplit('.', 1)[-1]
        return ext in ('csv', 'tsv', 'xlsx')
    return False

def is_2d_numpy_array(obj):
    try:
        import numpy as np
        return isinstance(obj, np.ndarray) and obj.ndim == 2
    except Exception:
        return False


def is_csv_path(obj):
    if not isinstance(obj, str):
        return False
    if not obj.lower().endswith(".csv"):
        return False
    return os.path.exists(obj)

def delve_dataframe(ctx, obj):
    import curses
    from cursesDataFrame import idf  # your file containing the TUI

    # idf() accepts DataFrame, ndarray, or CSV path directly
    # so we just pass it as-is.

    def launch(stdscr):
        # idf uses curses.wrapper internally, so we bypass it here:
        curses.endwin()  # clean up controlling terminal
        idf(obj)
        return

    curses.wrapper(lambda scr: launch(scr))
    return ctx

# --- DICOM viewer integration (please, don't use this, and at least with pydicom)  -------------------------------------------------
import os

def is_dicom_path(obj):
    """
    Detects .dcm files or any path that looks like DICOM.
    """
    if not isinstance(obj, str):
        return False
    low = obj.lower()
    if low.endswith(".dcm") and os.path.exists(obj):
        return True
    # heuristic: a file exists AND starts with DICM signature
    if os.path.exists(obj):
        try:
            with open(obj, "rb") as f:
                f.seek(128)
                sig = f.read(4)
                return sig == b"DICM"
        except Exception:
            return False
    return False


def is_pydicom_object(obj):
    """
    Detect pydicom Dataset without forcing import if unused.
    """
    mod = getattr(obj.__class__, "__module__", "")
    return mod.startswith("pydicom.")


def delve_dicom(ctx, obj):
    import curses
    from cursesDICOM import delver_dicom_viewer

    def launch(stdscr):
        delver_dicom_viewer(ctx, obj)

    curses.wrapper(launch)
    return ctx



register_viewer(
    name="dicom",
    predicate=lambda o: (
        is_dicom_path(o)
        or is_pydicom_object(o)
    ),
    viewer=delve_dicom
)


# --- Time-series / waveform viewer integration (cursesScope) -----------------
def is_timeseries_array(obj):
    try:
        import numpy as np
        if not isinstance(obj, np.ndarray):
            return False

        # 1D signals always qualify
        if obj.ndim == 1:
            return True

        # 2D: only treat as timeseries if it's long (many samples) and few channels
        if obj.ndim == 2 and obj.shape[0] > obj.shape[1] * 4:
            return True

        return False
    except Exception:
        return False


def is_timeseries_list(obj):
    if isinstance(obj, (list, tuple)):
        # (data, sr) tuple is handled separately
        if len(obj) == 2 and isinstance(obj[1], (int, float)):
            import numpy as np
            arr = np.asarray(obj[0])
            return arr.ndim in (1, 2)
        # bare list/tuple array
        try:
            import numpy as np
            arr = np.asarray(obj)
            return arr.ndim in (1, 2)
        except Exception:
            return False
    return False

def is_timeseries_file(obj):
    if not isinstance(obj, str):
        return False
    if not os.path.exists(obj):
        return False
    ext = obj.lower().split(".")[-1]
    return ext in ("wav", "aiff", "flac", "ogg")

def delve_timeseries(ctx, obj):
    import curses
    from cursesScope import cursesScope

    # We simply forward the raw object to cursesScope, because its
    # internal load_signal() handles all normalization.
    def launch(stdscr):
        curses.endwin()  # avoid nested curses state
        cursesScope(stdscr, obj)

    curses.wrapper(lambda scr: launch(scr))
    return ctx


register_viewer(
    name="timeseries",
    predicate=lambda o: (
        is_timeseries_array(o)
        or is_timeseries_list(o)
        or is_timeseries_file(o)
    ),
    viewer=delve_timeseries
)


# --- SQL database viewer integration -----------------------------------------
import os

SQLITE_EXTS = {".sqlite", ".db", ".sqlite3"}


def is_sqlite_path(obj):
    if not isinstance(obj, str):
        return False
    low = obj.lower()
    ext = os.path.splitext(low)[1]
    if ext in SQLITE_EXTS and os.path.exists(obj):
        return True
    return False


def is_postgres_descriptor(obj):
    """
    Detect tuple format:
        ("postgres", { "host":..., "dbname":..., "user":..., "password":..., "port":... })
    """
    if not isinstance(obj, tuple):
        return False
    if len(obj) != 2:
        return False
    tag, params = obj
    if tag != "postgres":
        return False
    if not isinstance(params, dict):
        return False
    return True


def delve_sql(ctx, obj):
    import curses

    # import your SQL viewer module here
    from cursesSQLDB import (
        delver_sql_viewer
    )

    def launch(stdscr):
        curses.endwin()

        # SQLite path
        if is_sqlite_path(obj):
            delver_sql_viewer(obj)

        # Postgres descriptor
        elif is_postgres_descriptor(obj):
            tag, params = obj
            # expects keys host, dbname, user, password, port
            required = {"host", "dbname", "user", "password"}
            missing = required - set(params.keys())
            if missing:
                print(f"\nMissing fields for postgres connection: {missing}")
                input("\nPress Enter to return…")
                return
            host = params["host"]
            dbname = params["dbname"]
            user = params["user"]
            password = params["password"]
            port = params.get("port", 5432)
            delver_sql_viewer(host=host, dbname=dbname, user=user, password=password, port=port)

        curses.doupdate()
        return

    curses.wrapper(lambda scr: launch(scr))
    return ctx


register_viewer(
    name="sql",
    predicate=lambda o: is_sqlite_path(o) or is_postgres_descriptor(o),
    viewer=delve_sql
)

# --- Numeric Tensor / Array viewer integration -------------------------------
def is_tensor_obj(obj):
    try:
        import numpy as np
        arr = np.asarray(obj)
        return arr.ndim >= 3       # <-- Only launch viewer when rank ≥ 3
    except Exception:
        return False

def delve_tensor(ctx, obj):
    from cursesTensor import delver_tensor_viewer
    delver_tensor_viewer(obj, ctx)
    return ctx

register_viewer(
    name="tensor",
    predicate=is_tensor_obj,
    viewer=delve_tensor
)

def is_molecule_obj(obj):
    try:
        from cursesMolecules import Molecule
        return isinstance(obj, Molecule)
    except Exception:
        return False

def is_smiles_string(obj):
    """
    Lightweight heuristic for SMILES recognition.
    Accepts common atom symbols and syntax, rejects likely code or netlists.
    """
    if not isinstance(obj, str):
        return False

    s = obj.strip()
    if not s or " " in s or len(s) > 200:
        return False

    # Contains at least one letter, and only SMILES-safe characters
    allowed = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789@+-=#$()[]/.\\")
    if not set(s) <= allowed:
        return False

    # Heuristic: must contain at least one valid element symbol
    if not any(elem in s for elem in (
        "C", "N", "O", "S", "P", "F", "Cl", "Br", "I"
    )):
        return False

    # Avoid matching single letters or very short netlist-like strings
    if len(s) < 3:
        return False

    # Avoid accidental Verilog/module keywords
    if any(tok in s for tok in (".SUBCKT", ".MODEL", ".ENDS", "module", "endmodule")):
        return False

    return True


def is_molfile_path(obj):
    if not isinstance(obj, str):
        return False
    return obj.lower().endswith(".mol") and os.path.exists(obj)

def delve_molecule(ctx, obj):
    from cursesMolecules import molecule_viewer, load_molecule
    import curses

    # normalize to list-of-entries because the molecule TUI expects a list
    if is_molecule_obj(obj):
        entries = [obj]
    else:
        entries = [obj]

    def launch(stdscr):
        molecule_viewer(stdscr, entries)

    curses.wrapper(launch)
    return ctx   # keep same delver context

register_viewer(
    name="molecule",
    predicate=lambda o: (
        is_molecule_obj(o)
        or is_smiles_string(o)
        or is_molfile_path(o)
        or is_molfile_path(o)
    ),
    viewer=delve_molecule
)

register_viewer(
    name="dataframe",
    predicate=lambda o: (
        is_dataframe_obj(o)
        or is_2d_numpy_array(o)
        or is_csv_path(o)
    ),
    viewer=delve_dataframe
)

register_viewer(
    name="embeddings",
    predicate=lambda o: (
        is_embedding_array(o)
        or is_npy_path(o)
        or is_embedding_tuple(o)
    ),
    viewer=delve_embeddings
)



###############################################################################
# Delve Dispatcher
###############################################################################


def delve(obj):
    """
    Unified user-facing entry point.
    Creates a context and dispatches entirely through registry-driven logic.
    Falls back to Python-object viewer if no specialized viewer matches.
    """
    import curses
    ctx = DelveContext(obj)

    if DEBUG_DISPATCH:
        print("\n[delve] dispatching for object:", type(obj).__name__)

    try:
        result = dispatch_viewer(ctx, obj)
        if result is not None:
            return result
    except Exception:
        traceback.print_exc()

    # fallback - basic Python object viewer
    try:
        from cursesPython import delver_python_viewer
        return delver_python_viewer(obj, ctx)
    except Exception:
        traceback.print_exc()
        print("No suitable viewer available for this object.")
        return ctx

def delve_encoded(encoded):
    """
    The notebook sends us an encoded object string.
    We decode it, create a context, and dispatch normal viewers.
    """
    obj = _decode_obj(encoded)
    return delve(obj)

# Default instance with safe defaults
delver_pdb = DelverPDBIntegration(
    auto_locals=False,
    auto_return=False,
    auto_exceptions=True
)

def bp_debug():
    delver_pdb.set_trace()

def enable_delver_breakpoint():
    delver_pdb.activate()



def advertiseDelveableFileExtensions(as_json=False):
    """
    Advertise the file extensions, patterns, and capabilities that Delver can
    handle. This is consumed by notals to offer context-sensitive actions.

    Returns a list of dicts:
        {
            "label": "Human readable name",
            "extensions": {".ext", ...} or {"*"} for generic,
            "predicate": callable or None,  # optional type-level detection
        }

    If as_json=True, returns a JSON-safe version with:
      - 'extensions' as lists
      - 'predicate' replaced with its name or None
    """

    def block(exts, label, predicate=None):
        return {
            "label": label,
            "extensions": set(exts),
            "predicate": predicate,
        }

    blocks = [
        block({".ipynb"}, "Notebook Viewer", predicate=is_ipynb),
        block({".mol", ".smi", ".sdf"}, "Molecule Viewer",
              predicate=lambda o: (
                  is_molecule_obj(o)
                  or is_smiles_string(o)
                  or is_molfile_path(o)
              )),
        block({".h5", ".hdf5"}, "HDF5 / Hierarchical Viewer", predicate=is_hdf_like),
        block({".json", ".gml", ".graphml"}, "Graph Viewer",
              predicate=lambda o: (
                  is_graph_native(o)
                  or is_graph_d3(o)
                  or is_graph_networkx(o)
              )),
        block({".npy"}, "Embedding Viewer",
              predicate=lambda o: (
                  is_embedding_array(o)
                  or is_npy_path(o)
                  or is_embedding_tuple(o)
              )),
        block({".obj", ".ply", ".stl", ".binvox"}, "3D Mesh / Voxel Viewer",
              predicate=is_3d_file),
        block({".sp", ".spi", ".cir", ".v"}, "Netlist Viewer",
              predicate=lambda o: (
                  is_netlist_graph(o)
                  or is_netlist_text(o)
                  or is_netlist_path(o)
              )),
        block({".png", ".jpg", ".jpeg", ".gif", ".tiff"}, "Image Viewer"),
        block({".mp4", ".mp3", ".wav", ".ogg", ".flac"}, "Media / Timeseries Viewer",
              predicate=lambda o: (
                  is_timeseries_array(o)
                  or is_timeseries_list(o)
                  or is_timeseries_file(o)
              )),
        block({".dcm"}, "DICOM Viewer",
              predicate=lambda o: (
                  is_dicom_path(o)
                  or is_pydicom_object(o)
              )),
        block({".csv", ".tsv", ".xlsx"}, "DataFrame Viewer",
              predicate=lambda o: (
                  is_dataframe_obj(o)
                  or is_2d_numpy_array(o)
                  or is_csv_path(o)
              )),
        block({".db", ".sqlite", ".sqlite3"}, "SQL Database Viewer",
              predicate=is_sqlite_path),
        block({".json", ".yaml", ".yml", ".toml", ".txt"},
              "Generic Structured Data Viewer"),
        block({".py"}, "Python Source Viewer"),
        block({"*"}, "Generic Object Viewer"),
    ]

    if as_json:
        # Fully JSON-safe: convert sets and predicates
        safe_blocks = []
        for b in blocks:
            p = b["predicate"]
            safe_blocks.append({
                "label": b["label"],
                "extensions": sorted(list(b["extensions"])),  # convert set → list
                "predicate": getattr(p, "__name__", "lambda") if callable(p) else None
            })
        return safe_blocks

    return blocks


if __name__ == "__main__":
    import sys, json, os, traceback

    # Support for: python cursedelvermeta.py --advertise
    if len(sys.argv) > 1 and sys.argv[1] == "--advertise":
        try:
            # always call with as_json=True for safety
            blocks = advertiseDelveableFileExtensions(as_json=True)
            print(json.dumps(blocks, indent=2))
        except Exception:
            breakpoint()
            traceback.print_exc()
            sys.exit(1)
        sys.exit(0)



    # Support for: python cursedelvermeta.py <file_or_object>
    if len(sys.argv) > 1:
        target = sys.argv[1]
        try:
            # If it looks like a file path, read or pass it appropriately
            if os.path.exists(target):
                # For text-based formats, read contents;
                # for binaries, just pass the path.
                ext = os.path.splitext(target)[1].lower()
                if ext in {".smi", ".json", ".yaml", ".yml", ".toml", ".txt"}:
                    with open(target, "r", encoding="utf-8", errors="ignore") as f:
                        data = f.read()
                    delve(data)
                else:
                    delve(target)
            else:
                # Non-file argument: could be a SMILES string, etc.
                delve(target)
        except Exception:
            traceback.print_exc()
            sys.exit(1)


###############################################################################
# End of File
###############################################################################




# ---------------------------------------------------------------------------
# Delver Architecture Notes (Core + Viewer Responsibilities)
#
# This system is divided into:
#   - cursedelvermeta/        (runtime: context, history, transforms, routing)
#   - cursesDatatypeA2*.py       (viewers: dataframe, tensor, graph, etc.)
#
# The following planned features should be implemented in the indicated layer:
#
# 1) Object Neighborhood Navigation (attributes / container refs)
#    Location: cursedelvermeta
#    Add helpers to enumerate referenced objects and allow pushing them
#    via DelveContext. Viewers call into these helpers to drill deeper.
#
# 2) Live Watches (observed values that refresh when revisiting context)
#    Location: new module: cursedelver_watches.py
#    Store watches inside DelveContext; viewers optionally display them.
#
# 3) Branching History (undo tree instead of linear list)
#    Location: DelveContext (replace history list with a small persistent tree)
#    Navigation changes only; viewers don’t need structural awareness.
#
# 4) Staged Pipelines (preview pending transforms before committing)
#    Location: new viewer: cursesdelver_pipeline_viewer.py
#    Runtime adds ctx.pending_transforms list; UI previews via copy.
#
# 5) Lenses (referential sub-views back to a parent object)
#    Location: cursedelvermeta
#    Introduce a Lens(obj, accessor) wrapper so viewers can round-trip focus.
#
# 6) Snapshots (save/restore object state for later return)
#    Location: cursedelvermeta (optional dependency on pickle/cloudpickle)
#    Store snapshots under .snapshots/ ; restoring swaps ctx.history.
#
# 7) Diff Viewer (type-aware comparison between two objects)
#    Location: new viewer: cursesdelver_diff.py
#    Dispatcher calls into the diff viewer when two objects are selected.
#
# 8) Code Round-Tripping (record transform steps as regeneration code)
#    Location: DelveContext.apply_transform
#    Store text describing the applied transform; viewers may expose export UI.
#
# 9) Inline Value Hints in Notebook / Editor Modes
#    Location: notebook UI, NOT core or viewers
#    Simply query ctx.current and render a summary in surrounding editor.
#
# 10) Callable History Nodes (export pipeline as a Python function)
#     Location: DelveContext
#     Provide a method to return a function that replays transforms from root.
#
# The rule:
#   - Behavior that changes "what an object *is* or how we move between objects"
#       belongs in cursedelvermeta.
#   - Behavior that changes "how an object *looks* or is interacted with"
#       belongs in a viewer under cursesdelver_*.
# ---------------------------------------------------------------------------

