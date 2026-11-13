# Bazar.com: System Design

## Overview

Bazar.com is a small multi-tier bookstore with four seeded books. It is split into three HTTP microservices: a front-end service, a catalog service, and an order service. Each service is a separate Flask process and can run in its own Docker container. A command-line client runs on the host and communicates only with the front end. Services exchange JSON over REST endpoints.

The implementation uses Python and Flask because both make it straightforward to expose small HTTP APIs. SQLite stores catalog inventory and the order log on disk. The assignment permits SQLite and does not require a graphical interface, so a CLI client keeps the demonstration small and repeatable.

## Components and interfaces

### Front end

The front-end service listens on port 5000 inside its container and is published on host port 8000. It exposes the user-facing `GET /search/<topic>`, `GET /info/<item_number>`, and `POST /purchase/<item_number>` routes. Search and info calls are forwarded to the catalog service. Purchase calls are forwarded to the order service. The front end returns backend JSON and HTTP status codes to the client, and reports a clear service-unavailable response if a backend cannot be reached.

The front end does not own catalog or order data. Its purpose is to accept requests and route them to the service that owns each operation. This keeps business data out of the entry point and allows the three services to run on separate hosts or containers.

### Catalog service

The catalog service listens on port 5001 and owns book titles, topics, prices, and stock quantities. It provides:

- `GET /search/<topic>` to return item numbers and titles for a topic.
- `GET /info/<item_number>` to return title, price, and quantity.
- `PUT /update/<item_number>` to update price and/or quantity.
- `GET /health` for container health checks.

The catalog database is initialized with the four assignment books when it is empty. SQLite uses parameterized SQL for values, and the database path can be set with `CATALOG_DB_PATH`. Docker Compose mounts a named volume so the catalog survives container recreation.

### Order service

The order service listens on port 5002 and owns a persistent order log. `POST /purchase/<item_number>` first requests the book details from the catalog. It returns 404 for an unknown item and 409 when the quantity is zero. For an available book, it asks the catalog to decrement the quantity, then stores the item number, title, and price in its SQLite order log. A completed order is printed as `bought book <title>`. `GET /orders` returns saved orders newest first, and `GET /health` supports container health checks.

The order service uses a process-level lock around purchases. In a single order-service process, simultaneous requests are handled sequentially, so requests do not both use the same observed stock count. The catalog address and order database path are configurable through `CATALOG_URL` and `ORDER_DB_PATH`.

## Request flow

For a search, the client sends a topic to the front end. The front end URL-encodes the topic and requests the catalog search endpoint. The catalog queries SQLite and returns a JSON list, which the front end relays to the client. Info requests follow the same path with an item number.

For a purchase, the client posts an item number to the front end. The front end forwards the request to the order service. The order service checks current quantity through the catalog API. If stock remains, it asks the catalog to update the quantity to one less and then appends a record to the order database. The client receives an order ID, book title, price, and remaining stock. Backend logs show the received HTTP requests and the order service prints the required purchase message.

## Deployment and operation

The repository contains a Dockerfile for each service and a `docker-compose.yml` defining the three containers. Compose gives services DNS names on a shared network: the order service reaches the catalog at `http://catalog:5001`, and the front end reaches the catalog and order services by their service names. Health checks run against each service's `/health` endpoint, and dependent services wait for healthy backends. Named volumes persist the SQLite databases.

With Docker Compose available, run `docker compose up --build` from the repository root. Then run the host client in a second terminal:

```powershell
python client.py search "distributed systems"
python client.py info 2
python client.py purchase 2
```

The same services can run locally in separate terminals with `python catalog/app.py`, `python order/app.py`, and `python frontend/app.py`. Install each service's dependencies from its `requirements.txt` first. Set `PORT=8000` in the front-end terminal. The CLI client needs only the Python standard library. Full steps and endpoint summaries are in the root README.

## Tradeoffs and limitations

Flask and SQLite keep the project lightweight and avoid external database administration. The tradeoff is that SQLite and the current inventory update API are suitable for the single-container-per-service lab deployment, not a high-traffic production store. There is no authentication, TLS configuration, payment processing, or graphical user interface. The assignment does not specify a currency, so the seeded prices are sample values.

Inventory decrement and order insertion span two independent services and databases. They cannot share one SQLite transaction. If the catalog decrement succeeds but the order database write fails, stock may be reduced without an order record. The order lock coordinates only threads handled by one order-service process. Multiple order-service replicas could still race because the catalog currently accepts an absolute quantity update rather than an atomic conditional decrement. Client retries also do not use idempotency keys, so a repeated purchase request may create another order.

## Possible improvements

The catalog could expose an atomic `decrement-if-in-stock` operation that performs the stock check and decrement in one database statement. The order service could use idempotency keys and a reservation/compensation workflow to make retries and partial failures safer. Additional improvements include automated integration tests, request IDs and structured logs, authentication, TLS, configurable timeouts and retry policies, and a richer client interface. A larger deployment could move from SQLite to a database designed for concurrent multi-instance access.
