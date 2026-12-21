from . import adb, media
import math
import time
from fractions import Fraction

SHUTTER_BY_SECONDS = {float(Fraction(label.removesuffix("s"))): label for label in adb.SHUTTER_SPEEDS}

def capture_one(exposure_s: float):
    if not math.isfinite(exposure_s) or exposure_s <= 0:
        raise ValueError("Exposure must be a positive finite number of seconds")

    shutter = adb.pro_photo_shutter()
    if not shutter.wait(timeout=3):
        raise RuntimeError("Pro Photo shutter is unavailable")

    before = media.list_dngs()
    adb.run_adb("shell", "input", "keyevent", "KEYCODE_CAMERA")

    remote_path = media.wait_for_new_dng(before, timeout=exposure_s + 30.0)
    local_path = media.pull_dng(remote_path)
    return local_path, media.read_dng_green(local_path)

def capture_series(count: int, exposure_s: float) -> list[float]:
    if count <= 0:
        return []

    speed = SHUTTER_BY_SECONDS.get(exposure_s)
    if speed is None:
        raise ValueError(f"Unsupported shutter speed: {exposure_s}s")

    device = adb.u2.connect(adb.DEVICE)
    frame_times = []

    try:
        with adb.screen_for_controls():
            adb.set_shutter_speed(device, speed)

        time.sleep(1)
        for i in range(count):
            print(f"Taking {i + 1}/{count} at {speed}", flush=True)
            start = time.monotonic()
            path, _ = capture_one(exposure_s)
            elapsed = time.monotonic() - start
            frame_times.append(elapsed)
            print(f"{path.name} {elapsed:.1f}s", flush=True)

    finally:
        adb.set_screen(True)

    return frame_times