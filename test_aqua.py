import json
import random
import sys
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import app as server  # noqa: E402
from aqua.graph import Graph  # noqa: E402
from aqua.hashtable import HashTable  # noqa: E402
from aqua.heap import Heap, PriorityQueue  # noqa: E402
from aqua.linkedqueue import LinkedQueue  # noqa: E402
from aqua.runtime import Runtime, new_demo  # noqa: E402
from aqua.scenario import demo_state  # noqa: E402
from aqua.scoring import WEIGHTS, score_request  # noqa: E402
from aqua.system import AquaError, AquaSystem, MAX_TRIPS  # noqa: E402


class HashTableTests(unittest.TestCase):
    def test_matches_a_dict_under_random_operations(self):
        rng, ht, ref = random.Random(1), HashTable(), {}
        for _ in range(3000):
            k = f"k{rng.randint(0, 200)}"
            if rng.random() < 0.6:
                v = rng.random()
                self.assertEqual(ht.put(k, v), k not in ref)
                ref[k] = v
            else:
                self.assertEqual(ht.delete(k), ref.pop(k, None) is not None)
            self.assertEqual(len(ht), len(ref))
        self.assertEqual(dict(ht.items()), ref)
        for k in ref:
            self.assertEqual(ht.get(k), ref[k])
        self.assertIsNone(ht.get("missing"))

    def test_grows_and_keeps_load_factor_bounded(self):
        ht = HashTable(4)
        for i in range(500):
            ht.put(f"area-{i}", i)
        st = ht.stats()
        self.assertGreater(st["resizes"], 3)
        self.assertLessEqual(st["load_factor"], HashTable.MAX_LOAD)
        self.assertTrue(all(ht.get(f"area-{i}") == i for i in range(500)))

    def test_hash_is_stable_between_runs(self):
        from aqua.hashtable import hash_string
        self.assertEqual(hash_string("a"), (5381 * 33 + 97) & 0xFFFFFFFF)

    def test_probe_reports_chain_work(self):
        ht = HashTable(2)
        ht.MAX_LOAD = 100            # never grow: force collisions
        for k in "abcdef":
            ht.put(k, 1)
        p = ht.probe("f")
        self.assertTrue(p["found"])
        self.assertEqual(p["compares"], p["chain"].index("f") + 1)
        self.assertFalse(ht.probe("zzz")["found"])

    def test_non_string_keys_rejected(self):
        with self.assertRaises(TypeError):
            HashTable().put(5, 1)


class HeapTests(unittest.TestCase):
    def test_heap_sorts_and_stays_valid(self):
        rng = random.Random(2)
        h = Heap(lambda a, b: a < b)
        data = [rng.randint(0, 100) for _ in range(300)]
        for x in data:
            h.push(x)
            self.assertTrue(h.is_valid())
        self.assertEqual([h.pop() for _ in range(len(data))], sorted(data))

    def test_priority_queue_order_ties_and_remove(self):
        pq = PriorityQueue()
        for k, p in [("a", 10), ("b", 50), ("c", 50), ("d", 30), ("e", 50)]:
            pq.push(k, p)
        self.assertEqual(pq.peek(), ("b", 50))
        self.assertTrue(pq.remove("c"))
        self.assertFalse(pq.remove("zzz"))
        self.assertEqual([pq.pop()[0] for _ in range(len(pq))], ["b", "e", "d", "a"])   # ties leave in arrival order

    def test_remove_and_reprioritise_keep_the_heap_valid(self):
        rng = random.Random(3)
        pq = PriorityQueue()
        keys = [f"r{i}" for i in range(120)]
        for k in keys:
            pq.push(k, rng.random() * 100)
        for k in rng.sample(keys, 40):
            self.assertTrue(pq.remove(k))
            self.assertTrue(pq.heap.is_valid())
        left = [k for k, _ in pq.array()]
        new = {k: rng.random() * 100 for k in left}
        pq.reprioritise(new)
        self.assertTrue(pq.heap.is_valid())
        out = [pq.pop() for _ in range(len(pq))]
        self.assertEqual([p for _, p in out], sorted(new.values(), reverse=True))

    def test_empty_errors(self):
        with self.assertRaises(IndexError):
            PriorityQueue().pop()
        with self.assertRaises(IndexError):
            LinkedQueue().dequeue()


