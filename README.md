# SEG2102 DBMS Final Assessment - Group 31

**Optimizing Product Catalogue Queries in MongoDB: A Comparison of Single-Field and Compound Indexes**

This repository has the code, raw results, graphs and execution evidence for our benchmark. We compare three index setups on the same product catalogue at 10,000, 100,000 and 500,000 products, and measure search time, documents examined, server CPU, insert and price-update time, and index storage. We also check schema validation and access control.

| Collection | Indexes |
|---|---|
| Collection A (`products_A`) | default `_id` index only (baseline) |
| Collection B (`products_B`) | `_id` + single-field index `{category: 1}` |
| Collection C (`products_C`) | `_id` + compound index `{category: 1, brand: 1, price: 1}` |

Each product looks like `{ _id: 1, category: "C00", brand: "B03", price: 7999, stock: 8 }` (price is in sen).

Demo video: **[add link here]**

## Folder layout

```
MongoDB Execution Results.pdf   screenshots of every script run, by report section
src/                            benchmark scripts and the 10k pilot data
results/report_runs/            raw output used in the report (27-28 Nov 2026)
results/rerun_2026-12-14/       CPU and access-check reruns shown in the screenshots
graphs/                         graph script, combined CSVs and the four report figures
```

## Requirements

Tested on a Windows laptop (AMD Ryzen 7 8845HS, 15.31 GiB usable RAM, NVMe SSD) with:

- MongoDB Community Server 9.0.8 running locally on `localhost:27017` (no authentication on this server)
- MongoDB Compass 1.53.3 / mongosh (optional, only for looking at the data)
- Python 3.13.2
- PyMongo 4.20.2, pandas, Matplotlib 3.11.2

Install the Python packages:

```
python -m pip install -r requirements.txt
```

The CPU scripts read Windows performance counters through PowerShell, so they only run on Windows. Everything else should work on any OS.

## How to run

We ran everything with system Python from Command Prompt. All scripts in `src/` must stay in the same folder because they import each other and read `seg31_pilot_10000.json` from that folder.

```
cd src
```

1. **Set up the 10k pilot collections** (only once, on an empty server)
   ```
   python setup_pilot_collections.py
   ```
   Creates `seg31_catalogue` with `products_A`, `products_B` and `products_C`, each with the same 10,000 products and the same validator, then adds the index for B and C. The other scripts check that these collections exist and have the right indexes before they start.

2. **Pilot narrow-price search** (10k)
   ```
   python benchmark_pilot.py
   ```
   Output: `pilot_narrow_<time>.csv`

3. **Six read queries at 10k**
   ```
   python benchmark_reads.py
   ```
   Output: folder `pilot_reads_<time>/` with `timings.csv`, `storage.json` and one explain plan JSON per query and collection. (Only the 500k plans are kept in this repo, since those are the ones in the report.)

4. **Insert and price-update batches at 10k**
   ```
   python benchmark_writes.py
   ```
   Output: `pilot_writes_<time>.csv` (5 rounds of 200 inserts and 200 price updates per collection, on throwaway copies)

5. **Reads, writes and storage at 100k**
   ```
   python benchmark_100k.py
   ```
   Output: folder `catalogue_100k_<time>/` (same files as step 3 plus `writes.csv`)

6. **Reads, writes and storage at 500k**
   ```
   python benchmark_500k.py
   ```
   Output: folder `catalogue_500k_<time>/`, also `storage_recheck_100000.json` and `storage_recheck_500000.json` (index sizes read again after 60 and 120 seconds). This step takes a while.

7. **Server CPU at all three sizes** (Windows only, about 14 minutes of timed windows plus loading)
   ```
   python benchmark_cpu_all_sizes.py
   ```
   Output: `cpu_all_sizes_<time>.csv`. `benchmark_cpu.py` is the earlier version that only measured 500k (`cpu_500k_<time>.csv`). The all-sizes script reuses its functions, so keep both files.

8. **Data integrity and access control**
   ```
   python integrity_access_checks.py
   ```
   Starts a temporary MongoDB server on port 27027 with authorization on, creates a reader and a writer account, runs 13 checks and then deletes the temporary server. Output: `access_checks_<time>.csv`. If it cannot find `mongod`, set the path first, for example:
   ```
   set MONGOD_PATH=C:\Program Files\MongoDB\Server\9.0\bin\mongod.exe
   ```

9. **Rebuild the graphs**
   ```
   cd ..\graphs
   python combine_runs.py
   python make_report_graphs.py
   ```
   `combine_runs.py` collects the measured runs from `results/report_runs/` into `benchmark_measured_runs.csv` and `benchmark_cpu_runs.csv`. `make_report_graphs.py` then saves the four PNGs plus `graph_values_median_and_quartiles.csv` and `cpu_values_median.csv`.

Notes:
- Every script checks the returned product IDs (and price order for sorted queries) and stops if they do not match the expected results.
- The 100k, 500k and CPU scripts build their own temporary databases (`seg31_growth_...` / `seg31_cpu_...`) from a fixed random seed (31) and drop the collections when they finish. Nothing in `seg31_catalogue` is changed.
- New runs are saved inside `src/` with a timestamp in the name, so earlier results are never overwritten. To graph a new run, move it into `results/report_runs/` and change the folder names at the top of `graphs/combine_runs.py`.
- Timings depend on the machine and what else is running, so a rerun will not give exactly the same numbers. The query plans, match counts and storage sizes should be the same.

## Where each report table and figure comes from

All report numbers come from `results/report_runs/`.

| Report item | File(s) |
|---|---|
| Table III - search times at 500k | `catalogue_500k_20261127_212059_331689/timings.csv` |
| Table IV - insert, price-update times and index storage at 500k | `catalogue_500k_20261127_212059_331689/writes.csv` and `storage.json` |
| Table V - server CPU at 500k | `cpu_all_sizes_20261128_230617_478389.csv` (rows with size 500000) |
| Table VI - query plans at 500k | `catalogue_500k_20261127_212059_331689/query_plans/*.json` |
| Table VII - index storage at all sizes | `storage.json` in each size folder, plus `storage_recheck_*.json` in the 500k folder |
| Table IX - integrity and access control | `access_checks_20261128_173715_333293.csv` (13/13 passed) |
| Fig. 2 - search times at 500k | `graphs/Search_Time_at_500k_Products.png` |
| Fig. 3 - search times by catalogue size | `graphs/Search_Time_by_Catalogue_Size.png` |
| Fig. 4 - server CPU by catalogue size | `graphs/CPU_Time_by_Catalogue_Size.png` (from the same 28 Nov CPU file) |
| Fig. 5 - write times by catalogue size | `graphs/Write_Time_by_Catalogue_Size.png` (from `pilot_writes_...csv` and the 100k/500k `writes.csv`) |

10k results are in `pilot_reads_20261127_210238_975941/` and `pilot_writes_...csv`, 100k in `catalogue_100k_20261127_211632_719059/`.

## Execution evidence

`MongoDB Execution Results.pdf` has screenshots of each script running, grouped by report section.

The screenshot for the original CPU run (28 Nov) is missing, so we reran the CPU script on 14 Dec 2026 and took screenshots of that run. The integrity checks were also rerun that day. Both rerun files are in `results/rerun_2026-12-14/`. Their timings are a bit different from the original run, which is expected. The report and Fig. 4 still use the original 28 Nov CPU data.

## Group members

- Member 1: Yap Win Shuen - abstract, introduction, conclusion, formatting
- Member 2: Michelle Siew Vern Ci - literature review, methodology
- Member 3: Ong Sharn May - implementation, repository, video, results and discussion
