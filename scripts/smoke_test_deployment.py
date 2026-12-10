
#!/usr/bin/env python3
"""Read-only smoke checks for ARTECO."""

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


def fetch(url: str, *, timeout: float = 10.0):
    request = Request(
        url,
        headers={"User-Agent": "arteco-smoke-test/2.0"}
    )

    try:
        with urlopen(request, timeout=timeout) as response:
            return (
                response.status,
                response.headers.get("Content-Type", ""),
                response.read().decode("utf-8")
            )
    except HTTPError as error:
        return (
            error.code,
            error.headers.get("Content-Type", ""),
            error.read().decode("utf-8")
        )


def check_frontend(url: str, *, timeout: float = 10.0):
    try:
        status, content_type, body = fetch(url, timeout=timeout)
    except (URLError, TimeoutError) as error:
        return CheckResult("frontend", False, str(error))

    markers = (
        "ARTECO",
        "Registrar vehículo autorizado",
        "Iniciar sesión"
    )

    ok = (
        status == 200
        and "text/html" in content_type
        and all(marker in body for marker in markers)
    )

    return CheckResult("frontend", ok, f"HTTP {status}")


def check_status(name, url, expected_status, *, timeout=10.0):
    try:
        status, content_type, body = fetch(url, timeout=timeout)
        payload = json.loads(body)

        expected_message = {
            401: "Unauthorized",
            404: "Not Found"
        }[expected_status]

        ok = (
            status == expected_status
            and "application/json" in content_type
            and isinstance(payload, dict)
            and payload.get("message") == expected_message
        )

        return CheckResult(
            name,
            ok,
            f"HTTP {status}; expected {expected_status}"
        )

    except (URLError, TimeoutError, ValueError) as error:
        return CheckResult(name, False, str(error))


def check_protected_api(url: str, *, timeout: float = 10.0):
    return check_status(
        "protected-api",
        url,
        401,
        timeout=timeout
    )


def check_removed_demo(url: str, *, timeout: float = 10.0):
    demo_url = url.rstrip("/").rsplit("/", 1)[0] + "/demo/vehicle-access"

    return check_status(
        "removed-demo",
        demo_url,
        404,
        timeout=timeout
    )


def run(frontend_url: str, api_url: str, *, timeout: float = 10.0):
    return [
        check_frontend(frontend_url, timeout=timeout),
        check_protected_api(api_url, timeout=timeout),
        check_removed_demo(api_url, timeout=timeout)
    ]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frontend-url", required=True)
    parser.add_argument("--api-url", required=True)
    parser.add_argument("--timeout", type=float, default=10.0)

    args = parser.parse_args(argv)

    results = run(
        args.frontend_url,
        args.api_url,
        timeout=args.timeout
    )

    for result in results:
        print(
            f"[{'PASS' if result.ok else 'FAIL'}] "
            f"{result.name}: {result.detail}"
        )

    return 0 if all(result.ok for result in results) else 1


if __name__ == "__main__":
    sys.exit(main())
