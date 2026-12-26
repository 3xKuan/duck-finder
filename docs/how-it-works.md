# What happens after you ask "Where are the scissors?"

## 1. Understand: `duck_finder/understand.py`

The program looks for words it knows. "Scissors" and "shears" both mean the scissors. It first removes phrases that only look like an item, such as "key ring" or "glasses case". If you ask about two things at once, it says it doesn't know instead of guessing.

**Try it:** add your own words under `aliases` in `data/vocabulary.json`.

## 2. Remember: `duck_finder/memory.py`

The memory is the list in `data/room.json`. Each item has a name, a place and coordinates in meters, with (0, 0) at the center of the room. This step needs no training.

**Try it:** change the scissors' `x` to `0.3` and ask again.

## 3. Navigate: `duck_finder/navigate.py`

First it plans a route. If the straight line would step on another item, it places 8 candidate points around each item and finds the shortest way through them.

Then, 50 times a second, it decides what to do:

- Far off course: turn on the spot.
- Roughly on course: walk forward and correct the heading on the way.
- Within 22 cm of the target: stop.

**Try it:** set `clearance` to `0` and see whether the duck trips.

## 4. Walk: `duck_finder/simulator.py`

The previous step only says "walk forward" or "turn left". A policy trained by Pollen Robotics with reinforcement learning works out how to move the 14 joints. Every 0.02 seconds it reads 61 numbers (body tilt, joint angles, its last action, the command and so on) and outputs a target angle for each joint.

This policy stands still when told to walk slower than about 0.3 m/s, so the duck can't creep up on the target. It has to walk to the right spot and stop. The command is 0.3 m/s, but in testing the duck closed in on its target at only about 0.08 m/s on average, including the time spent turning.

## Why does it fail?

The first version walked straight at the target. In 200 development trips it touched another item in 24, fell 11 times and failed to arrive 4 times. Every fall was on a trip where it had touched something.

With route planning added, the same 200 trips had no contact and no falls. The walking policy did not change at all, only the route it was given.

## Not done yet

1. Position errors and furniture
2. Using the camera to check that an item is still there, and updating the memory if it isn't
3. Asking by voice
