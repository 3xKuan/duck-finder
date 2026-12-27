"""Storage: keep the room, the duck's memory and where it stands, so that nothing is lost when you quit."""

import json
import os
from pathlib import Path

from .localize import Pose
from .memory import Memory

DATA = Path(__file__).parent.parent / "data"
ROOM = DATA / "room.json"  # how everything starts out
SAVED = DATA / "my_room.json"  # how you left it. Delete this file to start over


def load(start: Pose, saved: Path = SAVED) -> tuple[Memory, Memory, Pose]:
    """Return the real room, what the duck remembers, and where the duck stands."""
    if not saved.exists():
        return Memory.load(ROOM), Memory.load(ROOM), start
    data = json.loads(saved.read_text(encoding="utf-8"))
    return Memory.from_dict(data["room"]), Memory.from_dict(data["memory"]), tuple(data["duck"])


def save(room: Memory, memory: Memory, duck: Pose, saved: Path = SAVED) -> None:
    data = {"room": room.to_dict(), "memory": memory.to_dict(), "duck": [round(v, 3) for v in duck]}
    draft = saved.with_suffix(".tmp")  # so that a crash halfway can't ruin the file
    draft.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(draft, saved)
