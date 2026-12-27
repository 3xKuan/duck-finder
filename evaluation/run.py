"""Automatic test: ask every question, then walk 100 trips through random furnished rooms.

The same 100 trips are walked once for each size of position error.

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
from duck_finder.localize import Localizer
from duck_finder.memory import Furniture, Memory, Place
from duck_finder.navigate import Box, Settings, plan_path
from duck_finder.simulator import ROOM_SIZE, Simulator
from duck_finder.understand import ALIASES, find_items

HERE = Path(__file__).parent
FINAL_SEED = 2026  # for the final test only; use another seed while tuning the code


# name, width along the wall, depth, height, stands against a wall
FURNITURE = [("sofa", 0.8, 0.3, 0.3, True), ("bookshelf", 0.6, 0.2, 0.4, True), ("table", 0.6, 0.4, 0.25, False)]
DUCK_PASSAGE = 0.45  # leave at least this much room between two pieces of furniture


def random_furniture(rng: np.random.Generator) -> list[Furniture]:
    half = ROOM_SIZE / 2 - 0.02
    pieces = []
    for name, width, depth, height, on_wall in FURNITURE:
        sideways = rng.random() < 0.5
        w, d = (depth, width) if sideways else (width, depth)
        reach = [half - w / 2, half - d / 2]
        if not on_wall:
            reach = [r - DUCK_PASSAGE for r in reach]
        x, y = rng.uniform(-reach[0], reach[0]), rng.uniform(-reach[1], reach[1])
        if on_wall and sideways:
            x = math.copysign(reach[0], x)
        elif on_wall:
            y = math.copysign(reach[1], y)
        pieces.append(Furniture(name, float(x), float(y), w, d, height))
    return pieces


def random_trip(seed: int, number: int) -> dict:
    """Furnish a room, scatter 5 items, and pick a target, a start and a heading, all at random."""
    rng = np.random.default_rng([seed, number])
    reach = ROOM_SIZE / 2 - 0.25
    names = list(ALIASES)
    while True:
        furniture = random_furniture(rng)
        boxes = [Box(f.x, f.y, f.width / 2, f.depth / 2) for f in furniture]
        if any(
            abs(a.x - b.x) < a.half_width + b.half_width + DUCK_PASSAGE
            and abs(a.y - b.y) < a.half_depth + b.half_depth + DUCK_PASSAGE
            for i, a in enumerate(boxes) for b in boxes[:i]
        ):
            continue
        spots = [tuple(map(float, p)) for p in rng.uniform(-reach, reach, (5, 2))]
        start = tuple(map(float, rng.uniform(-reach, reach, 2)))
        if min(math.dist(a, b) for i, a in enumerate(spots) for b in spots[:i]) < 0.4:
            continue
        if min(b.distance_to_point(p) for b in boxes for p in spots) < 0.25:
            continue
        if min(math.dist(start, p) for p in spots) < 0.4 or min(b.distance_to_point(start) for b in boxes) < 0.35:
            continue
        target = int(rng.integers(5))
        obstacles = boxes + [Box(*p) for i, p in enumerate(spots) if i != target]
        if plan_path(start, spots[target], obstacles, ROOM_SIZE / 2 - 0.15, 0.2):  # it must be reachable
            break
    return {
        "trip": number,
        "memory": Memory([Place(n, "", x, y) for n, (x, y) in zip(names, spots)], furniture),
        "target": names[target],
        "start": (*start, float(rng.uniform(-math.pi, math.pi))),
    }


def run_trip(job: tuple[dict, float, bool]) -> dict:
    trip, error, use_sensor = job
    memory = trip["memory"]
    target = memory.recall(trip["target"])
    x, y, heading = trip["start"]
    sim = Simulator(memory, x, y, heading)
    result = go_to(sim, target, memory, Localizer(sim.pose, error, seed=trip["trip"]), Settings(use_sensor=use_sensor))
    return {
        "position_error_m": error,
        "trip": trip["trip"],
        "item": target.item,
        "start_x": round(x, 3), "start_y": round(y, 3), "start_heading_deg": round(math.degrees(heading), 1),
        "target_x": round(target.x, 3), "target_y": round(target.y, 3),
        "start_distance_m": round(math.dist((x, y), (target.x, target.y)), 3),
        "arrived": result.arrived, "fell": result.fell,
        "final_distance_m": round(result.distance, 3), "seconds": round(result.seconds, 2),
        "touched": "; ".join(_name(t, memory) for t in result.touched),
    }


def _name(touched: str, memory: Memory) -> str:
    kind, number = touched.split("_")
    if kind == "wall":
        return "wall"
    return memory.all()[int(number)].item if kind == "item" else memory.furniture[int(number)].name


def summarize(rows: list[dict], rules: dict) -> dict:
    success = [r for r in rows if r["arrived"] and r["final_distance_m"] <= rules["within_meters"]]
    seconds = sorted(r["seconds"] for r in success)
    touched = [set(r["touched"].split("; ")) - {""} for r in rows]
    furniture = {f[0] for f in FURNITURE}
    return {
        "position_error_m": rows[0]["position_error_m"],
        "trips": len(rows), "successful": len(success),
        "falls": sum(r["fell"] for r in rows),
        "without_contact": sum(not t for t in touched),
        "touched_furniture": sum(bool(t & furniture) for t in touched),
        "touched_wall": sum("wall" in t for t in touched),
        "touched_target": sum(r["item"] in t for r, t in zip(rows, touched)),
        "touched_other_item": sum(bool(t - furniture - {"wall", r["item"]}) for r, t in zip(rows, touched)),
        "median_seconds": seconds[len(seconds) // 2] if seconds else None,
        "slowest_seconds": seconds[-1] if seconds else None,
        "median_final_distance_m": round(float(np.median([r["final_distance_m"] for r in rows])), 3),
    }


def check(results: list[dict], rules: dict) -> dict:
    """Compare the results with the pass marks, as shares of the trips so that short runs work too."""
    share = lambda r, key: r[key] / r["trips"]
    lost = max(share(results[0], "successful") - share(r, "successful") for r in results)
    n = rules["trips"]
    return {
        "successful": all(share(r, "successful") >= rules["trips_successful_at_least"] / n for r in results),
        "lost_to_error": lost <= rules["successful_trips_lost_to_error_at_most"] / n,
        "falls": all(share(r, "falls") < rules["falls_fewer_than"] / n for r in results),
        "without_contact": all(
            share(r, "without_contact") >= rules["trips_without_contact_at_least"] / n for r in results
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, default=FINAL_SEED)
    parser.add_argument("--trips", type=int)
    parser.add_argument("--out", type=Path, default=HERE / "results")
    parser.add_argument("--no-sensor", action="store_true", help="walk without the distance sensor, to compare")
    args = parser.parse_args()
    rules = json.loads((HERE / "criteria.json").read_text())
    trips = args.trips or rules["trips"]
    errors = rules["position_errors_m"]

    by_language = json.loads((HERE / "questions.json").read_text(encoding="utf-8"))
    questions = [pair for pairs in by_language.values() for pair in pairs]
    wrong = [
        {"question": q, "expected": want, "got": find_items(q)} for q, want in questions if find_items(q) != want
    ]

    with ProcessPoolExecutor(os.cpu_count()) as pool:
        rooms = list(pool.map(random_trip, [args.seed] * trips, range(trips)))
        rows = list(pool.map(run_trip, [(room, error, not args.no_sensor) for error in errors for room in rooms]))
    results = [summarize(rows[i * trips:(i + 1) * trips], rules) for i in range(len(errors))]
    summary = {
        "seed": args.seed,
        "distance_sensor": not args.no_sensor,
        "questions": len(questions), "questions_correct": len(questions) - len(wrong),
        "wrong_questions": wrong,
        "results": results,
        "passed": {
            "questions": 1 - len(wrong) / len(questions) >= rules["questions_correct_at_least"],
            **check(results, rules),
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
