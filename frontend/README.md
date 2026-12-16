# Front-end Service

The front end exposes the user-facing REST API and forwards each request to the service that owns the data.

## Setup and run locally

From the repository root, install dependencies:

```powershell
python -m pip install -r frontend/requirements.txt
```

Start catalog and order in separate terminals first. In another terminal, run:

```powershell
$env:PORT = "8000"
python frontend/app.py
```

The front end listens on port 8000 in this local setup. `CATALOG_URL` and `ORDER_URL` can override the backend URLs.

## Endpoints

- `GET /search/<topic>` forwards to the catalog.
- `GET /info/<item_number>` forwards to the catalog.
- `POST /purchase/<item_number>` forwards to the order service.
- `GET /orders` reads order history from a healthy order replica without caching it.
- `GET /health` reports the front-end service status.
