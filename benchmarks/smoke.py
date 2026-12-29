"""Exercise the shared shopping UI on installed release builds."""

import argparse
import json
import time
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

from device import APPS, HOME, LATTE, MENU, animations, screenshot, shell


@contextmanager
def landscape():
    mode = shell("cmd window user-rotation")
    orientation = int(shell("settings get system user_rotation"))
    if mode not in ("free", f"lock {orientation}") or orientation != 0:
        raise RuntimeError(f"Expected portrait before rotation test, got {mode}, {orientation}")
    try:
        shell("cmd window user-rotation lock 1; sleep 1")
        yield
    finally:
        shell(f"cmd window user-rotation lock {orientation}; sleep 1")
        if mode == "free":
            shell("cmd window user-rotation free")
        if shell("cmd window user-rotation") != mode:
            raise RuntimeError(f"Restore user-rotation to {mode}")


def exercise(name, out, *, demo=False, regular=False, rotate=False):
    app = APPS[name]
    if regular:
        app = replace(app, package=app.package.removesuffix(".benchmark"))
    screens = {}
    pid = None

    def check(page, *labels):
        time.sleep(0.55)
        screen = app.screen(*labels)
        if shell(f"pidof {app.package}") != pid:
            raise RuntimeError(f"{name} process changed on {page}")
        print(f"{name} {page}", flush=True)
        if out:
            screenshot(out / f"{name}-{page}.png")
            screens[page] = screen.nodes
        return screen

    try:
        app.stop()
        app.launch(demo=demo)
        pid = shell(f"pidof {app.package}")
        time.sleep(1.5 if demo else 0.4)
        home = check("home", *HOME, "Happy New Year 2026!", "BLUE-MING NEW YEAR")
        home.tap(LATTE if home.has(LATTE) else "20% OFF")
        check("product", LATTE, "Quantity", "Add to Cart • $6.80")
        shell("input keyevent BACK")
        home = check("dismissed", *HOME)
        if home.has("Quantity"):
            raise RuntimeError("Back left the product dialog open")
        home.tap("Menu")
        time.sleep(0.85)
        menu = check("menu", *MENU, "1 item", "$ 11.05")
        menu.tap("Coconut Series")
        time.sleep(0.65)
        check("category", *MENU, "BLUE-MING NEW YEAR").tap(LATTE)
        check("detail", "Quantity", "1", "+").tap("+")
        check("quantity", "Quantity", "2", "Add to Cart • $13.60").tap("Add to Cart • $13.60")
        check("cart", "3 item", "$ 24.65").tap("Order")
        time.sleep(0.6)
        check("orders", "My Orders", "No Orders Yet", "Browse Menu").tap("Account")
        time.sleep(0.5)
        check("account", "Guest User", "Payment Methods", "Rewards & Coupons")
        if rotate:
            with landscape():
                view = check("landscape", "Guest User", "Account")
                if view.center("Account")[0] < view.center("Account")[1]:
                    raise RuntimeError("Account tab did not move to landscape")
            check("portrait", "Guest User", "Rewards & Coupons")
        shell("input keyevent BACK")
        time.sleep(1.5 if demo else 0.3)
        check("back", *HOME).tap("Menu")
        time.sleep(1)
        check("before-restore", *MENU)
        # Let Android save the activity, then kill only its background process.
        shell("input keyevent HOME; sleep 1")
        for _ in range(6):
            shell(f"am kill {app.package}; sleep 0.8")
            if not shell(f"pidof {app.package} || true"):
                break
        else:
            raise RuntimeError("Android did not evict the background process")
        app.launch(demo=demo)
        new_pid = shell(f"pidof {app.package}")
        if new_pid == pid:
            raise RuntimeError("Expected a new process on restoration")
        pid = new_pid
        time.sleep(1)
        check("restored", *MENU).tap("Order")
        time.sleep(0.6)
        check("after-restore", "My Orders", "Browse Menu")
        if out:
            (out / f"{name}.json").write_text(json.dumps(screens, ensure_ascii=False, indent=2) + "\n")
    finally:
        app.stop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apps", choices=APPS, nargs="+", default=["jvm", "native"])
    parser.add_argument(
        "--rotate", action="store_true", help="Rotate a portrait emulator to landscape and back"
    )
    parser.add_argument(
        "--regular", action="store_true", help="Test ordinary release APKs with demo behavior"
    )
    parser.add_argument("--out", type=Path, help="New directory for screenshots and accessibility labels")
    parser.add_argument("--demo", action="store_true", help="Keep demo delays and auto-paging")
    parser.add_argument("--animations", action="store_true", help="Temporarily use 1x animator scale")
    args = parser.parse_args()
    if args.regular and set(args.apps) - {"jvm", "native"}:
        parser.error("Only jvm and native have ordinary release packages")
    if args.out:
        args.out.mkdir(parents=True)
    with animations(args.animations):
        for name in args.apps:
            exercise(name, args.out, demo=args.demo or args.regular, regular=args.regular, rotate=args.rotate)
