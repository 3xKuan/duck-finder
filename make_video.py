"""Record the duck finding something that has moved, as a video: python make_video.py output/demo.mp4"""

import argparse
import math
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import imageio.v2 as imageio
import mujoco
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from duck_finder.finder import Walk
from duck_finder.localize import Localizer
from duck_finder.memory import Furniture, Memory
from duck_finder.sensor import Surroundings
from duck_finder.speak import Speaker
from duck_finder.simulator import DECISION_SECONDS, ROOM_SIZE, Simulator
from duck_finder.understand import find_items

WIDTH, HEIGHT, PANEL = 1280, 720, 380
VIEW = WIDTH - PANEL
CLOSEUP = (316, 220)  # close-up view at the bottom left
FPS = 25
SPEED = 3  # playback speed
QUESTIONS = ["Where are the scissors?"]
SCISSORS = (-0.45, 0.75)  # where they really are; the duck thinks they are by the bookshelf
CHAIR = Furniture("chair", 0.80, 0.0, 0.25, 0.25, 0.3)  # the duck doesn't know about this
START = (0.0, -0.7, 1.57)
POSITION_ERROR = 0.05  # meters
ROOM = Path(__file__).parent / "data/room.json"


def real_room() -> Memory:
    room = Memory.load(ROOM)
    room.update("scissors", *SCISSORS)
    room.furniture.append(CHAIR)
    return room


def record() -> list[dict]:
    """Run the simulation first, saving what each video frame needs."""
    room, memory = real_room(), Memory.load(ROOM)
    sim = Simulator(room, *START)
    localizer, surroundings = Localizer(sim.pose, POSITION_ERROR), Surroundings(memory, ROOM_SIZE)
    frames = []
    every = round(SPEED / FPS / DECISION_SECONDS)
    for question in QUESTIONS:
        item = find_items(question)[0]
        place, really = memory.recall(item), room.recall(item)
        start = sim.time

        def show(state: str, seconds: float = 0.0) -> None:
            place = memory.recall(item)
            frames.extend([{
                "question": question, "item": item, "where": Speaker(memory).where(place), "remembered": (place.x, place.y),
                "qpos": sim.data.qpos.copy(), "distance": math.dist(sim.pose[:2], (really.x, really.y)),
                "seconds": sim.time - start, "state": state,
            }] * max(1, int(FPS * seconds)))

        show("heard the question", 1.6)
        walk = Walk(sim, localizer, place, memory, surroundings=surroundings)
        steps = 0
        while not walk.arrived and not walk.gave_up:
            walk.step()
            steps += 1
            if walk.asking:
                right = math.dist(sim.pose[:2], (really.x, really.y)) < 0.4
                show('asks: "Is this it?"', 1.6)
                walk.answer(right)
                show("you say yes" if right else "you say no", 1.2)
            elif steps % every == 0:
                show("not there, searching" if walk.searching else "walking")
        show("arrived" if walk.arrived else "could not find it", 1.6)
        print(question, f"{sim.time - start:.0f} s", "touched:", sim.touched)
    return frames


