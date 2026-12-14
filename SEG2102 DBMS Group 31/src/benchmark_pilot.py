"""Time the Group 31 narrow price search on the verified 10,000-product pilot."""
import csv
from datetime import datetime
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from pymongo import MongoClient

QUERY = {"category": "C00", "brand": "B03", "price": {"$gte": 5000, "$lt": 10000}}
COLLECTIONS = ["products_A", "products_B", "products_C"]
EXPECTED_IDS = {480, 1130, 1217, 1357, 1374, 1599, 2505, 2776, 3715, 6122,
                6285, 6600, 7388, 7522, 7821, 7861, 8247, 8412, 8957, 9490}


def main():
    rows = []
    with MongoClient("mongodb://localhost:27017/", serverSelectionTimeoutMS=5000) as client:
        db = client["seg31_catalogue"]
        for name in COLLECTIONS:
            if db[name].count_documents({}) != 10000:
                raise ValueError(f"{name}: expected 10,000 pilot products.")

        for phase, rounds in [("warmup", 3), ("measured", 10)]:
            for trial in range(rounds):
                offset = trial % len(COLLECTIONS)
                order = COLLECTIONS[offset:] + COLLECTIONS[:offset]
                for position, name in enumerate(order, start=1):
                    collection = db[name]
                    start = perf_counter_ns()
                    documents = list(collection.find(QUERY))
                    elapsed_ms = (perf_counter_ns() - start) / 1_000_000
                    if {doc["_id"] for doc in documents} != EXPECTED_IDS:
                        raise ValueError(f"{name}: product IDs differ from the verified pilot.")
                    rows.append((phase, trial + 1, position, name, elapsed_ms, len(documents)))

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    output = Path(__file__).with_name(f"pilot_narrow_{stamp}.csv")
    with output.open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["phase", "round", "position", "collection", "elapsed_ms", "returned"])
        writer.writerows(rows)
    for name in COLLECTIONS:
        times = [row[4] for row in rows if row[0] == "measured" and row[3] == name]
        print(f"{name}: median {median(times):.3f} ms across {len(times)} measured searches")
    print("All runs returned the verified 20 products.")
    print(f"Results saved to {output}")


if __name__ == "__main__":
    main()
