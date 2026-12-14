"""Windowed CPU measurements at 10k, 100k and 500k products (same method as benchmark_cpu.py).

For each size: load fresh A/B/C copies (nested data, same validator and indexes), warm up,
then run each search back to back for 15-second windows in three rounds (ABC, BCA, CAB),
reading the mongod CPU counter before and after each window. Writes one CSV for all sizes.
benchmark_cpu.py is left unchanged; this script reuses its functions.
"""
import csv
import os
from datetime import datetime
from statistics import median
from uuid import uuid4

from pymongo import MongoClient

from benchmark_500k import ROOT, large_catalogue, prepared
from benchmark_cpu import QUERIES, SECONDS, counters, measure
from benchmark_reads import expected_ids

SIZES = (10000, 100000, 500000)


def main():
    output = ROOT / datetime.now().strftime("cpu_all_sizes_%Y%m%d_%H%M%S_%f.csv")
    data = large_catalogue()
    with MongoClient("mongodb://localhost:27017/", serverSelectionTimeoutMS=5000) as client:
        pid = client.admin.command("serverStatus")["pid"]
        cores = os.cpu_count()
        if not cores:
            raise RuntimeError("Could not read the logical processor count.")
        opts = client.seg31_catalogue.products_A.options()
        options = {k: opts[k] for k in ("validator", "validationLevel", "validationAction") if k in opts}
        print(f"About {len(SIZES) * len(QUERIES) * 9 * SECONDS // 60} minutes of timed windows, plus loading.",
              flush=True)
        with counters(pid) as sample, output.open("x", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["size", "query", "design", "round", "position", "logical_cpus", "returned_per_search",
                             "searches", "window_seconds", "mongod_cpu_seconds", "machine_cpu_pct",
                             "cpu_ms_per_search"])
            for size in SIZES:
                subset = data[:size]
                db = client["seg31_cpu_" + uuid4().hex]
                try:
                    with prepared(db, subset, options):
                        for label, query in QUERIES.items():
                            ids = expected_ids(subset, query)
                            summary = {d: [] for d in "ABC"}
                            for design in "ABC":
                                coll = db["products_" + design]
                                for _ in range(3):
                                    if {v["_id"] for v in coll.find(query)} != ids:
                                        raise ValueError("Warm-up ID verification failed")
                            for trial, order in enumerate(["ABC", "BCA", "CAB"], 1):
                                for position, design in enumerate(order, 1):
                                    values = measure(db["products_" + design], query, len(ids), sample, cores)
                                    writer.writerow([size, label, design, trial, position, cores, len(ids), *values])
                                    stream.flush()
                                    summary[design].append(values)
                                    print(f"{size:,} {label}, round {trial}, {design}: {values[-2]:.2f}% CPU, "
                                          f"{values[-1]:.3f} CPU ms/search, {values[0]} searches", flush=True)
                            for design, runs in summary.items():
                                print(f"{size:,} {label}, {design}, median: {median(r[-2] for r in runs):.2f}% CPU, "
                                      f"{median(r[-1] for r in runs):.3f} CPU ms/search, "
                                      f"{median(r[0] for r in runs)} searches", flush=True)
                finally:
                    client.drop_database(db.name)
    print(f"Results saved to {output}")


if __name__ == "__main__":
    main()
