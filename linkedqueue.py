"""FIFO queue on a singly linked list: enqueue at the tail, dequeue at the head, both O(1)."""

from __future__ import annotations


class _Node:
    __slots__ = ("value", "next")

    def __init__(self, value):
        self.value, self.next = value, None


class LinkedQueue:
    def __init__(self, items=()):
        self._head = self._tail = None
        self._n = 0
        for it in items:
            self.enqueue(it)

    def enqueue(self, value):
        node = _Node(value)
        if self._tail is None:
            self._head = self._tail = node
        else:
            self._tail.next = node
            self._tail = node
        self._n += 1

    def dequeue(self):
        if self._head is None:
            raise IndexError("dequeue from an empty queue")
        node = self._head
        self._head = node.next
        if self._head is None:
            self._tail = None
        self._n -= 1
        return node.value

    def peek(self):
        if self._head is None:
            raise IndexError("peek at an empty queue")
        return self._head.value

    def __len__(self):
        return self._n

    def __bool__(self):
        return self._n > 0

    def __iter__(self):
        node = self._head
        while node:
            yield node.value
            node = node.next

    def to_list(self):
        return list(self)
