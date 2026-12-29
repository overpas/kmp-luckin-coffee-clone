"""Small adb driver shared by the Luckin smoke tests and benchmark runner."""

import json
import os
import re
import subprocess
import time
from contextlib import contextmanager
from dataclasses import dataclass


@dataclass(frozen=True)
class App:
    package: str
    activity: str = "android.app.NativeActivity"

    @property
    def renderer(self):
        return "gl-worker" if self.activity == "android.app.NativeActivity" else "hwui"

    def stop(self):
        shell(f"am force-stop {self.package}")

    def clear(self):
        if not self.package.endswith(".benchmark") or shell(f"pm clear {self.package}") != "Success":
            raise RuntimeError(f"Cannot clear {self.package}")

    def launch(self, *, warm=False, demo=False):
        # Warm launches replace the task's activity while retaining its process.
        flags = "-f 0x10008000" if warm else ""
        cmd = (
            f"am start -W {flags} -a android.intent.action.MAIN -c android.intent.category.LAUNCHER "
            f"-n {self.package}/{self.activity} --ez benchmark {str(not demo).lower()}"
        )
        result = shell(cmd)
        fields = dict(re.findall(r"^(\w+): (.+)$", result, re.MULTILINE))
        expected = "WARM" if warm else "COLD"
        if (
            fields.get("Status") != "ok"
            or fields.get("LaunchState") != expected
            or not fields.get("Activity", "").startswith(self.package + "/")
        ):
            raise RuntimeError(result)
        return int(fields["TotalTime"])

    def screen(self, *expected, timeout=6):
        deadline = time.monotonic() + timeout
        while True:
            result = shell(f"am instrument -w -r -e app {self.package} com.luckin.clone.probe/.Snapshot")
            match = re.search(r"^INSTRUMENTATION_RESULT: labels=(.*)$", result, re.MULTILINE)
            if match and "INSTRUMENTATION_CODE: -1" in result:
                inset = NATIVE_TOP_INSET if self.renderer == "gl-worker" else 0
                screen = Screen(json.loads(match[1]), inset)
                if all(screen.has(label) for label in expected):
                    return screen
            if time.monotonic() > deadline:
                raise RuntimeError(f"Expected {expected} in {self.package}, got {result}")
            time.sleep(0.25)


APPS = {
    "legacy": App("com.luckin.clone.legacy.benchmark", "com.luckin.clone.MainActivity"),
    "jvm": App("com.luckin.clone.benchmark", "com.luckin.clone.MainActivity"),
    "native": App("com.luckin.clone.nativeapp.benchmark"),
    "local": App("com.luckin.clone.nativeapp.local.benchmark"),
}
LATTE = "Blue-ming Coconut Latte"
# On smaller viewports the product title is below the fold, but its badge is visible.
HOME = ("Home", "Menu", "Order", "Account", "Recommend for You", "20% OFF")
MENU = ("Pasir Ris Mall", "Luckin Day", "Coconut Series", LATTE)
NATIVE_TOP_INSET = int(os.environ.get("LUCKIN_NATIVE_TOP_INSET", "0"))


def adb(*args, data=None):
    return subprocess.run(["adb", *args], input=data, check=True, timeout=90, stdout=subprocess.PIPE).stdout


def shell(command):
    return adb("shell", command).decode().strip()


@contextmanager
def animations(enable):
    # The native host runs the app's animation clocks at 1x. Match that on ART.
    original = shell("settings get global animator_duration_scale")
    change = original != "null" and float(original) != 1
    if change and not enable:
        raise RuntimeError(f"Animator scale is {original}. Pass --animations to use 1x temporarily.")
    try:
        if change:
            shell("settings put global animator_duration_scale 1")
            if float(shell("settings get global animator_duration_scale")) != 1:
                raise RuntimeError("Could not set animation scale")
        yield
    finally:
        if change:
            shell(f"settings put global animator_duration_scale {original}")
            if shell("settings get global animator_duration_scale") != original:
                raise RuntimeError(f"Restore animator_duration_scale to {original}")


