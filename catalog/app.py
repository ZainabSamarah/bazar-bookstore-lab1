import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).with_name("catalog.db")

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


if __name__ == "__main__":
    initialize_database()