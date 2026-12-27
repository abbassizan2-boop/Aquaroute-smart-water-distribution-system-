#!/usr/bin/env python3
"""AquaRoute: a smart water distribution system, plus a searching and sorting lab.

    python app.py                      # http://127.0.0.1:8000
    python app.py --port 9000 --open

Standard library only.  Settings come from flags or environment variables:
AQUAROUTE_HOST, AQUAROUTE_PORT, AQUAROUTE_STATE, AQUAROUTE_RATE_CAPACITY,
AQUAROUTE_RATE_REFILL, AQUAROUTE_LOG_LEVEL.

AquaRoute API: see aqua/api.py (everything under /api/aqua).
Algorithm Lab API:
    GET  /api/algorithms   POST /api/run | /api/compare | /api/benchmark | /api/cases | /api/generate
    GET  /healthz          liveness probe for containers
"""

from __future__ import annotations

import argparse
import logging
import mimetypes
import os
import secrets
import sys
import threading
import webbrowser
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from time import monotonic, perf_counter
from urllib.parse import parse_qsl, unquote, urlsplit

from algorithms import (CATALOG, ORDER, SORTS, is_sorted, run_counted,
                        run_recorded)
from algorithms import bench
from algorithms.inputs import CASE_LABELS, KINDS, generate
from aqua import api as aqua_api
from aqua.runtime import Runtime
from aqua.web import ApiError, Request, Response, Router

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
log = logging.getLogger("aquaroute")

MAX_RUN_N = 150          # elements animated in the visualizer
MAX_STEPS = 40000        # animation steps per run
MAX_COMPARE_N = 2000
MAX_BENCH_N = 3000
MAX_CASE_N = 2000
MAX_VALUE = 1_000_000
MAX_JSON_BODY = 2_000_000

TIMING_LOCK = threading.Lock()   # timed work runs one request at a time so timings stay fair

CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
       "font-src https://fonts.gstatic.com; img-src 'self' data:; connect-src 'self'; "
       "base-uri 'none'; form-action 'self'; frame-ancestors 'none'")


@dataclass
class Settings:
    host: str = "127.0.0.1"
    port: int = 8000
    state_path: str = str(ROOT / "data" / "aquaroute.json")
    rate_capacity: float = 200.0       # burst size, in tokens
    rate_refill: float = 5.0           # tokens per second
    log_requests: bool = True

    @classmethod
    def from_env(cls):
        e = os.environ
        return cls(
            host=e.get("AQUAROUTE_HOST", cls.host),
            port=int(e.get("AQUAROUTE_PORT", cls.port)),
            state_path=e.get("AQUAROUTE_STATE", cls.state_path),
            rate_capacity=float(e.get("AQUAROUTE_RATE_CAPACITY", cls.rate_capacity)),
            rate_refill=float(e.get("AQUAROUTE_RATE_REFILL", cls.rate_refill)),
        )


class RateLimiter:
    """Token bucket per client address; heavy requests cost more."""

    def __init__(self, capacity, refill):
        self.capacity, self.refill = capacity, refill
        self.buckets = {}
        self.lock = threading.Lock()

    def allow(self, ip, cost=1.0):
        now = monotonic()
        with self.lock:
            tokens, last = self.buckets.get(ip, (self.capacity, now))
            tokens = min(self.capacity, tokens + (now - last) * self.refill)
            if tokens < cost:
                self.buckets[ip] = (tokens, now)
                return False, max(1, int((cost - tokens) / self.refill) + 1)
            self.buckets[ip] = (tokens - cost, now)
            if len(self.buckets) > 5000:                         # forget idle clients
                self.buckets = {k: v for k, v in self.buckets.items() if now - v[1] < 600}
            return True, 0


# ----------------------------------------------------------------- validation
def clean_numbers(raw, max_n):
    if not isinstance(raw, list):
        raise ApiError("data must be a list of numbers")
    if len(raw) > max_n:
        raise ApiError(f"Use at most {max_n} numbers here (you gave {len(raw)}).")
    out = []
    for v in raw:
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise ApiError(f"'{v}' is not a number.")
        if v != v or abs(v) > MAX_VALUE:
            raise ApiError(f"Numbers must be between -{MAX_VALUE:,} and {MAX_VALUE:,}.")
        out.append(int(v) if float(v).is_integer() else float(v))
    return out


def need_algo(body, kind=None):
    key = body.get("algo")
    if key not in CATALOG:
        raise ApiError("Unknown algorithm.")
    if kind and CATALOG[key]["kind"] != kind:
        raise ApiError(f"{CATALOG[key]['name']} is not a {kind} algorithm.")
    return key


def need_sizes(body, max_n, max_count=8):
    sizes = body.get("sizes")
    if (not isinstance(sizes, list) or not sizes or len(sizes) > max_count
            or not all(isinstance(s, int) and not isinstance(s, bool) and 1 <= s <= max_n
                       for s in sizes)):
        raise ApiError(f"sizes must be 1 to {max_count} whole numbers between 1 and {max_n}.")
    return sorted(set(sizes))


