import argparse
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from recoil_common import (  # noqa: E402
    SCHEMA, axis_scale, read_json, set_axis_scales, shot_count, state_dir,
    write_json_atomic,
)

ap = argparse.ArgumentParser()
ap.add_argument("--profile", required=True)
ap.add_argument("--install", action="store_true", help="copy into the profile library too")
ap.add_argument("--name", default=None)
args = ap.parse_args()
src = Path(args.profile)
data = read_json(src)
if "steps" not in data:
    raise SystemExit("invalid profile: no steps")
data.setdefault("schema", SCHEMA)
data.setdefault("shot_count", shot_count(data))
sx, sy = axis_scale(data, "x"), axis_scale(data, "y")
if "scale_x" not in data or "scale_y" not in data:
    set_axis_scales(data, sx, sy)
state = state_dir()
active = state / "active_profile.json"
write_json_atomic(active, data)
installed = None
if args.install:
    lib = state / "profiles"
    lib.mkdir(parents=True, exist_ok=True)
    installed = lib / (args.name or src.name)
    write_json_atomic(installed, data)
print(json.dumps({
    "ok": True,
    "active_profile": str(active),
    "installed": str(installed) if installed else None,
    "name": data.get("name", src.stem),
    "shots": shot_count(data),
    "scale_x": data.get("scale_x"),
    "scale_y": data.get("scale_y"),
}, ensure_ascii=False, indent=2))
