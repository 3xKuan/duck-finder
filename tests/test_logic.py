"""Tests that run without downloading any models."""

import json
import math
from pathlib import Path

import numpy as np
import pytest

from duck_finder import sound, storage
from duck_finder.localize import Localizer
from duck_finder.memory import Furniture, Memory, Place
from duck_finder.navigate import Box, Navigator, angle_difference, plan_path
from duck_finder.search import Search
from duck_finder.sensor import Surroundings
from duck_finder.speak import Speaker
from duck_finder.understand import Lesson, find_furniture, find_items, find_lesson, wants_to_move, yes_or_no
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


def test_navigator_stops_at_the_target_even_before_a_waypoint_next_to_it():
    navigator = Navigator([(1.0, 0.15), (1.0, 0.0)])
    assert navigator.command(0.85, 0.0, 0.0) == (0, 0) and navigator.arrived
    looking = Navigator([(1.0, 0.15), (1.0, 0.0)], stop_distance=0.35)
    assert looking.command(0.7, 0.0, 0.0) != (0, 0) and not looking.arrived


def test_path_goes_straight_when_clear():
    assert plan_path((0, 0), (1, 0), [Box(0.5, 0.8)], 1.35, 0.2) == [(1, 0)]


def test_path_avoids_item_in_the_way():
    start, target, item = (0, 0), (1, 0), Box(0.5, 0.0)
    path = [start, *plan_path(start, target, [item], 1.35, 0.2)]
    assert path[-1] == target and len(path) > 2
    assert all(item.distance_to_segment(a, b) >= 0.2 for a, b in zip(path, path[1:]))


def test_path_backs_away_from_an_item_beside_the_start():
    start, target, item = (0, 0), (1, 0), Box(0.12, 0.0)
    path = [start, *plan_path(start, target, [item], 1.35, 0.2)]
    assert len(path) > 2
    assert item.distance_to_segment(path[0], path[1]) >= 0.11


def test_path_goes_around_furniture():
    start, target, table = (-1, 0), (1, 0), Box(0, 0.1, 0.3, 0.4)
    path = [start, *plan_path(start, target, [table], 1.35, 0.2)]
    assert path[-1] == target and len(path) > 2
    assert all(table.distance_to_segment(a, b) >= 0.2 for a, b in zip(path, path[1:]))


def test_no_path_through_a_blocked_room():
    assert plan_path((-1, 0), (1, 0), [Box(0, 0, 0.1, 1.5)], 1.35, 0.2) is None


def test_distance_from_box_to_line():
    box = Box(0, 0, 0.5, 0.5)
    assert box.distance_to_segment((-1, 0), (1, 0)) == 0  # straight through, with both ends outside
    assert box.distance_to_segment((-1, 0.8), (1, 0.8)) == pytest.approx(0.3)
    assert box.distance_to_segment((0.8, 0.9), (0.8, 2)) == pytest.approx(0.5)  # nearest to the corner


def test_position_is_off_by_exactly_the_error():
    localizer = Localizer((0, 0, 0), error=0.15)
    for i in range(100):
        localizer.update((i * 0.01, 0, 0), 0.02)
        assert math.dist(localizer.position[:2], (i * 0.01, 0)) == pytest.approx(0.15)
    assert math.dist(localizer.odometry[:2], (0.99, 0)) < 0.06


def look(around, column, times=6, pose=(0.0, 0.0, 0.0)):
    """Look several times with one column of the sensor seeing these (forward, left, height) points."""
    scan = np.full((8, 8, 3), np.nan)
    scan[:len(column), 3] = column
    for i in range(times):
        view = around.look(scan, pose, i * 0.08)
    return view


@pytest.fixture
def around():
    keys, wallet = Place("keys", "", 0.6, 0.0), Place("wallet", "", 0.6, 0.6)
    return Surroundings(Memory([keys, wallet], [Furniture("table", 0.0, -0.9, 0.6, 0.4, 0.3)]), 3.0)


def test_sensor_finds_an_item(around):
    look(around, [(0.65, 0.0, 0.03), (0.4, 0.0, 0.0)])
    [thing] = around.things
    assert (thing.x, thing.y) == pytest.approx((0.68, 0.0))  # the middle is a little behind the front
    assert around.owner(thing).item == "keys"


def test_things_far_from_remembered_places_have_no_owner(around):
    look(around, [(0.5, -0.4, 0.03)])
    assert around.owner(around.things[0]) is None


def test_stray_readings_are_not_an_item(around):
    look(around, [(0.5, 0.0, 0.03)], times=3)
    look(around, [(0.5, 0.0, 0.001)])  # bare floor
    look(around, [(0.5, 0.0, 0.2), (0.5, 0.0, 0.03)])  # the bottom of something tall
    assert not around.things


