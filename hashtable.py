"""Hash table with separate chaining, written from scratch.

Python's built-in ``hash()`` for strings changes on every run, which would make the
bucket view different each time you open it.  This table uses a fixed polynomial hash
(djb2), so the same key always lands in the same bucket.
"""

from __future__ import annotations


def hash_string(key: str) -> int:
    h = 5381
    for ch in key:
        h = (h * 33 + ord(ch)) & 0xFFFFFFFF
    return h


class HashTable:
    MAX_LOAD = 0.75

    def __init__(self, capacity: int = 8):
        self._buckets: list[list[list]] = [[] for _ in range(max(2, capacity))]
        self._size = 0
        self.resizes = 0
        self.collisions = 0          # inserts into a bucket that already held a key

    # ---- core operations (average O(1))
    def _index(self, key: str) -> int:
        return hash_string(key) % len(self._buckets)

    def put(self, key: str, value) -> bool:
        """Insert or replace. Returns True when the key is new."""
        if not isinstance(key, str):
            raise TypeError("keys must be strings")
        chain = self._buckets[self._index(key)]
        for entry in chain:
            if entry[0] == key:
                entry[1] = value
                return False
        if chain:
            self.collisions += 1
        chain.append([key, value])
        self._size += 1
        if self._size / len(self._buckets) > self.MAX_LOAD:
            self._grow()
        return True

    def get(self, key: str, default=None):
        for k, v in self._buckets[self._index(key)]:
            if k == key:
                return v
        return default

    def delete(self, key: str) -> bool:
        chain = self._buckets[self._index(key)]
        for i, entry in enumerate(chain):
            if entry[0] == key:
                del chain[i]
                self._size -= 1
                return True
        return False

    def __contains__(self, key):
        return self.probe(key)["found"]

    def __len__(self):
        return self._size

    # ---- iteration (insertion order inside a bucket, bucket order overall)
    def items(self):
        for chain in self._buckets:
            for k, v in chain:
                yield k, v

    def keys(self):
        return [k for k, _ in self.items()]

    def values(self):
        return [v for _, v in self.items()]

    # ---- growth
    def _grow(self):
        old = self._buckets
        self._buckets = [[] for _ in range(len(old) * 2)]
        self.resizes += 1
        for chain in old:                      # rehash: every key may move
            for k, v in chain:
                self._buckets[self._index(k)].append([k, v])

    # ---- teaching helpers
    def probe(self, key: str) -> dict:
        """Look a key up and report exactly what was touched."""
        idx = self._index(key)
        chain = self._buckets[idx]
        compares = 0
        found = False
        for k, _ in chain:
            compares += 1
            if k == key:
                found = True
                break
        return {"key": key, "hash": hash_string(key), "bucket": idx, "buckets": len(self._buckets),
                "chain": [k for k, _ in chain], "compares": compares, "found": found}

    def snapshot(self) -> list[dict]:
        return [{"index": i, "keys": [k for k, _ in chain]} for i, chain in enumerate(self._buckets)]

    def stats(self) -> dict:
        lengths = [len(c) for c in self._buckets]
        return {"size": self._size, "buckets": len(self._buckets),
                "load_factor": round(self._size / len(self._buckets), 3),
                "max_load": self.MAX_LOAD,
                "longest_chain": max(lengths), "empty_buckets": lengths.count(0),
                "collisions": self.collisions, "resizes": self.resizes}
