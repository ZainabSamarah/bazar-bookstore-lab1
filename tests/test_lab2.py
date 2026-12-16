"""Focused Lab 2 checks using Flask clients and isolated SQLite files."""

import importlib.util
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def load_service(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeResponse:
    def __init__(self, payload=None, status=200):
        self.payload = payload or {}
        self.status_code = status
        self.ok = 200 <= status < 400

    def json(self):
        return self.payload


class Lab2Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = load_service("lab2_catalog", ROOT / "catalog" / "app.py")
        cls.frontend = load_service("lab2_frontend", ROOT / "frontend" / "app.py")
        cls.order = load_service("lab2_order", ROOT / "order" / "app.py")

    def setUp(self):
        # SQLite connections held by a test method can remain referenced until
        # unittest finishes tearDown on Windows; defer locked-file cleanup safely.
        self.temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        base = Path(self.temp.name)
        self.catalog.DB_PATH = base / "catalog.db"
        self.catalog.initialize_database()
        self.order.DB_PATH = base / "orders.db"
        self.order.initialize_database()
        self.frontend.cache.clear()
        self.frontend.CACHE_MAX_ITEMS = 2
        self.frontend.replica_positions = {"catalog": 0, "order": 0}
        self.catalog_client = self.catalog.app.test_client()
        self.frontend_client = self.frontend.app.test_client()
        self.order_client = self.order.app.test_client()

    def tearDown(self):
        self.temp.cleanup()

    def test_delayed_read_cannot_refill_invalidated_cache(self):
        from threading import Event
        from concurrent.futures import ThreadPoolExecutor
        started, release = Event(), Event()

        def read():
            with self.frontend.app.test_client() as client:
                return client.get("/info/5").get_json()

        def fetch(*args, **kwargs):
            if not started.is_set():
                started.set()
                self.assertTrue(release.wait(5))
                return FakeResponse({"quantity": 5})
            return FakeResponse({"quantity": 4})

        with patch.object(self.frontend, "next_healthy_replica", return_value="http://catalog"), patch.object(self.frontend.requests, "get", side_effect=fetch), ThreadPoolExecutor(1) as pool:
            pending = pool.submit(read)
            self.assertTrue(started.wait(5))
            self.frontend_client.post("/invalidate/5")
            release.set()
            self.assertEqual(pending.result()["quantity"], 5)
            self.assertEqual(read()["quantity"], 4)
            self.assertEqual(read()["quantity"], 4)

    def test_catalog_migration_preserves_existing_inventory(self):
        with sqlite3.connect(self.catalog.DB_PATH) as db:
            db.execute("DELETE FROM books WHERE id > 4")
            db.execute("UPDATE books SET quantity = 2, price = 41 WHERE id = 1")
        self.catalog.initialize_database()
        with sqlite3.connect(self.catalog.DB_PATH) as db:
            rows = db.execute("SELECT id, quantity, price FROM books ORDER BY id").fetchall()
        self.assertEqual(len(rows), 7)
        self.assertEqual(rows[0], (1, 2, 41.0))

    def test_frontend_caches_bypasses_and_invalidates_reads(self):
        calls = []

        def backend_get(url, timeout=1):
            calls.append(url)
            return FakeResponse({"title": "Book", "quantity": 4, "price": 10})

        with patch.object(self.frontend, "next_healthy_replica", return_value="http://catalog-a"), \
             patch.object(self.frontend.requests, "get", side_effect=backend_get):
            self.assertEqual(self.frontend_client.get("/info/1").status_code, 200)
            self.frontend_client.get("/info/1")
            self.assertEqual(len(calls), 1)
            self.frontend_client.get("/info/1?cache=off")
            self.assertEqual(len(calls), 2)
            self.frontend_client.post("/invalidate/1")
            self.frontend_client.get("/info/1")
            self.assertEqual(len(calls), 3)

    def test_frontend_evicts_least_recently_used_entry(self):
        calls = []

        def backend_get(url, timeout=1):
            calls.append(url)
            return FakeResponse({"title": "Book", "quantity": 4, "price": 10})

        with patch.object(self.frontend, "next_healthy_replica", return_value="http://catalog-a"), \
             patch.object(self.frontend.requests, "get", side_effect=backend_get):
            for item in (1, 2, 1, 3, 2):
                self.frontend_client.get(f"/info/{item}")
        self.assertEqual(len(calls), 4)
        self.assertEqual(list(self.frontend.cache), [("info", 3), ("info", 2)])

    def test_order_history_is_forwarded_to_order_replicas(self):
        selected = []

        def select_replica(kind, replicas):
            selected.append(kind)
            return "http://order1" if len(selected) == 1 else "http://order2"

        def forwarded(method, url):
            return self.frontend.jsonify([{"replica": url.rsplit("/", 1)[0]}]), 200

        with patch.object(self.frontend, "next_healthy_replica", side_effect=select_replica), \
             patch.object(self.frontend, "forward_request", side_effect=forwarded) as forward:
            first = self.frontend_client.get("/orders")
            second = self.frontend_client.get("/orders")
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(selected, ["order", "order"])
        self.assertEqual(forward.call_count, 2)

    def test_healthy_replica_selection_uses_round_robin(self):
        with patch.object(self.frontend.requests, "get", return_value=FakeResponse({"status": "ok"})):
            chosen = [
                self.frontend.next_healthy_replica("catalog", ["http://cat1", "http://cat2"])
                for _ in range(4)
            ]
        self.assertEqual(chosen, ["http://cat1", "http://cat2", "http://cat1", "http://cat2"])

    def test_catalog_update_invalidates_before_replica_write(self):
        events = []

        def post(url, **kwargs):
            events.append("invalidate")
            return FakeResponse({"invalidated": 5})

        def put(url, **kwargs):
            events.append("peer-write")
            return FakeResponse({"replicated": 5})

        self.catalog.CACHE_URL = "http://frontend:5000"
        self.catalog.PEER_URL = "http://catalog2:5001"
        with patch.object(self.catalog.requests, "post", side_effect=post), \
             patch.object(self.catalog.requests, "put", side_effect=put):
            response = self.catalog_client.put("/update/5", json={"quantity": 3})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(events, ["invalidate", "peer-write"])
        with sqlite3.connect(self.catalog.DB_PATH) as db:
            self.assertEqual(db.execute("SELECT quantity FROM books WHERE id=5").fetchone()[0], 3)

    def test_purchase_decrements_catalog_and_replicates_order(self):
        events = []
        self.order.CATALOG_WRITE_URL = "http://catalog1:5001"
        self.order.PEER_URL = "http://order2:5002"
        self.order.CATALOG_URLS = ["http://catalog1:5001", "http://catalog2:5001"]

        def get(url, **kwargs):
            return FakeResponse({"title": "Lab book", "quantity": 2, "price": 55})

        def post(url, **kwargs):
            events.append(url)
            if url.endswith("/decrement/5"):
                return FakeResponse({"title": "Lab book", "quantity": 1, "price": 55})
            return FakeResponse({"replicated": kwargs["json"]["id"]})

        with patch.object(self.order, "choose_catalog", return_value="http://catalog1:5001"), \
             patch.object(self.order.requests, "get", side_effect=get), \
             patch.object(self.order.requests, "post", side_effect=post):
            response = self.order_client.post("/purchase/5")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.get_json()["remaining_stock"], 1)
        self.assertTrue(events[0].endswith("/decrement/5"))
        self.assertTrue(events[1].endswith("/replica/order"))
        with sqlite3.connect(self.order.DB_PATH) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM orders").fetchone()[0], 1)

    def test_out_of_stock_purchase_is_not_recorded(self):
        def get(url, **kwargs):
            return FakeResponse({"title": "Empty", "quantity": 0, "price": 5})

        with patch.object(self.order, "choose_catalog", return_value="http://catalog1:5001"), \
             patch.object(self.order.requests, "get", side_effect=get):
            response = self.order_client.post("/purchase/5")
        self.assertEqual(response.status_code, 409)
        with sqlite3.connect(self.order.DB_PATH) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM orders").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
