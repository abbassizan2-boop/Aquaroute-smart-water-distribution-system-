"""Weighted undirected graph (the pipe network) and the algorithms that run on it.

Every algorithm can record a ``trace``: a list of small dicts the browser replays as an
animation.  Closed pipes are skipped by all of them, so closing a pipe changes routes
and can cut areas off the network.
"""

from __future__ import annotations

from .heap import Heap
from .linkedqueue import LinkedQueue

INF = float("inf")


class Graph:
    def __init__(self):
        self.nodes: dict[str, dict] = {}
        self.edges: dict[str, dict] = {}
        self.adj: dict[str, list[str]] = {}          # node id -> edge ids

    # ---- building
    def add_node(self, nid, **attrs):
        self.nodes[nid] = {"id": nid, **attrs}
        self.adj.setdefault(nid, [])

    def add_edge(self, eid, a, b, km, closed=False):
        if a not in self.nodes or b not in self.nodes:
            raise KeyError(f"pipe {eid} joins unknown nodes {a}, {b}")
        if km <= 0:
            raise ValueError("pipe length must be positive")
        self.edges[eid] = {"id": eid, "a": a, "b": b, "km": float(km), "closed": bool(closed)}
        self.adj[a].append(eid)
        self.adj[b].append(eid)

    def other(self, eid, node):
        e = self.edges[eid]
        return e["b"] if e["a"] == node else e["a"]

    def open_edges(self, node):
        for eid in self.adj[node]:
            if not self.edges[eid]["closed"]:
                yield eid

    # ---- Dijkstra with a binary heap: O((V + E) log V)
    def dijkstra(self, src, accept=None, trace=None):
        """Shortest distances from ``src``.

        If ``accept(node)`` is given, stop as soon as an accepted node is settled (the
        nearest one).  Returns ``(dist, prev_edge, found_node_or_None)``.
        """
        dist = {src: 0.0}
        prev: dict[str, str] = {}
        settled: set[str] = set()
        heap = Heap(lambda x, y: (x[0], x[1]) < (y[0], y[1]))
        tick = 0
        heap.push((0.0, tick, src))

        def view():
            live = sorted((d, n) for d, _, n in heap.a if n not in settled and d <= dist.get(n, INF))
            return [[n, round(d, 2)] for d, n in live[:10]]

        if trace is not None:
            trace.append({"op": "init", "node": src, "heap": view()})
        found = None
        while len(heap):
            d, _, u = heap.pop()
            if u in settled or d > dist.get(u, INF):
                continue                                   # stale entry (lazy deletion)
            settled.add(u)
            if trace is not None:
                trace.append({"op": "settle", "node": u, "dist": round(d, 2), "heap": view()})
            if accept is not None and accept(u):
                found = u
                break
            for eid in self.open_edges(u):
                v = self.other(eid, u)
                if v in settled:
                    continue
                nd = d + self.edges[eid]["km"]
                old = dist.get(v)
                better = old is None or nd < old - 1e-12
                if better:
                    dist[v] = nd
                    prev[v] = eid
                    tick += 1
                    heap.push((nd, tick, v))
                if trace is not None:
                    trace.append({"op": "relax", "edge": eid, "from": u, "to": v,
                                  "old": None if old is None else round(old, 2),
                                  "new": round(nd, 2), "improved": better, "heap": view()})
        return dist, prev, found

    def path_to(self, src, dst, prev):
        """Walk ``prev`` back from dst: returns (nodes, edge ids)."""
        nodes, edges = [dst], []
        while nodes[-1] != src:
            eid = prev[nodes[-1]]
            edges.append(eid)
            nodes.append(self.other(eid, nodes[-1]))
        nodes.reverse()
        edges.reverse()
        return nodes, edges

    def shortest_path(self, src, dst, trace=None):
        dist, prev, _ = self.dijkstra(src, accept=lambda n: n == dst, trace=trace)
        if dst not in dist or (dst != src and dst not in prev):
            return None
        nodes, edges = self.path_to(src, dst, prev)
        result = {"nodes": nodes, "edges": edges, "km": round(dist[dst], 2)}
        if trace is not None:
            trace.append({"op": "done", **result})
        return result

    def nearest(self, src, accept, trace=None):
        """Nearest node (by pipe length) for which accept(node) is true."""
        dist, prev, found = self.dijkstra(src, accept=accept, trace=trace)
        if found is None:
            return None
        nodes, edges = self.path_to(src, found, prev)
        result = {"target": found, "nodes": nodes, "edges": edges, "km": round(dist[found], 2)}
        if trace is not None:
            trace.append({"op": "done", **result})
        return result

    # ---- Breadth-first search with the linked queue: fewest pipe segments, O(V + E)
    def bfs(self, sources, trace=None):
        sources = [sources] if isinstance(sources, str) else list(sources)
        hops = {s: 0 for s in sources}
        via: dict[str, str] = {}
        q = LinkedQueue(sources)
        if trace is not None:
            trace.append({"op": "init", "nodes": sources, "queue": q.to_list()})
        while q:
            u = q.dequeue()
            if trace is not None:
                trace.append({"op": "dequeue", "node": u, "hops": hops[u], "queue": q.to_list()})
            for eid in self.open_edges(u):
                v = self.other(eid, u)
                if v not in hops:
                    hops[v] = hops[u] + 1
                    via[v] = eid
                    q.enqueue(v)
                    if trace is not None:
                        trace.append({"op": "visit", "edge": eid, "from": u, "to": v,
                                      "hops": hops[v], "queue": q.to_list()})
        return hops, via

    def reachable_from(self, sources):
        hops, _ = self.bfs(sources)
        return set(hops)

    # ---- Prim's minimum spanning tree with the heap: the cheapest pipe backbone
    def prim(self, start, trace=None):
        if start not in self.nodes:
            raise KeyError(start)
        in_tree = {start}
        chosen: list[str] = []
        total = 0.0
        heap = Heap(lambda x, y: (x[0], x[1]) < (y[0], y[1]))
        tick = 0
        for eid in self.open_edges(start):
            tick += 1
            heap.push((self.edges[eid]["km"], tick, eid, start))
        if trace is not None:
            trace.append({"op": "init", "node": start})
        while len(heap):
            km, _, eid, frm = heap.pop()
            v = self.other(eid, frm)
            if v in in_tree:
                if trace is not None:
                    trace.append({"op": "skip", "edge": eid, "km": km})
                continue
            in_tree.add(v)
            chosen.append(eid)
            total += km
            if trace is not None:
                trace.append({"op": "take", "edge": eid, "to": v, "km": km, "total": round(total, 2)})
            for e2 in self.open_edges(v):
                if self.other(e2, v) not in in_tree:
                    tick += 1
                    heap.push((self.edges[e2]["km"], tick, e2, v))
        return {"edges": chosen, "km": round(total, 2), "nodes": sorted(in_tree),
                "spans_all": len(in_tree) == len(self.nodes)}

    # ---- A tanker tour: visit every stop, always driving to the nearest unvisited one
    def tour(self, start, stops):
        """Greedy nearest-neighbour tour using shortest pipe-network distances.

        Returns the visiting order, each leg's path, the total, and the total if the stops
        had been visited in the order given, so the saving is visible.
        """
        def leg(a, b):
            return self.shortest_path(a, b)

        remaining = list(dict.fromkeys(stops))
        here, legs, order, total = start, [], [], 0.0
        unreachable = []
        while remaining:
            dist, prev, _ = self.dijkstra(here)
            reachable = [s for s in remaining if s in dist]
            unreachable += [s for s in remaining if s not in dist]
            if not reachable:
                break
            nxt = min(reachable, key=lambda s: (dist[s], s))
            nodes, edges = self.path_to(here, nxt, prev)
            legs.append({"from": here, "to": nxt, "km": round(dist[nxt], 2), "nodes": nodes, "edges": edges})
            total += dist[nxt]
            order.append(nxt)
            remaining = [s for s in reachable if s != nxt]
            here = nxt
        given, here = 0.0, start
        for s in dict.fromkeys(stops):
            if s in unreachable:
                continue
            p = leg(here, s)
            if p is None:
                continue
            given += p["km"]
            here = s
        return {"start": start, "order": order, "legs": legs, "km": round(total, 2),
                "km_as_listed": round(given, 2), "unreachable": sorted(set(unreachable))}
