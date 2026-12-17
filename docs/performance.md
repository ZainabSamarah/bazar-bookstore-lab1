# Lab 2 Performance Measurements

## Procedure

For a repeatable local run that does not require Docker or modify Lab 1 databases, run `python scripts/local_lab2_evaluation.py --iterations 20 --runs 3`. It starts five real Flask HTTP servers on temporary loopback ports and creates disposable SQLite files. The script checks book search, cache invalidation after purchase, catalog and order replication, and out-of-stock handling before measuring latency. The measurements include local HTTP and Flask overhead, but exclude Docker networking and container startup. The output is saved in [lab2-output.json](lab2-output.json).

For measurements inside Docker, start `docker compose up --build` and run `python benchmark.py --iterations 20` from a second terminal at least three times. This benchmark changes stock in its target database, so use a disposable volume if preserving inventory matters. The original local run preceded the separate Docker evaluation below.

## Local HTTP results

Three 20-iteration runs were measured with the local five-service HTTP harness on Windows 11, Python 3.12.3. CPU and memory details were unavailable to the restricted process. Values are milliseconds per request except the percentage column.

| Run | Iterations | Uncached read avg (ms) | Cached read avg (ms) | Read latency reduction (%) | Catalog update + invalidation avg (ms) | Post-invalidation read avg (ms) | Purchase avg (ms) | Host details |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 1 | 20 | 27.122 | 8.247 | 69.59 | 58.214 | 36.389 | 205.372 | Windows 11, Python 3.12.3, local HTTP |
| 2 | 20 | 39.561 | 13.541 | 65.77 | 72.848 | 41.571 | 161.606 | Windows 11, Python 3.12.3, local HTTP |
| 3 | 20 | 21.683 | 9.097 | 58.05 | 51.931 | 29.872 | 198.440 | Windows 11, Python 3.12.3, local HTTP |
| Mean | 20 | 29.455 | 10.295 | 64.47 | 60.998 | 35.944 | 188.473 | Same host and harness |

The cached info path reduced measured read latency by about 64.47% on average in this local-process harness. Updates include front-end invalidation and synchronous catalog peer replication. A post-invalidation read takes the cache-miss path. The Docker results below use a different host environment. These measurements describe this lab implementation and host; they are not production capacity claims.

## Docker Compose recheck after cache fix (2026-12-16)

Three rounds of 20 iterations ran against five healthy containers with dedicated test volumes. The final checks confirmed all 60 benchmark orders on both order replicas and matching catalog stock on both catalog replicas. Full logs are recorded in [lab2-output.txt](lab2-output.txt); Lab 1 client commands and output are in [lab1-docker.txt](lab1-docker.txt).

![Docker Compose read latency after cache fix](docker-read-latency-after-fix.svg)

The graph compares uncached reads, warm cached reads, and the first read after invalidation. The ratio of the mean uncached and cached times is a 44.61% reduction. Averaging the three round-level reductions gives 45.12%; both calculations are shown to make the aggregation clear.

![Docker Compose purchase and update latency after cache fix](docker-write-latency-after-fix.svg)

Purchases and catalog updates are writes and bypass the read cache. Purchase latency includes inventory decrement and order recording/replication. Catalog update latency includes invalidation and catalog replica synchronization; it does not isolate invalidation overhead.

| Round | Uncached read (ms) | Cached read (ms) | Read reduction (%) | Update + invalidation (ms) | First read after invalidation (ms) | Purchase (ms) |
|---|---:|---:|---:|---:|---:|---:|
| 1 | 23.454 | 13.942 | 40.560 | 14.263 | 17.075 | 56.702 |
| 2 | 17.190 | 7.923 | 53.910 | 20.904 | 15.162 | 54.163 |
| 3 | 17.353 | 10.259 | 40.880 | 22.077 | 16.210 | 56.569 |
| Mean | 19.332 | 10.708 | 45.117 | 19.081 | 16.149 | 55.811 |

Warm reads were faster in each round. The new run used separate Docker volumes and different host conditions than the earlier Docker run below; the difference between runs cannot be attributed solely to the cache fix.

## Earlier Docker Compose results before the cache-fix recheck (2026-12-16)

The Windows host ran `python benchmark.py --iterations 20` three times against five healthy containers in project `bazarlab2test34c6aa3` with separate test volumes. The catalog image includes the missing requests dependency. Times are HTTP round trips in milliseconds, excluding startup. Each round resets book 5 stock to 22 before purchases. The percentage column averages per-round reductions.

![Docker Compose catalog read latency chart](docker-read-latency.svg)

The read chart compares uncached and warm cached reads, and the first read after invalidation, which follows the cache-miss path. Its 42.37% reduction is calculated from the overall mean latencies (19.600 ms and 11.295 ms). The table's 37.51% is the mean of the three per-round percentage reductions; these are two valid aggregation methods. Purchases and catalog updates are writes, so neither is served from the read cache. Their timings are shown separately below; there is no cached-versus-uncached purchase pair in this design.

![Docker Compose purchase and catalog update latency chart](docker-write-latency.svg)

The write-path chart compares purchase response time, catalog update including invalidation/replication, and the first read after invalidation. A purchase is slower because it checks and decrements stock and stores and replicates an order; an update includes invalidation and catalog peer synchronization.

| Round | Uncached read (ms) | Cached read (ms) | Read reduction (%) | Update + invalidation (ms) | First read after invalidation (ms) | Purchase (ms) |
|---|---:|---:|---:|---:|---:|---:|
| 1 | 14.679 | 11.091 | 24.440 | 23.443 | 14.430 | 61.142 |
| 2 | 16.833 | 12.471 | 25.910 | 17.914 | 15.092 | 52.355 |
| 3 | 27.287 | 10.324 | 62.170 | 22.070 | 17.440 | 56.997 |
| Mean | 19.600 | 11.295 | 37.507 | 21.142 | 15.654 | 56.831 |

Cached reads were faster in all three rounds. The separate local and Docker environments have different network overhead, so compare results within each table rather than treating them as the same test environment. Uncached Docker read latency varied most in round 3. See [Docker checks and raw measurements](lab2-output.txt).
