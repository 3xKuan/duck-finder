"""Automatic test: ask every question, then walk 100 trips from random positions.

    python -m evaluation.run                                         # final test
    python -m evaluation.run --seed 7 --trips 20 --out output/dev    # while developing

The pass marks are in criteria.json and were set before the final test was run.
"""

import argparse
import csv
import json
import math
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from duck_finder.finder import go_to
from duck_finder.memory import Place
from duck_finder.simulator import ROOM_SIZE, Simulator
from duck_finder.understand import ALIASES, find_items

HERE = Path(__file__).parent
FINAL_SEED = 2026  # for the final test only; use another seed while tuning the code


def random_trip(seed: int, number: int) -> dict:
    """Place 5 items at random, pick one as the target, and pick a random start and heading."""
    rng = np.random.default_rng([seed, number])
    reach = ROOM_SIZE / 2 - 0.25
    while True:
        spots = rng.uniform(-reach, reach, (5, 2))
        start = rng.uniform(-reach, reach, 2)
        gaps = [math.dist(a, b) for i, a in enumerate(spots) for b in spots[:i]]
        if min(gaps) > 0.4 and min(math.dist(start, s) for s in spots) > 0.4:
            break
    names = list(ALIASES)
    return {
        "trip": number,
        "places": [Place(n, "", float(x), float(y)) for n, (x, y) in zip(names, spots)],
        "target": int(rng.integers(5)),
        "start": (float(start[0]), float(start[1]), float(rng.uniform(-math.pi, math.pi))),
    }


def run_trip(trip: dict) -> dict:
    places, target = trip["places"], trip["places"][trip["target"]]
    x, y, heading = trip["start"]
    result = go_to(Simulator(places, x, y, heading), target, [p for p in places if p is not target])
    touched = [
        "wall" if t.startswith("wall") else places[int(t.split("_")[1])].item for t in result.touched
    ]
    return {
        "trip": trip["trip"],
        "item": target.item,
        "start_x": round(x, 3), "start_y": round(y, 3), "start_heading_deg": round(math.degrees(heading), 1),
        "target_x": round(target.x, 3), "target_y": round(target.y, 3),
        "start_distance_m": round(math.dist((x, y), (target.x, target.y)), 3),
        "arrived": result.arrived, "fell": result.fell,
        "final_distance_m": round(result.distance, 3), "seconds": round(result.seconds, 2),
        "touched": "; ".join(touched),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, default=FINAL_SEED)
    parser.add_argument("--trips", type=int)
    parser.add_argument("--out", type=Path, default=HERE / "results")
    args = parser.parse_args()
    rules = json.loads((HERE / "criteria.json").read_text())
    trips = args.trips or rules["trips"]

    by_language = json.loads((HERE / "questions.json").read_text(encoding="utf-8"))
    questions = [pair for pairs in by_language.values() for pair in pairs]
    wrong = [
        {"question": q, "expected": want, "got": find_items(q)} for q, want in questions if find_items(q) != want
    ]

    with ProcessPoolExecutor(os.cpu_count()) as pool:
        rows = list(pool.map(run_trip, (random_trip(args.seed, i) for i in range(trips))))
    success = [r for r in rows if r["arrived"] and r["final_distance_m"] <= rules["within_meters"]]
    falls = sum(r["fell"] for r in rows)
    seconds = sorted(r["seconds"] for r in success)
    accuracy = 1 - len(wrong) / len(questions)
    summary = {
        "seed": args.seed,
        "questions": len(questions), "questions_correct": len(questions) - len(wrong),
        "wrong_questions": wrong,
        "trips": trips, "trips_successful": len(success), "falls": falls,
        "median_seconds": seconds[len(seconds) // 2] if seconds else None,
        "slowest_seconds": seconds[-1] if seconds else None,
        "median_final_distance_m": float(np.median([r["final_distance_m"] for r in rows])),
        "trips_touching_target": sum(r["item"] in r["touched"] for r in rows),
        "trips_touching_other_items": sum(
            any(t not in (r["item"], "wall") for t in r["touched"].split("; ") if t) for r in rows
        ),
        "trips_touching_walls": sum("wall" in r["touched"] for r in rows),
        "passed": {
            "questions": accuracy >= rules["questions_correct_at_least"],
            "trips": len(success) / trips >= rules["trips_successful_at_least"] / rules["trips"],
            "falls": falls / trips < rules["falls_fewer_than"] / rules["trips"],
        },
    }
    args.out.mkdir(parents=True, exist_ok=True)
    with open(args.out / "trips.csv", "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, rows[0])
        writer.writeheader()
        writer.writerows(rows)
    (args.out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
