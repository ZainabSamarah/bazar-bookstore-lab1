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

## Docker Compose results (2026-12-16)

The Windows host ran `python benchmark.py --iterations 20` three times against five healthy containers in project `bazarlab2test34c6aa3` with separate test volumes. The catalog image includes the missing requests dependency. Times are HTTP round trips in milliseconds, excluding startup. Each round resets book 5 stock to 22 before purchases. The percentage column averages per-round reductions.

![Docker Compose catalog read latency chart](docker-read-latency.svg)

The chart compares the Docker mean uncached read, warm cached read, and first read after invalidation. Its 42.37% reduction is calculated from the overall mean latencies (19.600 ms and 11.295 ms). The table's 37.51% is the mean of the three per-round percentage reductions; these are two valid aggregation methods.

| Round | Uncached | Cached | Reduction (%) | Update + invalidation | After invalidation | Purchase |
|---|---:|---:|---:|---:|---:|---:|
| 1 | 14.679 | 11.091 | 24.440 | 23.443 | 14.430 | 61.142 |
| 2 | 16.833 | 12.471 | 25.910 | 17.914 | 15.092 | 52.355 |
| 3 | 27.287 | 10.324 | 62.170 | 22.070 | 17.440 | 56.997 |
| Mean | 19.600 | 11.295 | 37.507 | 21.142 | 15.654 | 56.831 |

Cached reads were faster in all three rounds. Uncached latency varied most in round 3. See [Docker checks and raw measurements](lab2-output.txt).
