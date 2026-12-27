"""The simulated room and the simulated duck.

The room is what is really there. What the duck remembers is kept apart, in memory.py.

The motor settings and the observation layout are adapted from Pollen Robotics'
microduck_rl/scripts/infer_policy.py (Apache 2.0).
The walking policy runs 50 times a second: it reads 61 numbers and outputs
target angles for 14 joints.
"""

import math
from pathlib import Path

import mujoco
import numpy as np
import onnxruntime as ort
from bam.model import load_model
from bam.mujoco import MujocoController

from .memory import Memory, Place

ASSETS = Path(__file__).parent.parent / "assets"
SCENE = ASSETS / "microduck_rl/src/mjlab_microduck/robot/microduck/scene.xml"
WALK_POLICY = ASSETS / "policies/velstand.onnx"

ROOM_SIZE = 3.0  # meters
PHYSICS_STEP = 0.005
STEPS_PER_DECISION = 4
DECISION_SECONDS = PHYSICS_STEP * STEPS_PER_DECISION

COLORS = {
    "scissors": (0.90, 0.25, 0.25, 1),
    "keys": (0.95, 0.75, 0.15, 1),
    "remote": (0.25, 0.25, 0.30, 1),
    "glasses": (0.25, 0.55, 0.95, 1),
    "wallet": (0.55, 0.35, 0.20, 1),
}
SPARE_COLORS = {  # for items that are added while the simulator runs
    "purple": (0.60, 0.30, 0.80, 1),
    "green": (0.25, 0.70, 0.35, 1),
    "orange": (0.95, 0.50, 0.15, 1),
    "pink": (0.95, 0.55, 0.75, 1),
    "white": (0.95, 0.95, 0.95, 1),
    "cyan": (0.25, 0.80, 0.80, 1),
}
SPARE_ITEMS = 20
OUT_OF_SIGHT = (0, 0, -1)  # under the floor
FURNITURE_COLORS = {
    "sofa": (0.35, 0.50, 0.58, 1),
    "bed": (0.72, 0.62, 0.70, 1),
    "bookshelf": (0.48, 0.33, 0.22, 1),
    "table": (0.74, 0.56, 0.36, 1),
}
SENSOR_ZONES = 8  # the distance sensor measures 8 x 8 directions
SENSOR_VIEW = math.radians(45)
SENSOR_RANGE = 1.0  # meters; a real one is unreliable beyond this
SENSOR_NOISE = 0.025  # typical error, as a share of the distance
ROOM_GROUP = np.array([1, 0, 0, 0, 0, 0], np.uint8)  # the sensor ignores the duck itself, in groups 2 and 3
ITEM_HALF_SIZE = (0.03, 0.03, 0.02)


def position(room: Memory, place: Place) -> tuple[float, float, float]:
    """Where to draw an item. What is in or under furniture isn't drawn."""
    if place.in_sight:
        return place.x, place.y, 0.0
    tops = [f.height for f in room.furniture if f.name == place.furniture and place.relation == "on"]
    return (place.x, place.y, tops[0]) if tops else OUT_OF_SIGHT


