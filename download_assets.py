"""Download the duck's 3D model and the official trained walking policy. Run this once.

The versions are pinned, so later changes at the source don't affect this project.
"""

import subprocess
import urllib.request
from pathlib import Path

ASSETS = Path(__file__).parent / "assets"

ROBOT_REPO = "https://github.com/pollen-robotics/microduck_rl.git"
ROBOT_COMMIT = "bae39f5900b318f7e87fc485c30a31213cfa14eb"

POLICY_URL = (
    "https://huggingface.co/pollen-robotics/microduck-policies/resolve/"
    "665ae4eb20bfe13bca1ef4ea6d4bb6b4a096e448/"
)
POLICY_FILES = ["velstand.onnx", "manifest.json"]


def main() -> None:
    robot = ASSETS / "microduck_rl"
    if not robot.exists():
        print("Downloading the duck's 3D model...")
        subprocess.run(
            ["git", "clone", "--filter=blob:none", "--no-checkout", ROBOT_REPO, str(robot)], check=True
        )
        subprocess.run(
            ["git", "-C", str(robot), "-c", "advice.detachedHead=false", "checkout", ROBOT_COMMIT],
            check=True,
        )

    policies = ASSETS / "policies"
    policies.mkdir(parents=True, exist_ok=True)
    for name in POLICY_FILES:
        target = policies / name
        if not target.exists():
            print(f"Downloading {name}...")
            partial = target.with_suffix(".part")
            urllib.request.urlretrieve(POLICY_URL + name, partial)
            partial.rename(target)
    print("Done.")


if __name__ == "__main__":
    main()
