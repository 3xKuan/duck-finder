"""Ask the duck on your own computer: type a question and watch it walk there.

    python ask.py        Windows, Linux
    mjpython ask.py      macOS
"""

import threading
import time
from pathlib import Path

import mujoco.viewer

from duck_finder.finder import go_to
from duck_finder.memory import Memory
from duck_finder.simulator import DECISION_SECONDS, Simulator
from duck_finder.understand import find_item

memory = Memory.load(Path(__file__).parent / "data/room.json")


def main() -> None:
    sim = Simulator(memory.all())
    with mujoco.viewer.launch_passive(sim.model, sim.data) as viewer:
        viewer.cam.lookat[:] = (0, 0, 0)
        viewer.cam.distance, viewer.cam.azimuth, viewer.cam.elevation = 4.2, 90, -50

        def show(_):
            viewer.sync()
            time.sleep(DECISION_SECONDS)

        print("I remember these: " + ", ".join(p.item for p in memory.all()))
        while viewer.is_running():
            sentence = input("\nWhat are you looking for? (press Enter to quit) ")
            if not sentence.strip():
                break
            item = find_item(sentence)
            place = memory.recall(item) if item else None
            if place is None:
                print("I don't remember where that is.")
                continue
            print(f"I remember: {item}, {place.where}. Follow me!")
            trip = go_to(sim, place, [p for p in memory.all() if p != place], on_step=show)
            if trip.arrived:
                print(f"Here we are, {trip.distance * 100:.0f} cm away after {trip.seconds:.0f} seconds.")
            else:
                print("I couldn't get there.")
    # Wait for the window to close fully, or Python can crash on exit
    for thread in threading.enumerate():
        if thread not in (threading.main_thread(), threading.current_thread()):
            thread.join(timeout=3)


if __name__ == "__main__":
    main()
