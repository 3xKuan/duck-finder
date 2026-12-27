"""Record two questions as a video: python make_video.py output/demo.mp4"""

import argparse
import math
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import imageio.v2 as imageio
import mujoco
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from duck_finder.finder import go_to
from duck_finder.localize import Localizer
from duck_finder.memory import Memory
from duck_finder.simulator import DECISION_SECONDS, Simulator
from duck_finder.understand import find_items

WIDTH, HEIGHT, PANEL = 1280, 720, 380
VIEW = WIDTH - PANEL
CLOSEUP = (316, 220)  # close-up view at the bottom left
FPS = 25
SPEED = 2  # playback speed
QUESTIONS = ["Where are the scissors?", "Where are my keys?"]
START = (0.0, -0.7, 1.57)
POSITION_ERROR = 0.05  # meters
memory = Memory.load(Path(__file__).parent / "data/room.json")


def record() -> list[dict]:
    """Run the simulation first, saving what each video frame needs."""
    sim = Simulator(memory, *START)
    localizer = Localizer(sim.pose, POSITION_ERROR)
    frames = []
    every = round(SPEED / FPS / DECISION_SECONDS)
    for question in QUESTIONS:
        place = memory.recall(find_items(question)[0])
        base = {"question": question, "item": place.item, "where": place.where}
        distance = lambda: math.dist(sim.pose[:2], (place.x, place.y))
        still = {"qpos": sim.data.qpos.copy(), "distance": distance(), "seconds": 0.0}
        frames += [{**base, **still, "state": "heard the question"}] * int(FPS * 1.6)
        start, count = sim.time, 0

        def save(s):
            nonlocal count
            if count % every == 0:
                frames.append({**base, "qpos": s.data.qpos.copy(), "distance": distance(),
                               "seconds": s.time - start, "state": "walking"})
            count += 1

        trip = go_to(sim, place, memory, localizer, on_step=save)
        end = {"qpos": sim.data.qpos.copy(), "distance": trip.distance, "seconds": trip.seconds}
        frames += [{**base, **end, "state": "arrived" if trip.arrived else "could not get there"}] * int(FPS * 1.6)
        print(question, trip)
    return frames


def render(frames: list[dict]) -> list[np.ndarray]:
    sim = Simulator(memory)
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
        for piece in memory.furniture:
            u, v = _project(gl, (piece.x, piece.y, piece.height))
            draw.text((PANEL + u, v), piece.name, font=small, anchor="mm", fill=(255, 255, 255),
                      stroke_width=2, stroke_fill=(60, 50, 40))
        for p in memory.all():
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