class QueueTests(unittest.TestCase):
    def test_fifo(self):
        q = LinkedQueue([1, 2])
        q.enqueue(3)
        self.assertEqual(q.peek(), 1)
        self.assertEqual([q.dequeue() for _ in range(3)], [1, 2, 3])
        self.assertFalse(q)
        q.enqueue(9)                      # works again after emptying
        self.assertEqual(q.to_list(), [9])


def ladder():
    g = Graph()
    for n in "ABCDEFG":
        g.add_node(n, kind="junction")
    for i, (a, b, km) in enumerate([("A", "B", 1), ("B", "C", 2), ("A", "C", 5), ("C", "D", 1), ("B", "D", 7),
                                    ("D", "E", 2), ("E", "F", 1)], 1):
        g.add_edge(f"e{i}", a, b, km)
    return g


class GraphTests(unittest.TestCase):
    def test_dijkstra_matches_brute_force(self):
        rng = random.Random(4)
        for _ in range(30):
            g = Graph()
            n = rng.randint(2, 12)
            for i in range(n):
                g.add_node(str(i), kind="x")
            k = 0
            for i in range(n):
                for j in range(i + 1, n):
                    if rng.random() < 0.35:
                        k += 1
                        g.add_edge(f"e{k}", str(i), str(j), rng.randint(1, 9))
            dist, _, _ = g.dijkstra("0")
            best = {"0": 0}                                  # Bellman-Ford as the reference
            for _ in range(n):
                for e in g.edges.values():
                    for a, b in ((e["a"], e["b"]), (e["b"], e["a"])):
                        if a in best and best[a] + e["km"] < best.get(b, 1e9):
                            best[b] = best[a] + e["km"]
            self.assertEqual({k: round(v, 6) for k, v in dist.items()}, {k: round(v, 6) for k, v in best.items()})

    def test_path_and_closed_pipes(self):
        g = ladder()
        p = g.shortest_path("A", "F")
        self.assertEqual(p["nodes"], ["A", "B", "C", "D", "E", "F"])
        self.assertEqual(p["km"], 7)
        g.edges["e4"]["closed"] = True                      # C-D closed: detour through B-D
        self.assertEqual(g.shortest_path("A", "D")["km"], 8)
        g.edges["e5"]["closed"] = True
        self.assertIsNone(g.shortest_path("A", "D"))
        self.assertEqual(g.reachable_from("A"), {"A", "B", "C"})

    def test_trace_is_replayable(self):
        g, steps = ladder(), []
        g.shortest_path("A", "F", trace=steps)
        ops = [s["op"] for s in steps]
        self.assertEqual(ops[0], "init")
        self.assertEqual(ops[-1], "done")
        self.assertIn("relax", ops)
        settled = [s["node"] for s in steps if s["op"] == "settle"]
        dists = [s["dist"] for s in steps if s["op"] == "settle"]
        self.assertEqual(dists, sorted(dists))              # nodes settle in distance order
        self.assertEqual(len(settled), len(set(settled)))

    def test_bfs_counts_hops(self):
        g = ladder()
        hops, _ = g.bfs("A")
        self.assertEqual(hops["F"], 4)
        self.assertEqual(hops["D"], 2)

    def test_prim_is_minimum(self):
        g = ladder()
        res = g.prim("A")
        self.assertFalse(res["spans_all"])                   # G is isolated, so no tree can span it
        self.assertEqual(res["km"], 1 + 2 + 1 + 2 + 1)      # A-B B-C C-D D-E E-F
        self.assertEqual(len(res["edges"]), 5)

    def test_tour_visits_all_and_beats_listed_order(self):
        g = ladder()
        t = g.tour("A", ["F", "B", "D"])
        self.assertEqual(t["order"], ["B", "D", "F"])
        self.assertLessEqual(t["km"], t["km_as_listed"])
        g.edges["e7"]["closed"] = True
        self.assertEqual(g.tour("A", ["F", "B"])["unreachable"], ["F"])


