"""
cursedelvermeta.collab
Shared inspection state for multi-user collaborative Delver sessions.

This does NOT do networking.
It only:
  - Maintains a shared registry of visible objects.
  - Lets multiple UI sessions subscribe to "context changed" events.
  - Propagates navigation events across sessions.

External transports attach by calling:
    session.on("switch", callback)
    session.emit("switch", obj_id)
    or SharedState.broadcast(...)
"""

import weakref
import threading


class SharedState:
    """
    A singleton-like coordination object.
    One running Python kernel → one SharedState.

    Tracks:
      - object registry (obj -> id)
      - reverse registry (id -> obj)
      - currently active object selection (optional)
      - connected sessions (zero or many)
    """

    _instance = None
    _lock = threading.Lock()

    def __new__(cls):
        with cls._lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
                cls._instance._init()
        return cls._instance

    def _init(self):
        self._registry = weakref.WeakValueDictionary()
        self._rev = {}
        self._next_id = 1
        self.sessions = weakref.WeakSet()
        self.current_id = None

    # ------------------------------- Registry -------------------------------

    def register_obj(self, obj):
        """
        Ensure obj has an ID. Return the ID.
        """
        oid = self._rev.get(id(obj))
        if oid is not None:
            return oid

        oid = self._next_id
        self._next_id += 1

        self._registry[oid] = obj
        self._rev[id(obj)] = oid
        return oid

    def get_obj(self, oid):
        return self._registry.get(oid)

    # ------------------------------- Broadcast ------------------------------

    def broadcast(self, event, payload, origin=None):
        """
        Notify all sessions *except* the sender (if any).
        """
        for sess in list(self.sessions):
            if sess is origin:
                continue
            sess._deliver(event, payload)


class Session:
    """
    One UI attached to the shared state.

    Example:
        from cursedelvermeta.collab import Session, SharedState

        state = SharedState()
        sess = Session(state)

        sess.on("switch", lambda oid: print("Other user moved to:", oid))
        sess.send_switch(obj)   # tell others
    """

    def __init__(self, state=None):
        self.state = state or SharedState()
        self.state.sessions.add(self)
        self._handlers = {}

    # ------------------------------ Subscription ----------------------------

    def on(self, event, handler):
        """
        Subscribe to events: "switch", "history", ...
        """
        self._handlers.setdefault(event, []).append(handler)

    def _deliver(self, event, payload):
        for h in self._handlers.get(event, []):
            try:
                h(payload)
            except Exception:
                pass  # Never break event chain

    # ------------------------------ Actions ---------------------------------

    def switch_to_object(self, obj):
        """
        Called when *this UI's* user selects a new object.
        This:
          - Assigns it an ID if necessary,
          - Broadcasts switch event to others,
          - Updates SharedState.current_id.
        """
        oid = self.state.register_obj(obj)
        self.state.current_id = oid
        self.state.broadcast("switch", oid, origin=self)

    def announce_history_change(self, ctx):
        """
        Optional: broadcast when history stack changes.
        E.g., ctx.push(...) calls this.
        """
        # We could broadcast the history index or the full path.
        self.state.broadcast("history", ctx.index, origin=self)

    # ------------------------------ API for UIs -----------------------------

    def follow(self, oid):
        """
        UI calls this to load another user's selected object.
        """
        return self.state.get_obj(oid)

