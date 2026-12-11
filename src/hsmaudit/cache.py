"""Bounded store for assembled result lists.

The store is keyed by an opaque key the caller builds.  Eviction is a
deterministic least recently used policy, so the same sequence of conditions
produces the same resident set on every run; nothing here touches a random
source.  Capacity zero means nothing is ever retained.

Callers own the lists they receive: a stored list is copied on the way out and
on the way in, so mutating a returned answer can never poison a later answer.
"""

from __future__ import annotations

from collections import OrderedDict


class Cache:
    """A small key/value store with bounded resident count."""

    def __init__(self, capacity=8):
        capacity = int(capacity)
        self.capacity = capacity if capacity >= 0 else 0
        self._data = OrderedDict()
        self.hits = 0
        self.misses = 0

    def get(self, key):
        if self.capacity and key in self._data:
            self.hits += 1
            value = self._data.pop(key)
            self._data[key] = value
            return [dict(hit) for hit in value]
        self.misses += 1
        return None

    def put(self, key, value):
        if self.capacity <= 0:
            return
        stored = [dict(hit) for hit in value]
        if key in self._data:
            self._data.pop(key)
        self._data[key] = stored
        while len(self._data) > self.capacity:
            self._data.popitem(last=False)

    def stats(self):
        return {
            "hits": self.hits,
            "misses": self.misses,
            "size": len(self._data),
        }

    def keys(self):
        return sorted(repr(key) for key in self._data)
