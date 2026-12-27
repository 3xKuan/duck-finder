"""Tests that run without downloading any models."""

import math
from pathlib import Path

import numpy as np
import pytest

from duck_finder import sound
from duck_finder.memory import Memory
from duck_finder.navigate import Navigator, angle_difference, distance_to_segment, plan_path
from duck_finder.understand import find_items
from play import DOWN, LEFT, RIGHT, UP, Driver

ROOM = Path(__file__).parent.parent / "data/room.json"


@pytest.mark.parametrize("sentence, items", [
    ("Where are the scissors?", ["scissors"]),
    ("where are my KEYS", ["keys"]),
    ("Do monkeys like bananas", []),
    ("Where are my sunglasses", []),
    ("Where is my umbrella", []),
    ("wallet and keys", ["wallet", "keys"]),
    ("\u526a\u5200\u5728\u54ea", ["scissors"]),  # Chinese: where are the scissors
    ("\u773c\u93e1\u5e03\u5728\u54ea", []),  # Chinese: where is the glasses cloth
])
def test_find_items(sentence, items):
    assert find_items(sentence) == items


def test_memory():
    memory = Memory.load(ROOM)
    assert memory.recall("scissors").where == "by the bookshelf"
    assert memory.recall("umbrella") is None


def test_angle_wraps_around():
    assert angle_difference(math.radians(179), math.radians(-179)) == pytest.approx(math.radians(-2))


@pytest.mark.parametrize("heading", [0, 1.5, 3.1, -3.1, -1.5])
def test_navigator_reaches_target_with_ideal_walker(heading):
    x = y = 0.0
    navigator = Navigator([(1.0, -0.8)])
    for _ in range(5000):
        forward, turn = navigator.command(x, y, heading)
        if navigator.arrived:
            break
        x += forward * math.cos(heading) * 0.02
        y += forward * math.sin(heading) * 0.02
        heading += turn * 0.02
    assert navigator.arrived
    assert math.hypot(1.0 - x, -0.8 - y) < 0.3


def test_path_goes_straight_when_clear():
    assert plan_path((0, 0), (1, 0), [(0.5, 0.8)], 1.35, 0.2) == [(1, 0)]


def test_path_avoids_item_in_the_way():
    start, target, item = (0, 0), (1, 0), (0.5, 0.0)
    path = [start, *plan_path(start, target, [item], 1.35, 0.2)]
    assert path[-1] == target and len(path) > 2
    assert all(distance_to_segment(item, a, b) >= 0.2 for a, b in zip(path, path[1:]))


def test_path_backs_away_from_an_item_beside_the_start():
    start, target, item = (0, 0), (1, 0), (0.12, 0.0)
    path = [start, *plan_path(start, target, [item], 1.35, 0.2)]
    assert len(path) > 2
    assert distance_to_segment(item, path[0], path[1]) >= 0.11


def test_driving_keys():
    driver = Driver()
    assert driver.command() == (0, 0)
    driver.press(LEFT)
    assert driver.command() == (0, 1.0)  # turns on the spot
    driver.press(UP)
    assert driver.command() == (0.3, 0)
    driver.press(RIGHT)
    assert driver.command() == (0.3, -0.5)  # curves while walking
    driver.press(DOWN)
    assert driver.command() == (0, 0)


def test_quack_is_short_and_not_clipped():
    samples = sound.quack()
    assert 0.3 < len(samples) / sound.SAMPLE_RATE < 1
    assert 0.3 < np.abs(samples).max() < 1
