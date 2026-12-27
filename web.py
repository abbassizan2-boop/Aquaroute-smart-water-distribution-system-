"""Tiny request/response/router layer shared by every API route."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field


class ApiError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


@dataclass
class Request:
    method: str
    path: str
    query: dict
    body: bytes
    groups: tuple
    ctx: object
    ip: str = ""

    def json(self):
        if not self.body:
            return {}
        try:
            data = json.loads(self.body)
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise ApiError("The request body is not valid JSON.")
        if not isinstance(data, dict):
            raise ApiError("The request body must be a JSON object.")
        return data

    def int_param(self, name, default, lo, hi):
        raw = self.query.get(name)
        if raw is None:
            return default
        try:
            v = int(raw)
        except ValueError:
            raise ApiError(f"'{name}' must be a whole number.")
        return max(lo, min(hi, v))


@dataclass
class Response:
    body: bytes | dict
    status: int = 200
    ctype: str = "application/json; charset=utf-8"
    headers: dict = field(default_factory=dict)


@dataclass
class Route:
    method: str
    pattern: re.Pattern
    fn: object
    heavy: bool = False        # runs timed/CPU-heavy work: serialised and rate-limit cost 5
    upload: bool = False       # accepts a large body


class Router:
    def __init__(self):
        self.routes = []

    def add(self, method, pattern, fn, heavy=False, upload=False):
        self.routes.append(Route(method, re.compile("^" + pattern + "$"), fn, heavy, upload))

    def match(self, method, path):
        path_known = False
        for r in self.routes:
            m = r.pattern.match(path)
            if m:
                path_known = True
                if r.method == method:
                    return r, m.groups(), False
        return None, (), path_known
