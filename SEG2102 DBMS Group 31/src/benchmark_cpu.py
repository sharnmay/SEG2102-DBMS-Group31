"""Windowed CPU measurements for the local MongoDB catalogue server on Windows."""
import csv
import subprocess
from contextlib import contextmanager
from datetime import datetime
from statistics import median
from time import perf_counter
from uuid import uuid4

from pymongo import MongoClient
from benchmark_500k import ROOT, large_catalogue, prepared
from benchmark_reads import expected_ids

SECONDS = 15
QUERIES = {
    "common_category": {"category": "C00"},
    "narrow_price": {"category": "C00", "brand": "B03", "price": {"$gte": 5000, "$lt": 10000}},
}


@contextmanager
def counters(server_pid):
    # Read cumulative CPU ticks and the matching timestamp from the same Windows sample.
    cmd = """
$ErrorActionPreference='Stop'
while ([Console]::ReadLine() -eq 'sample') {
    $row=Get-CimInstance Win32_PerfRawData_PerfProc_Process -Filter 'IDProcess = PID_VALUE'
    if (!$row -or $row.Name -notlike 'mongod*') { throw 'MongoDB process counter unavailable' }
    [Console]::WriteLine(('{0},{1}' -f $row.PercentProcessorTime,$row.Timestamp_Sys100NS))
}
""".replace("PID_VALUE", str(int(server_pid)))
    proc = subprocess.Popen(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", cmd],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    def sample():
        proc.stdin.write("sample\n")
        proc.stdin.flush()
        reply = proc.stdout.readline().strip()
        if not reply:
            raise RuntimeError("Windows could not read the local mongod CPU counter.")
        return tuple(map(int, reply.split(",")))
    try:
        sample()
        yield sample
    finally:
        proc.stdin.close()
        proc.wait(timeout=15)


def measure(collection, query, count, sample, cores):
    cpu0, clock0 = sample()
    start = perf_counter()
    completed = 0
    while perf_counter() - start < SECONDS:
        if len(list(collection.find(query))) != count:
            raise ValueError("Unexpected number of returned products")
        completed += 1
    cpu1, clock1 = sample()
    cpu = (cpu1 - cpu0) / 10000000
    wall = (clock1 - clock0) / 10000000
    if wall <= 0 or cpu < 0:
        raise RuntimeError("Invalid Windows performance counter interval")
    return completed, wall, cpu, 100 * cpu / (wall * cores), 1000 * cpu / completed


def main():
    output = ROOT / datetime.now().strftime("cpu_500k_%Y%m%d_%H%M%S_%f.csv")
    with MongoClient("mongodb://localhost:27017/", serverSelectionTimeoutMS=5000) as client:
        pid = client.admin.command("serverStatus")["pid"]
        import os
        cores = os.cpu_count()
        if not cores:
            raise RuntimeError("Could not read the logical processor count.")
        opts = client.seg31_catalogue.products_A.options()
        options = {k: opts[k] for k in ("validator", "validationLevel", "validationAction") if k in opts}
        db = client["seg31_cpu_" + uuid4().hex]
        with counters(pid) as sample:
            data = large_catalogue()
            with prepared(db, data, options), output.open("x", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(["query","design","round","position","logical_cpus","returned_per_search",
                                 "searches","window_seconds","mongod_cpu_seconds","machine_cpu_pct","cpu_ms_per_search"])
                for label, query in QUERIES.items():
                    ids = expected_ids(data, query)
                    summary = {d: [] for d in "ABC"}
                    for design in "ABC":
                        coll = db["products_" + design]
                        for _ in range(3):
                            if {v["_id"] for v in coll.find(query)} != ids:
                                raise ValueError("Warm-up ID verification failed")
                    for trial, order in enumerate(["ABC", "BCA", "CAB"], 1):
                        for position, design in enumerate(order, 1):
                            values = measure(db["products_" + design], query, len(ids), sample, cores)
                            writer.writerow([label,design,trial,position,cores,len(ids),*values])
                            stream.flush()
                            summary[design].append(values)
                            print(f"{label}, round {trial}, {design}: {values[-2]:.2f}% CPU, "
                                  f"{values[-1]:.3f} CPU ms/search", flush=True)
                    for design, runs in summary.items():
                        print(f"{label}, {design}, median: {median(r[-2] for r in runs):.2f}% CPU, "
                              f"{median(r[-1] for r in runs):.3f} CPU ms/search")
    print(f"Results saved to {output}")


if __name__ == "__main__":
    main()
