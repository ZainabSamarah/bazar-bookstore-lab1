import os
import sqlite3
import time
from functools import wraps
from pathlib import Path
from threading import Lock

import requests
from flask import Flask, jsonify, request
DB_PATH = Path(os.environ.get("CATALOG_DB_PATH", Path(__file__).with_name("catalog.db")))
CACHE_URL = os.environ.get("CACHE_URL", "http://127.0.0.1:5000").rstrip("/")
PEER_URL = os.environ.get("CATALOG_PEER_URL", "").rstrip("/")
SYNC_FROM_URL = os.environ.get("CATALOG_SYNC_FROM_URL", "").rstrip("/")
app = Flask(__name__)
write_lock = Lock()


def serialize_inventory_access(function):
    """Keep info reads outside the interval between invalidation and commit."""
    @wraps(function)
    def wrapped(*args, **kwargs):
        with write_lock:
            return function(*args, **kwargs)
    return wrapped

BOOKS = [
    (1, "How to get a good grade in DOS in 40 minutes a day", "distributed systems", 40, 5),
    (2, "RPCs for Noobs", "distributed systems", 50, 5),
    (3, "Xen and the Art of Surviving Undergraduate School", "undergraduate school", 45, 5),
    (4, "Cooking for the Impatient Undergrad", "undergraduate school", 35, 5),
    (5, "How to finish Project 3 on time", "distributed systems", 55, 5),
    (6, "Why theory classes are so hard.", "computer science", 45, 5),
    (7, "Spring in the Pioneer Valley", "fiction", 30, 5),
]


def initialize_database():
    """Create the book table and seed it only when it is empty."""
    with sqlite3.connect(DB_PATH) as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS books (
                id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                topic TEXT NOT NULL,
                price REAL NOT NULL,
                quantity INTEGER NOT NULL CHECK (quantity >= 0)
            )
        """)

        # Add any missing Lab 2 books without resetting data already in the catalog.
        cursor = connection.executemany(
            """
            INSERT OR IGNORE INTO books (id, title, topic, price, quantity)
            VALUES (?, ?, ?, ?, ?)
            """,
            BOOKS,
        )
        print(f"Catalog contains seven books ({cursor.rowcount} added).")


def sync_from_primary():
    """Copy the existing catalog state into a newly created replica."""
    if not SYNC_FROM_URL:
        return
    for _ in range(20):
        try:
            response = requests.get(f"{SYNC_FROM_URL}/replica/export", timeout=2)
            if response.ok:
                books = response.json()
                with sqlite3.connect(DB_PATH) as connection:
                    connection.executemany("""
                        INSERT INTO books (id, title, topic, price, quantity)
                        VALUES (?, ?, ?, ?, ?)
                        ON CONFLICT(id) DO UPDATE SET title=excluded.title,
                            topic=excluded.topic, price=excluded.price,
                            quantity=excluded.quantity
                    """, [(book["id"], book["title"], book["topic"],
                           book["price"], book["quantity"]) for book in books])
                print(f"Synchronized {len(books)} books from catalog primary.")
                return
        except (requests.RequestException, ValueError, KeyError, sqlite3.Error):
            pass
        time.sleep(1)
    raise RuntimeError("Could not synchronize new catalog replica from primary")


@app.get("/replica/export")
def export_books():
    with sqlite3.connect(DB_PATH) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            "SELECT id, title, topic, price, quantity FROM books ORDER BY id"
        ).fetchall()
    return jsonify([dict(row) for row in rows])


@app.get("/search/<path:topic>")
def search_books(topic):
    """Return the catalog entries assigned to a topic."""
    with sqlite3.connect(DB_PATH) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            """
            SELECT id, title
            FROM books
            WHERE lower(topic) = lower(?)
            ORDER BY id
            """,
            (topic.strip(),),
        ).fetchall()

    return jsonify([
        {"id": row["id"], "title": row["title"]}
        for row in rows
    ])


@app.get("/health")
def health():
    return jsonify({"status": "ok", "service": "catalog"})


@app.get("/info/<int:item_number>")
@serialize_inventory_access
def book_info(item_number):
    """Return the current price and stock for one book."""
    with sqlite3.connect(DB_PATH) as connection:
        row = connection.execute(
            """
            SELECT title, quantity, price
            FROM books
            WHERE id = ?
            """,
            (item_number,),
        ).fetchone()

    if row is None:
        return jsonify({"error": "Book not found"}), 404

    title, quantity, price = row
    return jsonify({
        "title": title,
        "quantity": quantity,
        "price": price,
    })
@app.put("/update/<int:item_number>")
@serialize_inventory_access
def update_book(item_number):
    """Update a book's price and/or absolute stock quantity."""
    data = request.get_json(silent=True)

    if not isinstance(data, dict) or not data:
        return jsonify({"error": "Send price and/or quantity as JSON"}), 400

    allowed_fields = {"price", "quantity"}
    if not set(data).issubset(allowed_fields):
        return jsonify({"error": "Only price and quantity can be updated"}), 400

    if "price" in data:
        price = data["price"]
        if isinstance(price, bool) or not isinstance(price, (int, float)) or price < 0:
            return jsonify({"error": "price must be a non-negative number"}), 400

    if "quantity" in data:
        quantity = data["quantity"]
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 0:
            return jsonify({"error": "quantity must be a non-negative integer"}), 400

    assignments = []
    values = []

    for field in ("price", "quantity"):
        if field in data:
            assignments.append(f"{field} = ?")
            values.append(data[field])

    # Reject unknown items before asking the front end to invalidate anything.
    with sqlite3.connect(DB_PATH) as connection:
        exists = connection.execute(
            "SELECT 1 FROM books WHERE id = ?", (item_number,)
        ).fetchone()
    if exists is None:
        return jsonify({"error": "Book not found"}), 404

    # Fail closed so a write cannot leave stale book information in the cache.
    try:
        invalidation = requests.post(
            f"{CACHE_URL}/invalidate/{item_number}", timeout=3
        )
    except requests.RequestException:
        app.logger.exception("Could not invalidate front-end cache")
        return jsonify({"error": "Cache invalidation failed; update aborted"}), 503
    if not invalidation.ok:
        return jsonify({"error": "Cache invalidation failed; update aborted"}), 503

    if PEER_URL:
        try:
            peer_response = requests.put(
                f"{PEER_URL}/replica/update/{item_number}", json=data, timeout=5
            )
            if not peer_response.ok:
                return jsonify({"error": "Peer replica rejected update; write aborted"}), 503
        except requests.RequestException:
            app.logger.exception("Catalog peer unavailable; update aborted")
            return jsonify({"error": "Peer replica unavailable; update aborted"}), 503

    values.append(item_number)

    with sqlite3.connect(DB_PATH) as connection:
        cursor = connection.execute(
            f"UPDATE books SET {', '.join(assignments)} WHERE id = ?",
            values,
        )

        if cursor.rowcount == 0:
            return jsonify({"error": "Book not found"}), 404

        row = connection.execute(
            "SELECT title, quantity, price FROM books WHERE id = ?",
            (item_number,),
        ).fetchone()

    title, quantity, price = row
    return jsonify({
        "title": title,
        "quantity": quantity,
        "price": price,
    })