def test_an_item_that_is_gone_is_forgotten(around):
    look(around, [(0.55, 0.0, 0.03)])
    assert around.things
    look(around, [(0.7, 0.0, 0.0), (0.4, 0.0, 0.0)], times=40)
    assert not around.things


def test_new_furniture_is_noticed_and_known_furniture_is_not_new(around):
    look(around, [(0.0, -0.7, 0.2)])  # the front of the table
    assert not around.new_furniture
    look(around, [(0.6, 0.0, 0.2)])
    [box] = around.new_furniture
    assert box.distance_to_point((0.6, 0.0)) < 0.05


def test_furniture_that_is_gone_is_forgotten(around):
    look(around, [(0.0, -0.7, 0.0), (0.0, -0.4, 0.0)], times=20, pose=(0.0, -0.4, 0.0))
    assert not around._memory.furniture


def test_search_starts_near_the_old_place_and_moves_on():
    search = Search(Place("keys", "", 1.0, 0.0))
    first = search.next_place((0.5, 0.0, 0.0), (0.0, 0.0), [])
    assert math.dist(first, (1.0, 0.0)) < 0.6
    search.give_up_on(first)
    assert search.next_place((0.5, 0.0, 0.0), first, []) != first


def test_replies_follow_the_language_of_the_sentence(around):
    memory = around._memory
    speaker = Speaker(memory)
    assert speaker.where(memory.update("keys", 0.0, -0.5)) == "near the table"
    assert speaker.where(memory.update("keys", 0.0, 1.0)) == "out on the floor"
    assert speaker.where(memory.teach("keys", "table", "under", (0.0, 0.0))) == "under the table"
    speaker.heard("\u9470\u5319")  # Chinese: keys
    assert not speaker.entry(memory.recall("keys")).isascii()


def test_replies_exist_in_both_languages():
    replies = json.loads((ROOM.parent / "replies.json").read_text(encoding="utf-8"))
    assert replies["en"].keys() == replies["zh"].keys()


@pytest.mark.parametrize("sentence, lesson", [
    ("My passport is by the sofa.", Lesson("passport", "sofa", "beside")),
    ("the shears are on the desk", Lesson("scissors", "table", "on")),
    ("I put my hat in the bookshelf", Lesson("hat", "bookshelf", "in")),
    ("my hat is here", Lesson("hat", None, "here")),
    ("\u8b77\u7167\u5728\u6c99\u767c\u65c1\u908a", Lesson("\u8b77\u7167", "sofa", "beside")),  # Chinese: passport by the sofa
    ("Is my passport by the sofa?", None),
    ("where is my passport", None),
])
def test_find_lesson(sentence, lesson):
    assert find_lesson(sentence) == lesson


def test_taught_names_do_not_hide_each_other():
    taught = ["passport", "passport cover", "glasses case"]
    assert find_items("where is my passport cover", taught) == ["passport cover"]
    assert find_items("glasses case and passport", taught) == ["glasses case", "passport"]
    assert find_items("where are my glasses", taught) == ["glasses"]


def test_spot_beside_furniture_is_free(around):
    memory = around._memory
    assert memory.spot_at("fridge", (0, 0)) is None
    memory.update("keys", *memory.spot_at("table", (0, 0)))
    spot = memory.spot_at("table", (0, 0))
    assert math.dist(spot, (memory.recall("keys").x, memory.recall("keys").y)) > 0.3
    assert max(map(abs, spot)) < 1.3


def test_saving_and_loading(tmp_path):
    room, memory, start = storage.load((0, 0, 0), tmp_path / "saved.json")
    memory.teach("passport", "sofa", "beside", (0.5, -1.0))
    memory.forget("keys")
    storage.save(room, memory, (0.1, 0.2, 0.3), tmp_path / "saved.json")
    room, again, start = storage.load((0, 0, 0), tmp_path / "saved.json")
    assert start == (0.1, 0.2, 0.3)
    assert again.all() == memory.all() and again.furniture == memory.furniture
    assert room.recall("keys")  # still in the room, although the duck has forgotten it


@pytest.mark.parametrize("sentence, answer", [
    ("yes", True), ("Yes, that's it", True), ("no, that's the wallet", False),
    ("\u662f", True), ("\u4e0d\u662f", False),  # Chinese: yes, no
    ("where are my keys", None), ("nobody", None),
])
def test_yes_or_no(sentence, answer):
    assert yes_or_no(sentence) is answer


def test_orders_to_move_things():
    assert wants_to_move("move the table") and find_furniture("move the table") == ["table"]
    assert wants_to_move("hide my keys") and not wants_to_move("where are my keys")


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
