"""Run the Group 31 read, storage and write comparisons at 100,000 products."""
import csv
import random
from contextlib import ExitStack
from datetime import datetime
from pathlib import Path
from statistics import median
from time import perf_counter_ns
from uuid import uuid4

from bson import json_util
from pymongo import MongoClient, UpdateOne, WriteConcern
from benchmark_reads import NAMES, expected_ids, searches
from benchmark_writes import DESIGNS, check_batch, fresh_copy

ROOT = Path(__file__).resolve().parent


def catalogue():
    rng = random.Random(31)
    weights = [40, 18, 12, 9, 7, 5, 4, 3, 1, 1]
    products = []
    for product_id in range(1, 100001):
        category = rng.choices(range(10), weights=weights, k=1)[0]
        products.append({
            "_id": product_id, "category": f"C{category:02d}",
            "brand": f"B{rng.randrange(10):02d}",
            "price": rng.randint(1000, 100000), "stock": rng.randint(0, 200),
        })
    pilot = json_util.loads((ROOT / "seg31_pilot_10000.json").read_text(encoding="utf-8-sig"))
    if products[:10000] != pilot:
        raise ValueError("The first 10,000 generated products differ from the verified pilot.")
    return products


def read_tests(db, products, output):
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


def write_tests(db, products, options, output):
    sample = random.Random(31).sample(products, 200)
    inserts = [dict(p, _id=len(products) + i) for i, p in enumerate(sample, 1)]
    updates = [UpdateOne({"_id": p["_id"]}, {"$inc": {"price": 100}}) for p in sample]
    changed = [dict(p, price=p["price"] + 100) for p in sample]
    with output.open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["operation", "round", "position", "design", "starting_count",
                         "affected", "elapsed_ms", "verified"])
        for operation in ("insert", "price_update"):
            timings = {key: [] for key in DESIGNS}
            for trial in range(5):
                order = list(DESIGNS)
                shift = trial % len(order)
                for position, design in enumerate(order[shift:] + order[:shift], 1):
                    with fresh_copy(db, products, DESIGNS[design], options) as collection:
                        if operation == "insert":
                            start = perf_counter_ns()
                            result = collection.insert_many(inserts)
                            elapsed = perf_counter_ns() - start
                            affected = len(result.inserted_ids)
                            check_batch(collection, inserts, len(products) + 200)
                        else:
                            start = perf_counter_ns()
                            result = collection.bulk_write(updates)
                            elapsed = perf_counter_ns() - start
                            affected = result.modified_count
                            if result.matched_count != 200:
                                raise ValueError("Expected to match 200 products.")
                            check_batch(collection, changed, len(products))
                        if affected != 200:
                            raise ValueError("Expected 200 acknowledged changes.")
                        ms = elapsed / 1_000_000
                        writer.writerow([operation, trial + 1, position, design, len(products), affected, ms, True])
                        stream.flush()
                        timings[design].append(ms)
                print(f"{operation}: completed round {trial + 1} of 5", flush=True)
            for design, values in timings.items():
                print(f"{operation}, {design}: median {median(values):.3f} ms per 200 products")


def main():
    products = catalogue()
    output = ROOT / datetime.now().strftime("catalogue_100k_%Y%m%d_%H%M%S_%f")
    with MongoClient("mongodb://localhost:27017/", serverSelectionTimeoutMS=5000) as client:
        source = client.seg31_catalogue.products_A
        if source.count_documents({}) != 10000:
            raise ValueError("Expected the original pilot in seg31_catalogue.products_A.")
        source_options = source.options()
        options = {k: source_options[k] for k in ("validator", "validationLevel", "validationAction")
                   if k in source_options}
        db = client.get_database("seg31_growth_" + uuid4().hex, write_concern=WriteConcern(w=1))
        output.mkdir()
        with ExitStack() as cleanup:
            for name, keys in zip(NAMES, DESIGNS.values()):
                print(f"Preparing {name}: 100,000 products", flush=True)
                collection = db.create_collection(name, **options)
                cleanup.callback(collection.drop)
                collection.insert_many(products)
                if keys:
                    collection.create_index(keys)
                if collection.count_documents({}) != len(products):
                    raise ValueError(f"Incomplete load for {name}")
            read_tests(db, products, output)
        write_tests(db, products, options, output / "writes.csv")
    print(f"Results saved to {output}")


if __name__ == "__main__":
    main()
