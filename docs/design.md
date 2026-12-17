# Bazar.com: Lab 1 and Lab 2 Design

## System overview

Bazar.com is a small multi-tier bookstore built with three Flask services and SQLite. Lab 1 establishes the base application: a single front-end service receives client requests, a catalog service owns book information and stock, and an order service verifies purchases and records order history. Each service exposes REST endpoints and sends JSON over HTTP. SQLite keeps the catalog and order records on disk, so restarting a service does not reset its database.

Lab 2 extends this same application rather than replacing it. The catalog gains three titles while preserving existing inventory and prices. The front end adds an in-memory LRU cache and round-robin selection across two catalog replicas and two order replicas. The front end remains a single instance.

## Lab 1 request flow

A user runs `client.py` from the host and chooses search, info, or purchase. The client sends a REST request to the front end on port 8000. For search and info, the front end forwards the query to the catalog service on port 5001 and returns the catalog's JSON response in a readable form. The catalog handles topic searches and item lookups using its SQLite database.

For a purchase, the front end forwards the request to the order service on port 5002. The order service checks the catalog for the item and its current quantity. If the book is in stock, it asks the catalog to decrement stock, records the order in its database, prints a purchase message, and returns the result to the client. An out-of-stock request fails and is not recorded as a successful order. These service boundaries keep catalog management separate from purchase history while allowing each process to run on its own machine.

## Lab 2 read path and cache

The front end stores successful catalog search and info responses in a bounded `OrderedDict` guarded by a lock. Cache keys distinguish searches by topic from info lookups by item number. A repeated read returns the saved response without contacting a catalog replica. A hit moves its entry to the most-recently-used position. When the configured capacity (128 entries by default) is reached, the least-recently-used entry is evicted. The `CACHE_MAX_ITEMS` setting changes the limit. Writes and purchases do not use the cache.

On a cache miss, the front end checks catalog replica health and chooses among healthy replicas using round-robin selection. The selected replica queries its own SQLite database and returns JSON. The front end caches the successful response and replies to the client. Cache inspection and clearing endpoints support evaluation without changing the service structure.

## Cache consistency and replica synchronization

A catalog update first sends an invalidation request to the front end for that book. If the front end cannot confirm invalidation, the catalog update is aborted. Once invalidation succeeds, the primary catalog replica sends the update to its peer and applies the change locally. This ordering reduces the chance that a later read will use an old cached value. Purchase stock decrements are serialized at catalog replica 1 and synchronized to replica 2 before the order reports success. A new catalog replica imports the current primary's data when it starts.

The front end assigns cache reads a generation number. A read records the current generation before contacting a replica; every invalidation and full cache clear increments the generation. If a delayed response returns after the generation changes, it is returned to that request but is not inserted into the cache. Catalog replicas also serialize item-info reads with inventory writes, so a read that reaches a replica during its invalidate-and-write interval waits and sees the committed value. A request that already fetched an old snapshot can still receive that response, but it cannot make later cache hits stale. The generation check assumes a single front-end process; a multi-process front end would need shared generation state. This protocol improves cache freshness but is not a consensus algorithm.

Order requests can be load-balanced across two order processes. Each order process records a successful order in SQLite and synchronously sends the same record and ID to its peer. A new order replica copies the primary's existing history during startup. If the peer is unavailable after the local insert, that local record remains and the request reports a synchronization error; the replicas may then need manual reconciliation. Purchase retries do not carry idempotency keys, so a client retry may create a second order.

## Deployment and operation

Docker Compose defines five Lab 2 containers: one front end, two catalog replicas, and two order replicas. Health checks gate startup so the front end starts after its backends are ready. The front end is available to the host on port 8000. Catalog replica 1 and order replica 1 expose ports 5001 and 5002 for administration and measurements; their second replicas are internal to the Compose network. The root README contains exact Docker and five-terminal local run instructions, plus client commands. Lab 1's three-service Compose deployment and its recorded run are retained in the repository.

For repeatable performance evaluation, `benchmark.py` reports uncached and warm cached reads, purchases, catalog updates including invalidation and replication, and the first read after invalidation. Separate local HTTP measurements use temporary databases; Docker measurements use separate test volumes. The recorded output and tables are in `docs/lab1-docker.txt`, `docs/lab2-output.txt`, and `docs/performance.md`. The performance page includes a read-latency chart and a write/update chart.

## Design tradeoffs and future improvements

Flask and SQLite keep the services small and easy to run on modest machines. They also limit write throughput compared with a production database. Keeping the cache inside the sole front-end process avoids another service and REST hop, but a front-end restart clears the cache. Synchronous peer writes make successful operations wait for both copies, increasing write latency. The order and catalog databases cannot participate in one shared transaction, so a failure between stock decrement and order replication can leave partial state.

The current deployment has a fixed catalog primary. If catalog replica 1 fails, stock-changing purchases cannot be committed; the front end's health checks distribute reads but do not elect a new write primary. A future version could use leader election or a clearly defined promotion procedure, with fencing to prevent two primaries from accepting writes. A durable replication log or transactional outbox could retry peer updates after transient failures. Idempotency keys would make purchase retries safe. Per-item generations could avoid skipping unrelated in-flight cache fills; a multi-process front end would need to coordinate generation state across instances. Additional automated tests could inject replica failures during writes, run concurrent purchases, and confirm recovery after restart.

These are known limits of this lab implementation, not claims that the peer protocol provides fault-tolerant consensus. The documented Docker runs verify the normal startup, read, purchase, invalidation, and replica synchronization paths; they do not prove recovery from every failure mode.
