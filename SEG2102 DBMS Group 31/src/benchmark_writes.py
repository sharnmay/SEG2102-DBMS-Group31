"""Measure acknowledged batches of 200 writes on disposable 10k catalogue copies."""
import csv
import random
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from statistics import median
from time import perf_counter_ns
from uuid import uuid4

from bson import json_util
from pymongo import MongoClient, UpdateOne, WriteConcern

ROOT = Path(__file__).resolve().parent
DESIGNS = {
    "A": [],
    "B": [("category", 1)],
    "C": [("category", 1), ("brand", 1), ("price", 1)],
}


def batches(products):
    if len(products) != 10000 or len({p["_id"] for p in products}) != 10000:
        raise ValueError("Expected the verified 10,000-product pilot.")
    sample = random.Random(31).sample(products, 200)
    highest_id = max(p["_id"] for p in products)
    inserts = [dict(p, _id=highest_id + i) for i, p in enumerate(sample, 1)]
    updates = [UpdateOne({"_id": p["_id"]}, {"$inc": {"price": 100}}) for p in sample]
    after_update = [dict(p, price=p["price"] + 100) for p in sample]
    return inserts, updates, after_update


@contextmanager
def fresh_copy(db, products, keys, options):
    # Own this collection only after its creation succeeds.
    collection = db.create_collection("pilot_write_" + uuid4().hex, **options)
    try:
        collection.insert_many(products)
        if keys:
            collection.create_index(keys)
        yield collection
    finally:
        collection.drop()


def check_batch(collection, expected, total):
    targets = {p["_id"]: p for p in expected}
    actual = {p["_id"]: p for p in collection.find({"_id": {"$in": list(targets)}})}
    if actual != targets or collection.count_documents({}) != total:
        raise ValueError("Batch validation failed.")


def main():
    products = json_util.loads((ROOT / "seg31_pilot_10000.json").read_text(encoding="utf-8-sig"))
    inserts, updates, changed = batches(products)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    output = ROOT / f"pilot_writes_{stamp}.csv"
    with MongoClient("mongodb://localhost:27017/", serverSelectionTimeoutMS=5000) as client:
        db = client.get_database("seg31_catalogue", write_concern=WriteConcern(w=1))
        source_options = db.products_A.options()
        options = {k: source_options[k] for k in ("validator", "validationLevel", "validationAction")
                   if k in source_options}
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
                                check_batch(collection, inserts, 10200)
                            else:
                                start = perf_counter_ns()
                                result = collection.bulk_write(updates)
                                elapsed = perf_counter_ns() - start
                                affected = result.modified_count
                                if result.matched_count != 200:
                                    raise ValueError("Expected to match 200 products.")
                                check_batch(collection, changed, 10000)
                            if affected != 200:
                                raise ValueError("Expected 200 acknowledged changes.")
                            ms = elapsed / 1_000_000
                            writer.writerow([operation, trial + 1, position, design, 10000, affected, ms, True])
                            stream.flush()
                            timings[design].append(ms)
                    print(f"{operation}: completed round {trial + 1} of 5", flush=True)
                for design, values in timings.items():
                    print(f"{operation}, {design}: median {median(values):.3f} ms per 200 products")
    print(f"Results saved to {output}")


if __name__ == "__main__":
    main()
