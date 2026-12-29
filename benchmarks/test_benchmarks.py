"""Host-side checks for the benchmark's gates and arithmetic."""

import itertools
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from apks import sizes
from compare import FIRST_PAGE, SECOND_PAGE, launch_metrics, schedule, tap_point, validate_motion
from device import APPS, App, Screen, animations, swipe
from frames import NS, check_period, drag_stats, input_windows, renderer, tap
from report import check_row, summarize


def frame(index, at, worker="RenderThread", **overrides):
    fields = {
        "number": index,
        "submitted": (at - 6) * NS,
        "latched": (at - 4) * NS,
        "presented": at * NS,
        "worker": worker,
        "egl": worker != "RenderThread",
        "main": False,
    }
    fields.update(overrides)
    return SimpleNamespace(**fields)


class DriverTest(unittest.TestCase):
    def test_refresh_period_tolerance(self):
        check_period(16666666, 16666665, 16666666)
        check_period(16666666, 16665666, 16667666)
        for low, high in [(None, None), (8333333, 16666666), (16666666, 33333333), (16666666, 16667667)]:
            with self.subTest(low=low, high=high), self.assertRaises(ValueError):
                check_period(16666666, low, high)

    def test_merged_and_individual_nodes(self):
        screen = Screen([["Home\n$6.80", 0, 5, 11, 17], ["Home", 50, 10, 62, 16]])
        self.assertEqual(screen.center("Home"), (56, 13))
        self.assertEqual(screen.center("$6.80"), (5, 11))
        self.assertFalse(screen.has("$6"))

    def test_launch_order_uses_all_permutations(self):
        apps = ["jvm", "native", "local"]
        plan = schedule(apps, ["home", "menu"], 12, 42)
        self.assertEqual(plan, schedule(apps, ["home", "menu"], 12, 42))
        for start in range(0, len(plan), 18):
            orders = [tuple(r["app"] for r in plan[i : i + 3]) for i in range(start, start + 18, 3)]
            self.assertCountEqual(orders, itertools.permutations(apps))

    @patch("device.shell")
    def test_does_not_clear_ordinary_install(self, shell):
        with self.assertRaises(RuntimeError):
            App("com.luckin.clone").clear()
        shell.assert_not_called()

    @patch("device.shell")
    def test_checks_launch_type(self, shell):
        shell.return_value = (
            "Status: ok\nLaunchState: COLD\nActivity: com.luckin.clone.benchmark/.MainActivity\n"
            "TotalTime: 122\nWaitTime: 126"
        )
        self.assertEqual(APPS["jvm"].launch(), 122)
        with self.assertRaises(RuntimeError):
            APPS["jvm"].launch(warm=True)

    @patch("device.shell")
    def test_animator_restore_after_failed_trial(self, shell):
        shell.side_effect = ["0", "", "1", "", "0"]
        with self.assertRaisesRegex(ValueError, "trial"), animations(True):
            raise ValueError("trial")
        self.assertEqual(shell.call_args_list[-2].args[0], "settings put global animator_duration_scale 0")

    def test_only_current_launch_and_exact_package(self):
        pkg = "com.luckin.clone"
        logs = f"""89.2 I ActivityTaskManager: Fully drawn {pkg}/.A: +72ms
        90.2 I ActivityTaskManager: Fully drawn {pkg}.native/.A: +1ms
        91.3 I ActivityTaskManager: Fully drawn {pkg}/.A: +1s4ms"""
        memory = "TOTAL PSS:  512  TOTAL RSS:  1234  TOTAL SWAP (KB): 0"
        self.assertEqual(
            launch_metrics(pkg, 90, logs, memory), {"fully_drawn_ms": 1004, "pss_kib": 512, "rss_kib": 1234}
        )
        for since in (88, 93):
            with self.assertRaises(ValueError):
                launch_metrics(pkg, since, logs, memory)

    def test_swipe_and_scroll_endpoints(self):
        self.assertEqual(tap_point((1080, 2400)), (640, 2280))
        self.assertEqual(swipe("menu", (1080, 2400), True), "input swipe 660 930 660 1610 850")
        validate_motion("home", 1378, 234, True, 2400)
        validate_motion("pager", FIRST_PAGE, SECOND_PAGE, True, 2400)
        with self.assertRaises(ValueError):
            validate_motion("menu", 1043, 1043, True, 2400)
        with self.assertRaises(ValueError):
            validate_motion("pager", FIRST_PAGE, FIRST_PAGE, True, 2400)


