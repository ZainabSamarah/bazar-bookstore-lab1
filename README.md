# Bazar.com Bookstore

A three-service online bookstore for four books. The front end exposes a small REST API, the catalog service owns book details and inventory, and the order service checks stock and records purchases.

## Lab 2 progress

- Step 1: The catalog includes the three new Lab 2 books. Existing databases gain missing rows without resetting stock or prices.
- Step 2: The front end caches successful catalog search and info responses in a bounded LRU cache. Catalog writes invalidate the book-info entry before changing the database; if the cache cannot be reached, the write is aborted. `GET /cache` reports cache use and `POST /cache/clear` clears it for measurements.

## Architecture and ports

| Service | Port | Main responsibility |
| --- | ---: | --- |
| Front end | 8000 on the host (5000 in its container) | Accept search, info, and purchase requests and route them to the backend services |
| Catalog | 5001 | Search books, return book details, and update price or quantity in SQLite |
| Order | 5002 | Check catalog stock, decrement quantity, and persist the order in SQLite |

The command-line client runs on the host and sends requests to the front-end service.

## Run with Docker Compose

Install and start Docker Desktop with Docker Compose available, then run these commands from the repository root:

```powershell
docker compose up --build
```

In a second terminal, use the client:

```powershell
python client.py search "distributed systems"
python client.py info 2
python client.py purchase 2
```

Open `http://127.0.0.1:8000/health` to check the front-end service. Stop the services with `Ctrl+C`, then run `docker compose down`. SQLite databases persist in named volumes. `docker compose down -v` also deletes those volumes and their stored catalog and order data.

## Run locally without Docker

Install dependencies in the same Python environment:

```powershell
python -m pip install -r catalog/requirements.txt
python -m pip install -r order/requirements.txt
python -m pip install -r frontend/requirements.txt
```

Start the catalog service in one terminal and the order service in a second terminal. In a third terminal, start the front end on port 8000:

```powershell
# Terminal 1
python catalog/app.py
# Terminal 2
python order/app.py
# Terminal 3
$env:PORT = "8000"
python frontend/app.py
```

The local defaults connect the front end to `127.0.0.1:5001` and `127.0.0.1:5002`. The front end uses port 5000 by default; set `PORT=8000` so the client uses the same host port as it does with Compose. Set `CATALOG_URL`, `ORDER_URL`, `CATALOG_DB_PATH`, or `ORDER_DB_PATH` to override the defaults.

## REST API

- `GET /search/<topic>` returns matching item numbers and titles.
- `GET /info/<item_number>` returns title, price, and stock.
- `POST /purchase/<item_number>` checks stock, updates inventory, and records an order. Out-of-stock requests return HTTP 409.
- `GET /orders` returns the saved order history.
- `GET /health` is available on each service for health checks.

See `docs/design.md` for the system design, tradeoffs, limitations, and run instructions. `docs/sample-output.txt` contains output captured from a local end-to-end run.
