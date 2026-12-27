"""Holds the live AquaSystem, serialises access to it, and saves it to a JSON file."""

from __future__ import annotations

import json
import logging
import os
import threading
from pathlib import Path

from .scenario import SEED_REQUESTS, demo_state
from .system import AquaSystem

log = logging.getLogger("aquaroute")


def new_demo() -> AquaSystem:
    s = AquaSystem(demo_state())
    for area, litres, urgency, reason in SEED_REQUESTS:
        s.register(area, litres, urgency, reason)
    s.process_intake(4)                      # four are scored; the rest still wait in the intake queue
    s.log.clear()
    s._log("info", "Demo district loaded: 3 sources, 7 valves, 12 areas, 4 tankers.")
    return s


class Runtime:
    def __init__(self, path: str | None):
        self.lock = threading.RLock()
        self.path = None if path in (None, "", ":memory:") else Path(path)
        self.system = self._load()

    def _load(self) -> AquaSystem:
        if self.path and self.path.exists():
            try:
                return AquaSystem(json.loads(self.path.read_text(encoding="utf-8")))
            except (OSError, ValueError, KeyError, TypeError) as e:
                bad = self.path.with_suffix(".corrupt")
                log.warning("Could not read %s (%s). Moved it to %s and started the demo district.", self.path, e, bad)
                try:
                    os.replace(self.path, bad)
                except OSError:
                    pass
        return new_demo()

    def save(self):
        if not self.path:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.system.to_state()), encoding="utf-8")
            os.replace(tmp, self.path)                 # atomic: a crash never leaves half a file
        except OSError as e:
            log.error("Could not save state to %s: %s", self.path, e)

    def reset(self):
        self.system = new_demo()
        self.save()