# ------------------------------------------------------- learning endpoints
def api_algorithms(_body=None):
    return {
        "order": ORDER,
        "algorithms": CATALOG,
        "input_kinds": KINDS,
        "case_labels": CASE_LABELS,
        "limits": {"run_n": MAX_RUN_N, "compare_n": MAX_COMPARE_N,
                   "bench_n": MAX_BENCH_N, "case_n": MAX_CASE_N},
    }


def api_run(body):
    key = need_algo(body)
    meta = CATALOG[key]
    data = clean_numbers(body.get("data"), MAX_RUN_N)
    if not data:
        raise ApiError("Enter at least one number.")

    target = None
    autosorted = False
    start = list(data)
    if meta["kind"] == "search":
        raw_target = body.get("target")
        if isinstance(raw_target, bool) or not isinstance(raw_target, (int, float)):
            raise ApiError("Enter a number to search for.")
        target = clean_numbers([raw_target], 1)[0]
        if meta["needs_sorted"] and not is_sorted(start):
            start.sort()
            autosorted = True

    rec, result = run_recorded(key, start, target, limit=MAX_STEPS)
    if rec.overflow:
        raise ApiError(f"This run needs more than {MAX_STEPS:,} animation steps. "
                       "Use fewer numbers or a faster algorithm.")

    stats, _ = run_counted(key, start, target, repeats=3 if len(start) <= 500 else 1)
    # The counted run and the recorded run must agree: same algorithm, same ops.
    assert stats["comparisons"] == rec.comparisons and stats["swaps"] == rec.swaps

    out = {
        "algo": key,
        "kind": meta["kind"],
        "input": data,
        "start": start,
        "autosorted": autosorted,
        "target": target,
        "steps": rec.steps,
        "stats": {**stats, "n": len(start), "steps": len(rec.steps)},
    }
    if meta["kind"] == "search":
        out["result"] = {"found": result >= 0, "index": result}
    else:
        out["result"] = {"sorted": result}
    return out


def api_compare(body):
    if "data" in body:
        data = clean_numbers(body.get("data"), MAX_COMPARE_N)
    else:                                  # or let Python generate the input
        kind, n = body.get("kind", "random"), body.get("n", 300)
        if kind not in KINDS or not isinstance(n, int) or not 1 <= n <= MAX_COMPARE_N:
            raise ApiError(f"n must be a whole number from 1 to {MAX_COMPARE_N}.")
        data = generate(kind, n)
    if not data:
        raise ApiError("Enter at least one number.")
    algos = body.get("algos") or SORTS
    if not all(a in SORTS for a in algos):
        raise ApiError("Unknown sorting algorithm.")
    return {"n": len(data), "results": bench.compare_on_input(data, algos)}


def api_benchmark(body):
    mode = body.get("mode", "sort")
    sizes = need_sizes(body, MAX_BENCH_N if mode == "sort" else 50000)
    if mode == "search":
        res = bench.sweep_searches(sizes)
        metrics = {"comparisons": "Comparisons per search (average)",
                   "worst": "Comparisons for a missing target",
                   "time_us": "Time per search (µs)"}
    elif mode == "sort":
        kind = body.get("kind", "random")
        if kind not in KINDS:
            raise ApiError("Unknown input type.")
        algos = body.get("algos") or SORTS
        if not all(a in SORTS for a in algos):
            raise ApiError("Unknown sorting algorithm.")
        res = bench.sweep_sorts(sizes, kind, algos)
        metrics = {"time_us": "Execution time (µs)", "comparisons": "Comparisons",
                   "swaps": "Swaps", "writes": "Array writes"}
    else:
        raise ApiError("mode must be 'sort' or 'search'.")
    return {"mode": mode, "sizes": sizes, "metrics": metrics, "results": res}


def api_cases(body):
    key = need_algo(body)
    sizes = need_sizes(body, MAX_CASE_N, max_count=8)
    return {"algo": key, "sizes": sizes, "cases": bench.sweep_cases(key, sizes),
            "labels": CASE_LABELS}


def api_generate(body):
    kind = body.get("kind", "random")
    n = body.get("n", 20)
    if kind not in KINDS or not isinstance(n, int) or not 1 <= n <= MAX_RUN_N:
        raise ApiError("Bad generator settings.")
    return {"data": generate(kind, n)}


def healthz(req):
    return {"ok": True, "day": req.ctx.aqua.system.day}


def build_router() -> Router:
    r = Router()
    r.add("GET", "/healthz", healthz)
    r.add("GET", "/api/algorithms", lambda req: api_algorithms())
    r.add("POST", "/api/run", lambda req: api_run(req.json()), heavy=True)
    r.add("POST", "/api/compare", lambda req: api_compare(req.json()), heavy=True)
    r.add("POST", "/api/benchmark", lambda req: api_benchmark(req.json()), heavy=True)
    r.add("POST", "/api/cases", lambda req: api_cases(req.json()), heavy=True)
    r.add("POST", "/api/generate", lambda req: api_generate(req.json()))
    aqua_api.register_routes(r)
    return r


