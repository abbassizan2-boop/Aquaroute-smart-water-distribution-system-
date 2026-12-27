"""AquaRoute: requests, availability, priorities and dispatch, built on the data structures.

    Hash table    areas and requests are looked up by id, in O(1) on average
    Queue         intake (requests in arrival order) and the tanker fleet (round robin)
    Priority queue  pending requests, most urgent first
    Graph         the pipe network: nearest water source, tanker routes, cut-off areas
"""

from __future__ import annotations

from .graph import Graph
from .hashtable import HashTable
from .heap import PriorityQueue
from .linkedqueue import LinkedQueue
from .scoring import LABELS, WEIGHTS, score_request

LPCD = 90                    # litres per person per day
MAX_TRIPS = 3                # trips one tanker can make per day
MAX_OPEN = 300               # requests waiting at once
MAX_LITRES = 200_000
MIN_LITRES = 500
REASONS = ("shortage", "leak", "medical", "event")
LOG_MAX = 150
DAYS_KEPT = 3                # finished requests are kept this many days, then dropped


class AquaError(ValueError):
    """A problem the user can fix; the message is shown as is."""


class AquaSystem:
    def __init__(self, state: dict):
        s = state
        self.day = int(s["day"])
        self.next_request = int(s["next_request"])
        self.graph = Graph()
        for n in s["nodes"]:
            self.graph.add_node(n["id"], kind=n["kind"], name=n["name"], x=n["x"], y=n["y"])
        for p in s["pipes"]:
            self.graph.add_edge(p["id"], p["a"], p["b"], p["km"], p.get("closed", False))
        self.areas = HashTable()
        for a in s["areas"]:
            self.areas.put(a["id"], dict(a))
        self.sources = HashTable()
        for src in s["sources"]:
            self.sources.put(src["id"], dict(src))
        self.tankers = HashTable()
        for t in s["tankers"]:
            self.tankers.put(t["id"], dict(t))
        self.fleet = LinkedQueue(s["fleet"])
        self.requests = HashTable()
        for r in s["requests"]:
            self.requests.put(r["id"], dict(r))
        self.intake = LinkedQueue(s["intake"])
        self.pq = PriorityQueue()
        for rid in sorted(s["pq"], key=lambda i: self.requests.get(i)["seq"]):
            self.pq.push(rid, self.requests.get(rid)["score"])
        self.log = list(s.get("log", []))
        self._reach_cache = None

    # ------------------------------------------------------------ persistence
    def to_state(self) -> dict:
        g = self.graph
        return {
            "day": self.day, "next_request": self.next_request,
            "nodes": [{k: n[k] for k in ("id", "kind", "name", "x", "y")} for n in g.nodes.values()],
            "pipes": [dict(e) for e in g.edges.values()],
            "areas": self.areas.values(), "sources": self.sources.values(), "tankers": self.tankers.values(),
            "fleet": self.fleet.to_list(),
            "requests": self.requests.values(), "intake": self.intake.to_list(),
            "pq": [k for k, _ in self.pq.array()], "log": self.log,
        }

    # ------------------------------------------------------------ availability
    def _reachable(self) -> set:
        """Nodes that still have a path to some water source (breadth-first, all sources at once)."""
        if self._reach_cache is None:
            srcs = [k for k in self.sources.keys()]
            self._reach_cache = self.graph.reachable_from(srcs)
        return self._reach_cache

    def demand(self, a) -> int:
        return a["population"] * LPCD

    def network_supply(self, a) -> float:
        if a["id"] not in self._reachable():
            return 0.0                                  # cut off: the mains deliver nothing
        return self.demand(a) * a["supply_pct"] / 100

    def deficit(self, a) -> float:
        return max(0.0, self.demand(a) - self.network_supply(a) - a["tanker_l"])

    def deficit_ratio(self, a) -> float:
        return self.deficit(a) / self.demand(a)

    def area_view(self, a) -> dict:
        d, n = self.demand(a), self.network_supply(a)
        return {"id": a["id"], "name": a["name"], "population": a["population"], "critical": a["critical"],
                "demand": d, "network": round(n), "tanker": a["tanker_l"], "deficit": round(self.deficit(a)),
                "ratio": round(self.deficit_ratio(a), 3), "days_short": a["days_short"],
                "cut_off": a["id"] not in self._reachable()}

    def availability(self) -> dict:
        areas = [self.area_view(a) for a in self.areas.values()]
        srcs = self.sources.values()
        return {
            "water_in_sources": sum(s["level"] for s in srcs), "source_capacity": sum(s["capacity"] for s in srcs),
            "demand": sum(a["demand"] for a in areas), "network": sum(a["network"] for a in areas),
            "tanker": sum(a["tanker"] for a in areas), "deficit": sum(a["deficit"] for a in areas),
            "areas_short": sum(1 for a in areas if a["deficit"] > 0), "areas_cut_off": sum(1 for a in areas if a["cut_off"]),
        }

    # ------------------------------------------------------------ requests
    def _need_area(self, area_id):
        a = self.areas.get(area_id) if isinstance(area_id, str) else None
        if a is None:
            raise AquaError("Choose an area from the list.")
        return a

    def register(self, area_id, litres, urgency, reason) -> dict:
        a = self._need_area(area_id)
        if isinstance(litres, bool) or not isinstance(litres, (int, float)) or litres != litres:
            raise AquaError("Litres needed must be a number.")
        if not MIN_LITRES <= litres <= MAX_LITRES:
            raise AquaError(f"Litres needed must be between {MIN_LITRES:,} and {MAX_LITRES:,}.")
        if isinstance(urgency, bool) or not isinstance(urgency, int) or not 1 <= urgency <= 5:
            raise AquaError("Urgency must be a whole number from 1 (low) to 5 (critical).")
        if reason not in REASONS:
            raise AquaError("Reason must be one of: " + ", ".join(REASONS) + ".")
        open_now = sum(1 for r in self.requests.values() if r["status"] in ("queued", "pending"))
        if open_now >= MAX_OPEN:
            raise AquaError(f"{MAX_OPEN} requests are already waiting. Dispatch some before adding more.")
        rid = f"R-{self.next_request:04d}"
        self.next_request += 1
        req = {"id": rid, "seq": self.next_request - 1, "area": a["id"], "litres": int(litres), "remaining": int(litres),
               "urgency": urgency, "reason": reason, "day": self.day, "status": "queued",
               "score": 0.0, "parts": {}, "delivered": 0, "trips": 0}
        self.requests.put(rid, req)
        self.intake.enqueue(rid)
        self._log("register", f"{rid}: {a['name']} asks for {int(litres):,} L (urgency {urgency}).", request=rid)
        return self.request_view(req)

    def _score(self, req):
        a = self.areas.get(req["area"])
        return score_request(deficit_ratio=self.deficit_ratio(a), urgency=req["urgency"], critical=a["critical"],
                             days_short=a["days_short"], days_waiting=self.day - req["day"], population=a["population"])

    def process_intake(self, limit=None) -> list:
        """Dequeue requests in arrival order, score each, and push it into the priority queue."""
        moved = []
        while self.intake and (limit is None or len(moved) < limit):
            rid = self.intake.dequeue()
            req = self.requests.get(rid)
            req["score"], req["parts"] = self._score(req)
            req["status"] = "pending"
            self.pq.push(rid, req["score"])
            self._log("score", f"{rid} scored {req['score']:.1f} and joined the priority queue.", request=rid)
            moved.append(self.request_view(req))
        return moved

    def cancel(self, rid):
        req = self.requests.get(rid) if isinstance(rid, str) else None
        if req is None:
            raise AquaError("No such request.")
        if req["status"] not in ("queued", "pending"):
            raise AquaError("Only waiting requests can be cancelled.")
        if req["status"] == "pending":
            self.pq.remove(rid)                                      # O(log n) thanks to the position index
        else:
            keep = [r for r in self.intake if r != rid]              # rebuild the queue without it
            self.intake = LinkedQueue(keep)
        req["status"] = "cancelled"
        self._log("cancel", f"{rid} was cancelled.", request=rid)
        return self.request_view(req)

    def request_view(self, r) -> dict:
        a = self.areas.get(r["area"])
        return {"id": r["id"], "area": r["area"], "area_name": a["name"], "litres": r["litres"], "remaining": r["remaining"],
                "urgency": r["urgency"], "reason": r["reason"], "day": r["day"], "status": r["status"],
                "score": r["score"], "parts": r["parts"], "delivered": r["delivered"], "trips": r["trips"]}

    # ------------------------------------------------------------ dispatch
    def dispatch_next(self, trace=True) -> dict:
        """Send the most urgent request a tanker: pick the tanker (queue), the nearest source with water (graph)."""
        if not len(self.pq):
            waiting = len(self.intake)
            hint = f" {waiting} {'request is' if waiting == 1 else 'requests are'} still in the intake queue: process them first." if waiting else ""
            return {"ok": False, "reason": "The priority queue is empty." + hint}
        if not self.fleet:
            return {"ok": False, "reason": "No tanker is free. All tankers have used their trips today: advance the day."}
        rid, prio = self.pq.peek()
        req = self.requests.get(rid)
        area = self.areas.get(req["area"])
        want = min(req["remaining"], max(t["capacity"] for t in self.tankers.values()))
        steps = [] if trace else None
        has = lambda n: self.graph.nodes[n]["kind"] == "source" and self.sources.get(n)["level"] >= want
        found = self.graph.nearest(area["id"], has)
        if found is None:                                            # nobody has enough: take any water at all
            found = self.graph.nearest(area["id"], lambda n: self.graph.nodes[n]["kind"] == "source"
                                       and self.sources.get(n)["level"] > 0)
        if found is None:
            reachable = self.graph.reachable_from(area["id"])
            reason = ("No water source can be reached from " + area["name"] + ": the pipes around it are closed."
                      if not any(self.graph.nodes[n]["kind"] == "source" for n in reachable)
                      else "Every reachable source is empty. Advance the day to let them refill.")
            return {"ok": False, "reason": reason, "request": rid}
        if trace:
            self.graph.nearest(area["id"], lambda n: n == found["target"], trace=steps)   # replay for the animation
        # commit: from here on the dispatch happens
        self.pq.pop()
        tanker_id = self.fleet.dequeue()
        tanker = self.tankers.get(tanker_id)
        source = self.sources.get(found["target"])
        load = int(min(req["remaining"], tanker["capacity"], source["level"]))
        source["level"] -= load
        area["tanker_l"] += load
        req["remaining"] -= load
        req["delivered"] += load
        req["trips"] += 1
        tanker["trips"] += 1
        if tanker["trips"] < MAX_TRIPS:
            self.fleet.enqueue(tanker_id)                            # back of the line: round robin
        done = req["remaining"] <= 0
        if done:
            req["status"] = "delivered"
        else:
            req["score"], req["parts"] = self._score(req)           # still short: re-rank with today's numbers
            self.pq.push(rid, req["score"])
        route = {"nodes": list(reversed(found["nodes"])), "edges": list(reversed(found["edges"])), "km": found["km"]}
        src_name = self.graph.nodes[found["target"]]["name"]
        self._log("dispatch", f"{tanker_id} took {load:,} L from {src_name} to {area['name']} ({found['km']} km) for {rid}."
                  + ("" if done else f" {req['remaining']:,} L still needed."), request=rid)
        return {"ok": True, "request": self.request_view(req), "tanker": tanker_id, "source": found["target"],
                "source_name": src_name, "litres": load, "route": route, "finished": done,
                "area": self.area_view(area), "trace": steps or []}

    def dispatch_many(self, limit=10) -> dict:
        out, why = [], ""
        for _ in range(limit):
            r = self.dispatch_next(trace=False)
            if not r["ok"]:
                why = r["reason"]
                break
            out.append(r)
        return {"dispatches": out, "stopped_because": why}

    # ------------------------------------------------------------ time
    def advance_day(self) -> dict:
        for a in self.areas.values():
            a["days_short"] = a["days_short"] + 1 if self.deficit(a) > 0 else 0
            a["tanker_l"] = 0
        for s in self.sources.values():
            s["level"] = min(s["capacity"], s["level"] + s["inflow"])
        self.day += 1
        for t in self.tankers.values():
            t["trips"] = 0
        queued = set(self.fleet)
        for t in sorted(self.tankers.keys()):
            if t not in queued:
                self.fleet.enqueue(t)
        scores = {}
        for rid, _ in self.pq.array():                               # ageing and new shortages change every score
            req = self.requests.get(rid)
            req["score"], req["parts"] = self._score(req)
            scores[rid] = req["score"]
        self.pq.reprioritise(scores)                                 # one O(n) heap rebuild
        for key in [r["id"] for r in self.requests.values()
                    if r["status"] in ("delivered", "cancelled") and self.day - r["day"] > DAYS_KEPT]:
            self.requests.delete(key)                                # forget old finished requests
        self._log("day", f"Day {self.day} begins. Sources refilled, tankers back, {len(self.pq)} requests re-scored.")
        return {"day": self.day, "rescored": len(scores)}

    def set_pipe(self, pid, closed=None) -> dict:
        e = self.graph.edges.get(pid)
        if e is None:
            raise AquaError("No such pipe.")
        e["closed"] = (not e["closed"]) if closed is None else bool(closed)
        self._reach_cache = None
        a, b = self.graph.nodes[e["a"]]["name"], self.graph.nodes[e["b"]]["name"]
        self._log("pipe", f"Pipe {a} - {b} {'closed' if e['closed'] else 'reopened'}.")
        return dict(e)

    # ------------------------------------------------------------ routes and algorithm demos
    def plan_tour(self, start, stops) -> dict:
        g = self.graph
        if start not in g.nodes or g.nodes[start]["kind"] != "source":
            raise AquaError("Start the tour at a water source.")
        if not isinstance(stops, list) or not stops:
            raise AquaError("Choose at least one area to visit.")
        if len(stops) > 12 or any(not isinstance(s, str) or s not in g.nodes for s in stops):
            raise AquaError("Choose up to 12 areas from the list.")
        return g.tour(start, stops)

    def algorithm_trace(self, kind, src, dst=None) -> dict:
        g = self.graph
        if src not in g.nodes:
            raise AquaError("Choose a starting point.")
        trace: list = []
        if kind == "dijkstra":
            if dst not in g.nodes:
                raise AquaError("Choose a destination.")
            res = g.shortest_path(src, dst, trace=trace)
            if res is None:
                raise AquaError("No route exists: the pipes between them are closed.")
        elif kind == "bfs":
            hops, via = g.bfs(src, trace=trace)
            res = {"reached": len(hops), "of": len(g.nodes), "max_hops": max(hops.values())}
        elif kind == "prim":
            res = g.prim(src, trace=trace)
        else:
            raise AquaError("Unknown algorithm.")
        return {"kind": kind, "src": src, "dst": dst, "steps": trace, "result": res}

    def find_area(self, text) -> dict:
        """The same lookup three ways, so you can count the work each one does."""
        key = (text or "").strip().lower()
        if not key:
            raise AquaError("Type an area id such as hill-view.")
        ids = self.areas.keys()
        linear = {"compares": 0, "found": False}
        for k in ids:
            linear["compares"] += 1
            if k == key:
                linear["found"] = True
                break
        ordered = sorted(ids)
        lo, hi, binary = 0, len(ordered) - 1, {"compares": 0, "found": False}
        while lo <= hi:
            mid = (lo + hi) // 2
            binary["compares"] += 1
            if ordered[mid] == key:
                binary["found"] = True
                break
            lo, hi = (mid + 1, hi) if ordered[mid] < key else (lo, mid - 1)
        return {"key": key, "hash": self.areas.probe(key), "linear": linear, "binary": binary, "n": len(ids)}

    # ------------------------------------------------------------ snapshot for the browser
    def _log(self, kind, text, **extra):
        self.log.append({"day": self.day, "kind": kind, "text": text, **extra})
        del self.log[:-LOG_MAX]

    def view(self) -> dict:
        g = self.graph
        reqs = sorted(self.requests.values(), key=lambda r: -r["seq"])
        return {
            "day": self.day, "weights": WEIGHTS, "labels": LABELS, "lpcd": LPCD, "max_trips": MAX_TRIPS, "reasons": REASONS,
            "nodes": [dict(n) for n in g.nodes.values()],
            "pipes": [dict(e) for e in g.edges.values()],
            "areas": [self.area_view(a) for a in self.areas.values()],
            "sources": [{**s, "name": g.nodes[s["id"]]["name"]} for s in self.sources.values()],
            "tankers": [dict(t) for t in sorted(self.tankers.values(), key=lambda t: t["id"])],
            "fleet": self.fleet.to_list(),
            "intake": [self.request_view(self.requests.get(r)) for r in self.intake],
            "priority": [self.request_view(self.requests.get(k)) for k, _ in self.pq.ordered()],
            "heap": [{"id": k, "score": p} for k, p in self.pq.array()],
            "requests": [self.request_view(r) for r in reqs[:80]],
            "availability": self.availability(),
            "hash": {"areas": self.areas.stats(), "requests": self.requests.stats(), "buckets": self.areas.snapshot()},
            "log": self.log[-40:][::-1],
        }