def _build(room: Memory):
    motor = load_model(motor_name="xl330", model="m6")
    motor.actuator.kp = 200.0
    motor.actuator.vin = 7.4
    motor.actuator.max_current = None
    max_torque = motor.actuator.vin * motor.kt.value / motor.R.value

    spec = mujoco.MjSpec.from_file(str(SCENE))
    motor_names = []
    for act in spec.actuators:
        joint_name = act.target.name if hasattr(act.target, "name") else str(act.target)
        act.set_to_motor()
        act.forcelimited = True
        act.forcerange = (-max_torque, max_torque)
        act.ctrllimited = False
        act.gear = [1.0, 0, 0, 0, 0, 0]
        motor_names.append(act.name)
        for joint in spec.joints:
            if joint.name == joint_name:
                joint.damping = np.zeros((3, 1))
                joint.frictionloss = 0.0
                joint.solref_friction = (-5.0e4, -2.0e2)
                joint.solimp_friction = (0.99, 0.9999, 0.001, 0.5, 2.0)

    half = ROOM_SIZE / 2
    for i, (x, y, sx, sy) in enumerate(
        [(half, 0, 0.02, half), (-half, 0, 0.02, half), (0, half, half, 0.02), (0, -half, half, 0.02)]
    ):
        spec.worldbody.add_geom(
            name=f"wall_{i}", type=mujoco.mjtGeom.mjGEOM_BOX, pos=(x, y, 0.1), size=(sx, sy, 0.1),
            rgba=(0.62, 0.60, 0.56, 1),
        )
    # Items and furniture stand on "mocap" bodies, which stay put but can be moved by the program
    places = room.all()
    for i in range(len(places) + SPARE_ITEMS):
        item = places[i].item if i < len(places) else ""
        color = COLORS.get(item) or tuple(SPARE_COLORS.values())[i % len(SPARE_COLORS)]
        pos = position(room, places[i]) if i < len(places) else OUT_OF_SIGHT
        body = spec.worldbody.add_body(name=f"item_{i}", mocap=True, pos=pos)
        body.add_geom(
            name=f"item_{i}", type=mujoco.mjtGeom.mjGEOM_BOX, pos=(0, 0, ITEM_HALF_SIZE[2]),
            size=ITEM_HALF_SIZE, rgba=color,
        )
    for i, piece in enumerate(room.furniture):
        body = spec.worldbody.add_body(name=f"furniture_{i}", mocap=True, pos=(piece.x, piece.y, 0))
        body.add_geom(
            name=f"furniture_{i}", type=mujoco.mjtGeom.mjGEOM_BOX, pos=(0, 0, piece.height / 2),
            size=(piece.width / 2, piece.depth / 2, piece.height / 2),
            rgba=FURNITURE_COLORS.get(piece.name, (0.5, 0.5, 0.5, 1)),
        )
    floor = spec.texture("groundplane")
    floor.rgb1, floor.rgb2, floor.markrgb = (0.50, 0.44, 0.36), (0.46, 0.40, 0.33), (0.40, 0.35, 0.28)
    spec.material("groundplane").reflectance = 0
    spec.visual.global_.offwidth = 1280
    spec.visual.global_.offheight = 720

    model = spec.compile()
    model.opt.timestep = PHYSICS_STEP
    data = mujoco.MjData(model)
    motors = MujocoController(motor, motor_names, model, data, vin_drop_gain=0.1, vin_min=6.0)
    return model, data, motors


