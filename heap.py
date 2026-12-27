"""Binary heap and the priority queue built on it, written from scratch.

The heap is an array where the children of index ``i`` are ``2i+1`` and ``2i+2``.
``before(a, b)`` says which of two items belongs nearer the root, so one class
serves as a min-heap (Dijkstra, Prim) and, with a different rule, a max-priority queue.
"""

from __future__ import annotations

from .hashtable import HashTable


class Heap:
    def __init__(self, before, key_of=None):
        self.a: list = []
        self.before = before
        self.key_of = key_of                  # optional: lets us find an item in O(1)
        self._pos = HashTable() if key_of else None
        self.swaps = 0
        self.comparisons = 0

    def __len__(self):
        return len(self.a)

    def peek(self):
        if not self.a:
            raise IndexError("peek from an empty heap")
        return self.a[0]

    def _set(self, i, item):
        self.a[i] = item
        if self._pos is not None:
            self._pos.put(self.key_of(item), i)

    def _swap(self, i, j):
        self.swaps += 1
        x, y = self.a[i], self.a[j]
        self._set(i, y)
        self._set(j, x)

    def _less(self, i, j):
        self.comparisons += 1
        return self.before(self.a[i], self.a[j])

    def _up(self, i):
        while i > 0:
            parent = (i - 1) // 2
            if not self._less(i, parent):
                break
            self._swap(i, parent)
            i = parent

    def _down(self, i):
        n = len(self.a)
        while True:
            best = i
            for c in (2 * i + 1, 2 * i + 2):
                if c < n and self._less(c, best):
                    best = c
            if best == i:
                return
            self._swap(i, best)
            i = best

    def push(self, item):                                    # O(log n)
        self.a.append(item)
        if self._pos is not None:
            self._pos.put(self.key_of(item), len(self.a) - 1)
        self._up(len(self.a) - 1)

    def pop(self):                                           # O(log n)
        if not self.a:
            raise IndexError("pop from an empty heap")
        top = self.a[0]
        last = self.a.pop()
        if self._pos is not None:
            self._pos.delete(self.key_of(top))
        if self.a:
            self._set(0, last)
            self._down(0)
        return top

    def remove(self, key):                                   # O(log n), needs key_of
        i = self._pos.get(key)
        if i is None:
            return None
        item = self.a[i]
        last = self.a.pop()
        self._pos.delete(key)
        if i < len(self.a):
            self._set(i, last)
            self._up(i)
            self._down(self._pos.get(self.key_of(last)))
        return item

    def update(self, item):                                  # O(log n): change priority in place
        i = self._pos.get(self.key_of(item))
        if i is None:
            self.push(item)
            return
        self._set(i, item)
        self._up(i)
        self._down(self._pos.get(self.key_of(item)))

    def rebuild(self, items):                                # O(n) build-heap (Floyd)
        self.a = list(items)
        if self._pos is not None:
            self._pos = HashTable()
            for i, it in enumerate(self.a):
                self._pos.put(self.key_of(it), i)
        for i in range(len(self.a) // 2 - 1, -1, -1):
            self._down(i)

    def __contains__(self, key):
        return self._pos is not None and self._pos.get(key) is not None

    def is_valid(self) -> bool:
        return all(not self.before(self.a[c], self.a[(c - 1) // 2])
                   for c in range(1, len(self.a)))


class PriorityQueue:
    """Highest priority first; equal priorities leave in arrival order (fair)."""

    def __init__(self):
        self._seq = 0
        self._heap = Heap(lambda x, y: (-x[0], x[1]) < (-y[0], y[1]), key_of=lambda e: e[2])

    def __len__(self):
        return len(self._heap)

    def push(self, key: str, priority: float):
        self._seq += 1
        self._heap.push((priority, self._seq, key))

    def peek(self):
        p, _, k = self._heap.peek()
        return k, p

    def pop(self):
        p, _, k = self._heap.pop()
        return k, p

    def remove(self, key):
        return self._heap.remove(key) is not None

    def reprioritise(self, scores: dict[str, float]):
        """Apply new priorities to everything and rebuild the heap in O(n)."""
        items = [(scores.get(k, p), s, k) for p, s, k in self._heap.a]
        self._heap.rebuild(items)

    def __contains__(self, key):
        return key in self._heap

    def array(self):
        """Heap array order, for drawing the tree: [(key, priority), ...]."""
        return [(k, p) for p, _, k in self._heap.a]

    def ordered(self):
        """Keys in the order they would leave, without disturbing the queue."""
        return [(k, p) for p, _, k in sorted(self._heap.a, key=lambda e: (-e[0], e[1]))]

    @property
    def heap(self):
        return self._heap
