# AquaRoute: smart water distribution

Water is not shared equally. Some neighbourhoods get a trickle while others have plenty. AquaRoute is a small
dispatch system that **registers water requests, tracks what is available, puts the neediest areas first, and
finds efficient tanker routes** over the pipe network. It also keeps a step-by-step **searching and sorting lab**
(linear and binary search, bubble, selection, merge and quick sort) with complexity analysis and comparison charts.

Python standard library only. No build step, no dependencies. The demo district ("Neelum Valley") is made up.

![Network](docs/network.png)

## The four data structures, and where each is used

All four are written from scratch (no `heapq`, no `collections.deque`, no `dict` for the registries).

| Structure | Where it works in AquaRoute | Cost |
|---|---|---|
| **Hash table** (separate chaining, djb2 hash, grows at load 0.75) | Area registry and request registry: look up by id | O(1) average |
| **Queue** (linked list) | Intake queue (requests in arrival order), the tanker rotation, and the frontier of breadth-first search | O(1) enqueue and dequeue |
| **Priority queue** (binary heap with a position index) | Chooses the next request to serve; also drives Dijkstra and Prim | O(log n) push, pop, remove; O(n) rebuild |
| **Graph** (weighted, undirected, adjacency lists) | Pipes and junctions: nearest source with water, shortest route, tanker tours, areas cut off by closed pipes | Dijkstra O((V+E) log V), BFS O(V+E), Prim O(E log V) |

## How a request travels

1. **Register**: an area asks for litres, with an urgency from 1 to 5 and a reason. It goes to the **back of the intake queue**
   and is stored in the request hash table.
2. **Score**: "Score and queue all" takes requests from the **front** of the intake queue, gives each a 0 to 100 priority score
   and pushes it into the **priority queue**. The score is shown broken down: share of demand unmet (40), urgency (20),
   hospital or critical site (15), days in shortage (10), time waiting (10), people affected (5). Waiting time is the
   fairness term, so a low-priority request slowly climbs instead of starving.
3. **Dispatch**: the top request is popped. The next **tanker** comes off the front of the fleet queue (and rejoins at the back, so
   work rotates; each does up to 3 trips a day). Dijkstra finds the **nearest source with enough water**, the tanker drives the
   route on the map, source level and area supply update, and a partly served request is re-scored and goes back in the heap.
4. **Next day**: sources refill, tankers return, and every waiting request is re-scored in one O(n) heap rebuild.

**Availability** is tracked live: water stored per source, daily demand, what the mains deliver, tanker top-ups, and what is still short.
**Close a pipe** on the map and every route changes; if an area loses its last open pipe, the mains stop reaching it,
its shortage jumps, and its requests rise in the queue.

![Requests](docs/requests.png)

## Other screens

**Structures** shows the four structures as they are right now: the hash table's buckets and chains with a lookup that counts
comparisons for hash, binary and linear search; the heap drawn as a tree; and a **step-by-step player** for Dijkstra, breadth-first
search and Prim's minimum spanning tree (the cheapest pipe backbone), showing the priority queue or queue at every step.

![Structures](docs/structures.png)

**Tour planner** (Network tab): tick several areas and a source; the planner always drives to the nearest unvisited stop and shows
how much shorter that is than the order you ticked them in.

**Search & sort, Compare, Complexity** is the algorithm lab. Animations play, pause, step and scrub; counters for comparisons,
swaps and writes tick live; Compare runs every sort on the same input and charts growth; Complexity runs each algorithm on
purpose-built best, average and worst-case inputs. "Use AquaRoute shortages" loads the current shortage figures into the lab.

![Search and sort](docs/search-sort.png)
![Compare](docs/compare.png)

| Algorithm | Best | Average | Worst | Space | Stable |
|---|---|---|---|---|---|
| Linear search | O(1) | O(n) | O(n) | O(1) | n/a |
| Binary search | O(1) | O(log n) | O(log n) | O(1) | n/a |
| Bubble sort (early exit) | O(n) | O(n²) | O(n²) | O(1) | yes |
| Selection sort | O(n²) | O(n²) | O(n²) | O(1) | no |
| Insertion sort | O(n) | O(n²) | O(n²) | O(1) | yes |
| Merge sort | O(n log n) | O(n log n) | O(n log n) | O(n) | yes |
| Quick sort (last-element pivot) | O(n log n) | O(n log n) | O(n²) | O(log n) | no |
| Heap sort | O(n log n) | O(n log n) | O(n log n) | O(1) | no |

## Run it

Requires Python 3.10 or newer and nothing else.

```bash
git clone <your-repo-url> aquaroute && cd aquaroute
python app.py --open        # http://127.0.0.1:8000
python -m unittest discover -s tests -v
```

The water system is saved to `data/aquaroute.json` after every change, so it survives restarts. "Reset demo" restores the start.
The algorithms run on the Python server, so this needs `python app.py` running; it cannot be hosted on GitHub Pages as-is.
Any service that runs Python (Render, Railway, Fly.io, PythonAnywhere) or Docker works:

```bash
docker compose up --build   # provided, but not tested in the environment this was built in
```

| Setting | Flag | Variable | Default |
|---|---|---|---|
| Host / port | `--host` `--port` | `AQUAROUTE_HOST` `AQUAROUTE_PORT` | 127.0.0.1 / 8000 |
| State file | `--state` | `AQUAROUTE_STATE` | `data/aquaroute.json` |
| Rate limit bucket / refill per second | | `AQUAROUTE_RATE_CAPACITY` `AQUAROUTE_RATE_REFILL` | 200 / 5 |
| Log level | `--log-level` | `AQUAROUTE_LOG_LEVEL` | INFO |

## Project layout

```
app.py              HTTP server, router, rate limiting, security headers, static files, algorithm-lab API
aqua/hashtable.py   hash table          aqua/heap.py     binary heap + priority queue
aqua/linkedqueue.py FIFO queue          aqua/graph.py    Dijkstra, BFS, Prim, tanker tours
aqua/scoring.py     priority score      aqua/system.py   requests, availability, dispatch
aqua/scenario.py    demo district       aqua/runtime.py  locking and JSON persistence
aqua/api.py         /api/aqua endpoints
algorithms/         the six searching/sorting algorithms with a step tracer, benchmarks, complexity catalog
static/             vanilla JavaScript modules and SVG charts, no build step
tests/              unit and HTTP tests
```

### API (`/api/aqua`)

| Endpoint | Purpose |
|---|---|
| `GET state` | everything the screens show |
| `POST requests`, `DELETE requests/<id>` | register or cancel a request |
| `POST intake/process` | score intake requests into the priority queue |
| `POST dispatch`, `POST dispatch/batch` | serve the top request (with the search trace), or up to N |
| `POST day` | advance a day |
| `POST pipes/<id>` | close, reopen or toggle a pipe |
| `POST tour`, `POST trace`, `GET find?q=` | tanker tour, algorithm trace, three-way lookup |
| `POST reset` | restore the demo |

## Limits and honesty

- The demo data is synthetic. Mains supply is a fixed share of demand per area; it is not a hydraulic model, and mains water is not deducted from the sources (only tanker loads are).
- No login: it is meant for local or trusted use. Put it behind an authenticating proxy before exposing it.
- Requests are limited to 500 to 200,000 litres, 300 waiting at once, and 1 MB bodies. A per-client rate limiter returns `429`.
- Tour planning is a greedy nearest-neighbour heuristic: fast and usually good, not guaranteed shortest.
