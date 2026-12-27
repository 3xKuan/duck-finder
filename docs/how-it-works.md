# What happens after you ask "Where are the scissors?"

## 1. Understand: `duck_finder/understand.py`

The program looks for words it knows. "Scissors" and "shears" both mean the scissors. It first removes phrases that only look like an item, such as "key ring" or "glasses case". If you name several things, the duck visits them in the order you said them.

**Try it:** add your own words under `aliases` in `data/vocabulary.json`.

## 2. Remember: `duck_finder/memory.py`

The memory is the list in `data/room.json`. Each item has a name, a place and coordinates in meters, with (0, 0) at the center of the room. This step needs no training.

**Try it:** change the scissors' `x` to `0.3` and ask again.

The list also holds the furniture: where the middle of each piece is, and its width, depth and height.

**Try it:** move the table by changing its `x` and `y`. Don't leave the duck standing inside it: it starts at (0, -0.7).

## 3. Locate: `duck_finder/localize.py` and `duck_finder/sensor.py`

A real duck never knows exactly where it is. Pollen Robotics [measured this](https://pollen-robotics.com/microduck/blog/microduck-slam/): their mapping software was typically 3 to 5 cm off, and 15 cm at worst. So the simulated duck isn't told its true position either. It has three imperfect sources:

| Source | How it is wrong here |
|---|---|
| Position on the map | Always off by a set amount, such as 5 cm, in a direction that slowly wanders. The heading is 3° off. |
| Counting its own steps (odometry) | Drifts by 2.4 cm for each meter walked, and is 2° off in heading |
| Distance sensor in its head | Each reading is off by about 2.5%. Sees up to 1 m |

The duck crosses the room using its position on the map. When the sensor sees something small on the floor close to where the item should be, the duck switches to steering by that. Odometry fills in the last 30 cm, where the item is too close and too low for the sensor to see.

The sensor measures only 8 x 8 distances, so it can't tell scissors from keys. It can only say "something small is here". The memory supplies the rest.

**Try it:** set `POSITION_ERROR` in `play.py` to `0.15`. The duck still finds things. Then set `use_sensor` in `duck_finder/navigate.py` to `False` and compare.

## 4. Navigate: `duck_finder/navigate.py`

First it plans a route. If the straight line would pass too close to furniture or another item, it places candidate points around the corners of everything in the room and finds the shortest way through them. It tries to keep 32 cm away from things, and accepts 26 or 20 cm when the room is too tight for that.

Then, 50 times a second, it decides what to do:

- Far off course: turn on the spot.
- Roughly on course: walk forward and correct the heading on the way.
- Within 22 cm of the target: stop.

**Try it:** set `clearances` to `(0.0,)` and see whether the duck trips.

## 5. Walk: `duck_finder/simulator.py`

The previous step only says "walk forward" or "turn left". A policy trained by Pollen Robotics with reinforcement learning works out how to move the 14 joints. Every 0.02 seconds it reads 61 numbers (body tilt, joint angles, its last action, the command and so on) and outputs a target angle for each joint.

This policy stands still when told to walk slower than about 0.3 m/s, so the duck can't creep up on the target. It has to walk to the right spot and stop. The command is 0.3 m/s, but in testing the duck closed in on its target at only about 0.08 m/s on average, including the time spent turning.

## Why does it fail?

**Tripping over things.** The first version walked straight at the target in a room without furniture. In 200 development trips it touched another item in 24, fell 11 times and failed to arrive 4 times. Every fall was on a trip where it had touched something. With route planning added, the same 200 trips had no contact and no falls.

**Not knowing where it is.** With furniture and position errors added, that version still managed 100 of 100 development trips when it was 5 cm off, but only 79 at 10 cm and 67 at 15 cm. Two changes fixed this:

- Keeping further away from things, which stopped it from brushing against them.
- Using the distance sensor. A duck that is 15 cm off can stop anywhere from 15 cm too early to 15 cm too late. The gap between "too far away to count" and "bumped into it" is narrower than that, so no stopping distance works. It has to look.

**Seeing things that aren't there.** One of the 400 trips in the final test failed: trip 81 at 15 cm, which stopped 43 cm from the wallet. Sensor noise made the bare floor look like a small item three times, and three sightings are enough for the duck to believe it. It is left unfixed here, because changing the code after the final test would make the result meaningless. Asking for sightings that agree with each other would be a good first improvement.

The walking policy never changed, only what it was told to do.

## Not done yet

1. Searching for an item that has been moved, and updating the memory
2. Using the camera to tell items apart
3. Asking by voice
