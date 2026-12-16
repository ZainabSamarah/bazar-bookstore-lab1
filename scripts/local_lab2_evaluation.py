"""Run five local Flask services against disposable databases and measure Lab 2."""

import importlib.util
import contextlib
import io
import json
import logging
import platform
import statistics
import tempfile
import threading
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from werkzeug.serving import make_server

ROOT = Path(__file__).resolve().parents[1]


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def call(url, method="GET", body=None):
    data = None if body is None else json.dumps(body).encode()
    headers = {} if data is None else {"Content-Type": "application/json"}
    try:
        with urlopen(Request(url, data=data, headers=headers, method=method), timeout=10) as response:
            return response.status, json.loads(response.read().decode())
    except HTTPError as error:
        return error.code, json.loads(error.read().decode())


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def measured_call(url, method="GET", body=None, expected=200):
    started = time.perf_counter()
    status, payload = call(url, method, body)
    elapsed_ms = (time.perf_counter() - started) * 1000
    require(status == expected, f"{method} {url} returned {status}, expected {expected}: {payload}")
    return elapsed_ms


def average(values):
    return round(statistics.mean(values), 3)


def measure_once(base_url, catalog_url, item, iterations):
    info_url = f"{base_url}/info/{item}"
    uncached = [measured_call(f"{info_url}?cache=off") for _ in range(iterations)]
    measured_call(f"{base_url}/cache/clear", "POST")
    measured_call(info_url)  # warm the cache
    cached = [measured_call(info_url) for _ in range(iterations)]

    stock = {"quantity": iterations + 2}
    measured_call(f"{catalog_url}/update/{item}", "PUT", stock)
    updates = [measured_call(f"{catalog_url}/update/{item}", "PUT", stock)
               for _ in range(iterations)]
    post_invalidation = []
    for _ in range(iterations):
        post_invalidation.append(measured_call(info_url))
        measured_call(f"{catalog_url}/update/{item}", "PUT", stock)
    purchases = [measured_call(f"{base_url}/purchase/{item}", "POST", expected=201)
                 for _ in range(iterations)]

    uncached_avg, cached_avg = statistics.mean(uncached), statistics.mean(cached)
    reduction = (uncached_avg - cached_avg) / uncached_avg * 100 if uncached_avg else 0
    return {
        "iterations": iterations,
        "uncached_read_average_ms": round(uncached_avg, 3),
        "cached_read_average_ms": round(cached_avg, 3),
        "cached_read_latency_reduction_percent": round(reduction, 2),
        "catalog_update_and_invalidation_average_ms": average(updates),
        "post_invalidation_read_average_ms": average(post_invalidation),
        "purchase_average_ms": average(purchases),
    }


