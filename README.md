# duck-finder

English | [繁體中文](README.zh-TW.md)

Ask the duck "Where are the scissors?" and it remembers where they are, then walks there to show you. If they have moved, it looks for them and remembers the new place.

![Simulation of the duck finding scissors that have moved, at 3x speed](docs/demo.gif)

This project runs the two-legged [Microduck](https://github.com/pollen-robotics/microduck) robot in a simulator. **It has only been tested in simulation, not on a real duck.** It is unofficial and not affiliated with Pollen Robotics.

## Install

You need Git and [uv](https://docs.astral.sh/uv/), which also sets up Python 3.12 for you. No graphics card is required. On a Mac, you need Apple silicon and macOS 14 or later.

```bash
git clone https://github.com/3xKuan/duck-finder.git
cd duck-finder
uv venv --python 3.12
uv pip install -r requirements.txt
uv run python download_assets.py     # gets the duck model and the official walking policy
```

**On a Mac, also run this once.** Without it, `mjpython`, which opens the simulator window on macOS, [can't find uv's Python library](https://github.com/google-deepmind/mujoco/issues/1923):

```bash
ln -sf "$(.venv/bin/python -c 'import sys; print(sys.base_prefix)')/lib/libpython3.12.dylib" .venv/
```

## Use

```bash
uv run python play.py                # on a Mac: uv run mjpython play.py
```

**Ask the duck.** Type "Where are the scissors?" or "I can't find my keys" in the terminal, and the duck walks there from wherever it is. Ask for several things, such as "wallet and keys", and it visits them in that order. It quacks each time it reaches one. It understands English and Chinese, and answers in the language you used.

**Teach it.** Type "my passport is by the sofa" and it remembers that, for any item you like. When you ask for the passport, it goes to the sofa, looks around and asks "Is this it?". Once you say yes, it knows the exact spot. If you drive the duck up to something, you can also say "my passport is here". For things it can't see, such as "my hat is in the bookshelf", it walks to the bookshelf and tells you. "Forget the passport" removes it. In the simulator, saying where something is also puts a small block there.

**Move things behind its back.** Type "hide the scissors" or "move the table". The duck isn't told. It notices furniture in its way and plans a new route. If an item is gone, it searches the room, stops at whatever it finds and asks "Is this it?". Answer "yes" or "no", or tell it more: "no, that's the wallet". It remembers the new places.

**Drive it yourself.** Click the window, then press an arrow key once: Up to walk, Left or Right to turn, Down to stop. The duck keeps going until you press another key. You can take over at any time, even while it is on its way to an item.

To quit, press Enter on an empty line or close the window. Everything is kept in `data/my_room.json` for next time.

- To start over, delete `data/my_room.json`.
- To change the furniture or the items it starts with, edit `data/room.json`, then start over.
- To make the duck more or less sure of where it is, change `POSITION_ERROR` in `play.py`. It starts at 5 cm.
- To teach it other words for the same thing, edit `data/vocabulary.json`.

## Test results

The pass marks were written in [`evaluation/criteria.json`](evaluation/criteria.json) before the final test. There are four tests of 100 trips. Every trip has a room with random furniture, item positions, start and heading, all different from the ones used during development:

1. **As remembered:** everything is where the duck remembers it.
2. **Furniture in the way:** something the duck doesn't know about blocks its route.
3. **Item moved:** the item is at least 0.5 m from where the duck remembers it, and one other item has moved too. When the duck asks whether it has found the item, the test answers yes or no.
4. **Taught:** the duck was only told which piece of furniture the item is beside, not which side or how far. It asks here too.

The same trips are repeated with the duck wrong about its own position by different amounts. On a real Microduck, Pollen Robotics [measured](https://pollen-robotics.com/microduck/blog/microduck-slam/) typical errors of 3 to 5 cm, and 15 cm at worst.

| Test | Position error | Stops within 30 cm | Falls | Touches nothing | Median time |
|---|---|---|---|---|---|
| **Pass mark** | | **at least 80** | **fewer than 5** | **at least 90** | |
| As remembered | 0 cm | 99 | 1 | 99 | 19 s |
| | 5 cm | 98 | 1 | 99 | 19 s |
| | 10 cm | 99 | 0 | 100 | 20 s |
| | 15 cm | 97 | 1 | 99 | 20 s |
| Furniture in the way | 5 cm | 100 | 0 | 97 | 39 s |
| | 15 cm | 99 | 1 | 97 | 42 s |
| Item moved | 5 cm | 100 | 0 | 99 | 89 s |
| | 15 cm | 93 | 0 | 96 | 84 s |
| Taught | 5 cm | 97 | 0 | 100 | 35 s |
| | 15 cm | 89 | 2 | 95 | 33 s |

In 13 of the 14 failed trips in the "taught" test, the duck ran out of time or gave up without finding the item.

For comparison, a duck that ignores things it doesn't know about reaches the item in only 36 (at 5 cm) and 43 (at 15 cm) of the 100 "furniture in the way" trips, and bumps into something in 90 and 88.

It also understood 100 of 100 questions (53 English, 47 Chinese) and 50 of 50 sentences for teaching (25 of each), and it didn't mistake any of the questions for teaching. The pass mark for both is 95%. Every trip is listed in [`evaluation/results/trips.csv`](evaluation/results/trips.csv).

```bash
uv run python -m evaluation.run      # repeat the final test, about 20 minutes on 4 cores
uv run python -m pytest              # check the logic, no downloads needed
```

### What these results do not show

- The duck **can't tell items apart**. Its distance sensor sees that something small is on the floor, but not what it is, and it does not use its camera. It relies on you to say whether it found the right thing: in the third test it asked about 1.6 times per trip.
- Items lie in the open, at least 25 cm from furniture and walls. The duck **can't find things on, in or under furniture**. It can only take you to the furniture you named, and that was not part of the final test.
- Things move between trips, not while the duck is walking. A person or a pet crossing its path was not tested.
- The position error has a fixed size. A real duck's position is also often **missing altogether**, which isn't simulated.
- Furniture is plain boxes, and the floor is perfectly flat.
- The distance sensor is simplified: one reading per direction with random noise, and no trouble with dark, shiny or thin things.
- The questions, the teaching sentences and the rules that read them were written by the same author. Other people's wording may not be understood. A name must be typed the way it was taught, so "umbrella" and its Chinese name count as two different things.
- The duck only knows places by the furniture in `data/room.json`. It can't learn new furniture or rooms by typing.

## How it works

See [`docs/how-it-works.md`](docs/how-it-works.md).

## License

The code is under Apache 2.0. The duck's 3D model files, which are downloaded separately, are by Pollen Robotics under CC BY-NC-SA 4.0, **for non-commercial use only**. The same applies to the animation above, which shows them. See [`NOTICE`](NOTICE).
