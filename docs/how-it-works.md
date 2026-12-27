# What happens after you ask "Where are the scissors?"

## 1. Understand: `duck_finder/understand.py`

The program looks for words it knows. "Scissors" and "shears" both mean the scissors. It first removes phrases that only look like an item, such as "key ring" or "glasses case". If you name several things, the duck visits them in the order you said them.

Sentences such as "my passport is by the sofa" match one of a few patterns: an item, a word like "by", and a place. The item can be anything, because it is simply whatever comes before "is". Questions are ruled out first, so "is my passport by the sofa?" doesn't teach anything.

**Try it:** add your own words under `aliases` in `data/vocabulary.json`.

## 2. Remember: `duck_finder/memory.py`

The memory is a list. Each item has a name and coordinates in meters, with (0, 0) at the center of the room. The list also holds the furniture: where the middle of each piece is, and its width, depth and height. This step needs no training.

If you say "by the sofa", the duck doesn't know the coordinates. It notes down the sofa and a free spot beside it to start looking from. When you confirm that it has found the item, it replaces that with the exact place.

The simulator keeps two lists: where things really are, and what the duck remembers. The duck only ever sees its own. Both start out as `data/room.json` and are saved in `data/my_room.json`.

**Try it:** type `my passport is by the sofa`, ask for it, and compare the two lists in `data/my_room.json`.

## 3. Locate: `duck_finder/localize.py`

A real duck never knows exactly where it is. Pollen Robotics [measured this](https://pollen-robotics.com/microduck/blog/microduck-slam/): their mapping software was typically 3 to 5 cm off, and 15 cm at worst. So the simulated duck isn't told its true position either. It has two imperfect sources:

| Source | How it is wrong here |
|---|---|
| Position on the map | Always off by a set amount, such as 5 cm, in a direction that slowly wanders. The heading is 3° off. |
| Counting its own steps (odometry) | Drifts by 2.4 cm for each meter walked, and is 2° off in heading |

The duck combines them. From one moment to the next it goes by its own steps, which are smooth, and over about 10 seconds it lets the map pull it back, which stops the drift from adding up.

**Try it:** set `POSITION_ERROR` in `play.py` to `0.15`.

## 4. Look around: `duck_finder/sensor.py`

The duck has a distance sensor in its head that measures 8 x 8 distances, up to 1 m away. That is enough to see that something is there, and whether it is small like an item or tall like furniture. It is **not** enough to tell scissors from keys. The duck works out what it sees by comparing it with its memory:

- **Something small where an item should be:** that must be the item, so walk to where it was seen, not to where the memory says.
- **Something small anywhere else:** unknown. It could be an item that has moved.
- **Something tall where no furniture should be:** a new obstacle. Note it down and plan a new route.
- **Bare floor where furniture should be:** that piece is gone, so forget it.

Each reading is off by about 2.5%, which is enough to make bare floor look like an item now and then. So the duck believes in an item only after 4 sightings within 1.5 seconds and 7 cm of each other.

**Try it:** set `AGREEING` to `1` and watch the duck chase things that aren't there.

## 5. Search: `duck_finder/search.py`

If the duck has had a good look at the right place and the item isn't there, it starts searching. It divides the floor into 10 cm squares and keeps count of how often it has looked at each. It always goes to an unchecked square that is close both to itself and to the item's old place, so it starts nearby and works outwards. Floor right beside furniture comes last, because the duck can easily bump into things there.

When it finds something small that it doesn't know, it stops and asks "Is this it?".

- **"Yes"**: it remembers the new place, and next time goes straight there.
- **"No"**: it keeps looking and won't ask about that one again.
- **"No, that's the wallet"**: it also remembers where the wallet is.

**Try it:** type `hide the scissors`, then ask where they are. Ask again afterwards.

## 6. Navigate: `duck_finder/navigate.py`

First it plans a route. If the straight line would pass too close to furniture or another item, it places candidate points around the corners of everything it knows about and finds the shortest way through them. It tries to keep 32 cm away from things, and accepts less, down to 15 cm, when there isn't enough room. It plans again whenever it notices something new.

Then, 50 times a second, it decides what to do:

- Far off course: turn on the spot.
- Roughly on course: walk forward and correct the heading on the way.
- Within 22 cm of the target: stop.

**Try it:** set `avoid_new_things` to `False`, start the duck, and type `move the table`.

## 7. Walk: `duck_finder/simulator.py`

The previous step only says "walk forward" or "turn left". A policy trained by Pollen Robotics with reinforcement learning works out how to move the 14 joints. Every 0.02 seconds it reads 61 numbers (body tilt, joint angles, its last action, the command and so on) and outputs a target angle for each joint.

This policy stands still when told to walk slower than about 0.3 m/s, so the duck can't creep up on the target. It has to walk to the right spot and stop. The command is 0.3 m/s, but in testing the duck closed in on its target at only about 0.08 m/s on average, including the time spent turning.

## Why does it fail?

Every feature above is there because an earlier version failed without it.

**Tripping over things.** The first version walked straight at the target in a room without furniture. In 200 development trips it touched another item in 24, fell 11 times and failed to arrive 4 times. Every fall was on a trip where it had touched something. Planning a route brought all three down to 0.

**Not knowing where it is.** With furniture and position errors added, it managed 100 of 100 development trips when it was 5 cm off, but only 79 at 10 cm and 67 at 15 cm. A duck that is 15 cm off can stop anywhere from 15 cm too early to 15 cm too late. The gap between "too far away to count" and "bumped into it" is narrower than that, so no stopping distance works. It has to look.

**Seeing things that aren't there.** Once it did look, one of 400 trips failed because noise had made bare floor look like a wallet three times in 10 seconds. That is why sightings now have to agree.

**Trusting the map too much.** Without `avoid_new_things`, the duck touched something on 37 of 40 development trips in which furniture stood in its way and its position was 15 cm off.

**Being sure but wrong.** If the wallet ends up where the scissors used to be, the duck announces that it has found the scissors. It can't know better without a camera. You can tell it: "no" also works after it has arrived.

The walking policy never changed, only what it was told to do.

## Not done yet

1. Using the camera to tell items apart, so that the duck has to ask less
2. Learning new furniture and rooms
3. Coping when the position is missing altogether, as it often is on a real duck
4. Asking by voice
