"""Data-integrity and access-control checks for the Group 31 product catalogue.

What it does (about one minute):
1. Reads the validator from seg31_catalogue.products_A on your normal server
   (localhost:27017). Nothing on that server is changed.
2. Starts a separate, temporary MongoDB server on port 27027 with authorization
   switched on, in a temporary folder.
3. Creates a copy of 20 catalogue products there with the same validator and the
   compound index, plus two accounts: catalogue_reader (role "read") and
   catalogue_writer (role "readWrite").
4. Tries each action in the CHECKS list as the named account and records whether
   MongoDB allowed or refused it, with the error code.
5. Shuts the temporary server down and deletes its folder.

Passwords are generated randomly and never printed or saved.
Results: printed as a table and saved to access_checks_<timestamp>.csv.

If mongod is not found, set MONGOD_PATH to the full path of mongod.exe, e.g.
  set MONGOD_PATH=C:\\Program Files\\MongoDB\\Server\\9.0\\bin\\mongod.exe
"""
import csv
import glob
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

from bson import json_util
from pymongo import MongoClient
from pymongo.errors import OperationFailure, PyMongoError

ROOT = Path(__file__).resolve().parent
MAIN_URI = "mongodb://localhost:27017/"
PORT = 27027
TEMP_URI = f"mongodb://127.0.0.1:{PORT}/"
CODE_NAMES = {13: "Unauthorized", 121: "DocumentValidationFailure", 11000: "DuplicateKey"}


def find_mongod():
    if os.environ.get("MONGOD_PATH"):
        return os.environ["MONGOD_PATH"]
    found = shutil.which("mongod")
    if found:
        return found
    for pattern in (r"C:\Program Files\MongoDB\Server\*\bin\mongod.exe",
                    "/usr/local/bin/mongod", "/opt/homebrew/bin/mongod", "/usr/bin/mongod"):
        hits = sorted(glob.glob(pattern))
        if hits:
            return hits[-1]
    sys.exit("Could not find mongod. Set MONGOD_PATH to the full path of mongod.exe and rerun.")


def wait_for(proc, log_path):
    deadline = time.monotonic() + 40
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            tail = log_path.read_text(errors="ignore")[-2000:] if log_path.exists() else ""
            sys.exit(f"The temporary MongoDB server stopped during start-up. Is port {PORT} free?\n{tail}")
        try:
            with MongoClient(TEMP_URI, directConnection=True, serverSelectionTimeoutMS=1000) as c:
                c.admin.command("ping")
                return
        except PyMongoError:
            time.sleep(0.5)
    sys.exit("The temporary MongoDB server did not start within 40 seconds.")


def client(user=None, pwd=None, source=None):
    if user is None:
        return MongoClient(TEMP_URI, directConnection=True, serverSelectionTimeoutMS=5000)
    return MongoClient(TEMP_URI, directConnection=True, serverSelectionTimeoutMS=5000,
                       username=user, password=pwd, authSource=source)


def attempt(action):
    try:
        detail = action()
        return "allowed", detail or ""
    except OperationFailure as exc:  # includes WriteError
        code = exc.code
        return "refused", f"code {code} {CODE_NAMES.get(code, '')}".strip()


