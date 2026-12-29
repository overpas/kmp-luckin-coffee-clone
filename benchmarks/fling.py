"""Check final scroll displacement after the same injected drag from the top of Home."""

import argparse
import csv
import time

from device import APPS, HOME, animations, apk, display_size, shell, swipe


def sample(app, size):
    anchor = "Recommend for You"
    app.stop()
    try:
        app.launch()
        time.sleep(1)
        start = app.screen(*HOME).find(anchor)[1]
        shell(swipe("home", size) + "; sleep 1")
        screen = app.screen("Home", "Menu")
        end = screen.find(anchor)[1] if screen.has(anchor) else None
        return start, end, start - end if end is not None else None
    finally:
        app.stop()


def run(args):
    size = display_size()
    drag = swipe("home", size)
    failed = 0
    with open(args.out, "x", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(["app", "apk_sha256", "drag", "trial", "start_y", "end_y", "distance_px"])
        for name in args.apps:
            app = APPS[name]
            checksum = apk(app.package)["sha256"]
            for trial in range(1, args.repeats + 1):
                start, end, delta = sample(app, size)
                writer.writerow([name, checksum, drag, trial, start, end, delta])
                out.flush()
                print(name, trial, start, end, delta, flush=True)
                if delta is None or delta < size[1] * 0.35:
                    failed += 1
    if failed:
        raise SystemExit(f"{failed} tests did not settle with the heading visible near the top")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apps", nargs="+", choices=APPS, default=["jvm", "native"])
    parser.add_argument("--out", required=True)
    parser.add_argument("--repeats", type=int, default=10)
    parser.add_argument("--animations", action="store_true")
    args = parser.parse_args()
    with animations(args.animations):
        run(args)
