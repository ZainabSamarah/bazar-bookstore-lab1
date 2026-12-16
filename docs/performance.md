# Lab 2 Performance Measurements

## Procedure

For a repeatable local run that does not require Docker or modify Lab 1 databases, run `python scripts/local_lab2_evaluation.py --iterations 20 --runs 3`. It starts five real Flask HTTP servers on temporary loopback ports and creates disposable SQLite files. The script checks book search, cache invalidation after purchase, catalog and order replication, and out-of-stock handling before measuring latency. The measurements include local HTTP and Flask overhead, but exclude Docker networking and container startup. The output is saved in [lab2-output.json](lab2-output.json).

For measurements inside Docker, start `docker compose up --build` and run `python benchmark.py --iterations 20` from a second terminal at least three times. This benchmark changes stock in its target database, so use a disposable volume if preserving inventory matters. The Docker engine was not running in this evaluation environment; Docker CLI version 29.9.3 is installed.

## Results

Three 20-iteration runs were measured with the local five-service HTTP harness on Windows 11, Python 3.12.3. CPU and memory details were unavailable to the restricted process. Values are milliseconds per request except the percentage column.

| Run | Iterations | Uncached read avg (ms) | Cached read avg (ms) | Read latency reduction (%) | Catalog update + invalidation avg (ms) | Post-invalidation read avg (ms) | Purchase avg (ms) | Host details |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 1 | 20 | 33.144 | 10.734 | 67.61 | 63.685 | 35.829 | 176.031 | Windows 11, Python 3.12.3, local HTTP |
| 2 | 20 | 34.435 | 11.901 | 65.44 | 61.242 | 49.247 | 183.933 | Windows 11, Python 3.12.3, local HTTP |
| 3 | 20 | 41.193 | 12.071 | 70.70 | 64.852 | 42.991 | 176.311 | Windows 11, Python 3.12.3, local HTTP |
| Mean | 20 | 36.257 | 11.569 | 67.92 | 63.260 | 42.689 | 178.758 | Same host and harness |

The cached info path reduced measured read latency by about 67.92% on average in this local-process harness. Updates include front-end invalidation and synchronous catalog peer replication. A post-invalidation read takes the cache-miss path. Since these runs do not include Docker or separate-machine network latency, run `benchmark.py` against the Compose deployment before presenting containerized performance as a measured result. These measurements describe this lab implementation and host; they are not production capacity claims.