def main():
    with MongoClient(MAIN_URI, serverSelectionTimeoutMS=5000) as main_server:
        source = main_server.seg31_catalogue.products_A
        opts = source.options()
        options = {k: opts[k] for k in ("validator", "validationLevel", "validationAction") if k in opts}
        sample = list(source.find().sort("_id", 1).limit(20))
    if len(sample) < 20:
        sys.exit("Expected the 10,000-product pilot in seg31_catalogue.products_A.")
    print("Validator on seg31_catalogue.products_A:")
    print(json_util.dumps(options, indent=2) if options else "  NONE FOUND (integrity checks will show what happens without one)")
    print()

    temp_dir = Path(tempfile.mkdtemp(prefix="seg31_auth_"))
    (temp_dir / "db").mkdir()
    log_path = temp_dir / "mongod.log"
    proc = subprocess.Popen([find_mongod(), "--port", str(PORT), "--bind_ip", "127.0.0.1",
                             "--dbpath", str(temp_dir / "db"), "--auth", "--logpath", str(log_path)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    admin_pwd, reader_pwd, writer_pwd = (secrets.token_urlsafe(18) for _ in range(3))
    admin = None
    try:
        wait_for(proc, log_path)
        # Localhost exception: the first user can be created before anyone logs in.
        with client() as first:
            first.admin.command("createUser", "seg31_admin", pwd=admin_pwd, roles=["root"])
        admin = client("seg31_admin", admin_pwd, "admin")
        version = admin.server_info()["version"]
        auth_on = admin.admin.command("getCmdLineOpts")["parsed"].get("security", {}).get("authorization")
        db = admin.seg31_access
        db.create_collection("products", **options)
        db.products.insert_many(sample)
        db.products.create_index([("category", 1), ("brand", 1), ("price", 1)])
        db.command("createUser", "catalogue_reader", pwd=reader_pwd,
                   roles=[{"role": "read", "db": "seg31_access"}])
        db.command("createUser", "catalogue_writer", pwd=writer_pwd,
                   roles=[{"role": "readWrite", "db": "seg31_access"}])

        anon = client()
        reader = client("catalogue_reader", reader_pwd, "seg31_access")
        writer = client("catalogue_writer", writer_pwd, "seg31_access")
        anon_p, reader_p, writer_p = (c.seg31_access.products for c in (anon, reader, writer))

        first_id, first_price = sample[0]["_id"], sample[0]["price"]
        new_id = 900001
        template = {k: v for k, v in sample[1].items() if k != "_id"}

        def reader_search():
            n = len(list(reader_p.find({"category": sample[0]["category"]})))
            return f"{n} products returned"

        def writer_insert():
            writer_p.insert_one(dict(template, _id=new_id))
            return "stored" if admin.seg31_access.products.find_one({"_id": new_id}) else "NOT FOUND"

        def writer_raise_price():
            writer_p.update_one({"_id": first_id}, {"$inc": {"price": 100}})
            now = admin.seg31_access.products.find_one({"_id": first_id})["price"]
            return f"price {first_price} -> {now} sen" + ("" if now == first_price + 100 else " (UNEXPECTED)")

        def stored_invalid():
            bad = admin.seg31_access.products.count_documents(
                {"$or": [{"price": {"$lt": 0}}, {"price": {"$type": "string"}}]})
            total = admin.seg31_access.products.count_documents({})
            return f"{bad} invalid prices among {total} products"

        checks = [
            ("No login", "none", "Read products", "refused", lambda: "document returned" if anon_p.find_one() else "no document"),
            ("Reader", "read", "Search one category", "allowed", reader_search),
            ("Reader", "read", "Insert a product", "refused",
             lambda: reader_p.insert_one(dict(template, _id=new_id + 1)) and None),
            ("Reader", "read", "Change a price", "refused",
             lambda: reader_p.update_one({"_id": first_id}, {"$inc": {"price": 100}}) and None),
            ("Reader", "read", "Delete a product", "refused",
             lambda: reader_p.delete_one({"_id": first_id}) and None),
            ("Writer", "readWrite", "Insert a valid product", "allowed", writer_insert),
            ("Writer", "readWrite", "Raise a price by RM1", "allowed", writer_raise_price),
            ("Writer", "readWrite", "Insert a negative price", "refused",
             lambda: writer_p.insert_one(dict(template, _id=new_id + 2, price=-500)) and None),
            ("Writer", "readWrite", "Insert a price as text", "refused",
             lambda: writer_p.insert_one(dict(template, _id=new_id + 3, price="49.90")) and None),
            ("Writer", "readWrite", "Set a price below zero", "refused",
             lambda: writer_p.update_one({"_id": first_id}, {"$set": {"price": -100}}) and None),
            ("Writer", "readWrite", "Reuse an existing product ID", "refused",
             lambda: writer_p.insert_one(dict(template, _id=first_id)) and None),
            ("Writer", "readWrite", "Create a new user", "refused",
             lambda: writer.seg31_access.command("createUser", "extra_user", pwd=secrets.token_urlsafe(12),
                                                 roles=["readWrite"]) and None),
        ]

        rows = []
        for actor, role, action, expected, fn in checks:
            actual, detail = attempt(fn)
            rows.append([actor, role, action, expected, actual, detail,
                         "PASS" if actual == expected else "CHECK"])
        rows.append(["Admin", "root", "Count invalid prices stored", "0 invalid", stored_invalid(), "",
                     "PASS" if stored_invalid().startswith("0 ") else "CHECK"])
        for c in (anon, reader, writer):
            c.close()

        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        output = ROOT / f"access_checks_{stamp}.csv"
        with output.open("x", newline="") as f:
            w = csv.writer(f)
            w.writerow(["actor", "role", "action", "expected", "actual", "detail", "result"])
            w.writerows(rows)

        print(f"Temporary MongoDB {version}, authorization = {auth_on}")
        print(f"{'Actor':9}{'Action':32}{'Expected':10}{'Actual':28}{'Detail':38}Result")
        for r in rows:
            print(f"{r[0]:9}{r[2]:32}{r[3]:10}{r[4]:28}{r[5]:38}{r[6]}")
        print(f"\n{sum(r[6] == 'PASS' for r in rows)} of {len(rows)} checks behaved as expected.")
        print(f"Results saved to {output}")
    finally:
        if admin is not None:
            try:
                admin.admin.command("shutdown")
            except PyMongoError:
                pass  # the server closes the connection as it shuts down
            admin.close()
        try:
            proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            proc.kill()
        shutil.rmtree(temp_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