@app.put("/replica/update/<int:item_number>")
@serialize_inventory_access
def apply_replica_update(item_number):
    """Invalidate this cache and apply a peer's catalog write without forwarding it."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not data or not set(data).issubset({"price", "quantity"}):
        return jsonify({"error": "Send price and/or quantity as JSON"}), 400
    if "price" in data and (
        isinstance(data["price"], bool)
        or not isinstance(data["price"], (int, float))
        or data["price"] < 0
    ):
        return jsonify({"error": "price must be a non-negative number"}), 400
    if "quantity" in data and (
        isinstance(data["quantity"], bool)
        or not isinstance(data["quantity"], int)
        or data["quantity"] < 0
    ):
        return jsonify({"error": "quantity must be a non-negative integer"}), 400

    try:
        invalidation = requests.post(f"{CACHE_URL}/invalidate/{item_number}", timeout=3)
        if not invalidation.ok:
            return jsonify({"error": "Cache invalidation failed; replica write aborted"}), 503
    except requests.RequestException:
        return jsonify({"error": "Cache unavailable; replica write aborted"}), 503
    with sqlite3.connect(DB_PATH) as connection:
        assignments = [f"{key} = ?" for key in data]
        values = list(data.values()) + [item_number]
        cursor = connection.execute(
            f"UPDATE books SET {', '.join(assignments)} WHERE id = ?", values
        )
        if cursor.rowcount == 0:
            return jsonify({"error": "Book not found"}), 404
    return jsonify({"replicated": item_number})


def invalidate_book(item_number):
    """Push cache invalidation before any catalog replica changes this book."""
    try:
        response = requests.post(f"{CACHE_URL}/invalidate/{item_number}", timeout=3)
        if response.ok:
            return None
    except requests.RequestException:
        app.logger.exception("Could not invalidate front-end cache")
    return jsonify({"error": "Cache invalidation failed; write aborted"}), 503


@app.post("/decrement/<int:item_number>")
@serialize_inventory_access
def decrement_stock(item_number):
    """Atomically reserve one item and synchronously mirror the new quantity."""
    with sqlite3.connect(DB_PATH) as connection:
        row = connection.execute(
            "SELECT title, quantity, price FROM books WHERE id = ?", (item_number,)
        ).fetchone()
    if row is None:
        return jsonify({"error": "Book not found"}), 404
    title, quantity, price = row
    if quantity <= 0:
        return jsonify({"error": "Book is out of stock"}), 409
    remaining = quantity - 1

    invalidation_error = invalidate_book(item_number)
    if invalidation_error:
        return invalidation_error
    if PEER_URL:
        try:
            peer_response = requests.put(
                f"{PEER_URL}/replica/quantity/{item_number}",
                json={"quantity": remaining}, timeout=5,
            )
            if not peer_response.ok:
                return jsonify({"error": "Peer replica rejected stock update"}), 503
        except requests.RequestException:
            return jsonify({"error": "Peer replica unavailable; stock update aborted"}), 503
    with sqlite3.connect(DB_PATH) as connection:
        connection.execute("UPDATE books SET quantity = ? WHERE id = ?", (remaining, item_number))
    return jsonify({"title": title, "quantity": remaining, "price": price})


@app.put("/replica/quantity/<int:item_number>")
@serialize_inventory_access
def apply_replica_quantity(item_number):
    data = request.get_json(silent=True)
    quantity = data.get("quantity") if isinstance(data, dict) else None
    if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 0:
        return jsonify({"error": "quantity must be a non-negative integer"}), 400
    invalidation_error = invalidate_book(item_number)
    if invalidation_error:
        return invalidation_error
    with sqlite3.connect(DB_PATH) as connection:
        cursor = connection.execute(
            "UPDATE books SET quantity = ? WHERE id = ?", (quantity, item_number)
        )
        if cursor.rowcount == 0:
            return jsonify({"error": "Book not found"}), 404
    return jsonify({"replicated": item_number, "quantity": quantity})

if __name__ == "__main__":
    initialize_database()
    sync_from_primary()
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5001")), debug=False)
