"""Shared mkdir lock for runtime tests.

Only the top-level test runner may set ``SIH_TEST_RUNNER_HOLDS_LOCK=1``.  That
mode is a pass-through for suites the runner already serialized; individual
tests must not set it to bypass mutual exclusion.
"""
from __future__ import annotations

import os
import time
from contextlib import contextmanager


LOCK_PATH = "/Users/moc/workspaces/SiAgent/experiments/rigs/redesign-2026-12-05/fix-tmp/teamb-test.lock"
LOCK_WAIT_SECONDS = 180
_RUNNER_HOLDS_LOCK_ENV = "SIH_TEST_RUNNER_HOLDS_LOCK"


@contextmanager
def shared_test_lock():
    """Hold the unique test lock, or pass through when the runner owns it."""

    if os.environ.get(_RUNNER_HOLDS_LOCK_ENV) == "1":
        yield
        return

    lock_path = LOCK_PATH
    os.makedirs(os.path.dirname(lock_path), exist_ok=True)
    deadline = time.monotonic() + LOCK_WAIT_SECONDS
    while True:
        try:
            os.mkdir(lock_path)
            break
        except FileExistsError:
            if time.monotonic() >= deadline:
                raise TimeoutError(
                    f"shared test lock was not acquired within "
                    f"{LOCK_WAIT_SECONDS}s: {lock_path}"
                )
            time.sleep(0.2)
    try:
        yield
    finally:
        os.rmdir(lock_path)


__all__ = ["LOCK_PATH", "LOCK_WAIT_SECONDS", "shared_test_lock"]
