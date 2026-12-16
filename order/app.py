import math
import os
import sqlite3
import time
from functools import wraps
from pathlib import Path
from threading import Lock

import requests
from flask import Flask, jsonify, request

DB_PATH = Path(os.environ.get("ORDER_DB_PATH", Path(__file__).with_name("orders.db")))
CATALOG_URLS = [url.strip().rstrip("/") for url in os.environ.get(
    "CATALOG_URLS", os.environ.get("CATALOG_URL", "http://127.0.0.1:5001")
).split(",") if url.strip()]
CATALOG_WRITE_URL = os.environ.get("CATALOG_WRITE_URL", CATALOG_URLS[0]).rstrip("/")
PEER_URL = os.environ.get("ORDER_PEER_URL", "").rstrip("/")
SYNC_FROM_URL = os.environ.get("ORDER_SYNC_FROM_URL", "").rstrip("/")
app = Flask(__name__)
purchase_lock = Lock()
catalog_position = 0
catalog_position_lock = Lock()


def serialize_purchases(function):
    """Serialize purchases handled by this order-service process."""
    @wraps(function)
    def wrapped(*args, **kwargs):
        with purchase_lock:
            return function(*args, **kwargs)

    return wrapped


def initialize_database():
    with sqlite3.connect(DB_PATH) as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                item_number INTEGER NOT NULL,
                book_title TEXT NOT NULL,
                price REAL NOT NULL,
                purchased_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)


def choose_catalog():
    """Round-robin catalog reads across available replicas."""
    global catalog_position
    with catalog_position_lock:
        start = catalog_position % len(CATALOG_URLS)
        catalog_position += 1
    for offset in range(len(CATALOG_URLS)):
        candidate = CATALOG_URLS[(start + offset) % len(CATALOG_URLS)]
        try:
            if requests.get(f"{candidate}/health", timeout=1).ok:
                return candidate
        except requests.RequestException:
            continue
    return None


def sync_from_primary():
    """Copy the existing order history into a newly created replica."""
    if not SYNC_FROM_URL:
        return
    for _ in range(20):
        try:
            response = requests.get(f"{SYNC_FROM_URL}/replica/orders", timeout=2)
            if response.ok:
                orders = response.json()
                with sqlite3.connect(DB_PATH) as connection:
                    connection.executemany("""
                        INSERT OR IGNORE INTO orders
                            (id, item_number, book_title, price, purchased_at)
                        VALUES (?, ?, ?, ?, ?)
                    """, [(order["id"], order["item_number"], order["book_title"],
                           order["price"], order["purchased_at"]) for order in orders])
                print(f"Synchronized {len(orders)} existing orders from primary.")
                return
        except (requests.RequestException, ValueError):
            pass
        time.sleep(1)
    raise RuntimeError("Could not synchronize order history from primary")


@app.get("/health")
def health():
    return jsonify({"status": "ok", "service": "order"})


@app.get("/orders")
def list_orders():
    """Return persisted orders, newest first."""
    with sqlite3.connect(DB_PATH) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            """
            SELECT id, item_number, book_title, price, purchased_at
            FROM orders
            ORDER BY id DESC
            """
        ).fetchall()

    return jsonify([dict(row) for row in rows])


@app.get("/replica/orders")
def export_orders():
    with sqlite3.connect(DB_PATH) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            "SELECT id, item_number, book_title, price, purchased_at FROM orders ORDER BY id"
        ).fetchall()
    return jsonify([dict(row) for row in rows])


@app.post("/replica/order")
def replicate_order():
    """Persist one order received from the other order replica."""
    order = request.get_json(silent=True)
    required = {"id", "item_number", "book_title", "price", "purchased_at"}
    if not isinstance(order, dict) or not required.issubset(order):
        return jsonify({"error": "Invalid replicated order"}), 400
    with sqlite3.connect(DB_PATH) as connection:
        connection.execute("""
            INSERT OR IGNORE INTO orders (id, item_number, book_title, price, purchased_at)
            VALUES (?, ?, ?, ?, ?)
        """, (order["id"], order["item_number"], order["book_title"],
              order["price"], order["purchased_at"]))
    return jsonify({"replicated": order["id"]}), 200


