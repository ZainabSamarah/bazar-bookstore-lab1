# Lab 2 Performance Measurements

## Procedure

Start the five-service deployment with `docker compose up --build`. Run `python benchmark.py --iterations 20` from another terminal. The script measures a cold-cache info read, warm-cache info reads, catalog updates (including cache invalidation and peer replication), reads after invalidation, and successful purchases. It raises the selected book's quantity before the measurements, so use a disposable database volume if you need to preserve a particular stock value.

Run the command at least three times on the same host. Record the host operating system, CPU, memory, Docker version, and iteration count alongside the results. The script prints JSON that can be copied into this table.

## Results

No measurements are recorded yet. The Docker engine was not running in the implementation environment, so inserting estimated timings here would be misleading.

| Run | Iterations | Cold-cache read avg (ms) | Warm-cache read avg (ms) | Catalog update + invalidation avg (ms) | Post-invalidation read avg (ms) | Purchase avg (ms) | Host details |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 1 | — | — | — | — | — | — | — |
| 2 | — | — | — | — | — | — | — |
| 3 | — | — | — | — | — | — | — |

Warm-cache reads should avoid the catalog network call. Catalog updates include a front-end invalidation request and synchronous replica update, while the first subsequent info request takes the cache-miss path. These measurements describe this lab deployment and host; they are not production capacity claims.
