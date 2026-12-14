"""Compare 500k catalogue reads and writes, and remeasure freshly built indexes."""
import json
import random
from contextlib import ExitStack, contextmanager
from datetime import datetime
from time import monotonic, sleep
from uuid import uuid4

from pymongo import MongoClient, WriteConcern

from benchmark_100k import ROOT, catalogue, read_tests, write_tests
from benchmark_writes import DESIGNS


def large_catalogue():
    rng = random.Random(31)
    weights = [40, 18, 12, 9, 7, 5, 4, 3, 1, 1]
    products = []
    for product_id in range(1, 500001):
        category = rng.choices(range(10), weights=weights, k=1)[0]
        products.append({
            "_id": product_id, "category": f"C{category:02d}",
            "brand": f"B{rng.randrange(10):02d}",
            "price": rng.randint(1000, 100000), "stock": rng.randint(0, 200),
        })
    if products[:100000] != catalogue():
        raise ValueError("Data prefix differs from the verified 100k generator.")
    return products


@contextmanager
def prepared(db, products, options):
    with ExitStack() as cleanup:
        for design, keys in DESIGNS.items():
            name = "products_" + design
            print(f"Preparing {name}: {len(products):,} products", flush=True)
            coll = db.create_collection(name, **options)
            cleanup.callback(coll.drop)
            for start in range(0, len(products), 10000):
                coll.insert_many(products[start:start + 10000])
            if keys:
                coll.create_index(keys)
            if coll.count_documents({}) != len(products):
                raise ValueError(f"Incomplete load for {name}")
        yield


def storage_samples(db, size, output):
    start = monotonic()
    snapshots = []
    for target in (0, 60, 120):
        if target:
            print(f"Waiting for the {target}-second storage reading ({size:,} products)...", flush=True)
            sleep(max(0, start + target - monotonic()))
        rows = {}
        for design in DESIGNS:
            name = "products_" + design
            stats = db.command("collStats", name, scale=1)
            rows[name] = {"count": stats["count"], "index_bytes": stats["indexSizes"],
                          "total_index_bytes": stats["totalIndexSize"]}
        snapshots.append({"seconds_after_load": round(monotonic() - start, 2), "collections": rows})
        (output / f"storage_recheck_{size}.json").write_text(json.dumps(snapshots, indent=2))
    print(f"Saved all storage readings for {size:,} products.", flush=True)


def main():
    products = large_catalogue()
    output = ROOT / datetime.now().strftime("catalogue_500k_%Y%m%d_%H%M%S_%f")
    with MongoClient("mongodb://localhost:27017/", serverSelectionTimeoutMS=5000) as client:
        source = client.seg31_catalogue.products_A
        if source.count_documents({}) != 10000:
            raise ValueError("Expected the original pilot in seg31_catalogue.products_A.")
        opts = source.options()
        options = {k: opts[k] for k in ("validator", "validationLevel", "validationAction") if k in opts}
        output.mkdir()
        for size in (100000, 500000):
            db = client.get_database("seg31_growth_" + uuid4().hex, write_concern=WriteConcern(w=1))
            subset = products[:size] if size < len(products) else products
            with prepared(db, subset, options):
                storage_samples(db, size, output)
                if size == len(products):
                    read_tests(db, products, output)
        write_tests(db, products, options, output / "writes.csv")
    print(f"Results saved to {output}")


if __name__ == "__main__":
    main()
