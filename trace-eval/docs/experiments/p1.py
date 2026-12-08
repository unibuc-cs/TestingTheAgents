"""Standalone elevator-stop counting exercise kept as a scratch experiment.

Read floor and trip data from stdin and print the number of stops. A local test.in file enables
file input and diagnostic memory logging; this script is separate from TRACE-Eval."""

import logging
import os.path
import sys

# Keep local diagnostics on stderr, separate from the answer.

IS_DEBUG_MODE = os.path.exists("test.in")
log_level = logging.INFO if IS_DEBUG_MODE else logging.CRITICAL
logging.basicConfig(stream=sys.stderr, level=log_level)
logger = logging.getLogger(__name__)


def log_memory(stage: str) -> None:
    if not IS_DEBUG_MODE:
        return

    import psutil

    memory = psutil.Process().memory_info()
    logger.info(
        "[memory] %s: RSS=%.2f MiB, peak RSS=%.2f MiB",
        stage,
        memory.rss / (1024 * 1024),
        memory.peak_wset / (1024 * 1024),
    )


def __main__():
    logger.log(logging.INFO, "Starting elevator simulation")
    log_memory("before reading input")

    if IS_DEBUG_MODE:
        sys.stdin = open("test.in", encoding="utf-8")

    data = list(map(int, sys.stdin.read().split()))
    log_memory("after reading all integers")
    data_iter = iter(data)

    n = next(data_iter)
    m = next(data_iter)

    s_i = [next(data_iter) for _ in range(m)]
    t_i = [next(data_iter) for _ in range(m)]

    del data_iter, data  # free memory
    log_memory("after building the floor lists")

    # Create two byte arrays to hold the events for going up and going down.
    up_events: bytearray = bytearray(n)
    down_events: bytearray = bytearray(n)

    for i in range(m):
        if s_i[i] < t_i[i]:
            up_events[s_i[i]] = 1
            up_events[t_i[i]] = 1
        elif s_i[i] > t_i[i]:  # otherwise, ignore.
            down_events[s_i[i]] = 1
            down_events[t_i[i]] = 1

    del s_i, t_i  # free memory
    log_memory("after building the event queues")

    # Count each floor once per travel direction.
    num_stops = sum(up_events) + sum(down_events)

    # At the top floor, dropping off and picking up share one stop.
    if up_events[n - 1] and down_events[n - 1]:
        num_stops -= 1

    log_memory("after simulation")

    logger.log(logging.INFO, f"Total number of stops: {num_stops}")
    print(num_stops)


__main__()
