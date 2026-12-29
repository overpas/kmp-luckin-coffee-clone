"""Record Perfetto data on the device, keeping only the pulled file."""

import os
import time
from contextlib import contextmanager

from device import adb, shell

CONFIG = b"""
buffers: { size_kb: 49152 fill_policy: RING_BUFFER }
data_sources: { config { name: "android.surfaceflinger.frametimeline" } }
data_sources: { config { name: "linux.process_stats" process_stats_config {
  scan_all_processes_on_start: true
} } }
data_sources: { config { name: "linux.ftrace" ftrace_config {
  atrace_categories: "am"
  atrace_categories: "wm"
  atrace_categories: "gfx"
  atrace_categories: "input"
  ftrace_events: "sched/sched_switch"
  ftrace_events: "sched/sched_process_exit"
  ftrace_events: "task/task_newtask"
  ftrace_events: "task/task_rename"
} } }
duration_ms: 30000
"""


@contextmanager
def record(file, trace_app=None):
    remote = f"/data/misc/perfetto-traces/luckin-{os.getpid()}.pftrace"
    config = CONFIG
    if trace_app:
        marker = b'atrace_categories: "am"'
        config = config.replace(marker, f'atrace_apps: "{trace_app}"\n  '.encode() + marker)
    pid = int(adb("shell", "perfetto", "--background-wait", "--txt", "-c", "-", "-o", remote, data=config))
    try:
        try:
            time.sleep(0.4)
            yield
            time.sleep(0.5)
        finally:
            shell(f"kill -TERM {pid} && while [ -d /proc/{pid} ]; do sleep 0.1; done")
        adb("pull", remote, str(file))
    finally:
        shell(f"rm -f {remote}")
