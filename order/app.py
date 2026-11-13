import sqlite3
from pathlib import Path

import requests
from flask import Flask, jsonify

DB_PATH = Path(__file__).with_name("orders.db")
CATALOG_URL = "http://127.0.0.1:5001"
app = Flask(__name__)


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


@app.post("/purchase/<int:item_number>")
def purchase_book(item_number):
    catalog_response = requests.get(f"{CATALOG_URL}/info/{item_number}", timeout=5)
    if catalog_response.status_code == 404:
        return jsonify({"error": "Book not found"}), 404

    book = catalog_response.json()
    quantity = book["quantity"]
    if quantity <= 0:
        return jsonify({"error": "Book is out of stock"}), 409

    update_response = requests.put(
        f"{CATALOG_URL}/update/{item_number}",
        json={"quantity": quantity - 1},
        timeout=5,
    )
    if update_response.status_code != 200:
        return jsonify({"error": "Catalog could not update stock"}), 502

    with sqlite3.connect(DB_PATH) as connection:
        cursor = connection.execute(
            "INSERT INTO orders (item_number, book_title, price) VALUES (?, ?, ?)",
            (item_number, book["title"], book["price"]),
        )

    print(f"bought book {book['title']}")
    return jsonify({
        "order_id": cursor.lastrowid,
        "item_number": item_number,
        "title": book["title"],
        "price": book["price"],
        "remaining_stock": quantity - 1,
    }), 201


if __name__ == "__main__":
    initialize_database()
    app.run(host="0.0.0.0", port=5002, debug=True)