class TraceTest(unittest.TestCase):
    def test_renderer_and_fallback(self):
        self.assertEqual(renderer([frame(1, 10)], "jvm"), "hwui")
        self.assertEqual(renderer([frame(1, 10, "Thread-2")], "local"), "gl-worker")
        invalid = [
            [],
            [frame(1, 10)],
            [frame(1, 10, "GL", main=True)],
            [frame(1, 10, "GL", egl=False)],
            [frame(1, 10, "GL"), frame(1, 27, "GL")],
            [frame(1, 10, "GL", submitted=11 * NS)],
        ]
        for group in invalid:
            with self.assertRaises(ValueError):
                renderer(group, "native")

    def test_ambiguous_tap(self):
        result = tap("jvm", [frame(1, 125)], 100 * NS)
        self.assertEqual(result["response_ms"], 25)
        self.assertEqual(result["submit_ms"], 19)
        for group in [[frame(0, 99), frame(1, 125)], [frame(1, 102)]]:
            with self.assertRaises(ValueError):
                tap("jvm", group, 100 * NS)

    def test_drags_exclude_gaps_between_touches_and_end_boundaries(self):
        frames = [frame(i, t) for i, t in enumerate([10, 35, 61, 850, 1010, 1034, 1850])]
        windows = [(0, 850 * NS), (1000 * NS, 1850 * NS)]
        moves = [t * NS for t in (10, 20, 1010, 1020)]
        active, gaps, details = drag_stats(windows, moves, frames)
        self.assertEqual(len(active), 5)
        self.assertEqual(gaps, [25 * NS, 26 * NS, 24 * NS])
        self.assertEqual([d["gaps_over_25_ms"] for d in details], [1, 0])
        with self.assertRaises(ValueError):
            drag_stats(windows, moves[:2], frames)

    def test_queued_frame_is_distinct_from_a_new_submission(self):
        frames = [frame(1, 12), frame(2, 29)]
        _, _, gestures = drag_stats([(10 * NS, 860 * NS)], [25 * NS, 45 * NS], frames)
        self.assertEqual(gestures[0]["first_present_ms"], 2.0)
        self.assertEqual(gestures[0]["first_new_present_ms"], 19.0)
        self.assertEqual(gestures[0]["already_queued"], 1)

    def test_incomplete_and_cancelled_gestures(self):
        for actions in (("DOWN", "MOVE"), ("DOWN", "CANCEL"), ("UP", "DOWN")):
            events = [
                SimpleNamespace(ts=i, name=f"publishMotionEvent(action={item})")
                for i, item in enumerate(actions)
            ]
            with self.assertRaises(ValueError):
                input_windows(SimpleNamespace(query=lambda _, rows=events: rows), "app", 1)

    def test_missing_or_misclassified_measurements(self):
        row = {
            "case": "tap",
            "app": "native",
            "round": "1",
            "position": "1",
            "renderer": "gl-worker",
            "response_ms": "27",
            "submit_ms": "10",
            "queue_to_display_ms": "17",
        }
        check_row(row, [], 2400)
        for changes in ({"renderer": "hwui"}, {"response_ms": "24"}, {"submit_ms": "nan"}):
            with self.assertRaises(ValueError):
                check_row({**row, **changes}, [], 2400)

    def test_summary_uses_per_trial_medians(self):
        rows = [
            {
                "case": "tap",
                "app": "native",
                "response_ms": str(v),
                "submit_ms": "2",
                "queue_to_display_ms": str(v - 2),
            }
            for v in [12, 5, 50, 10]
        ]
        summary = list(summarize({"cases": ["tap"], "apps": ["native"]}, rows))
        self.assertEqual(summary[-1]["median"], 11)
        self.assertEqual(summary[-1]["q1"], 8.75)
        self.assertEqual(summary[-1]["q3"], 21.5)

    def test_code_folding_and_padding(self):
        symbols = """100 10 t kfun:com.luckin.clone.App
100 10 t kfun:androidx.compose.ui.layout
110 0a t kfun:com.luckin.clone.home
200 30 T outside"""
        self.assertEqual(
            sizes(symbols, 0x100, 32), {"app_kotlin": 10, "folded_across_groups": 16, "unattributed": 6}
        )
        with self.assertRaises(ValueError):
            sizes(symbols + "\n112 03 t collision", 0x100, 32)


if __name__ == "__main__":
    unittest.main()