class ScoringTests(unittest.TestCase):
    def test_bounds_and_monotonic(self):
        lo, _ = score_request(deficit_ratio=0, urgency=1, critical=False, days_short=0, days_waiting=0, population=0)
        hi, parts = score_request(deficit_ratio=1, urgency=5, critical=True, days_short=9, days_waiting=9, population=99999)
        self.assertEqual(lo, 0)
        self.assertEqual(hi, 100)
        self.assertEqual(sum(WEIGHTS.values()), 100)
        self.assertEqual(round(sum(parts.values()), 2), hi)
        a, _ = score_request(deficit_ratio=.3, urgency=3, critical=False, days_short=1, days_waiting=0, population=1000)
        b, _ = score_request(deficit_ratio=.5, urgency=3, critical=False, days_short=1, days_waiting=0, population=1000)
        self.assertLess(a, b)

    def test_waiting_raises_priority(self):
        kw = dict(deficit_ratio=.2, urgency=2, critical=False, days_short=0, population=500)
        self.assertLess(score_request(days_waiting=0, **kw)[0], score_request(days_waiting=3, **kw)[0])


class SystemTests(unittest.TestCase):
    def setUp(self):
        self.s = AquaSystem(demo_state())

    def test_register_validates(self):
        bad = [dict(area="nope", litres=1000), dict(area="hill-view", litres=10), dict(area="hill-view", litres="x"),
               dict(area="hill-view", litres=5000, urgency=9), dict(area="hill-view", litres=5000, reason="fun"),
               dict(area="hill-view", litres=True)]
        for kw in bad:
            kw.setdefault("urgency", 3)
            kw.setdefault("reason", "shortage")
            with self.assertRaises(AquaError, msg=str(kw)):
                self.s.register(kw["area"], kw["litres"], kw["urgency"], kw["reason"])

    def test_intake_is_fifo_and_priority_is_not(self):
        r1 = self.s.register("green-park", 5000, 1, "event")["id"]
        r2 = self.s.register("civil-hospital", 5000, 5, "medical")["id"]
        r3 = self.s.register("sunset-heights", 5000, 4, "shortage")["id"]
        self.assertEqual([r["id"] for r in self.s.view()["intake"]], [r1, r2, r3])      # arrival order
        self.s.process_intake()
        self.assertEqual(self.s.view()["intake"], [])
        order = [r["id"] for r in self.s.view()["priority"]]
        self.assertEqual(order[0], r2)                       # hospital first
        self.assertEqual(order[-1], r1)                      # green park (no deficit) last

    def test_dispatch_uses_nearest_source_and_updates_water(self):
        self.s.register("sunset-heights", 12000, 4, "shortage")
        self.s.process_intake()
        before = {x["id"]: x["level"] for x in self.s.view()["sources"]}
        out = self.s.dispatch_next()
        self.assertTrue(out["ok"])
        self.assertEqual(out["source"], "east-tank")         # closest to Sunset Heights
        self.assertEqual(out["litres"], 12000)
        after = {x["id"]: x["level"] for x in self.s.view()["sources"]}
        self.assertEqual(before["east-tank"] - after["east-tank"], 12000)
        self.assertEqual(out["route"]["nodes"][0], "east-tank")
        self.assertEqual(out["route"]["nodes"][-1], "sunset-heights")
        self.assertEqual(out["trace"][-1]["op"], "done")
        self.assertEqual(out["area"]["tanker"], 12000)
        self.assertEqual(self.s.requests.get(out["request"]["id"])["status"], "delivered")

    def test_partial_delivery_requeues_with_new_score(self):
        rid = self.s.register("old-bazaar", 40000, 3, "shortage")["id"]
        self.s.process_intake()
        first = self.s.dispatch_next()
        self.assertFalse(first["finished"])
        self.assertEqual(first["request"]["remaining"], 40000 - first["litres"])
        self.assertIn(rid, self.s.pq)
        guard = 0
        while rid in self.s.pq and guard < 10:
            guard += 1
            if not self.s.dispatch_next()["ok"]:
                break
        self.assertEqual(self.s.requests.get(rid)["delivered"] + self.s.requests.get(rid)["remaining"], 40000)

    def test_tankers_rotate_then_run_out_of_trips(self):
        for _ in range(8):
            self.s.register("old-bazaar", 20000, 3, "shortage")
        self.s.process_intake()
        used = []
        while True:
            r = self.s.dispatch_next(trace=False)
            if not r["ok"]:
                self.assertIn("No tanker", r["reason"])
                break
            used.append(r["tanker"])
        self.assertEqual(used[:4], ["T1", "T2", "T3", "T4"])           # round robin through the fleet queue
        self.assertEqual(len(used), 4 * MAX_TRIPS)
        self.s.advance_day()
        self.assertEqual(len(self.s.fleet), 4)
        self.assertTrue(self.s.dispatch_next(trace=False)["ok"])

    def test_closing_pipes_cuts_off_an_area_and_changes_availability(self):
        base = self.s.availability()
        for e in self.s.graph.adj["riverside"]:
            self.s.set_pipe(e, True)
        self.assertEqual(self.s.availability()["areas_cut_off"], 1)
        self.assertGreater(self.s.availability()["deficit"], base["deficit"])
        self.s.register("riverside", 8000, 5, "shortage")
        self.s.process_intake()
        out = self.s.dispatch_next()
        self.assertFalse(out["ok"])
        self.assertIn("closed", out["reason"])
        self.assertEqual(len(self.s.pq), 1)                  # nothing lost
        for e in self.s.graph.adj["riverside"]:
            self.s.set_pipe(e, False)
        self.assertTrue(self.s.dispatch_next()["ok"])

    def test_empty_sources_and_empty_queue_explained(self):
        self.assertIn("empty", self.s.dispatch_next()["reason"])
        self.s.register("hill-view", 9000, 3, "shortage")
        self.assertIn("intake", self.s.dispatch_next()["reason"])
        for src in self.s.sources.values():
            src["level"] = 0
        self.s.process_intake()
        self.assertIn("empty", self.s.dispatch_next()["reason"])

    def test_cancel_from_both_queues(self):
        a = self.s.register("hill-view", 9000, 3, "shortage")["id"]
        b = self.s.register("canal-road", 9000, 3, "shortage")["id"]
        self.s.process_intake(1)                              # a pending, b queued
        self.s.cancel(a)
        self.s.cancel(b)
        self.assertEqual((len(self.s.pq), len(self.s.intake)), (0, 0))
        with self.assertRaises(AquaError):
            self.s.cancel(a)

    def test_advance_day_ages_scores_and_refills(self):
        self.s.register("green-park", 5000, 1, "event")
        self.s.process_intake()
        s0 = self.s.view()["priority"][0]["score"]
        lake = self.s.sources.get("east-tank")["level"]
        self.s.advance_day()
        self.assertGreater(self.s.view()["priority"][0]["score"], s0)
        self.assertEqual(self.s.sources.get("east-tank")["level"], lake + 40000)
        self.assertTrue(self.s.pq.heap.is_valid())

    def test_state_round_trip(self):
        s = new_demo()
        s.dispatch_next()
        s.set_pipe("p3", True)
        s.advance_day()
        copy = AquaSystem(json.loads(json.dumps(s.to_state())))
        a, b = s.view(), copy.view()
        for key in ("day", "areas", "sources", "priority", "intake", "fleet", "pipes", "availability"):
            self.assertEqual(a[key], b[key], key)

    def test_find_area_three_ways(self):
        r = self.s.find_area("Sunset-Heights")
        self.assertTrue(r["hash"]["found"] and r["linear"]["found"] and r["binary"]["found"])
        self.assertLessEqual(r["binary"]["compares"], 4)
        self.assertFalse(self.s.find_area("atlantis")["hash"]["found"])

    def test_tour_and_traces(self):
        t = self.s.plan_tour("lake", ["canal-road", "hill-view", "garden-town"])
        self.assertEqual(sorted(t["order"]), ["canal-road", "garden-town", "hill-view"])
        self.assertLessEqual(t["km"], t["km_as_listed"])
        for kind in ("dijkstra", "bfs", "prim"):
            out = self.s.algorithm_trace(kind, "lake", "sunset-heights")
            self.assertTrue(out["steps"])
        with self.assertRaises(AquaError):
            self.s.plan_tour("hill-view", ["canal-road"])
        with self.assertRaises(AquaError):
            self.s.algorithm_trace("nope", "lake")


