# Order Service

The order service accepts purchases, checks book availability through the catalog service, updates stock, and stores completed orders in SQLite.

## Setup

From the repository root, install the service dependencies:

```powershell
python -m pip install -r order/requirements.txt
```

## Run

Start the catalog service in one terminal, then start the order service from the repository root in another terminal:

```powershell
python order/app.py
```

The order service listens on port 5002. Set `CATALOG_URL` to the catalog service URL when the services run on different hosts or in Docker. Its local default is `http://127.0.0.1:5001`.

## Endpoints

- `GET /health` returns the service health status.
- `GET /orders` returns saved orders, newest first.
- `POST /purchase/<item_number>` checks stock, decrements the catalog quantity, and records the purchase.

Example local purchase request:

```powershell
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:5002/purchase/2"
```

The purchase response includes the order ID, book title, price, and remaining stock. Each completed purchase also prints `bought book <book title>` in the service log.

Purchases are serialized within one order-service process. An out-of-stock purchase returns HTTP 409; an unknown book returns HTTP 404; catalog connection failures return HTTP 503. In the Lab 2 deployment, both order replicas use the catalog primary's atomic stock-decrement endpoint to prevent overselling across order processes, then synchronously copy completed orders to the peer. The stock update and order record still span separate databases, so a database failure after stock changes can leave stock decremented without a completed order.