class Simulator:
    def __init__(self, room: Memory, x: float = 0.0, y: float = 0.0, heading: float = 0.0):
        self.model, self.data, self._motors = _build(room)
        self._policy = ort.InferenceSession(str(WALK_POLICY), _one_thread())
        self._input = self._policy.get_inputs()[0].name
        meta = self._policy.get_modelmeta().custom_metadata_map
        self._rest_pose = np.array([float(v) for v in meta["default_joint_pos"].split(",")][:14], np.float32)
        self._action_scale = float(meta.get("action_scale", "1.0").split(",")[0])

        joints = [self.model.actuator_trnid[i, 0] for i in range(14)]
        self._qpos = [int(self.model.jnt_qposadr[j]) for j in joints]
        self._qvel = [int(self.model.jnt_dofadr[j]) for j in joints]
        self._gyro = int(self.model.sensor("imu_ang_vel").adr[0])
        self._trunk = self.model.body("trunk_base").id
        self._duck_geoms = {
            g for g in range(self.model.ngeom)
            if self.model.body_rootid[self.model.geom_bodyid[g]] == self.model.body_rootid[self._trunk]
        }
        self._sensor = self.model.site("tof").id
        steps = (np.arange(SENSOR_ZONES) + 0.5) / SENSOR_ZONES - 0.5
        up, left = np.meshgrid(-np.tan(steps * SENSOR_VIEW), -np.tan(steps * SENSOR_VIEW), indexing="ij")
        rays = np.stack([np.ones_like(up), left, up], axis=-1)
        self._rays = rays / np.linalg.norm(rays, axis=-1, keepdims=True)
        self._noise = np.random.default_rng(0)
        self._last_action = np.zeros(14, np.float32)
        self.touched: set[str] = set()
        self.item_limit = len(room.all()) + SPARE_ITEMS

        mujoco.mj_resetDataKeyframe(self.model, self.data, self.model.key("STAND").id)
        self.data.qpos[0:2] = (x, y)
        self.data.qpos[3:7] = (math.cos(heading / 2), 0, 0, math.sin(heading / 2))
        self._motors.reset(self.data.qpos)
        self._motors.q_target[:] = self._rest_pose
        mujoco.mj_forward(self.model, self.data)

    def move(self, thing: str, x: float, y: float, z: float = 0.0) -> None:
        """Move "item_0", "furniture_2" and so on. The duck isn't told."""
        body = self.model.body(thing).id
        self.data.mocap_pos[self.model.body_mocapid[body]] = (x, y, z)

    def color(self, number: int) -> str | None:
        """The color of an item, if it is one of the spare blocks."""
        rgba = self.model.geom(f"item_{number}").rgba
        return next((name for name, c in SPARE_COLORS.items() if np.allclose(c, rgba)), None)

    @property
    def time(self) -> float:
        return float(self.data.time)

    @property
    def pose(self) -> tuple[float, float, float]:
        """The duck's true x, y and heading (radians)."""
        r = self.data.xmat[self._trunk].reshape(3, 3)
        return float(self.data.qpos[0]), float(self.data.qpos[1]), math.atan2(r[1, 0], r[0, 0])

    @property
    def uprightness(self) -> float:
        """1 is upright, 0 is lying on its side."""
        return float(self.data.xmat[self._trunk].reshape(3, 3)[2, 2])

    def scan(self) -> np.ndarray:
        """Read the distance sensor in the duck's head.

        Returns 8 rows (top to bottom) of 8 points (left to right), each as meters forward of the
        duck, meters to its left, and height above the floor. NaN means nothing within range.
        """
        origin = self.data.site_xpos[self._sensor]
        points = np.full((SENSOR_ZONES, SENSOR_ZONES, 3), np.nan)
        x, y, heading = self.pose
        c, s = math.cos(heading), math.sin(heading)
        hit = np.zeros(1, np.int32)
        for zone in np.ndindex(SENSOR_ZONES, SENSOR_ZONES):
            ray = self.data.site_xmat[self._sensor].reshape(3, 3) @ self._rays[zone]
            distance = mujoco.mj_ray(self.model, self.data, origin, ray, ROOM_GROUP, 1, -1, hit)
            distance *= 1 + SENSOR_NOISE * self._noise.standard_normal()
            if 0 < distance <= SENSOR_RANGE:
                dx, dy, height = origin + distance * ray - (x, y, 0)
                points[zone] = dx * c + dy * s, dy * c - dx * s, height
        return points

    def step(self, forward: float, turn: float) -> None:
        """Run the duck for 0.02 seconds with this command."""
        r = self.data.xmat[self._trunk].reshape(3, 3)
        command = np.zeros(13)
        command[0], command[2] = forward, turn
        observation = np.concatenate([
            self.data.sensordata[self._gyro:self._gyro + 3],
            -r[2],  # direction of gravity in the duck's own frame
            self.data.qpos[self._qpos] - self._rest_pose,
            self.data.qvel[self._qvel],
            self._last_action,
            command,
        ]).astype(np.float32)[None]
        self._last_action = self._policy.run(None, {self._input: observation})[0][0].astype(np.float32)
        self._motors.q_target[:] = self._rest_pose + self._last_action * self._action_scale
        for _ in range(STEPS_PER_DECISION):
            self._motors.update()
            mujoco.mj_step(self.model, self.data)
            self._record_touches()

    def _record_touches(self) -> None:
        for a, b in self.data.contact.geom:
            for duck, other in ((a, b), (b, a)):
                if duck in self._duck_geoms and other not in self._duck_geoms:
                    name = self.model.geom(other).name
                    if name != "floor":
                        self.touched.add(name)


def _one_thread() -> ort.SessionOptions:
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    return options
