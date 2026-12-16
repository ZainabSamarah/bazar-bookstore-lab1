"""Measure cache reads, purchases, invalidation, and catalog write latency."""

import argparse
import json
import statistics
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def call(url, method="GET", body=None):
    data = None if body is None else json.dumps(body).encode("utf-8")
    headers = {} if data is None else {"Content-Type": "application/json"}
    started = time.perf_counter()
    try:
        with urlopen(Request(url, data=data, headers=headers, method=method), timeout=15) as response:
            response.read()
            return (time.perf_counter() - started) * 1000, response.status
    except HTTPError as error:
        error.read()
        return (time.perf_counter() - started) * 1000, error.code


def average(values):
    return round(statistics.mean(values), 3)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--catalog-url", default="http://127.0.0.1:5001")
    parser.add_argument("--item", type=int, default=5)
    parser.add_argument("--iterations", type=int, default=20)
    args = parser.parse_args()
    if args.iterations < 1:
        parser.error("--iterations must be at least 1")

    base = args.base_url.rstrip("/")
    catalog = args.catalog_url.rstrip("/")
    info_url = f"{base}/info/{args.item}"

    uncached_reads = []
    for _ in range(args.iterations):
        elapsed, status = call(f"{info_url}?cache=off")
        if status != 200:
            raise SystemExit(f"Uncached info request failed with HTTP {status}")
        uncached_reads.append(elapsed)

    call(f"{base}/cache/clear", method="POST")
    elapsed, status = call(info_url)
    if status != 200:
        raise SystemExit(f"Cache warm-up failed with HTTP {status}")
    warm_reads = []
    for _ in range(args.iterations):
        elapsed, status = call(info_url)
        if status != 200:
            raise SystemExit(f"Cached info request failed with HTTP {status}")
        warm_reads.append(elapsed)

    # Ensure enough stock for the measured purchase requests.
    _, status = call(
        f"{catalog}/update/{args.item}", "PUT",
        {"quantity": args.iterations + 2},
    )
    if status != 200:
        raise SystemExit(f"Stock setup failed with HTTP {status}")

    update_times = []
    for _ in range(args.iterations):
        elapsed, status = call(
            f"{catalog}/update/{args.item}", "PUT",
            {"quantity": args.iterations + 2},
        )
        if status != 200:
            raise SystemExit(f"Catalog update failed with HTTP {status}")
        update_times.append(elapsed)

    post_invalidation_times = []
    for _ in range(args.iterations):
        elapsed, status = call(info_url)
        if status != 200:
            raise SystemExit(f"Post-invalidation read failed with HTTP {status}")
        post_invalidation_times.append(elapsed)
        # The read is cached again; invalidate before the next measured miss.
        call(f"{catalog}/update/{args.item}", "PUT", {"quantity": args.iterations + 2})

    purchase_times = []
    for _ in range(args.iterations):
        elapsed, status = call(f"{base}/purchase/{args.item}", method="POST")
        if status != 201:
            raise SystemExit(f"Purchase failed with HTTP {status}")
        purchase_times.append(elapsed)

    uncached_average = statistics.mean(uncached_reads)
    warm_average = statistics.mean(warm_reads)
    improvement = (
        (uncached_average - warm_average) / uncached_average * 100
        if uncached_average else 0
    )
    print(json.dumps({
        "iterations": args.iterations,
        "uncached_read_average_ms": round(uncached_average, 3),
        "cached_read_average_ms": round(warm_average, 3),
        "cached_read_latency_reduction_percent": round(improvement, 2),
        "catalog_update_and_invalidation_average_ms": average(update_times),
        "post_invalidation_read_average_ms": average(post_invalidation_times),
        "purchase_average_ms": average(purchase_times),
    }, indent=2))


if __name__ == "__main__":
    main()
