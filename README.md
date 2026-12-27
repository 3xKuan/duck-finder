# duck-finder

English | [繁體中文](README.zh-TW.md)

Ask the duck "Where are the scissors?" and it remembers where they are, then walks over to show you.

![Simulation of the duck walking to the scissors, at 2x speed](docs/demo.gif)

This project runs the two-legged [Microduck](https://github.com/pollen-robotics/microduck) robot in a simulator. **It has only been tested in simulation, not on a real duck.** It is unofficial and not affiliated with Pollen Robotics.

## Install

You need Git and Python 3.12. No graphics card is required.

```bash
python3.12 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python download_assets.py        # gets the duck model and the official walking policy
```

## Use

```bash
python ask.py                    # on macOS: mjpython ask.py
```

Type "Where are the scissors?" or "I can't find my keys", and the duck walks there in the window. It also understands questions in Chinese.

- To change the items or where they are, edit `data/room.json`.
- To teach it new words, edit `data/vocabulary.json`.

## Test results

The pass marks were written in [`evaluation/criteria.json`](evaluation/criteria.json) before the final test. Every trip uses random item positions, a random start and a random heading, all different from the ones used during development.

| What is tested | Pass mark | Result |
|---|---|---|
| Understands the question | at least 95% | 94 of 94 (50 English, 44 Chinese) |
| Stops within 30 cm of the item | at least 80 of 100 trips | 100 of 100 |
| Falls | fewer than 5 | 0 |

The median trip took 16 seconds and the longest 42 seconds. Every trip is listed in [`evaluation/results/trips.csv`](evaluation/results/trips.csv).

```bash
python -m evaluation.run         # repeat the final test, about 20 seconds on 4 cores
python -m pytest                 # check the logic, no downloads needed
```

### What these results do not show

- The duck is given its own **exact position** and the exact position of every item. A real duck's position estimate has errors and is often missing.
- The room has only walls and 5 small blocks. There is **no furniture**, and the floor is perfectly flat.
- The questions and the rules that read them were written by the same author. Other people's wording may not be understood.
- The items are colored blocks, and the duck **does not use its camera**. If something is moved, it won't know.

## How it works

See [`docs/how-it-works.md`](docs/how-it-works.md).

## License

The code is under Apache 2.0. The duck's 3D model files, which are downloaded separately, are by Pollen Robotics under CC BY-NC-SA 4.0, **for non-commercial use only**. The same applies to the animation above, which shows them. See [`NOTICE`](NOTICE).