def run_evaluation(iterations=20, runs=3):
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    services = {
        "catalog1": load_module("eval_catalog1", ROOT / "catalog" / "app.py"),
        "catalog2": load_module("eval_catalog2", ROOT / "catalog" / "app.py"),
        "order1": load_module("eval_order1", ROOT / "order" / "app.py"),
        "order2": load_module("eval_order2", ROOT / "order" / "app.py"),
        "frontend": load_module("eval_frontend", ROOT / "frontend" / "app.py"),
    }
    servers = []
    threads = []
    with tempfile.TemporaryDirectory(prefix="bazar-lab2-", ignore_cleanup_errors=True) as temp_dir:
        data_dir = Path(temp_dir)
        c1, c2 = services["catalog1"], services["catalog2"]
        o1, o2 = services["order1"], services["order2"]
        front = services["frontend"]
        c1.DB_PATH, c2.DB_PATH = data_dir / "catalog1.db", data_dir / "catalog2.db"
        o1.DB_PATH, o2.DB_PATH = data_dir / "order1.db", data_dir / "order2.db"
        for catalog in (c1, c2):
            catalog.initialize_database()
        for order in (o1, o2):
            order.initialize_database()

        # Bind all five processes to temporary loopback ports; no Docker or
        # pre-existing Lab 1 database is used by this evaluation.
        for name in ("catalog1", "catalog2", "order1", "order2", "frontend"):
            server = make_server("127.0.0.1", 0, services[name].app, threaded=True)
            servers.append(server)
        urls = {name: f"http://127.0.0.1:{server.server_port}"
                for name, server in zip(("catalog1", "catalog2", "order1", "order2", "frontend"), servers)}

        front.CATALOG_URLS = [urls["catalog1"], urls["catalog2"]]
        front.ORDER_URLS = [urls["order1"], urls["order2"]]
        front.cache.clear()
        front.CACHE_MAX_ITEMS = 128
        c1.CACHE_URL = c2.CACHE_URL = urls["frontend"]
        c1.PEER_URL, c2.PEER_URL = urls["catalog2"], urls["catalog1"]
        c2.SYNC_FROM_URL = urls["catalog1"]
        for order in (o1, o2):
            order.CATALOG_URLS = [urls["catalog1"], urls["catalog2"]]
            order.CATALOG_WRITE_URL = urls["catalog1"]
        o1.PEER_URL, o2.PEER_URL = urls["order2"], urls["order1"]
        o2.SYNC_FROM_URL = urls["order1"]

        for server in servers:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            threads.append(thread)
        try:
            c2.sync_from_primary()
            o2.sync_from_primary()

            status, search = call(f"{urls['frontend']}/search/distributed%20systems")
            require(status == 200 and [book["id"] for book in search] == [1, 2, 5],
                    "New catalog search failed")
            status, empty_orders = call(f"{urls['frontend']}/orders")
            require(status == 200 and empty_orders == [],
                    "Front-end order-history route failed")
            status, first = call(f"{urls['frontend']}/info/5")
            require(status == 200 and first["quantity"] == 5, "Initial book lookup failed")
            status, cached = call(f"{urls['frontend']}/info/5")
            require(status == 200 and cached == first, "Cached lookup failed")
            status, purchase = call(f"{urls['frontend']}/purchase/5", "POST")
            require(status == 201 and purchase["remaining_stock"] == 4,
                    "Purchase did not decrement stock")
            for name in ("catalog1", "catalog2"):
                code, replica_book = call(f"{urls[name]}/info/5")
                require(code == 200 and replica_book["quantity"] == 4,
                        f"{name} stock did not replicate")
            code, refreshed = call(f"{urls['frontend']}/info/5")
            require(code == 200 and refreshed["quantity"] == 4,
                    "Cache was stale after purchase")
            orders = [call(f"{urls[name]}/orders")[1] for name in ("order1", "order2")]
            require(len(orders[0]) == len(orders[1]) == 1,
                    "Order history did not replicate")
            status, frontend_orders = call(f"{urls['frontend']}/orders")
            require(status == 200 and len(frontend_orders) == 1,
                    "Front-end order history is not available")

            _, update = call(f"{urls['catalog1']}/update/5", "PUT", {"quantity": 0})
            require("quantity" in update, "Catalog update failed")
            status, out_of_stock = call(f"{urls['frontend']}/purchase/5", "POST")
            require(status == 409, "Out-of-stock purchase was not rejected")
            for name in ("order1", "order2"):
                require(len(call(f"{urls[name]}/orders")[1]) == 1,
                        "Rejected purchase was incorrectly recorded")

            measurements = []
            for run in range(1, runs + 1):
                measurements.append({
                    "run": run,
                    **measure_once(urls["frontend"], urls["catalog1"], 5, iterations),
                })

            return {
                "verification": {
                    "catalog_search_ids": [book["id"] for book in search],
                    "initial_stock": first["quantity"],
                    "stock_after_purchase_on_both_catalog_replicas": 4,
                    "cache_refreshed_after_purchase": refreshed["quantity"] == 4,
                    "orders_on_both_replicas": [len(orders[0]), len(orders[1])],
                    "frontend_order_history_count": len(frontend_orders),
                    "out_of_stock_status": 409,
                    "out_of_stock_order_count_unchanged": True,
                },
                "measurements": measurements,
                "environment": {
                    "platform": platform.platform(),
                    "python": platform.python_version(),
                    "measurement_mode": "five local Flask HTTP services, in one process, temporary SQLite databases; Docker networking and host-to-container latency excluded",
                    "iterations_per_run": iterations,
                },
            }
        finally:
            for server in servers:
                server.shutdown()
            for thread in threads:
                thread.join(timeout=2)
            for server in servers:
                server.server_close()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iterations", type=int, default=20)
    parser.add_argument("--runs", type=int, default=3)
    args = parser.parse_args()
    # Keep the saved JSON clean while suppressing Flask's example purchase prints.
    with contextlib.redirect_stdout(io.StringIO()):
        result = run_evaluation(args.iterations, args.runs)
    print(json.dumps(result, indent=2))
