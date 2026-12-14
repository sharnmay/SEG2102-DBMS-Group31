"""Create the 10,000-product pilot collections that the other scripts start from.

Run this once on an empty local MongoDB server (localhost:27017):
    python setup_pilot_collections.py

It creates database seg31_catalogue with three collections that hold the same
10,000 products from seg31_pilot_10000.json, in the same order and with the same
validator:
    products_A  default _id index only
    products_B  _id + {category: 1}
    products_C  _id + {category: 1, brand: 1, price: 1}

It stops without changing anything if any of the three collections already exist.
"""
import sys
from pathlib import Path

from bson import json_util
from pymongo import MongoClient

ROOT = Path(__file__).resolve().parent
VALIDATOR = {
    "$jsonSchema": {
        "bsonType": "object",
        "required": ["_id", "category", "brand", "price", "stock"],
        "properties": {
            "_id": {"bsonType": "int"},
            "category": {"bsonType": "string"},
            "brand": {"bsonType": "string"},
            "price": {"bsonType": "int", "minimum": 0},  # price in sen
            "stock": {"bsonType": "int", "minimum": 0},
        },
    }
}
DESIGNS = {
    "products_A": None,
    "products_B": [("category", 1)],
    "products_C": [("category", 1), ("brand", 1), ("price", 1)],
}


def main():
    products = json_util.loads((ROOT / "seg31_pilot_10000.json").read_text(encoding="utf-8-sig"))
    if len(products) != 10000:
        sys.exit("Expected 10,000 products in seg31_pilot_10000.json.")
    with MongoClient("mongodb://localhost:27017/", serverSelectionTimeoutMS=5000) as client:
        db = client["seg31_catalogue"]
        existing = set(db.list_collection_names()) & set(DESIGNS)
        if existing:
            sys.exit(f"seg31_catalogue already has {sorted(existing)}. Nothing was changed.")
        for name, keys in DESIGNS.items():
            coll = db.create_collection(name, validator=VALIDATOR,
                                        validationLevel="strict", validationAction="error")
            coll.insert_many(products)
            if keys:
                coll.create_index(keys)
            print(f"{name}: {coll.count_documents({}):,} products, indexes "
                  f"{[list(i['key'].items()) for i in coll.list_indexes()]}")


if __name__ == "__main__":
    main()
