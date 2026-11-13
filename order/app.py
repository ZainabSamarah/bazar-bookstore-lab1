import sqlite3
from pathlib import Path

from flask import Flask

DB_PATH = Path(__file__).with_name("orders.db")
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

    print("Order database initialized.")


if __name__ == "__main__":
    initialize_database()
    app.run(host="0.0.0.0", port=5002, debug=True)