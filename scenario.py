"""A made-up district ("Neelum Valley") used as the demo network. All numbers are synthetic."""

from __future__ import annotations

import math

SOURCES = [
    ("lake", "Lake Reservoir", 90, 120, 900_000, 780_000, 120_000),
    ("north-plant", "North Treatment Plant", 520, 55, 700_000, 520_000, 100_000),
    ("east-tank", "East Storage Tank", 920, 440, 500_000, 140_000, 40_000),
]
JUNCTIONS = [
    ("j1", "Valve J1", 250, 190), ("j2", "Valve J2", 430, 250), ("j3", "Valve J3", 650, 210),
    ("j4", "Valve J4", 770, 340), ("j5", "Valve J5", 450, 430), ("j6", "Valve J6", 240, 400),
    ("j7", "Valve J7", 650, 470),
]
# id, name, x, y, population, % of demand the mains deliver, critical site
AREAS = [
    ("hill-view", "Hill View", 330, 80, 1800, 35, False),
    ("north-lakeside", "North Lakeside", 150, 270, 1600, 88, False),
    ("garden-town", "Garden Town", 340, 310, 2200, 80, False),
    ("old-bazaar", "Old Bazaar", 550, 340, 2600, 55, False),
    ("canal-road", "Canal Road", 350, 510, 1500, 40, False),
    ("riverside", "Riverside", 110, 480, 1200, 100, False),
    ("civil-hospital", "Civil Hospital", 560, 150, 900, 60, True),
    ("model-colony", "Model Colony", 800, 120, 3000, 75, False),
    ("industrial-estate", "Industrial Estate", 890, 290, 700, 100, False),
    ("sunset-heights", "Sunset Heights", 840, 560, 1400, 30, False),
    ("green-park", "Green Park", 650, 570, 1900, 100, False),
    ("market-square", "Market Square", 470, 550, 1000, 70, False),
]
# (a, b, winding factor): length is the straight-line distance scaled to km, times the factor
PIPES = [
    ("lake", "j1", 1.1), ("lake", "north-lakeside", 1.2), ("lake", "hill-view", 1.3),
    ("hill-view", "j1", 1.1), ("hill-view", "north-plant", 1.2),
    ("north-plant", "civil-hospital", 1.0), ("north-plant", "j3", 1.1), ("north-plant", "model-colony", 1.2),
    ("civil-hospital", "j3", 1.0), ("civil-hospital", "j2", 1.1),
    ("j1", "j2", 1.0), ("j1", "north-lakeside", 1.0), ("j1", "garden-town", 1.1),
    ("j2", "garden-town", 1.0), ("j2", "old-bazaar", 1.1), ("j2", "j3", 1.1),
    ("j3", "j4", 1.0), ("j3", "model-colony", 1.1), ("model-colony", "j4", 1.2),
    ("j4", "industrial-estate", 1.0), ("j4", "east-tank", 1.1), ("j4", "old-bazaar", 1.1),
    ("east-tank", "industrial-estate", 1.2), ("east-tank", "sunset-heights", 1.1),
    ("old-bazaar", "j5", 1.1), ("old-bazaar", "j7", 1.2),
    ("garden-town", "j6", 1.1), ("j6", "north-lakeside", 1.1), ("j6", "riverside", 1.0),
    ("j6", "canal-road", 1.1), ("j5", "canal-road", 1.1), ("j5", "j6", 1.2),
    ("j5", "market-square", 1.0), ("j5", "j7", 1.1),
    ("j7", "green-park", 1.0), ("j7", "sunset-heights", 1.2), ("j7", "market-square", 1.1),
    ("green-park", "market-square", 1.1), ("riverside", "canal-road", 1.2),
]
TANKERS = [("T1", 12_000), ("T2", 12_000), ("T3", 15_000), ("T4", 10_000)]

# a few requests registered at start so the screens are not empty: (area, litres, urgency, reason)
SEED_REQUESTS = [
    ("sunset-heights", 36_000, 4, "shortage"),
    ("civil-hospital", 24_000, 5, "medical"),
    ("hill-view", 30_000, 3, "shortage"),
    ("garden-town", 12_000, 2, "leak"),
    ("canal-road", 24_000, 4, "shortage"),
    ("green-park", 10_000, 1, "event"),
    ("old-bazaar", 20_000, 3, "shortage"),
]


def demo_state() -> dict:
    pos = {}
    nodes = []
    for sid, name, x, y, *_ in SOURCES:
        nodes.append({"id": sid, "kind": "source", "name": name, "x": x, "y": y}); pos[sid] = (x, y)
    for jid, name, x, y in JUNCTIONS:
        nodes.append({"id": jid, "kind": "junction", "name": name, "x": x, "y": y}); pos[jid] = (x, y)
    for aid, name, x, y, *_ in AREAS:
        nodes.append({"id": aid, "kind": "area", "name": name, "x": x, "y": y}); pos[aid] = (x, y)
    pipes = []
    for i, (a, b, wind) in enumerate(PIPES, 1):
        (x1, y1), (x2, y2) = pos[a], pos[b]
        km = max(0.4, round(math.hypot(x2 - x1, y2 - y1) / 60 * wind, 1))
        pipes.append({"id": f"p{i}", "a": a, "b": b, "km": km, "closed": False})
    return {
        "day": 1, "next_request": 1, "nodes": nodes, "pipes": pipes,
        "areas": [{"id": a[0], "name": a[1], "population": a[4], "supply_pct": a[5], "critical": a[6],
                   "tanker_l": 0, "days_short": 0} for a in AREAS],
        "sources": [{"id": s[0], "capacity": s[4], "level": s[5], "inflow": s[6]} for s in SOURCES],
        "tankers": [{"id": t, "capacity": c, "trips": 0} for t, c in TANKERS],
        "fleet": [t for t, _ in TANKERS], "requests": [], "intake": [], "pq": [], "log": [],
    }
