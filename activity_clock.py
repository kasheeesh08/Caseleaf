"""Wall time for durable activity, with a scoped clock for synthetic seeds."""

import time
from contextlib import contextmanager
from contextvars import ContextVar


_clock = ContextVar("activity_clock", default=time.time)


def activity_time():
    return _clock.get()()


@contextmanager
def activity_clock(clock):
    token = _clock.set(clock)
    try:
        yield
    finally:
        _clock.reset(token)
