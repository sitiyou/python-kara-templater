"""Fork only in a single-threaded song compiler, where children can inherit template data."""

import os
import sys


def compiler_workers(limit: int) -> int:
    if limit < 2 or sys.platform != "linux":
        return 1
    try:
        if len(os.listdir("/proc/self/task")) != 1:
            return 1
        count = min(16, limit, len(os.sched_getaffinity(0)))
    except OSError:
        return 1
    if count > 1:
        import multiprocessing

        if not multiprocessing.current_process().daemon:
            return count
    return 1