# --------------------------------------------------------------------- server
class Context:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.aqua = Runtime(settings.state_path)
        self.router = build_router()
        self.limiter = RateLimiter(settings.rate_capacity, settings.rate_refill)


class Handler(BaseHTTPRequestHandler):
    server_version = "AquaRoute/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):            # replaced by our own structured line
        pass

    # ---- output
    def _send(self, status, body, ctype="application/json; charset=utf-8", headers=None):
        if isinstance(body, dict) or isinstance(body, list):
            import json
            body = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Request-Id", self._rid)
        self.send_header("Cache-Control", "no-store" if ctype.startswith("application/json") else "no-cache")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)
        self._status = status

    def _error(self, status, message, headers=None):
        self._send(status, {"error": message}, headers=headers)

    # ---- dispatch
    def _dispatch(self, method):
        t0 = perf_counter()
        self._rid = secrets.token_hex(4)
        self._status = 500
        ctx = self.server.ctx
        parts = urlsplit(self.path)
        path = unquote(parts.path)
        try:
            if method in ("GET", "HEAD") and not path.startswith("/api/") and path != "/healthz":
                return self._static(path)
            route, groups, path_known = ctx.router.match("GET" if method == "HEAD" else method, path)
            if route is None:
                return self._error(405 if path_known else 404, "Method not allowed." if path_known else "Not found.")
            ip = self.client_address[0]
            ok, retry = ctx.limiter.allow(ip, 5.0 if route.heavy else 1.0)
            if not ok:
                return self._error(429, f"Too many requests. Try again in {retry} s.", {"Retry-After": str(retry)})
            length = int(self.headers.get("Content-Length") or 0)
            limit = MAX_JSON_BODY
            if length > limit:
                self.close_connection = True
                return self._error(413, f"The request is larger than {limit // 1048576 or 1} MB.")
            body = self.rfile.read(length) if length else b""
            req = Request(method, path, dict(parse_qsl(parts.query)), body, groups, ctx, ip)
            if route.heavy:
                with TIMING_LOCK:
                    result = route.fn(req)
            else:
                result = route.fn(req)
            if isinstance(result, Response):
                return self._send(result.status, result.body, result.ctype, result.headers)
            return self._send(200, result)
        except ApiError as e:
            self._error(e.status, str(e))
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except Exception:
            log.exception("unhandled error rid=%s %s %s", self._rid, method, self.path)
            self._error(500, "Something went wrong on the server. The details are in the server log.")
        finally:
            if ctx.settings.log_requests:
                log.info("rid=%s %s %s -> %s %.0fms", self._rid, method, path, self._status, (perf_counter() - t0) * 1000)

    def _static(self, path):
        if path == "/":
            path = "/index.html"
        target = (STATIC / path.lstrip("/")).resolve()
        if STATIC not in target.parents or not target.is_file():
            return self._error(404, "Not found.")
        ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"
        self._send(200, target.read_bytes(), ctype)

    def do_GET(self): self._dispatch("GET")
    def do_HEAD(self): self._dispatch("HEAD")
    def do_POST(self): self._dispatch("POST")
    def do_DELETE(self): self._dispatch("DELETE")


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, addr, ctx):
        super().__init__(addr, Handler)
        self.ctx = ctx

    def handle_error(self, request, client_address):
        exc = sys.exc_info()[1]
        if isinstance(exc, (BrokenPipeError, ConnectionResetError, ConnectionAbortedError)):
            log.debug("client %s went away: %s", client_address[0], exc)     # a closed tab is not an error
        else:
            log.exception("error handling request from %s", client_address[0])


def make_server(host="127.0.0.1", port=8000, settings: Settings | None = None):
    settings = settings or Settings.from_env()
    settings.host, settings.port = host, port
    return Server((host, port), Context(settings))


def main():
    env = Settings.from_env()
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--host", default=env.host)
    ap.add_argument("--port", type=int, default=env.port)
    ap.add_argument("--state", default=env.state_path, help="JSON file where the water system is saved")
    ap.add_argument("--open", action="store_true", help="open the browser")
    ap.add_argument("--log-level", default=os.environ.get("AQUAROUTE_LOG_LEVEL", "INFO"))
    args = ap.parse_args()
    logging.basicConfig(level=args.log_level.upper(), format="%(asctime)s %(levelname)s %(name)s %(message)s")
    env.host, env.port, env.state_path = args.host, args.port, args.state
    srv = make_server(args.host, args.port, env)
    url = f"http://{args.host}:{args.port}"
    log.info("AquaRoute running at %s (state file: %s). Ctrl+C to stop.", url, env.state_path)
    if args.open:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        log.info("Stopped.")
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