class RuntimeTests(unittest.TestCase):
    def test_saves_and_reloads_and_survives_corruption(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "state.json"
            rt = Runtime(str(path))
            rt.system.register("hill-view", 7000, 3, "shortage")
            rt.save()
            self.assertEqual(Runtime(str(path)).system.next_request, rt.system.next_request)
            path.write_text("{not json")
            fresh = Runtime(str(path))
            self.assertEqual(fresh.system.day, 1)
            self.assertTrue((Path(d) / "state.corrupt").exists())


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = server.make_server("127.0.0.1", 0, server.Settings(state_path=":memory:", log_requests=False))
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def call(self, path, body=None, method=None):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", method=method or ("POST" if body is not None else "GET"),
                                     data=None if body is None else json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_full_workflow(self):
        self.call("/api/aqua/reset", {})
        code, st = self.call("/api/aqua/state")
        self.assertEqual(code, 200)
        self.assertEqual(len(st["areas"]), 12)
        code, out = self.call("/api/aqua/requests", {"area": "hill-view", "litres": 18000, "urgency": 4, "reason": "shortage"})
        self.assertEqual(code, 200)
        rid = out["request"]["id"]
        self.assertIn(rid, [r["id"] for r in out["state"]["intake"]])
        code, out = self.call("/api/aqua/intake/process", {})
        self.assertEqual(out["state"]["intake"], [])
        code, out = self.call("/api/aqua/dispatch", {})
        self.assertTrue(out["ok"])
        self.assertTrue(out["trace"])
        code, out = self.call("/api/aqua/dispatch/batch", {"limit": 50})
        self.assertEqual(code, 200)
        self.assertTrue(out["stopped_because"])
        code, out = self.call("/api/aqua/day", {})
        self.assertEqual(out["day"], 2)
        code, out = self.call("/api/aqua/pipes/p1", {"closed": True})
        self.assertTrue(out["pipe"]["closed"])
        code, out = self.call("/api/aqua/tour", {"start": "lake", "stops": ["hill-view", "riverside"]})
        self.assertEqual(code, 200)
        code, out = self.call("/api/aqua/trace", {"kind": "dijkstra", "src": "lake", "dst": "sunset-heights"})
        self.assertEqual(out["steps"][-1]["op"], "done")
        code, out = self.call("/api/aqua/find?q=hill-view")
        self.assertTrue(out["hash"]["found"])

    def test_errors_are_clear(self):
        self.call("/api/aqua/reset", {})
        code, out = self.call("/api/aqua/requests", {"area": "hill-view", "litres": 3})
        self.assertEqual(code, 400)
        self.assertIn("between", out["error"])
        self.assertEqual(self.call("/api/aqua/requests/R-9999", method="DELETE")[0], 400)
        self.assertEqual(self.call("/api/aqua/pipes/zzz", {})[0], 400)
        self.assertEqual(self.call("/api/aqua/nothing")[0], 404)
        self.assertEqual(self.call("/api/aqua/state", {})[0], 405)
        self.assertEqual(self.call("/api/aqua/dispatch/batch", {"limit": 1000})[0], 400)
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/api/aqua/requests", data=b"not json", method="POST")
        with self.assertRaises(urllib.error.HTTPError) as cm:
            urllib.request.urlopen(req)
        self.assertEqual(cm.exception.code, 400)

    def test_security_headers_and_health(self):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/") as r:
            self.assertIn("script-src 'self'", r.headers["Content-Security-Policy"])
            self.assertEqual(r.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(self.call("/healthz")[1]["ok"], True)


if __name__ == "__main__":
    unittest.main()