@app.post("/purchase/<int:item_number>")
@serialize_purchases
def purchase_book(item_number):
    catalog_url = choose_catalog()
    if catalog_url is None:
        return jsonify({"error": "Catalog service is unavailable"}), 503

    try:
        catalog_response = requests.get(
            f"{catalog_url}/info/{item_number}",
            timeout=5,
        )
    except requests.RequestException:
        return jsonify({"error": "Catalog service is unavailable"}), 503

    if catalog_response.status_code == 404:
        return jsonify({"error": "Book not found"}), 404
    if catalog_response.status_code != 200:
        return jsonify({"error": "Catalog service returned an error"}), 502

    try:
        book = catalog_response.json()
    except ValueError:
        return jsonify({"error": "Catalog returned invalid JSON"}), 502

    if not isinstance(book, dict):
        return jsonify({"error": "Catalog returned invalid book details"}), 502

    quantity = book.get("quantity")
    title = book.get("title")
    price = book.get("price")
    valid_price = (
        isinstance(price, (int, float))
        and not isinstance(price, bool)
        and math.isfinite(price)
        and price >= 0
    )
    if (
        isinstance(quantity, bool)
        or not isinstance(quantity, int)
        or not isinstance(title, str)
        or not title.strip()
        or not valid_price
    ):
        return jsonify({"error": "Catalog returned invalid book details"}), 502

    if quantity <= 0:
        return jsonify({"error": "Book is out of stock"}), 409

    # Inventory decrement is an atomic write on the primary catalog replica;
    # that replica invalidates the cache and mirrors the write to its peer.
    try:
        update_response = requests.post(
            f"{CATALOG_WRITE_URL}/decrement/{item_number}",
            timeout=5,
        )
    except requests.RequestException:
        return jsonify({"error": "Could not update catalog stock"}), 503

    if update_response.status_code == 404:
        return jsonify({"error": "Book not found"}), 404
    if update_response.status_code == 409:
        return jsonify({"error": "Book is out of stock"}), 409
    if update_response.status_code != 200:
        return jsonify({"error": "Catalog could not update stock"}), 502

    try:
        updated_book = update_response.json()
        remaining_stock = updated_book["quantity"]
        title = updated_book["title"]
        price = updated_book["price"]
    except (ValueError, KeyError, TypeError):
        return jsonify({"error": "Catalog returned invalid stock update"}), 502

    order_id = time.time_ns()
    purchased_at = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
    order_data = {
        "id": order_id,
        "item_number": item_number,
        "book_title": title,
        "price": price,
        "purchased_at": purchased_at,
    }

    try:
        with sqlite3.connect(DB_PATH) as connection:
            cursor = connection.execute(
                """
                INSERT INTO orders (id, item_number, book_title, price, purchased_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (order_id, item_number, title, price, purchased_at),
            )
    except sqlite3.Error:
        app.logger.exception("Could not save order after updating catalog stock")
        return jsonify({"error": "Stock was updated but the order could not be saved"}), 500

    if PEER_URL:
        try:
            peer_response = requests.post(f"{PEER_URL}/replica/order", json=order_data, timeout=5)
            if not peer_response.ok:
                raise requests.RequestException(f"Peer returned HTTP {peer_response.status_code}")
        except requests.RequestException:
            app.logger.exception("Order was written locally but could not be replicated")
            return jsonify({"error": "Order saved locally but replica synchronization failed"}), 503

    print(f"bought book {title}", flush=True)
    return jsonify({
        "order_id": order_id,
        "item_number": item_number,
        "title": title,
        "price": price,
        "remaining_stock": remaining_stock,
    }), 201


if __name__ == "__main__":
    initialize_database()
    sync_from_primary()
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5002")), debug=False)
