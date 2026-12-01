import os
from decimal import Decimal
from dotenv import load_dotenv
from pymongo import MongoClient
from pymongo.errors import PyMongoError, ServerSelectionTimeoutError
from bson import Decimal128, ObjectId

load_dotenv()

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/")
ATLAS_URI = os.getenv("ATLAS_URI", "")
DATABASE_NAME = os.getenv("DATABASE_NAME", "clothing_sales_tax_pos")

client = None
db = None
connection_info = {
    "connected": False,
    "mode": "Disconnected",
    "database": DATABASE_NAME,
    "replica_set": False,
    "error": None,
}


def init_connection():
    global client, db, connection_info

    # Primary connection attempt
    try:
        candidate_client = MongoClient(
            MONGO_URI,
            serverSelectionTimeoutMS=4000,
        )
        candidate_client.admin.command("ping")
        client = candidate_client
        db = client[DATABASE_NAME]
        is_atlas = "mongodb.net" in MONGO_URI or "mongodb+srv" in MONGO_URI
        rep = _check_replica_set(client)
        connection_info = {
            "connected": True,
            "mode": "MongoDB Atlas" if is_atlas else "Local MongoDB",
            "database": DATABASE_NAME,
            "replica_set": rep,
            "error": None,
        }
        host_label = MONGO_URI.split("@")[-1] if "@" in MONGO_URI else MONGO_URI
        print(f"Connected to MongoDB at: {host_label} | Database: {DATABASE_NAME}")
        return True
    except (PyMongoError, ServerSelectionTimeoutError, Exception) as primary_err:
        print(f"Warning: Primary connection to {MONGO_URI} failed: {primary_err}")

        # Fallback 1: Try local MongoDB if primary was remote
        if "mongodb.net" in MONGO_URI or "localhost" not in MONGO_URI:
            try:
                print("Attempting fallback to local MongoDB (mongodb://localhost:27017/)...")
                candidate_client = MongoClient(
                    "mongodb://localhost:27017/",
                    serverSelectionTimeoutMS=3000,
                )
                candidate_client.admin.command("ping")
                client = candidate_client
                fallback_db_name = "clothing_sales_tax_pos"
                db = client[fallback_db_name]
                rep = _check_replica_set(client)
                connection_info = {
                    "connected": True,
                    "mode": "Local MongoDB (Fallback)",
                    "database": fallback_db_name,
                    "replica_set": rep,
                    "error": None,
                }
                print(f"Fallback successful: Connected to local MongoDB | Database: {fallback_db_name}")
                return True
            except Exception as fallback_err:
                print(f"Local fallback also failed: {fallback_err}")

        # Fallback 2: Try ATLAS_URI if configured and primary was local
        if ATLAS_URI and ("localhost" in MONGO_URI or "127.0.0.1" in MONGO_URI):
            try:
                print("Attempting fallback to MongoDB Atlas...")
                candidate_client = MongoClient(ATLAS_URI, serverSelectionTimeoutMS=5000)
                candidate_client.admin.command("ping")
                client = candidate_client
                db = client[DATABASE_NAME]
                rep = _check_replica_set(client)
                connection_info = {
                    "connected": True,
                    "mode": "MongoDB Atlas (Fallback)",
                    "database": DATABASE_NAME,
                    "replica_set": rep,
                    "error": None,
                }
                print(f"Atlas fallback successful | Database: {DATABASE_NAME}")
                return True
            except Exception as atlas_err:
                print(f"Atlas fallback also failed: {atlas_err}")

        # Keep client instantiated with primary URI so app doesn't crash on import
        client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
        db = client[DATABASE_NAME]
        connection_info = {
            "connected": False,
            "mode": "Offline",
            "database": DATABASE_NAME,
            "replica_set": False,
            "error": str(primary_err),
        }
        return False


def _check_replica_set(target_client):
    try:
        hello = target_client.admin.command("hello")
        return bool(hello.get("setName"))
    except Exception:
        try:
            is_master = target_client.admin.command("isMaster")
            return bool(is_master.get("setName"))
        except Exception:
            return False


# Run initial connection
init_connection()


def test_connection():
    try:
        res = client.admin.command("ping")
        connection_info["connected"] = True
        connection_info["error"] = None
        return res
    except Exception as e:
        connection_info["connected"] = False
        connection_info["error"] = str(e)
        return {"ok": 0, "error": str(e)}


def get_db_status():
    """Returns live database status metadata for UI headers and health checks."""
    ping = test_connection()
    ok = ping.get("ok") == 1 or ping.get("ok") == 1.0
    rep = is_replica_set() if ok else False
    connection_info["connected"] = ok
    connection_info["replica_set"] = rep
    return dict(connection_info)


def is_replica_set():
    """Checks if connected MongoDB is a replica set (required for distributed transactions)."""
    return _check_replica_set(client)


def to_decimal(val):
    """Safely converts float, int, str, or Decimal128 to Python Decimal."""
    if val is None:
        return Decimal("0.00")
    if isinstance(val, Decimal128):
        return val.to_decimal()
    if isinstance(val, (int, float)):
        return Decimal(str(val))
    if isinstance(val, Decimal):
        return val
    try:
        return Decimal(str(val))
    except Exception:
        return Decimal("0.00")


def serialize_doc(doc):
    """Converts MongoDB BSON types (ObjectId, Decimal128) to JSON-serializable types."""
    if doc is None:
        return None
    if isinstance(doc, list):
        return [serialize_doc(item) for item in doc]
    if isinstance(doc, dict):
        result = {}
        for k, v in doc.items():
            if isinstance(v, ObjectId):
                result[k] = str(v)
            elif isinstance(v, Decimal128):
                result[k] = float(v.to_decimal())
            elif isinstance(v, Decimal):
                result[k] = float(v)
            elif hasattr(v, "isoformat"):
                result[k] = v.isoformat()
            elif isinstance(v, (dict, list)):
                result[k] = serialize_doc(v)
            else:
                result[k] = v
        return result
    return doc