class Screen:
    def __init__(self, nodes, top_inset=0):
        self.nodes = nodes
        self.top_inset = top_inset

    def find(self, label):
        # Compose may merge all the text in a clickable card into one virtual node.
        for text, *bounds in self.nodes:
            if text == label:
                return bounds
        for text, *bounds in self.nodes:
            if label in text.splitlines():
                return bounds
        raise LookupError(f"Missing {label!r} in {self.nodes}")

    def has(self, label):
        try:
            self.find(label)
            return True
        except LookupError:
            return False

    def center(self, label):
        left, top, right, bottom = self.find(label)
        return (left + right) // 2, (top + bottom) // 2

    def portrait_hitbox(self, label):
        # On the Pixel 5 the Native accessibility host adds the cutout height
        # to screen Y twice. Correct taps only. Keep raw scroll anchors intact.
        left, top, right, bottom = self.find(label)
        return left, top - self.top_inset, right, bottom - self.top_inset

    def tap(self, label):
        left, top, right, bottom = self.portrait_hitbox(label)
        x, y = (left + right) // 2, (top + bottom) // 2
        shell(f"input tap {x} {y}")


def screenshot(file):
    image = adb("exec-out", "screencap", "-p")
    if not image.startswith(b"\x89PNG\r\n\x1a\n"):
        raise RuntimeError(f"Invalid screenshot for {file}")
    file.write_bytes(image)


def display_size():
    return tuple(map(int, re.findall(r"(\d+)x(\d+)", shell("wm size"))[-1]))


def apk(package):
    paths = shell(f"pm path {package}").splitlines()
    if len(paths) != 1 or not paths[0].startswith("package:/data/app/"):
        raise ValueError(f"Expected a single installed APK for {package}")
    path = paths[0].removeprefix("package:")
    return {
        "package": package,
        "bytes": int(shell(f"stat -c %s {path}")),
        "sha256": shell(f"sha256sum {path}").split()[0],
    }


def swipe(case, size, reverse=False, duration=850):
    # size is the portrait display size. Account rotates to get a longer scroll range.
    x, y, end_x, end_y = {
        "home": (535, 1680, 535, 650),
        "menu": (660, 1610, 660, 930),
        "pager": (925, 430, 155, 430),
        # Start both directions in the blue header, left of the login button.
        "account": (600, 640, 600, 250),
    }[case]
    if reverse:
        x, y, end_x, end_y = end_x, end_y, x, y
    sx, sy = size[0] / 1080, size[1] / 2400
    if case == "account":
        sx, sy = sy, sx
    return f"input swipe {round(x * sx)} {round(y * sy)} {round(end_x * sx)} {round(end_y * sy)} {duration}"


def move_count(hz):
    # Each interval strictly inside the 850 ms gesture contributes one MOVE.
    return (850 * hz - 1) // 1000


def paced_swipe(app, command, hz):
    """Deliver the same path without waiting for the app to finish each MOVE."""
    if app not in APPS.values() or not 30 <= hz <= 120:
        raise ValueError("Expected a benchmark package and 30 to 120 Hz input")
    path = command.removeprefix("input swipe ")
    if not re.fullmatch(r"(?:[0-9]+ ){4}850", path):
        raise ValueError(f"Unexpected drag command: {command}")
    output = shell(
        f"if dumpsys window | grep -F mCurrentFocus= | grep -qF ' {app.package}/'; then "
        f"am instrument -w -r -e hz {hz} -e path '{path}' com.luckin.clone.probe/.PacedSwipe; "
        "else echo 'Benchmark lost focus'; fi"
    )
    expected = f"INSTRUMENTATION_RESULT: moves={move_count(hz)}"
    if expected not in output.splitlines() or "INSTRUMENTATION_CODE: -1" not in output:
        raise RuntimeError(f"Could not inject a paced drag: {output}")
