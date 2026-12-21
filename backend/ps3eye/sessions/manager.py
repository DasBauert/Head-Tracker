"""Exactly one active session per backend - it owns the cameras."""

import threading

from .base import Session, SessionContext
from .registry import SESSION_TYPES


class SessionBusy(RuntimeError):
    def __init__(self, current: dict):
        super().__init__(f"{current['label']} is running")
        self.current = current


class UnknownSession(ValueError):
    pass


class SessionManager:
    def __init__(self, ctx: SessionContext):
        self.ctx = ctx
        self._lock = threading.Lock()
        self._current: Session | None = None

    @property
    def current(self) -> Session | None:
        return self._current

    def status(self) -> dict | None:
        session = self._current
        return session.status() if session else None

    def start(self, variant: str, kind: str, params: dict | None = None, replace: bool = False) -> Session:
        """Starts a session. If another one is already running (and replace=False),
        SessionBusy is raised - the UI then asks whether to replace it. A
        finished/failed session is always replaced."""
        cls = SESSION_TYPES.get((variant, kind))
        if cls is None:
            raise UnknownSession(f"no session {kind!r} for variant {variant!r}")
        with self._lock:
            old = self._current
            if old is not None and old.running:
                same = old.kind == kind and old.variant == variant and old.params == (params or {})
                if same:
                    return old  # already the requested session - nothing to do
                if not replace:
                    raise SessionBusy(old.status())
            if old is not None:
                old.replaced = True
                old.stop()
            session = cls(self.ctx, variant, params)
            self._current = session
            session.start()
            return session

    def stop(self) -> None:
        with self._lock:
            session = self._current
            self._current = None
        if session is not None:
            session.stop()
            self.ctx.events.publish({"type": "session", "session": None})

    def shutdown(self) -> None:
        self.stop()
