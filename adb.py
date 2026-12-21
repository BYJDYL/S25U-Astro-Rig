import json
import subprocess
from pathlib import Path
import uiautomator2 as u2 # type: ignore
import time
from contextlib import contextmanager

DATA_ROOT = Path(r"D:\photo backup\.astro\S25u-Capture-Data")
config_file = Path(__file__).resolve().parents[1] / "adb-client.json"
with config_file.open(encoding="utf-8-sig") as file:
    config = json.load(file)
ADB_PATH = config["adb_path"]
DEBUG_PORT = config["debug_port"]
DEVICE = f"{config['device_host']}:{DEBUG_PORT}"

SHUTTER_SPEEDS = [
    "1/12000s", "1/8000s", "1/6000s", "1/4000s", "1/3000s", "1/2000s",
    "1/1500s", "1/1000s", "1/750s", "1/500s", "1/350s", "1/250s",
    "1/180s", "1/125s", "1/100s", "1/90s", "1/60s", "1/50s",
    "1/45s", "1/30s", "1/20s", "1/15s", "1/10s", "1/8s",
    "1/6s", "1/4s", "0.3s", "0.5s", "1s", "2s",
    "4s", "8s", "10s", "15s", "20s", "30s",
]
SHUTTER_STEP_PX = 48
MAX_SHUTTER_STEPS = 6

def run_adb(*arguments: str, timeout: float = 10.0) -> str:
    command = [ADB_PATH, "-s", DEVICE, *arguments]

    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=True,
            timeout=timeout,
        )
    except FileNotFoundError as exc:
        raise RuntimeError(f"ADB executable not found: {ADB_PATH}") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"ADB timed out after {timeout:g}s: {' '.join(arguments)}") from exc
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or exc.stdout or "").strip()
        raise RuntimeError(f"ADB command failed: {detail or f'exit code {exc.returncode}'}") from exc

    return result.stdout.strip()

def tap(x: int, y: int) -> None:
    """Send a tap event to the device at the specified coordinates."""
    run_adb("shell", "input", "tap", str(x), str(y))

def camera_in_foreground() -> bool:
    output = run_adb("shell", "dumpsys", "window", "displays")
    on_phone_display = False

    for line in output.splitlines():
        line = line.strip()
        if line.startswith("Display: mDisplayId="):
            on_phone_display = line.split()[1] == "mDisplayId=0"
        elif on_phone_display and line.startswith("mCurrentFocus="):
            return " com.sec.android.app.camera/" in line

    return False

def open_camera() -> None:
    run_adb("shell", "am", "start", "-W", "-n", "com.sec.android.app.camera/.Camera")

def lock_screen_showing() -> bool:
    output = run_adb("shell", "dumpsys", "window", "policy")
    keyguard = output.partition("KeyguardServiceDelegate")[2]

    for line in keyguard.splitlines():
        flag = line.strip()
        if flag in ("showing=true", "showing=false"):
            return flag == "showing=true"

    raise RuntimeError("Could not read the lock-screen state")

def select_pro_photo() -> None:
    device = u2.connect(DEVICE)
    device.jsonrpc.setConfigurator({
        "waitForIdleTimeout": 0,
        "waitForSelectorTimeout": 0,
    })

    prefix = "com.sec.android.app.camera:id/"
    pro_controls = device(resourceId=prefix + "shooting_mode_pro_main")
    photo_shutter = device(resourceId=prefix + "center_button_container", descriptionMatches=r"(?i)^take(?: a)? picture$")

    slider = device(resourceId=prefix + "focus_slider")
    if photo_shutter.wait(timeout=1) and (pro_controls.wait(timeout=1) or slider.wait(timeout=1)):
        return

    device(
        resourceId=prefix + "shooting_mode_item_button_full",
        textMatches=r"(?i)^pro$",
        clickable=True,
    ).click(timeout=5)

    if not pro_controls.wait(timeout=5) or not photo_shutter.wait(timeout=5):
        raise RuntimeError("Samsung Camera did not switch to Pro Photo")

def select_lens(lens: str = "5x") -> None:
    descriptions = {
        "1x": "Wide-angle lens, Button",
        "5x": "Super telephoto lens, Button",
    }
    device = u2.connect(DEVICE)
    device.jsonrpc.setConfigurator({
        "waitForIdleTimeout": 0,
        "waitForSelectorTimeout": 0,
    })

    button = {
        "resourceId": "com.sec.android.app.camera:id/zoom_lens_text_button_main",
        "description": descriptions[lens],
    }
    selected = device(**button, selected=True)
    if selected.wait(timeout=1):
        return

    device(**button, clickable=True).click(timeout=5)
    if not selected.wait(timeout=5):
        raise RuntimeError(f"Camera did not select the {lens} lens")

def pro_photo_shutter() -> u2.UiObject:
    if not camera_in_foreground():
        raise RuntimeError("Open Samsung Camera first")

    device = u2.connect(DEVICE)
    device.jsonrpc.setConfigurator({
        "waitForIdleTimeout": 0,
        "waitForSelectorTimeout": 0,
    })

    prefix = "com.sec.android.app.camera:id/"
    pro_controls = device(resourceId=prefix + "shooting_mode_pro_main")
    focus_slider = device(resourceId=prefix + "focus_slider")
    if not (pro_controls.wait(timeout=1) or focus_slider.wait(timeout=1)):
        raise RuntimeError("Select Pro Photo first")

    return device(
        resourceId=prefix + "center_button_container",
        descriptionMatches=r"(?i)^take(?: a)? picture$",
        enabled=True,
        clickable=True,
    )

def set_screen(on: bool) -> None:
    power = "power-reset" if on else "power-off"
    run_adb("shell", "cmd", "display", power, "0")

@contextmanager
def screen_for_controls():
    set_screen(True)
    try:
        time.sleep(0.5)
        yield
    finally:
        set_screen(False)

def read_shutter_speed(device) -> str:
    prefix = "com.sec.android.app.camera:id/"
    speed = device(resourceId=prefix + "pro_collapsed_item", description="SPEED")
    return speed.child(resourceId=prefix + "collapsed_item_value").get_text(timeout=2)

def set_shutter_speed(device, target: str) -> None:
    target_index = SHUTTER_SPEEDS.index(target)
    current = SHUTTER_SPEEDS.index(read_shutter_speed(device))
    if current == target_index:
        return

    prefix = "com.sec.android.app.camera:id/"
    slider = device(resourceId=prefix + "shutter_speed_slider")
    if not slider.exists:
        device(resourceId=prefix + "pro_collapsed_item", description="SPEED").click(timeout=3)
        if not slider.wait(timeout=3):
            raise RuntimeError("Shutter speed slider did not open")
        time.sleep(0.5)

    bar = slider.child(resourceId=prefix + "center_bar")
    while current != target_index:
        steps = max(-MAX_SHUTTER_STEPS, min(MAX_SHUTTER_STEPS, target_index - current))
        offset = steps * SHUTTER_STEP_PX
        x, y = map(int, bar.center())
        rotation = device.adb_device.rotation()
        dx, dy = ((1, 0), (0, -1), (-1, 0), (0, 1))[rotation]
        tap(x + dx * offset, y + dy * offset)
        time.sleep(0.5)

        expected = SHUTTER_SPEEDS[current + steps]
        actual = read_shutter_speed(device)
        if actual != expected:
            raise RuntimeError(f"Expected {expected}, got {actual}")
        current += steps