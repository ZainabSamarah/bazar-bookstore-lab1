import sqlite3
from pathlib import Path

from flask import Flask, jsonify

DB_PATH = Path(__file__).with_name("catalog.db")
app = Flask(__name__)

BOOKS = [
    (1, "How to get a good grade in DOS in 40 minutes a day", "distributed systems", 40, 5),
    (2, "RPCs for Noobs", "distributed systems", 50, 5),
    (3, "Xen and the Art of Surviving Undergraduate School", "undergraduate school", 45, 5),
    (4, "Cooking for the Impatient Undergrad", "undergraduate school", 35, 5),
]


def initialize_database():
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

        count = connection.execute(
            "SELECT COUNT(*) FROM books"
        ).fetchone()[0]

        if count == 0:
            connection.executemany(
                """
                INSERT INTO books (id, title, topic, price, quantity)
                VALUES (?, ?, ?, ?, ?)
                """,
                BOOKS,
            )
            print("Catalog initialized with four books.")
        else:
            print(f"Catalog already has {count} books; keeping existing data.")


@app.get("/search/<path:topic>")
def search_books(topic):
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


@app.get("/info/<int:item_number>")
def book_info(item_number):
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


if __name__ == "__main__":
    initialize_database()
    app.run(host="127.0.0.1", port=5001, debug=True)