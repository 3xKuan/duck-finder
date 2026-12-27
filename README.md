# duck-finder

English | [繁體中文](README.zh-TW.md)

Ask the duck "Where are the scissors?" and it remembers where they are, then walks around the furniture to show you.

![Simulation of the duck walking to the scissors, at 2x speed](docs/demo.gif)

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

**Ask the duck.** Type "Where are the scissors?" or "I can't find my keys" in the terminal, and the duck walks there from wherever it is. Ask for several things, such as "wallet and keys", and it visits them in that order. It quacks each time it reaches one. It also understands questions in Chinese.

**Drive it yourself.** Click the window, then press an arrow key once: Up to walk, Left or Right to turn, Down to stop. The duck keeps going until you press another key. You can take over at any time, even while it is on its way to an item.

To quit, press Enter on an empty line or close the window.

- To change the items, the furniture or where they are, edit `data/room.json`.
- To make the duck more or less sure of where it is, change `POSITION_ERROR` in `play.py`. It starts at 5 cm.
- To teach it new words, edit `data/vocabulary.json`.

## Test results

The pass marks were written in [`evaluation/criteria.json`](evaluation/criteria.json) before the final test. The duck walks 100 trips, each in a room with random furniture, item positions, start and heading, all different from the ones used during development. The same 100 trips are repeated with the duck wrong about its own position by 0, 5, 10 and 15 cm. On a real Microduck, Pollen Robotics [measured](https://pollen-robotics.com/microduck/blog/microduck-slam/) typical errors of 3 to 5 cm, and 15 cm at worst.

| What is tested | Pass mark | 0 cm | 5 cm | 10 cm | 15 cm |
|---|---|---|---|---|---|
| Stops within 30 cm of the item | at least 80 of 100, and at most 10 fewer than at 0 cm | 100 | 100 | 100 | 99 |
| Falls | fewer than 5 | 0 | 0 | 0 | 0 |
| Touches nothing on the way | at least 90 of 100 | 100 | 100 | 100 | 100 |
| *For comparison: stops within 30 cm without the distance sensor* | | 100 | 100 | 77 | 62 |

It also understood 100 of 100 questions (53 English, 47 Chinese; the pass mark is 95%). The median trip took 18 to 19 seconds and the longest 55 seconds. Every trip is listed in [`evaluation/results/trips.csv`](evaluation/results/trips.csv).

```bash
uv run python -m evaluation.run      # repeat the final test, about 3 minutes on 4 cores
uv run python -m pytest              # check the logic, no downloads needed
```

### What these results do not show

- Items are assumed to be **where the memory says**. If one is moved, the duck won't search for it.
- The duck **can't tell items apart**. Its distance sensor sees that something small is on the floor, but not what it is, and it does not use its camera.
- The position error has a fixed size. A real duck's position is also often **missing altogether**, which isn't simulated.
- The map of the furniture is exact, the furniture is plain boxes that never move, and the floor is perfectly flat.
- The distance sensor is simplified: one reading per direction with random noise, and no trouble with dark, shiny or thin things.
- The questions and the rules that read them were written by the same author. Other people's wording may not be understood.

## How it works

See [`docs/how-it-works.md`](docs/how-it-works.md).

## License

The code is under Apache 2.0. The duck's 3D model files, which are downloaded separately, are by Pollen Robotics under CC BY-NC-SA 4.0, **for non-commercial use only**. The same applies to the animation above, which shows them. See [`NOTICE`](NOTICE).
