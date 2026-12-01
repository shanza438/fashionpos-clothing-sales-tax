
from pymongo import MongoClient, ReplaceOne
from app.config.database import db as atlas_db

# LOCAL MongoDB
local_client = MongoClient("mongodb://localhost:27017/")
local_db = local_client["clothing_sales_tax_pos"]

collections = [
    "users",
    "categories",
    "products",
    "customers",
    "invoices",
    "payments",
    "inventory",
    "stock_movements",
    "tax_rates"
]

print("Starting Local to Atlas Migration...\n")

total = 0

for name in collections:
    source = local_db[name]
    target = atlas_db[name]

    documents = list(source.find({}))

    if not documents:
        print(f"{name}: No documents found")
        continue

    # Preserve original _id and relationships
    operations = [
        ReplaceOne(
            {"_id": document["_id"]},
            document,
            upsert=True
        )
        for document in documents
    ]

    result = target.bulk_write(operations, ordered=False)

    count = target.count_documents({})
    total += count

    print(f"{name}: {len(documents)} migrated | Atlas count: {count}")

print("\n================================")
print("ATLAS MIGRATION COMPLETED")
print("================================")
print("Total Atlas Documents:", total)

local_total = sum(local_db[name].count_documents({}) for name in collections)
atlas_total = sum(atlas_db[name].count_documents({}) for name in collections)

print("Local Total:", local_total)
print("Atlas Total:", atlas_total)

if local_total == atlas_total == 10000:
    print("SUCCESS: All 10,000 documents verified!")
else:
    print("WARNING: Check document counts.")
