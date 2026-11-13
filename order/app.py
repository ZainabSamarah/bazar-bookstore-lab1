import math
import os
import sqlite3
from functools import wraps
from pathlib import Path
from threading import Lock

import requests
from flask import Flask, jsonify

DB_PATH = Path(os.environ.get("ORDER_DB_PATH", Path(__file__).with_name("orders.db")))
CATALOG_URL = os.environ.get("CATALOG_URL", "http://127.0.0.1:5001").rstrip("/")
app = Flask(__name__)
purchase_lock = Lock()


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


@app.post("/purchase/<int:item_number>")
@serialize_purchases
def purchase_book(item_number):
    try:
        catalog_response = requests.get(
            f"{CATALOG_URL}/info/{item_number}",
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

    remaining_stock = quantity - 1
    try:
        update_response = requests.put(
            f"{CATALOG_URL}/update/{item_number}",
            json={"quantity": remaining_stock},
            timeout=5,
        )
    except requests.RequestException:
        return jsonify({"error": "Could not update catalog stock"}), 503

    if update_response.status_code == 404:
        return jsonify({"error": "Book not found"}), 404
    if update_response.status_code != 200:
        return jsonify({"error": "Catalog could not update stock"}), 502

    try:
        with sqlite3.connect(DB_PATH) as connection:
            cursor = connection.execute(
                """
                INSERT INTO orders (item_number, book_title, price)
                VALUES (?, ?, ?)
                """,
                (item_number, title, price),
            )
            order_id = cursor.lastrowid
    except sqlite3.Error:
        app.logger.exception("Could not save order after updating catalog stock")
        return jsonify({"error": "Stock was updated but the order could not be saved"}), 500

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
    app.run(host="0.0.0.0", port=5002, debug=False)
