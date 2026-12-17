"""Front-end API that routes user requests to catalog and order services."""

import os
from collections import OrderedDict
from threading import RLock
from urllib.parse import quote

import requests
from flask import Flask, jsonify, request

CATALOG_URLS = [url.strip().rstrip("/") for url in os.environ.get(
    "CATALOG_URLS", os.environ.get("CATALOG_URL", "http://127.0.0.1:5001")
).split(",") if url.strip()]
ORDER_URLS = [url.strip().rstrip("/") for url in os.environ.get(
    "ORDER_URLS", os.environ.get("ORDER_URL", "http://127.0.0.1:5002")
).split(",") if url.strip()]
CACHE_MAX_ITEMS = max(0, int(os.environ.get("CACHE_MAX_ITEMS", "128")))

app = Flask(__name__)
cache = OrderedDict()
cache_lock = RLock()
cache_epoch = 0  # One generation counter, independent of the number of books.
replica_lock = RLock()
replica_positions = {"catalog": 0, "order": 0}


def forward_request(method, url):
    """Forward a request and return the upstream JSON and status code."""
    try:
        response = requests.request(method, url, timeout=10)
    except requests.RequestException:
        app.logger.exception("Could not reach a backend service")
        return jsonify({"error": "A backend service is unavailable"}), 503

    try:
        payload = response.json()
    except ValueError:
        app.logger.error("Backend service returned invalid JSON from %s", url)
        return jsonify({"error": "A backend service returned invalid JSON"}), 502

    return jsonify(payload), response.status_code


def cached_catalog_get(key, url, use_cache=True):
    """Serve a catalog read from LRU storage or fetch it from a replica."""
    if use_cache:
        with cache_lock:
            read_epoch = cache_epoch
            if key in cache:
                cache.move_to_end(key)
                app.logger.info("Catalog cache hit: %s", key)
                return jsonify(cache[key]), 200

    app.logger.info("Catalog cache %s: %s", "miss" if use_cache else "bypassed", key)
    replica = next_healthy_replica("catalog", CATALOG_URLS)
    if replica is None:
        return jsonify({"error": "Catalog service is unavailable"}), 503
    try:
        response = requests.get(f"{replica}{url}", timeout=10)
    except requests.RequestException:
        app.logger.exception("Could not reach catalog service")
        return jsonify({"error": "A backend service is unavailable"}), 503
    try:
        payload = response.json()
    except ValueError:
        return jsonify({"error": "A backend service returned invalid JSON"}), 502

    if use_cache and response.status_code == 200 and CACHE_MAX_ITEMS:
        with cache_lock:
            # A delayed HTTP response must not undo an intervening invalidation.
            if read_epoch != cache_epoch:
                return jsonify(payload), response.status_code
            cache[key] = payload
            cache.move_to_end(key)
            while len(cache) > CACHE_MAX_ITEMS:
                evicted_key, _ = cache.popitem(last=False)
                app.logger.info("Evicted least-recently-used entry: %s", evicted_key)
    return jsonify(payload), response.status_code


@app.get("/health")
def health():
    return jsonify({"status": "ok", "service": "frontend"})


@app.get("/search/<path:topic>")
def search(topic):
    encoded_topic = quote(topic, safe="")
    app.logger.info("Searching catalog for topic: %s", topic)
    return cached_catalog_get(
        ("search", topic.strip().casefold()), f"/search/{encoded_topic}"
    )


@app.get("/info/<int:item_number>")
def book_info(item_number):
    app.logger.info("Requesting catalog information for book %s", item_number)
    bypass_cache = request.args.get("cache", "on").casefold() == "off"
    return cached_catalog_get(
        ("info", item_number), f"/info/{item_number}", use_cache=not bypass_cache
    )


@app.post("/purchase/<int:item_number>")
def purchase(item_number):
    app.logger.info("Forwarding purchase request for book %s", item_number)
    replica = next_healthy_replica("order", ORDER_URLS)
    if replica is None:
        return jsonify({"error": "Order service is unavailable"}), 503
    return forward_request("POST", f"{replica}/purchase/{item_number}")


@app.get("/orders")
def orders():
    """Return order history from one healthy replica without caching it."""
    replica = next_healthy_replica("order", ORDER_URLS)
    if replica is None:
        return jsonify({"error": "Order service is unavailable"}), 503
    return forward_request("GET", f"{replica}/orders")


def next_healthy_replica(kind, replicas):
    """Choose a healthy service instance in round-robin order."""
    if not replicas:
        return None
    with replica_lock:
        start = replica_positions[kind] % len(replicas)
        replica_positions[kind] += 1
    for offset in range(len(replicas)):
        replica = replicas[(start + offset) % len(replicas)]
        try:
            if requests.get(f"{replica}/health", timeout=1).ok:
                app.logger.info("Selected %s replica %s", kind, replica)
                return replica
        except requests.RequestException:
            app.logger.warning("%s replica unavailable: %s", kind, replica)
    return None


@app.post("/invalidate/<int:item_number>")
def invalidate(item_number):
    """Remove one book's cached info before a catalog write."""
    global cache_epoch
    with cache_lock:
        cache_epoch += 1
        removed = cache.pop(("info", item_number), None) is not None
    app.logger.info("Invalidated info for book %s (removed=%s)", item_number, removed)
    return jsonify({"invalidated": item_number, "removed": removed})


@app.get("/cache")
def cache_stats():
    with cache_lock:
        return jsonify({"items": len(cache), "capacity": CACHE_MAX_ITEMS})


@app.post("/cache/clear")
def clear_cache():
    global cache_epoch
    with cache_lock:
        cache_epoch += 1
        cache.clear()
    return jsonify({"cleared": True})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    app.run(host="0.0.0.0", port=port, debug=False)
