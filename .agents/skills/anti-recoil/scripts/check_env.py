import json
import shutil
import sys

out = {
    "python": sys.version.split()[0],
    "executable": sys.executable,
    "platform": sys.platform,
    "ffmpeg": shutil.which("ffmpeg"),
    "ffprobe": shutil.which("ffprobe"),
}
try:
    import numpy
    out["numpy"] = numpy.__version__
except Exception as exc:
    out["numpy"] = None
    out["numpy_error"] = str(exc)
try:
    import cv2
    out["opencv"] = cv2.__version__
    out["sift"] = hasattr(cv2, "SIFT_create")
except Exception as exc:
    out["opencv"] = None
    out["opencv_error"] = str(exc)
try:
    import tkinter
    out["tkinter"] = tkinter.TkVersion
except Exception as exc:
    out["tkinter"] = None
    out["tkinter_error"] = str(exc)
print(json.dumps(out, ensure_ascii=False, indent=2))
ok = all(out.get(k) for k in ("ffmpeg", "ffprobe", "numpy", "opencv", "tkinter"))
raise SystemExit(0 if ok else 1)
