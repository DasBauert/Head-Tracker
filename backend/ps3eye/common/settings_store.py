"""Loading/saving the settings as JSON, with validation and a live snapshot.

Sessions (trackers, tools) read store.current per frame - an immutable model
object that is atomically replaced by a new one on every change. A running
frame therefore never sees a half-changed state, and changes from the UI take
effect from the next frame on.
"""

import json
import os
import tempfile
import threading
from pathlib import Path
from typing import Callable, Generic, TypeVar

from pydantic import BaseModel

M = TypeVar("M", bound=BaseModel)


def write_json_atomic(path: Path, data) -> None:
    """Writes to a temp file next to it first and then renames - a crash in the
    middle of writing never leaves a half JSON file behind."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
            f.write("\n")
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise


class NoActiveSetup(RuntimeError):
    """Changing without a created setup - create/select a setup first."""


class SettingsStore(Generic[M]):
    def __init__(self, path: Path | None, model: type[M]):
        """path None = no active setup: defaults, changing is not possible."""
        self.path = Path(path) if path is not None else None
        self.model = model
        # One change at a time, from reading the current state to the last listener:
        # two PATCHes of different fields then cannot overwrite each other, and
        # listeners see the changes in order. Reentrant - a listener may change
        # the store itself.
        self._lock = threading.RLock()
        self._listeners: list[Callable[[M, M], None]] = []
        # True while switch() notifies the subscribers - for subscribers that only
        # care about real user changes (not the setup switch)
        self.switching = False
        self._current = self._load()

    def _load(self) -> M:
        """If the file is missing, the model defaults apply (not saved yet)."""
        if self.path is None or not self.path.exists():
            return self.model()
        with open(self.path, encoding="utf-8") as f:
            return self.model.model_validate(json.load(f))

    @property
    def current(self) -> M:
        return self._current

    def subscribe(self, listener: Callable[[M, M], None]) -> Callable[[], None]:
        """listener(old, new) after every change. Returns an unsubscribe function."""
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    def replace(self, data: dict) -> M:
        """Complete new state (PUT). Raises pydantic.ValidationError."""
        with self._lock:
            return self._commit(self.model.model_validate(data))

    def update(self, changes: dict) -> M:
        """Change only the given fields (PATCH). Raises pydantic.ValidationError."""
        with self._lock:
            merged = {**self._current.model_dump(), **changes}
            return self._commit(self.model.model_validate(merged))

    def reset(self) -> M:
        with self._lock:
            return self._commit(self.model())

    def switch(self, path: Path | None) -> M:
        """Switch to the settings file of another setup (subscribers learn about it
        like a normal change)."""
        with self._lock:
            old = self._current
            self.path = Path(path) if path is not None else None
            self._current = self._load()
            new = self._current
            if new != old:
                self.switching = True
                try:
                    self._notify(old, new)
                finally:
                    self.switching = False
            return new

    def _commit(self, new: M) -> M:
        """Save and notify - the caller holds the lock."""
        if self.path is None:
            raise NoActiveSetup("create or select a setup first")
        old = self._current
        write_json_atomic(self.path, new.model_dump(mode="json"))
        self._current = new
        self._notify(old, new)
        return new

    def _notify(self, old: M, new: M) -> None:
        for listener in list(self._listeners):
            listener(old, new)
