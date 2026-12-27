"""Automatic test: ask every question, then walk through random furnished rooms.

There are four tests of 100 trips. In the first, everything is where the duck remembers it. In
the second, furniture stands in its way. In the third, the item has moved. In the fourth, the
duck was only told which furniture the item is beside. The same 100 trips are walked once for
each size of position error.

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
from dataclasses import replace
from pathlib import Path

import numpy as np

from duck_finder.finder import go_to
from duck_finder.localize import Localizer
from duck_finder.memory import Furniture, Memory, Place
from duck_finder.navigate import Box, Settings, plan_path
from duck_finder.rearrange import spot_beside
from duck_finder.simulator import ROOM_SIZE, Simulator
from duck_finder.understand import ALIASES, find_items, find_lesson

HERE = Path(__file__).parent
FINAL_SEED = 2028  # for the final test only; use another seed while tuning the code, and a new one for each version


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
    memory = Memory([Place(n, "", x, y) for n, (x, y) in zip(names, spots)], furniture)
    return {
        "trip": number,
        "memory": memory,
        "room": memory,
        "target": names[target],
        "start": (*start, float(rng.uniform(-math.pi, math.pi))),
    }


def put_furniture_in_the_way(trip: dict, seed: int) -> dict | None:
    """Block the planned route with a new box, or with a piece of furniture from elsewhere in the room."""
    rng = np.random.default_rng([seed, trip["trip"], 1])
    memory, start = trip["memory"], trip["start"][:2]
    target = memory.recall(trip["target"])
    goal = (target.x, target.y)
    items = [Box(p.x, p.y) for p in memory.all() if p != target]
    boxes = [Box(f.x, f.y, f.width / 2, f.depth / 2) for f in memory.furniture]
    route = [start, *plan_path(start, goal, items + boxes, ROOM_SIZE / 2 - 0.15, 0.2)]
    for _ in range(300):
        i = int(rng.integers(len(route) - 1))
        t = rng.random()
        x, y = (float(a + t * (b - a)) for a, b in zip(route[i], route[i + 1]))
        furniture = list(memory.furniture)
        if rng.random() < 0.5:
            piece = furniture.pop(int(rng.integers(len(furniture))))
            piece = replace(piece, x=x, y=y)
        else:
            piece = Furniture("box", x, y, 0.3, 0.3, 0.3)
        new = Box(x, y, piece.width / 2, piece.depth / 2)
        others = [Box(f.x, f.y, f.width / 2, f.depth / 2) for f in furniture]
        if new.distance_to_point(start) < 0.35 or new.distance_to_point(goal) < 0.25:
            continue
        if any(new.distance_to_point((p.x, p.y)) < 0.25 for p in items):
            continue
        if any(abs(x - o.x) < new.half_width + o.half_width and abs(y - o.y) < new.half_depth + o.half_depth
               for o in others):
            continue
        if max(abs(x) + new.half_width, abs(y) + new.half_depth) > ROOM_SIZE / 2 - 0.02:
            continue
        if plan_path(start, goal, items + others + [new], ROOM_SIZE / 2 - 0.15, 0.2):  # there is a way around
            return {**trip, "room": Memory(memory.all(), [*furniture, piece])}
    return None


def move_items(trip: dict, seed: int) -> dict | None:
    """Move the target, and one other item, at least 0.5 m from where the duck remembers them."""
    rng = np.random.default_rng([seed, trip["trip"], 2])
    memory, start = trip["memory"], trip["start"][:2]
    places = {p.item: p for p in memory.all()}
    boxes = [Box(f.x, f.y, f.width / 2, f.depth / 2) for f in memory.furniture]
    reach = ROOM_SIZE / 2 - 0.25
    other = str(rng.choice([n for n in places if n != trip["target"]]))
    for name in (trip["target"], other):
        for _ in range(300):
            spot = tuple(map(float, rng.uniform(-reach, reach, 2)))
            old = memory.recall(name)
            rest = [p for p in places.values() if p.item != name]
            if math.dist(spot, (old.x, old.y)) < 0.5 or math.dist(spot, start) < 0.4:
                continue
            if min(math.dist(spot, (p.x, p.y)) for p in rest) < 0.4:
                continue
            if min(b.distance_to_point(spot) for b in boxes) < 0.25:
                continue
            obstacles = boxes + [Box(p.x, p.y) for p in rest]
            if plan_path(start, spot, obstacles, ROOM_SIZE / 2 - 0.15, 0.2):
                places[name] = Place(name, "", *spot)
                break
        else:
            return None
    return {**trip, "room": Memory(list(places.values()), memory.furniture)}


def teach_item(trip: dict, seed: int) -> dict | None:
    """Put the target beside some furniture, and tell the duck only which furniture that is."""
    rng = np.random.default_rng([seed, trip["trip"], 3])
    memory, item, start = trip["memory"], trip["target"], trip["start"][:2]
    piece = memory.furniture[int(rng.integers(len(memory.furniture)))]
    spot = spot_beside(memory, piece, item, start, rng)
    if not spot:
        return None
    room = Memory(memory.all(), memory.furniture)
    room.update(item, *spot)
    taught = Memory(memory.all(), memory.furniture)
    taught.teach(item, piece.name, "beside", taught.spot_at(piece.name, start))
    return {**trip, "room": room, "memory": taught}


def make_trips(test: str, seed: int, count: int, pool: ProcessPoolExecutor) -> list[dict]:
    """The first `count` random rooms in which this test can be set up."""
    changes = {"furniture_in_the_way": put_furniture_in_the_way, "item_moved": move_items, "taught": teach_item}
    change = changes.get(test)
    if not change:
        return list(pool.map(random_trip, [seed] * count, range(count)))
    trips, number = [], 0
    while len(trips) < count:
        batch = list(pool.map(random_trip, [seed] * count, range(number, number + count)))
        trips += [t for t in pool.map(change, batch, [seed] * count) if t]
        number += count
    return trips[:count]


def run_trip(job: tuple[str, dict, float, float, Settings]) -> dict:
    test, trip, error, time_limit, settings = job
    memory, room = trip["memory"], trip["room"]
    target, remembered = room.recall(trip["target"]), memory.recall(trip["target"])
    x, y, heading = trip["start"]
    sim = Simulator(room, x, y, heading)

    def is_it() -> bool:
        """Answer as a person would who looks at what the duck is standing next to."""
        nearest = min(room.all(), key=lambda p: math.dist((p.x, p.y), sim.pose[:2]))
        return nearest == target and math.dist((nearest.x, nearest.y), sim.pose[:2]) < 0.5

    localizer = Localizer(sim.pose, error, seed=trip["trip"])
    result = go_to(sim, remembered, memory, localizer, settings, time_limit, is_it=is_it, object_on_arrival=test == "item_moved")
    return {
        "test": test,
        "position_error_m": error,
        "trip": trip["trip"],
        "item": target.item,
        "start_x": round(x, 3), "start_y": round(y, 3), "start_heading_deg": round(math.degrees(heading), 1),
        "remembered_x": round(remembered.x, 3), "remembered_y": round(remembered.y, 3),
        "target_x": round(target.x, 3), "target_y": round(target.y, 3),
        "arrived": result.arrived, "fell": result.fell,
        "searched": result.searched, "questions": result.questions, "corrections": result.corrections,
        "final_distance_m": round(math.dist((target.x, target.y), sim.pose[:2]), 3),
        "seconds": round(result.seconds, 2),
        "touched": "; ".join(_name(t, room) for t in result.touched),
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
    furniture = {f[0] for f in FURNITURE} | {"box"}
    return {
        "test": rows[0]["test"],
        "position_error_m": rows[0]["position_error_m"],
        "trips": len(rows), "successful": len(success),
        "searched": sum(r["searched"] for r in rows),
        "questions_asked": sum(r["questions"] for r in rows),
        "corrected": sum(r["corrections"] > 0 for r in rows),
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
    n = rules["trips"]
    exact = next((r for r in results if r["position_error_m"] == 0), None)
    lost = max((share(exact, "successful") - share(r, "successful") for r in results), default=0) if exact else 0
    return {
        "successful": all(share(r, "successful") >= rules["trips_successful_at_least"] / n for r in results),
        "lost_to_error": lost <= rules["successful_trips_lost_to_error_at_most"] / n,
        "falls": all(share(r, "falls") < rules["falls_fewer_than"] / n for r in results),
        "without_contact": all(
            share(r, "without_contact") >= rules["trips_without_contact_at_least"] / n for r in results
        ),
    }


def understood(sentence: str) -> list | None:
    """What a sentence teaches, in the form used in teaching.json."""
    lesson = find_lesson(sentence)
    return lesson and [lesson.item, "here" if lesson.relation == "here" else lesson.furniture]


def _load(name: str) -> dict:
    return json.loads((HERE / name).read_text(encoding="utf-8"))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, default=FINAL_SEED)
    parser.add_argument("--trips", type=int)
    parser.add_argument("--test", help="run only this one of the tests in criteria.json")
    parser.add_argument("--without", choices=["use_sensor", "avoid_new_things", "search"], nargs="*", default=[],
                        help="switch off part of what the duck can do, to compare")
    parser.add_argument("--out", type=Path, default=HERE / "results")
    args = parser.parse_args()
    rules = _load("criteria.json")
    count = args.trips or rules["trips"]
    settings = Settings(**{name: False for name in args.without})

    questions = [pair for pairs in _load("questions.json").values() for pair in pairs]
    wrong = [
        {"question": q, "expected": want, "got": find_items(q)} for q, want in questions if find_items(q) != want
    ]

    lessons = [pair for pairs in _load("teaching.json").values() for pair in pairs]
    lessons += [(q, None) for q, _ in questions]  # none of the questions teaches anything
    misunderstood = [
        {"sentence": s, "expected": want, "got": got} for s, want in lessons if (got := understood(s)) != want
    ]

    results, rows = {}, []
    with ProcessPoolExecutor(os.cpu_count()) as pool:
        for test in rules["tests"]:
            if args.test and test["name"] != args.test:
                continue
            trips = make_trips(test["name"], args.seed, count, pool)
            for error in test["position_errors_m"]:
                jobs = [(test["name"], trip, error, test["time_limit_seconds"], settings) for trip in trips]
                rows += pool.map(run_trip, jobs)
                results.setdefault(test["name"], []).append(summarize(rows[-count:], rules))
    summary = {
        "seed": args.seed,
        "switched_off": args.without,
        "questions": len(questions), "questions_correct": len(questions) - len(wrong),
        "wrong_questions": wrong,
        "lessons": len(lessons), "lessons_correct": len(lessons) - len(misunderstood),
        "misunderstood_lessons": misunderstood,
        "results": results,
        "passed": {
            "questions": 1 - len(wrong) / len(questions) >= rules["questions_correct_at_least"],
            "lessons": 1 - len(misunderstood) / len(lessons) >= rules["teaching_correct_at_least"],
            **{name: check(r, rules) for name, r in results.items()},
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
