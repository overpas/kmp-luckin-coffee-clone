"""Check settled scroll displacement after an injected drag from the top of Home or Menu."""

import argparse
import csv
import time

from device import APPS, HOME, LATTE, MENU, animations, apk, display_size, shell, swipe


def sample(app, case, size):
    app.stop()
    try:
        app.launch()
        time.sleep(1)
        screen = app.screen(*HOME)
        anchor, edge = "Recommend for You", 1
        if case == "menu":
            screen.tap("Menu")
            time.sleep(1.4)
            screen = app.screen(*MENU)
            # The top of Native's merged card clips at the fixed header after a drag.
            anchor, edge = LATTE, 3
        start = screen.find(anchor)[edge]
        shell(swipe(case, size) + "; sleep 1")
        screen = app.screen("Home", "Menu")
        end = screen.find(anchor)[edge] if screen.has(anchor) else None
        return start, end, start - end if end is not None else None
    finally:
        app.stop()


def run(args):
    size = display_size()
    drag = swipe(args.case, size)
    minimum = size[1] * (0.35 if args.case == "home" else 0.20)
    failed = 0
    with open(args.out, "x", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(["app", "apk_sha256", "drag", "trial", "start_y", "end_y", "distance_px"])
        for name in args.apps:
            app = APPS[name]
            checksum = apk(app.package)["sha256"]
            for trial in range(1, args.repeats + 1):
                start, end, delta = sample(app, args.case, size)
                writer.writerow([name, checksum, drag, trial, start, end, delta])
                out.flush()
                print(name, trial, start, end, delta, flush=True)
                if delta is None or delta < minimum:
                    failed += 1
    if failed:
        raise SystemExit(f"{failed} tests did not settle with a visible anchor displaced by {minimum:g} px")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=("home", "menu"), default="home")
    parser.add_argument("--apps", nargs="+", choices=APPS, default=["jvm", "native"])
    parser.add_argument("--out", required=True)
    parser.add_argument("--repeats", type=int, default=10)
    parser.add_argument("--animations", action="store_true")
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("Use at least one repetition")
    with animations(args.animations):
        run(args)
