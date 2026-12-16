# Bazar.com Bookstore

Bazar.com is a Flask bookstore carried forward from Lab 1. Lab 2 adds the three required books, an in-memory front-end cache, cache invalidation, two catalog replicas, and two order replicas.

## Lab 2 implementation steps

1. Add the three new titles while preserving existing catalog stock and prices.
2. Cache successful catalog search and info reads in a bounded LRU cache. Catalog writes invalidate book info before writing and abort if invalidation fails.
3. Route cache misses and purchases round-robin across healthy replicas. Catalog changes and orders are synchronously copied to their peer replicas. New replica databases copy the current primary data at startup.
4. Measure uncached and cached reads, purchases, catalog updates, and reads after invalidation with `benchmark.py`; record actual results in `docs/performance.md`.

## Services and ports

| Service | Host port | Role |
| --- | ---: | --- |
| Front end | 8000 | Client API, LRU cache, round-robin load balancing |
| Catalog replica 1 | 5001 | Primary catalog database, cache invalidation, write replication |
| Catalog replica 2 | Internal 5001 | Catalog read replica, synchronized writes |
| Order replica 1 | 5002 | Purchase API and persistent order history |
| Order replica 2 | Internal 5002 | Purchase replica with synchronized order history |

Only the front end is required for normal client use. The two host ports on replica 1 are kept available for administration and measurements.

## Run with Docker Compose

Start Docker Desktop, then from the repository root run:

```powershell
docker compose up --build
```

In a second terminal:

```powershell
python client.py search "distributed systems"
python client.py info 2
python client.py purchase 2
```

Check `http://127.0.0.1:8000/health`. To stop the services, press `Ctrl+C` and run `docker compose down`. The first catalog and order replicas reuse the Lab 1 named volumes; the second replicas use their own volumes and synchronize on startup. `docker compose down -v` deletes the stored databases.

## Run locally without Docker

Install the dependencies:

```powershell
python -m pip install -r catalog/requirements.txt
python -m pip install -r order/requirements.txt
python -m pip install -r frontend/requirements.txt
```

Open five PowerShell terminals in the repository root, and start the processes in this order. Each code block goes in its own terminal and remains running there.

**Terminal 1 - catalog replica 1:**

```powershell
$env:PORT = "5001"
$env:CACHE_URL = "http://127.0.0.1:8000"
$env:CATALOG_PEER_URL = "http://127.0.0.1:5003"
python catalog/app.py
```

**Terminal 2 - catalog replica 2:**

```powershell
$env:PORT = "5003"
$env:CATALOG_DB_PATH = "catalog/catalog2.db"
$env:CACHE_URL = "http://127.0.0.1:8000"
$env:CATALOG_PEER_URL = "http://127.0.0.1:5001"
$env:CATALOG_SYNC_FROM_URL = "http://127.0.0.1:5001"
python catalog/app.py
```

**Terminal 3 - order replica 1:**

```powershell
$env:PORT = "5002"
$env:ORDER_DB_PATH = "order/orders.db"
$env:CATALOG_URLS = "http://127.0.0.1:5001,http://127.0.0.1:5003"
$env:CATALOG_WRITE_URL = "http://127.0.0.1:5001"
$env:ORDER_PEER_URL = "http://127.0.0.1:5004"
python order/app.py
```

**Terminal 4 - order replica 2:**

```powershell
$env:PORT = "5004"
$env:ORDER_DB_PATH = "order/orders2.db"
$env:CATALOG_URLS = "http://127.0.0.1:5001,http://127.0.0.1:5003"
$env:CATALOG_WRITE_URL = "http://127.0.0.1:5001"
$env:ORDER_PEER_URL = "http://127.0.0.1:5002"
$env:ORDER_SYNC_FROM_URL = "http://127.0.0.1:5002"
python order/app.py
```

**Terminal 5 - front end:**

```powershell
$env:PORT = "8000"
$env:CATALOG_URLS = "http://127.0.0.1:5001,http://127.0.0.1:5003"
$env:ORDER_URLS = "http://127.0.0.1:5002,http://127.0.0.1:5004"
python frontend/app.py
```

Replica 1 uses the Lab 1 database path, preserving its existing catalog and order records when those files are present. Replica 2 uses its own database file and copies the current primary data when it starts.

## REST API

- `GET /search/<topic>` and `GET /info/<item_number>` are client reads. Successful responses are cached by the front end.
- `POST /purchase/<item_number>` routes to an order replica. Out-of-stock responses use HTTP 409.
- `PUT /update/<item_number>` changes catalog price or absolute quantity and invalidates cached info first.
- `GET /orders` routes to a healthy order replica and returns its synchronized history; order history is not cached.
- `GET /cache` reports the front-end cache size; `POST /cache/clear` clears it for measurements.
- `POST /invalidate/<item_number>` is the server-push endpoint used by catalog replicas before writes.
- `POST /decrement/<item_number>` atomically reserves stock on the primary catalog and synchronizes the new quantity.

## Performance measurements

With the Compose stack running, run:

```powershell
python benchmark.py --iterations 20
```

The script reports average uncached and cached read times, the latency reduction from caching, purchase time, catalog update time, and the first read after invalidation. It raises stock before purchase measurements, so use a disposable database volume if preserving the current inventory matters. Run at least three times and enter the measured values and host details in `docs/performance.md`; performance varies by machine.

For isolated checks and a local five-service run without Docker, run:

```powershell
python -m unittest discover -s tests -v
python scripts/local_lab2_evaluation.py --iterations 20 --runs 3
```

The evaluation harness uses temporary SQLite databases and loopback HTTP servers; it does not change Lab 1 data. Its output is recorded in `docs/lab2-output.json`. The performance table explains which network and container costs are excluded.

See [docs/design.md](docs/design.md) for the design, tradeoffs, limitations, and request flow. `docs/sample-output.txt` records the Lab 1 run, and `docs/lab2-output.json` records the verified Lab 2 run.
