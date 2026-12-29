"""Host-side checks for the benchmark's gates and arithmetic."""

import itertools
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

from apks import sizes
from compare import (
    FIRST_PAGE,
    SECOND_PAGE,
    conditions,
    launch_metrics,
    sample_launch,
    schedule,
    tap_point,
    validate_motion,
)
from device import APPS, App, Screen, animations, move_count, paced_swipe, swipe
from dispatch import check_entry, intervals
from frames import (
    NS,
    check_cadence,
    check_period,
    dispatch_windows,
    drag_stats,
    input_windows,
    quiet_response,
    renderer,
    skiko_stages,
)
from memory import parse_memory
from report import check_row, check_stages, paired, summarize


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
    @patch("compare.time.sleep")
    @patch("compare.shell")
    def test_warm_memory_uses_original_process(self, shell, sleep):
        app = Mock(package="com.luckin.clone.benchmark")
        app.launch.return_value = 115
        shell.side_effect = ["123", "", "50.0", "dump", "123"]
        self.assertEqual(sample_launch(app, "warm"), (115, 50.0, "dump"))
        self.assertEqual(app.launch.call_args_list, [call(), call(warm=True, demo=False)])
        self.assertEqual(sleep.call_args_list, [call(1), call(3)])
        self.assertEqual(shell.call_args_list[-2], call("dumpsys meminfo com.luckin.clone.benchmark"))
        shell.side_effect = ["123", "", "50.0", "dump", "456"]
        with self.assertRaisesRegex(RuntimeError, "lost"):
            sample_launch(app, "warm")

    @patch("device.shell")
    def test_paced_input(self, shell):
        self.assertEqual([move_count(hz) for hz in (60, 90, 120)], [50, 76, 101])
        shell.return_value = "INSTRUMENTATION_RESULT: moves=76\nINSTRUMENTATION_CODE: -1"
        command = swipe("pager", (1080, 2340))
        paced_swipe(APPS["native"], command, 90)
        self.assertIn("com.luckin.clone.nativeapp.benchmark/", shell.call_args.args[0])
        self.assertIn("-e path '925 419 155 419 850'", shell.call_args.args[0])
        for response in (
            "Benchmark lost focus",
            "INSTRUMENTATION_RESULT: moves=75\nINSTRUMENTATION_CODE: -1",
        ):
            shell.return_value = response
            with self.assertRaises(RuntimeError):
                paced_swipe(APPS["native"], command, 90)
        shell.reset_mock()
        with self.assertRaises(ValueError):
            paced_swipe(App("com.luckin.clone"), command, 90)
        with self.assertRaises(ValueError):
            paced_swipe(APPS["native"], command + "; echo", 90)
        shell.assert_not_called()

    @patch("compare.shell")
    def test_monitor(self, shell):
        state = "level: 73\n  temperature: 351\n  status: 2\nThermal Status: 0\nsaver: 0\nperiod: 11111111"
        shell.return_value = state
        self.assertEqual(
            conditions(11111111),
            {"thermal_status": 0, "battery_pct": 73, "battery_deci_c": 351, "battery_status": 2},
        )
        for before, after in (("saver: 0", "saver: 1"), ("Status: 0", "Status: 3"), ("11111111", "16666666")):
            shell.return_value = state.replace(before, after)
            with self.assertRaises(RuntimeError):
                conditions(11111111)

    @patch("device.shell")
    @patch.dict("os.environ", {"LUCKIN_ORDER_Y": "2213"})
    def test_pixel_tap(self, shell):
        screen = Screen([["Order", 571, 2229, 709, 2388]], top_inset=136)
        self.assertEqual(screen.portrait_hitbox("Order"), (571, 2093, 709, 2252))
        self.assertEqual(screen.find("Order"), [571, 2229, 709, 2388])
        screen.tap("Order")
        shell.assert_called_once_with("input tap 640 2172")
        self.assertEqual(tap_point((1080, 2340)), (640, 2213))

    def test_refresh_period_tolerance(self):
        check_period(16666666, 16666665, 16666666)
        check_period(16666666, 16665666, 16667666)
        for low, high in [(None, None), (8333333, 16666666), (16666666, 33333333), (16666666, 16667667)]:
            with self.subTest(low=low, high=high), self.assertRaises(ValueError):
                check_period(16666666, low, high)

    def test_account_uses_the_rotated_display(self):
        size = (1080, 2400)
        self.assertEqual(swipe("account", size), "input swipe 600 640 600 250 850")
        self.assertEqual(swipe("account", (720, 1600), True), "input swipe 400 167 400 427 850")
        validate_motion("account", 600, 216, True, 1080)
        validate_motion("account", 600, 597, False, 1080)
        with self.assertRaises(ValueError):
            validate_motion("account", 600, 591, True, 1080)

    def test_memory_summary(self):
        sample = """
         .so mmap    240   4    5
        .ttf mmap     37   0   17
       Other mmap     34   2   29
          Unknown     72   69    4
              App Summary
           Java Heap:      800   2048
         Native Heap:      531   1144
                Code:       26    142
               Stack:       11     12
            Graphics:        0      0
       Private Other:      152
              System:      300
           TOTAL PSS:     1820            TOTAL RSS:    9999
        """
        fields = parse_memory(sample)
        self.assertEqual(fields["pss_kib"], 1820)
        self.assertEqual(fields["rss_kib"], 9999)
        self.assertEqual(fields["code_so_kib"], 9)
        self.assertEqual(fields["code_ttf_kib"], 17)
        self.assertEqual(fields["other_mmap_pss_kib"], 34)
        self.assertEqual(fields["unknown_pss_kib"], 72)
        self.assertEqual(fields["private_other_kib"], 152)
        with self.assertRaises(ValueError):
            parse_memory(sample.replace("1820", "1819"))
        self.assertEqual(parse_memory(sample.replace("ttf mmap", "extra mmap"))["code_remaining_kib"], 17)
        with self.assertRaises(ValueError):
            parse_memory(sample.replace("0   17", "0   30"))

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
    def test_queue_time_only_between_adjacent_moves(self):
        # DOWN, three MOVEs, UP. Exclude both edge intervals.
        times = [10, 20, 30, 50, 80]
        changes = [
            SimpleNamespace(ts=(t + delta) * NS, value=value)
            for t in times
            for delta, value in ((1, 1), (8, 0))
        ]
        windows = [(10 * NS, 80 * NS)]
        moves = [t * NS for t in times[1:-1]]
        (entry,) = intervals(windows, moves, changes)
        gesture = {"gesture": "1", "moves": "3", "median_move_ms": "15.0"}
        check_entry(entry, gesture)
        self.assertEqual(entry["mean_wait_ms"], 7)
        self.assertEqual(entry["mean_before_ms"], 1)
        self.assertEqual(entry["mean_after_ms"], 7)
        for bad in ({"moves": 2}, {"p95_wait_ms": 6}, {"mean_after_ms": 0}):
            with self.assertRaises(ValueError):
                check_entry({**entry, **bad}, gesture)
        for counters in (changes[:-1], changes[::-1]):
            with self.assertRaises(ValueError):
                list(intervals(windows, moves, counters))
        changes[3].ts = 31 * NS
        with self.assertRaises(ValueError):
            list(intervals(windows, moves, changes))

    def test_display_cadence_between_mode_changes(self):
        period = 11111111
        stamps = [i * (period + 24000) for i in range(25)]
        check_cadence(period, stamps + [t + 3_000_000_000 for t in stamps])
        for bad in ([], stamps[:9], [int(i * 1.5 * period) for i in range(20)]):
            with self.assertRaises(ValueError):
                check_cadence(period, bad)
        with self.assertRaises(ValueError):
            check_cadence(period, stamps + [stamps[-1] + i * 16666666 for i in range(1, 16)])

    def test_android_14_dispatch(self):
        times = [t * NS for t in (1, 12, 401, 800, 852, 2250, 2288, 2700, 3010, 3100)]
        windows, moves = dispatch_windows(times, 2)
        self.assertEqual(windows, [(times[0], times[4]), (times[5], times[-1])])
        self.assertEqual(moves, times[1:4] + times[6:-1])
        self.assertEqual(dispatch_windows(times[:2], 1), ([(times[0], times[1])], []))
        for events in ([], times[:5], times[:6], times + [times[-1]], times + [5000 * NS]):
            with self.assertRaises(ValueError):
                dispatch_windows(events, 2)
        for sent in (0, 2):
            rows = [SimpleNamespace(ts=t, sent=sent) for t in times]
            tp = SimpleNamespace(query=lambda q, rows=rows: [] if "publishMotionEvent" in q else rows)
            with self.assertRaises(ValueError):
                input_windows(tp, "pkg", 2)

    def test_android_14_touch_state_cross_check(self):
        def dispatch(state):
            events = [SimpleNamespace(ts=t * NS, sent=1) for t in (10, 15)]
            states = [SimpleNamespace(ts=t * NS, value=v) for t, v in state]
            results = iter([[], events, states])
            return input_windows(SimpleNamespace(query=lambda _: next(results)), "app", 1)

        self.assertEqual(dispatch([(12, 1), (215, 0)]), ([(10 * NS, 15 * NS)], []))
        for bad in ([], [(120, 1), (215, 0)], [(12, 1), (14, 0)], [(11, 0), (215, 1)]):
            with self.assertRaises(ValueError):
                dispatch(bad)

    @patch("frames.cpu", return_value={"render": 2 * NS})
    def test_skiko_sections_belong_to_first_render_worker(self, cpu):
        first = frame(1, 60, "GL", utid=20)
        launch = SimpleNamespace(ts=100)
        events = [
            SimpleNamespace(
                name="Skiko:" + label,
                ts=i * 10 * NS,
                dur=3 * NS,
                utid=10 if label == "record" else 20,
                main=label == "record",
            )
            for i, label in enumerate(["initEGL", "attachEGL", "record", "replay", "submit"], 1)
        ]
        events.extend(
            SimpleNamespace(name="Skiko:submit", ts=i * 15 * NS, dur=NS, utid=20, main=False)
            for i in range(5, 15)
        )
        tp = SimpleNamespace(query=lambda query: events)
        result = skiko_stages(tp, "sample", launch, first)
        self.assertEqual(result["submit_ms"], 3)
        self.assertEqual(result["submit_cpu_ms"], 2)
        self.assertEqual(result["next_10_submit_median_ms"], 1)
        self.assertEqual(cpu.call_args.args[3], [(50 * NS, 53 * NS)])
        events[3].utid = 17
        with self.assertRaises(ValueError):
            skiko_stages(tp, "sample", launch, first)

    def test_launch_stage_sums(self):
        common = {"case": "warm", "round": "1", "position": "1", "app": "native", "trace_sha256": "abc"}
        row = dict(**common, first_present_ms="126.5", cpu_to_present_ms="115.125")
        stages = dict(
            **common,
            before_start_ms=28,
            destroy_within_before_start_ms=20,
            perform_destroy_ms=17,
            destroy_main_cpu_ms=12,
            start_through_resume_ms=6,
            resume_to_submit_ms=86,
            submit_to_present_ms=6.5,
            main_cpu_ms=47,
            render_cpu_ms=67,
            other_cpu_ms=1.125,
        )
        check_stages([row], [stages])
        for change in (
            {"render_cpu_ms": 30},
            {"destroy_within_before_start_ms": 29},
            {"perform_destroy_ms": 21},
            {"destroy_main_cpu_ms": 25},
            {"resume_to_submit_ms": 80},
            {"trace_sha256": "other"},
        ):
            with self.assertRaises(ValueError):
                check_stages([row], [{**stages, **change}])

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
        result = quiet_response("jvm", [frame(1, 125)], 100 * NS)
        self.assertEqual(result["response_ms"], 25)
        self.assertEqual(result["submit_ms"], 19)
        for group in [[frame(0, 99), frame(1, 125)], [frame(1, 102)]]:
            with self.assertRaises(ValueError):
                quiet_response("jvm", group, 100 * NS)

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

    def test_pair_by_round_with_shuffled_positions(self):
        rows = [
            {
                "case": "tap",
                "round": i,
                "app": app,
                "response_ms": value,
                "submit_ms": 1,
                "queue_to_display_ms": value - 1,
            }
            for i, app, value in (
                (1, "jvm", 11),
                (1, "native", 9),
                (3, "native", 18),
                (3, "jvm", 22),
                (2, "native", 40),
                (2, "jvm", 6),
            )
        ]
        comparisons = list(paired({"cases": ["tap"], "rounds": 3}, rows, "native", "jvm"))
        # Deltas of -2, 34 and -4 have median -2. The difference of medians would be +7.
        self.assertEqual(comparisons[-1], ("tap", "response_ms", -3, -2, 16, 2))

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
