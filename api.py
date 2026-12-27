"""HTTP handlers for AquaRoute (all under /api/aqua)."""

from __future__ import annotations

from .system import AquaError
from .web import ApiError

P = "/api/aqua"


def _wrap(fn, mutates=True):
    def handler(req):
        rt = req.ctx.aqua
        with rt.lock:
            try:
                out = fn(rt.system, req)
            except AquaError as e:
                raise ApiError(str(e))
            if mutates:
                rt.save()
            return out
    return handler


def _int(body, name, default, lo, hi):
    v = body.get(name, default)
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        raise ApiError(f"'{name}' must be a whole number from {lo} to {hi}.")
    return v


def state(s, req):
    return s.view()


def register(s, req):
    b = req.json()
    return {"request": s.register(b.get("area"), b.get("litres"), b.get("urgency", 3), b.get("reason", "shortage")),
            "state": s.view()}


def cancel(s, req):
    return {"request": s.cancel(req.groups[0]), "state": s.view()}


def process(s, req):
    limit = req.json().get("limit")
    if limit is not None:
        limit = _int({"limit": limit}, "limit", 1, 1, 500)
    return {"moved": s.process_intake(limit), "state": s.view()}


def dispatch(s, req):
    out = s.dispatch_next()
    out["state"] = s.view()
    return out


def dispatch_batch(s, req):
    out = s.dispatch_many(_int(req.json(), "limit", 10, 1, 50))
    out["state"] = s.view()
    return out


def day(s, req):
    out = s.advance_day()
    out["state"] = s.view()
    return out


def pipe(s, req):
    b = req.json()
    closed = b.get("closed")
    if closed is not None and not isinstance(closed, bool):
        raise ApiError("'closed' must be true or false.")
    return {"pipe": s.set_pipe(req.groups[0], closed), "state": s.view()}


def tour(s, req):
    b = req.json()
    return s.plan_tour(b.get("start"), b.get("stops"))


def trace(s, req):
    b = req.json()
    return s.algorithm_trace(b.get("kind"), b.get("src"), b.get("dst"))


def find(s, req):
    return s.find_area(req.query.get("q", ""))


def register_routes(router):
    router.add("GET", P + "/state", _wrap(state, False))
    router.add("POST", P + "/requests", _wrap(register))
    router.add("DELETE", P + r"/requests/([\w-]+)", _wrap(cancel))
    router.add("POST", P + "/intake/process", _wrap(process))
    router.add("POST", P + "/dispatch", _wrap(dispatch))
    router.add("POST", P + "/dispatch/batch", _wrap(dispatch_batch))
    router.add("POST", P + "/day", _wrap(day))
    router.add("POST", P + r"/pipes/([\w-]+)", _wrap(pipe))
    router.add("POST", P + "/tour", _wrap(tour, False))
    router.add("POST", P + "/trace", _wrap(trace, False))
    router.add("GET", P + "/find", _wrap(find, False))
    router.add("POST", P + "/reset", lambda req: _reset_locked(req))


def _reset_locked(req):
    rt = req.ctx.aqua
    with rt.lock:
        rt.reset()
        return {"state": rt.system.view()}
