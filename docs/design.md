# Bazar.com: Lab 2 Design

## Overview

Lab 2 extends the Lab 1 Flask bookstore with caching, replication, load balancing, and consistency handling. The deployment contains one front-end process, two catalog processes, and two order processes. Each backend replica has its own SQLite database file. The front end owns a bounded in-memory LRU cache for catalog reads. Services exchange JSON over REST, and Docker Compose runs them on a shared network.

The three new titles are seeded with `INSERT OR IGNORE`. Existing Lab 1 databases gain missing books without resetting stock or prices already stored.

## Front end and cache

The front end accepts `GET /search/<topic>`, `GET /info/<id>`, and `POST /purchase/<id>`. Successful search and info responses are stored in an in-process `OrderedDict` guarded by a lock. A hit is promoted to most recently used; once the configured capacity is reached, the least recently used entry is removed. The default capacity is 128 and can be changed with `CACHE_MAX_ITEMS`.

On a cache miss, the front end uses round-robin selection and health checks to choose a catalog replica. Purchases use the same policy over order replicas. The front end itself remains a single instance, as required. `GET /cache` reports use and `POST /cache/clear` clears entries for measurements.

## Catalog consistency and replication

Before changing price or stock, a catalog replica sends `POST /invalidate/<id>` to the front end. If invalidation fails, the write is aborted so the system does not knowingly leave stale cached book details after an update.

A cache miss captures the current generation before contacting the catalog. Every invalidation and clear advances the generation under the same lock, even if the item was absent. A delayed reply may satisfy its original overlapping read, but cannot refill the cache after the generation changes. Each catalog serializes item reads with writes so a read cannot sample old stock between that replica's invalidation and commit. This conservative approach can skip unrelated cache fills and delay other reads during replication. It assumes a single process per service.

Catalog replica 1 is the primary for purchase decrements. Its `/decrement/<id>` operation serializes inventory writes, invalidates cached info, asks replica 2 to set the same remaining quantity, and then commits the local change. This keeps two simultaneous purchases from independently decrementing separate stock copies. Other catalog updates follow the same invalidation and peer replication pattern. Read queries can use either replica.

Replica 2 imports a snapshot from replica 1 when starting. In Compose, replica 1 reuses the Lab 1 `catalog_data` volume so existing values remain available; replica 2 has a separate named volume.

## Order replicas and purchase flow

The front end sends purchases to either order process. The order process checks a healthy catalog replica, then asks catalog replica 1 to decrement stock atomically. On success it stores an order locally and synchronously sends the same record and unique integer ID to its peer. Order replica 2 imports existing history from replica 1 when it starts. Each order replica has its own database volume, and both keep the order records in sync during successful writes.

Successful purchases print `bought book <title>` and return the order ID, title, price, and remaining stock. Unknown books return 404; out-of-stock purchases return 409. `GET /orders` returns the stored history.

## Deployment and operation

The repository includes a Dockerfile for each service type and a Compose service for each running process. Run `docker compose up --build` from the root, then use `client.py` from the host. Compose starts catalog replica 1 first, synchronizes replica 2, starts order replica 1, synchronizes order replica 2, and finally starts the front end after all backends are healthy. The host exposes the front end on port 8000, catalog replica 1 on 5001, and order replica 1 on 5002. The second replicas use internal ports. Detailed commands are in the root README.

## Tradeoffs and limitations

Flask and SQLite keep the services lightweight. The cache lives in the sole front-end process, so restarting that process clears it. Health checks add one small request before backend selection. Synchronous replication increases write latency but means both catalog copies are updated before a successful write response.

The peer protocol is not a consensus algorithm. A process failure between peer and local writes can leave replicas out of sync; startup snapshots initialize new replicas but do not automatically resolve later conflicts. Order writes replicate after the local insert. If the peer fails at that moment, the local order remains and the client receives a synchronization error, so manual reconciliation may be needed. Inventory and order writes span two services and cannot share one SQLite transaction. Client retries do not have idempotency keys and may create another purchase.

## Performance evaluation

`benchmark.py` reports average cold-cache read, warm-cache read, purchase, catalog update, and post-invalidation read latency. Catalog update timing includes cache invalidation and peer replication. The local five-service HTTP evaluation and measured results are recorded in `docs/performance.md`; it excludes container and separate-machine network overhead. Separate Docker tables record three 20-iteration rounds each before and after the concurrent cache-fill fix. The regression test delays a catalog response across invalidation and verifies the next read fetches fresh stock.

Possible extensions include durable write-ahead replication, automatic conflict recovery, purchase idempotency keys, request tracing, and latency percentiles.
