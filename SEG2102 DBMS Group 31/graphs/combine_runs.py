"""Collect the measured runs used in the report into the two CSVs that
make_report_graphs.py reads.

Run from Command Prompt in this folder:
    python combine_runs.py

benchmark_measured_runs.csv: every measured search (6 queries x 3 collections x 10 runs)
and every write batch (2 operations x 3 collections x 5 rounds) at 10k, 100k and 500k.
benchmark_cpu_runs.csv: a copy of the CPU run from 28 Nov (cpu_all_sizes_20261128_...).
"""
import csv
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = HERE.parent / "results" / "report_runs"
SOURCES = [
    (10000, "pilot_reads_20261127_210238_975941\\timings.csv", "pilot_writes_20261127_211102_635172.csv"),
    (100000, "catalogue_100k_20261127_211632_719059\\timings.csv", "catalogue_100k_20261127_211632_719059\\writes.csv"),
    (500000, "catalogue_500k_20261127_212059_331689\\timings.csv", "catalogue_500k_20261127_212059_331689\\writes.csv"),
]
CPU_RUN = "cpu_all_sizes_20261128_230617_478389.csv"


def read(name):
    with (RUNS / Path(*name.split("\\"))).open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


with (HERE / "benchmark_measured_runs.csv").open("w", newline="") as f:
    writer = csv.writer(f)
    writer.writerow(["size", "operation", "design", "round", "elapsed_ms", "source"])
    for size, reads, writes in SOURCES:
        read_rows = [r for r in read(reads) if r["phase"] == "measured"]
        write_rows = read(writes)
        assert len(read_rows) == 180 and len(write_rows) == 30
        for r in read_rows:
            assert r["ids_verified"] == "True"
            writer.writerow([size, r["query"], r["collection"][-1], r["round"], r["elapsed_ms"], reads])
        for r in write_rows:
            assert r["verified"] == "True" and int(r["affected"]) == 200
            writer.writerow([size, r["operation"], r["design"], r["round"], r["elapsed_ms"], writes])

shutil.copyfile(RUNS / CPU_RUN, HERE / "benchmark_cpu_runs.csv")
print("Saved benchmark_measured_runs.csv and benchmark_cpu_runs.csv")
