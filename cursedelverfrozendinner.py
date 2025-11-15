#!/usr/bin/env python3
"""
cursedelverfrozendinner.py
------------------------------------

A minimal "frozen dinner" module for Delver-like object worlds.
Provides:

    - WorldState: a container for globals, workspace, and root object.
    - freeze_world(path, world)
    - thaw_world(path)

Uses Python pickle (unsafe for untrusted input!) as requested.

NOTES:
------
This **does not** integrate with the curses inspector yet.
Where such integration should occur for Option 2 is clearly marked.

This module expects that:
    - snapshot_value / restore_value from your earlier code
      are available and imported (or pasted here).
    - delver histories or additional UI state may be added later.
"""


import pickle
import inspect
import types
import sys
from typing import Any, Dict, Optional


############################################################
# Utilities: Symbolic module/global reference capture
############################################################

def _refname(obj):
    """Return symbol like 'module.name' if possible, else None."""
    mod = getattr(obj, "__module__", None)
    qual = getattr(obj, "__qualname__", None)
    if mod and qual:
        return f"{mod}.{qual}"
    return None


def _snapshot_globals(module: types.ModuleType) -> Dict[str, Any]:
    """
    Snapshot a module's globals using symbolic references when possible.

    This is intentionally shallow: globals holding complex objects are
    NOT deep-copied here — we presumably capture the true active object
    world through `snapshot_value` on your delver root.

    This is more like a linkage table than a full memory dump.
    """
    out = {}

    for k, v in module.__dict__.items():
        # Skip private symbols, builtins, modules, import machinery
        if k.startswith("__") and k.endswith("__"):
            continue
        if isinstance(v, types.ModuleType):
            continue

        ref = _refname(v)
        if ref:
            out[k] = {"$refname": ref}
        else:
            try:
                # Best effort: pickle if possible, else drop.
                pickle.dumps(v)
                out[k] = v
            except Exception:
                # Unpicklable & no refname → omit
                continue

    return out


def _restore_globals(module: types.ModuleType, gspec: Dict[str, Any]):
    """
    Restore module globals from `_snapshot_globals`.

    NOTE:
        - This does NOT erase globals not listed.
        - It only overwrites entries explicitly captured.
        - Perfect fidelity is not possible in Python.
    """
    for k, v in gspec.items():
        if isinstance(v, dict) and "$refname" in v:
            modname, _, attr = v["$refname"].partition(".")
            mod = __import__(modname)
            setattr(module, k, getattr(mod, attr))
        else:
            setattr(module, k, v)


############################################################
# Workspace abstraction
#
# Rather than restoring real CPython locals, we maintain a
# simple dict that behaves like a workspace.
############################################################

class Workspace(dict):
    """
    A synthetic locals scope. Unlike real frame locals, this can be
    snapshotted and restored safely.

    Option 2 integration point:
        The curses inspector could expose the workspace
        for browsing and editing.
    """
    pass


############################################################
# WorldState
############################################################

class WorldState:
    """
    Represents all persistent state of a Delver work-session.

    Contains:
        - root:        the main object under inspection
        - workspace:   synthetic locals (Workspace)
        - globals:     symbolic snapshot of target module globals
        - meta:        optional metadata (timestamps, labels, etc.)
        - history:     optional delver history list (empty for now)

    Option 2 integration points:
        - store per-view UI state
        - store delver navigation tree/history
        - store scroll positions, selected node, viewer mode
    """

    def __init__(self,
                 root: Any,
                 module: Optional[types.ModuleType] = None,
                 workspace: Optional[Workspace] = None,
                 meta: Optional[dict] = None):

        self.root = root
        self.workspace = workspace or Workspace()
        self.meta = meta or {}

        if module is None:
            # Infer module from root object, fallback to __main__
            module = inspect.getmodule(root) or sys.modules["__main__"]

        self.module_name = module.__name__
        self.globals_spec = _snapshot_globals(module)

        # Placeholder for delver history — useful for Option 2.
        self.history = []


############################################################
# Freeze / Thaw
############################################################

def freeze_world(path: str, world: WorldState):
    """
    Save a WorldState to disk via pickle.

    WARNING:
        Pickle is not safe for untrusted files.
        This is intended for personal use only.

    Option 2 integration:
        Before freezing, you could request the curses inspector
        to capture the current UI state and write it into
        world.meta / world.history.
    """

    data = {
        "module_name": world.module_name,
        "globals": world.globals_spec,
        "workspace": world.workspace,
        "root": world.root,
        "meta": world.meta,
        "history": world.history,
    }

    with open(path, "wb") as f:
        pickle.dump(data, f)


def thaw_world(path: str) -> WorldState:
    """
    Restore a WorldState from a pickle file.

    Restores:
        - root object
        - workspace
        - globals into the associated module (symbolically)
        - optional meta and history

    Option 2 integration:
        After thawing, the curses inspector could be reopened with
        the restored root + history + viewer state.
    """

    with open(path, "rb") as f:
        data = pickle.load(f)

    # Locate target module
    module = __import__(data["module_name"])
    _restore_globals(module, data["globals"])

    ws = data["workspace"]
    root = data["root"]

    world = WorldState(root=root, module=module, workspace=ws, meta=data["meta"])
    world.history = data.get("history", [])

    return world

