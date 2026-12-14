"""Benchmark six read-only searches against the Group 31 pilot catalogue."""
import csv
from datetime import datetime
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from bson import json_util
from pymongo import MongoClient

ROOT = Path(__file__).resolve().parent
NAMES = ["products_A", "products_B", "products_C"]
INDEXES = [
    {(("_id", 1),)},
    {(("_id", 1),), (("category", 1),)},
    {(("_id", 1),), (("category", 1), ("brand", 1), ("price", 1))},
]


def searches():
    for category in ("C00", "C09"):
        yield f"category_{category}", {"category": category}, False
    for label, upper in (("narrow", 10000), ("broad", 80000)):
        yield f"price_{label}", {"category": "C00", "brand": "B03",
                                 "price": {"$gte": 5000, "$lt": upper}}, False
    for category in ("C00", "C09"):
        yield f"sorted_{category}", {"category": category, "brand": "B03"}, True


def expected_ids(products, query):
    bounds = query.get("price")
    return {p["_id"] for p in products
            if p["category"] == query["category"]
            and ("brand" not in query or p["brand"] == query["brand"])
            and (bounds is None or bounds["$gte"] <= p["price"] < bounds["$lt"])}


def main():
    products = json_util.loads((ROOT / "seg31_pilot_10000.json").read_text(encoding="utf-8-sig"))
    if len(products) != 10000:
        raise ValueError("Expected the 10,000-product pilot dataset.")
    with MongoClient("mongodb://localhost:27017/", serverSelectionTimeoutMS=5000) as client:
        db = client["seg31_catalogue"]
        for name, expected in zip(NAMES, INDEXES):
            actual = {tuple(idx["key"].items()) for idx in db[name].list_indexes()}
            if actual != expected or db[name].count_documents({}) != len(products):
                raise ValueError(f"Check the document count and index setup for {name}.")

        output = ROOT / datetime.now().strftime("pilot_reads_%Y%m%d_%H%M%S_%f")
        output.mkdir()
        storage = {}
        for name in NAMES:
            stats = db.command("collStats", name, scale=1)
            storage[name] = {"total_index_bytes": stats["totalIndexSize"],
                             "index_bytes": stats["indexSizes"]}
        (output / "storage.json").write_text(json_util.dumps(storage, indent=2), encoding="utf-8")

        with (output / "timings.csv").open("x", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(["query", "phase", "round", "position", "collection",
                             "elapsed_ms", "returned", "ids_verified"])
            for label, query, sorted_prices in searches():
                expected = expected_ids(products, query)
                measured = {name: [] for name in NAMES}
                for phase, repeats in (("warmup", 3), ("measured", 10)):
                    for trial in range(repeats):
                        shift = trial % len(NAMES)
                        order = NAMES[shift:] + NAMES[:shift]
                        for position, name in enumerate(order, 1):
                            collection = db[name]
                            start = perf_counter_ns()
                            cursor = collection.find(query)
                            if sorted_prices:
                                cursor = cursor.sort("price", 1)
                            docs = list(cursor)
                            ms = (perf_counter_ns() - start) / 1_000_000
                            if len(docs) != len(expected) or {d["_id"] for d in docs} != expected:
                                raise ValueError(f"Unexpected product IDs in {label} on {name}")
                            if sorted_prices and any(a["price"] > b["price"] for a, b in zip(docs, docs[1:])):
                                raise ValueError(f"Unexpected price order in {label} on {name}")
                            writer.writerow([label, phase, trial + 1, position, name, ms, len(docs), True])
                            if phase == "measured":
                                measured[name].append(ms)
                stream.flush()
                for name in NAMES:
                    command = {"find": name, "filter": query}
                    if sorted_prices:
                        command["sort"] = {"price": 1}
                    plan = db.command("explain", command, verbosity="executionStats")
                    (output / f"{label}_{name}.json").write_text(json_util.dumps(plan, indent=2), encoding="utf-8")
                summary = ", ".join(f"{n[-1]} {median(v):.3f} ms" for n, v in measured.items())
                print(f"{label}: {len(expected)} matches. Median times: {summary}", flush=True)
        print(f"Results saved to {output}")


if __name__ == "__main__":
    main()
