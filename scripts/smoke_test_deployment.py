#!/usr/bin/env python3
"""Read-only smoke checks for an already deployed ARTECO environment."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


@dataclass(frozen=True)
class CheckResult:
    name: str
    ok: bool
    detail: str


def fetch(url: str, *, timeout: float = 10.0) -> tuple[int, str, str]:
    request = Request(url, headers={"User-Agent": "arteco-smoke-test/1.0"})
    try:
        with urlopen(request, timeout=timeout) as response:
            return response.status, response.headers.get("Content-Type", ""), response.read().decode("utf-8")
    except HTTPError as error:
        return error.code, error.headers.get("Content-Type", ""), error.read().decode("utf-8")


def check_frontend(url: str, *, timeout: float = 10.0) -> CheckResult:
    try:
        status, content_type, body = fetch(url, timeout=timeout)
    except (URLError, TimeoutError) as error:
        return CheckResult("frontend", False, f"connection failed: {error}")
    markers = ("ARTECO", "Registrar vehículo autorizado")
    ok = status == 200 and "text/html" in content_type and all(marker in body for marker in markers)
    return CheckResult("frontend", ok, f"HTTP {status}; content-type={content_type or 'unknown'}")


def check_demo_api(url: str, *, timeout: float = 10.0) -> CheckResult:
    separator = "&" if "?" in url else "?"
    probe_url = f"{url}{separator}plate=SMOKE000"
    try:
        status, _content_type, body = fetch(probe_url, timeout=timeout)
    except (URLError, TimeoutError) as error:
        return CheckResult("demo-api", False, f"connection failed: {error}")
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        return CheckResult("demo-api", False, f"HTTP {status}; response is not JSON")
    ok = status == 200 and "events" in payload and isinstance(payload["events"], list)
    return CheckResult("demo-api", ok, f"HTTP {status}; events={len(payload.get('events', []))}")


def run(frontend_url: str, api_url: str, *, timeout: float = 10.0) -> list[CheckResult]:
    return [check_frontend(frontend_url, timeout=timeout), check_demo_api(api_url, timeout=timeout)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frontend-url", required=True)
    parser.add_argument("--api-url", required=True, help="DEV demo vehicle-access endpoint")
    parser.add_argument("--timeout", type=float, default=10.0)
    args = parser.parse_args(argv)
    results = run(args.frontend_url, args.api_url, timeout=args.timeout)
    for result in results:
        print(f"[{'PASS' if result.ok else 'FAIL'}] {result.name}: {result.detail}")
    return 0 if all(result.ok for result in results) else 1


if __name__ == "__main__":
    sys.exit(main())
