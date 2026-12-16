# Catalog Service

The catalog service stores the four Lab 1 books plus the three titles introduced in Lab 2 in SQLite. It provides REST endpoints for searching books, viewing book details, and updating price or stock.

## Setup

From the repository root, install Flask:

```powershell
python -m pip install -r catalog/requirements.txt
```

## Run

From the repository root:

```powershell
python catalog/app.py
```

The service listens on port 5001. Locally it is available at `http://127.0.0.1:5001`; its database path can be overridden with `CATALOG_DB_PATH`.

## Endpoints

- `GET /search/<topic>` - returns book IDs and titles for a topic.
- `GET /info/<item_number>` - returns a book's title, quantity, and price.
- `PUT /update/<item_number>` - updates its price, quantity, or both using a JSON body.
- `GET /health` - returns the service health status.

Example update body:

```json
{"price": 55}
```