def render(frames: list[dict]) -> list[np.ndarray]:
    room = real_room()
    sim = Simulator(room)
    renderer = mujoco.Renderer(sim.model, HEIGHT, VIEW)
    renderer.scene.flags[mujoco.mjtRndFlag.mjRND_REFLECTION] = 0
    camera = mujoco.MjvCamera()
    camera.lookat[:] = (0, 0, 0)
    camera.distance, camera.azimuth, camera.elevation = 4.1, 90, -52
    close_renderer = mujoco.Renderer(sim.model, CLOSEUP[1], CLOSEUP[0])
    close_renderer.scene.flags[mujoco.mjtRndFlag.mjRND_REFLECTION] = 0
    close_renderer.scene.flags[mujoco.mjtRndFlag.mjRND_SHADOW] = 0
    close_camera = mujoco.MjvCamera()
    close_camera.distance, close_camera.azimuth, close_camera.elevation = 0.75, 90, -18
    big, mid, small = (ImageFont.load_default(n) for n in (27, 25, 18))
    images = []
    last, view, closeup = None, None, None
    for f in frames:
        if last is not f["qpos"]:
            sim.data.qpos[:] = f["qpos"]
            mujoco.mj_forward(sim.model, sim.data)
            renderer.update_scene(sim.data, camera)
            close_camera.lookat[:] = (*f["qpos"][:2], 0.12)
            close_renderer.update_scene(sim.data, close_camera)
            closeup = Image.fromarray(close_renderer.render())
            view, last = Image.fromarray(renderer.render()), f["qpos"]
        image = Image.new("RGB", (WIDTH, HEIGHT), (250, 247, 240))
        image.paste(view, (PANEL, 0))
        image.paste(closeup, (32, 438))
        draw = ImageDraw.Draw(image)
        gl = renderer.scene.camera[0]
        for piece in room.furniture:
            u, v = _project(gl, (piece.x, piece.y, piece.height))
            draw.text((PANEL + u, v), piece.name, font=small, anchor="mm", fill=(255, 255, 255),
                      stroke_width=2, stroke_fill=(60, 50, 40))
        if math.dist(f["remembered"], SCISSORS) > 0.2:
            u, v = _project(gl, (*f["remembered"], 0))
            draw.text((PANEL + u, v), "remembered here", font=small, anchor="mm", fill=(190, 40, 30),
                      stroke_width=3, stroke_fill=(255, 255, 255))
        for p in room.all():
            u, v = _project(gl, (p.x, p.y, 0.1))
            chosen = p.item == f["item"]
            draw.text((PANEL + u, v), p.item, font=mid if chosen else small, anchor="mb",
                      fill=(190, 40, 30) if chosen else (60, 50, 40),
                      stroke_width=3, stroke_fill=(255, 255, 255))
        ink, grey = (45, 40, 35), (125, 115, 100)
        rows = [("You ask", f["question"]), ("I remember", f["where"]), ("Status", f["state"]),
                ("Distance to target", f"{f['distance'] * 100:.0f} cm"), ("Time", f"{f['seconds']:.0f} s")]
        for i, (label, value) in enumerate(rows):
            draw.text((32, 24 + i * 80), label, font=small, fill=grey)
            draw.text((32, 48 + i * 80), value, font=big, fill=ink)
        draw.text((32, HEIGHT - 44), f"Simulation, played at {SPEED}x speed", font=small, fill=grey)
        images.append(np.asarray(image))
    return images


def _project(gl, point) -> tuple[float, float]:
    """Convert a point in the room to a position in the picture."""
    offset = np.array(point) - gl.pos
    right = np.cross(gl.forward, gl.up)
    depth = offset @ gl.forward
    scale = HEIGHT / 2 / (gl.frustum_top / gl.frustum_near)
    return VIEW / 2 + offset @ right / depth * scale, HEIGHT / 2 - offset @ gl.up / depth * scale


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--stills", action="store_true", help="save only a few still pictures, for checking")
    args = parser.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    frames = record()
    print(f"{len(frames)} frames, {len(frames) / FPS:.0f} seconds")
    if args.stills:
        picks = [frames[int(k * (len(frames) - 1))] for k in (0, 0.3, 0.5, 0.8, 1)]
        for i, image in enumerate(render(picks)):
            Image.fromarray(image).save(args.out.with_name(f"still_{i}.png"))
        return
    chunks = [frames[i:i + 40] for i in range(0, len(frames), 40)]
    with ProcessPoolExecutor(os.cpu_count()) as pool, imageio.get_writer(
        args.out, fps=FPS, codec="libx264", quality=7, macro_block_size=8
    ) as video:
        for images in pool.map(render, chunks):
            for image in images:
                video.append_data(image)


if __name__ == "__main__":
    main()
