"""Small process-local caches for verified answers and versioned case context."""
from collections import OrderedDict
from threading import Lock
from time import monotonic, perf_counter


def ms(start):
    return round((perf_counter() - start) * 1000, 2)


class AnswerCache:
    def __init__(self, max_entries, ttl_seconds):
        self.entries = OrderedDict()
        self.lock = Lock()
        self.limit = max_entries
        self.ttl = ttl_seconds

    def get(self, key):
        with self.lock:
            entry = self.entries.get(key)
            if entry is not None:
                expires, value = entry
                if expires > monotonic():
                    self.entries.move_to_end(key)
                    return value
                del self.entries[key]
        return None

    def put(self, key, value):
        with self.lock:
            self.entries[key] = (monotonic() + self.ttl, value)
            self.entries.move_to_end(key)
            if len(self.entries) > self.limit:
                self.entries.popitem(last=False)


CONTEXT_CACHE = AnswerCache(64, 300)
RESPONSE_CACHE = AnswerCache(128, 300)
