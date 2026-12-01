
from pymongo import MongoClient
from bson import ObjectId, Decimal128
from faker import Faker
from datetime import datetime, timedelta
from random import randint, choice, uniform
from decimal import Decimal
from werkzeug.security import generate_password_hash

fake = Faker()

# MongoDB connection
client = MongoClient("mongodb://localhost:27017/")
db = client["clothing_sales_tax_pos"]

COLLECTIONS = [
    "users", "categories", "products", "customers",
    "invoices", "payments", "inventory",
    "stock_movements", "tax_rates"
]

# WARNING: This clears ONLY the collections listed above
# inside clothing_sales_tax_pos.
# Back up any existing project data before running.
for name in COLLECTIONS:
    db[name].delete_many({})

def money(value):
    return Decimal128(Decimal(str(round(value, 2))))

# ---------------- CATEGORIES: 10 ----------------
category_names = [
    "Men", "Women", "Kids", "Shirts", "Jeans",
    "Dresses", "Jackets", "Shoes", "Accessories", "Winter Wear"
]

categories = []
for name in category_names:
    categories.append({
        "_id": ObjectId(),
        "name": name,
        "description": f"{name} clothing category",
        "created_at": datetime.utcnow()
    })

db.categories.insert_many(categories)

# ---------------- TAX RATES: 5 ----------------
tax_rates = [
    {"name": "Standard", "rate": 18},
    {"name": "Reduced", "rate": 10},
    {"name": "Zero", "rate": 0},
    {"name": "Special", "rate": 5},
    {"name": "Luxury", "rate": 20}
]

tax_docs = []
for tax in tax_rates:
    tax_docs.append({
        "_id": ObjectId(),
        "name": tax["name"],
        "rate": tax["rate"],
        "is_active": True
    })

db.tax_rates.insert_many(tax_docs)

# ---------------- USERS: 5 ----------------
users = []
for i in range(5):
    users.append({
        "_id": ObjectId(),
        "name": fake.name(),
        "email": f"user{i}@fashionpos.local",
        "password_hash": generate_password_hash("DemoPass123!"),
        "role": choice(["admin", "cashier", "manager"]),
        "created_at": datetime.utcnow()
    })

db.users.insert_many(users)

# ---------------- PRODUCTS: 1800 ----------------
products = []
for i in range(1800):
    products.append({
        "_id": ObjectId(),
        "name": fake.word().title() + f" Clothing {i}",
        "sku": f"SKU-{i+1:05d}",
        "category_id": choice(categories)["_id"],
        "price": money(uniform(500, 15000)),
        "cost_price": money(uniform(200, 8000)),
        "tax_rate": choice(tax_docs)["rate"],
        "created_at": datetime.utcnow()
    })

db.products.insert_many(products)

# ---------------- CUSTOMERS: 1800 ----------------
customers = []
for i in range(1800):
    customers.append({
        "_id": ObjectId(),
        "name": fake.name(),
        "email": f"customer{i}@example.com",
        "phone": fake.phone_number(),
        "address": fake.address(),
        "created_at": datetime.utcnow()
    })

db.customers.insert_many(customers)

# ---------------- INVENTORY: 1800 ----------------
inventory = []
for product in products:
    inventory.append({
        "_id": ObjectId(),
        "product_id": product["_id"],
        "quantity": randint(5, 100),
        "reorder_level": 10,
        "updated_at": datetime.utcnow()
    })

db.inventory.insert_many(inventory)

# ---------------- INVOICES: 1800 ----------------
invoices = []
for i in range(1800):
    product = choice(products)
    customer = choice(customers)
    qty = randint(1, 4)
    price = float(product["price"].to_decimal())
    subtotal = price * qty
    tax = subtotal * product["tax_rate"] / 100
    total = subtotal + tax

    invoices.append({
        "_id": ObjectId(),
        "invoice_no": f"INV-{i+1:05d}",
        "customer_id": customer["_id"],
        "user_id": choice(users)["_id"],
        "items": [{
            "product_id": product["_id"],
            "product_name": product["name"],
            "quantity": qty,
            "price": money(price),
            "tax_rate": product["tax_rate"],
            "tax_amount": money(tax),
            "subtotal": money(subtotal)
        }],
        "subtotal": money(subtotal),
        "tax_amount": money(tax),
        "total": money(total),
        "status": "paid",
        "date": datetime.utcnow() - timedelta(days=randint(0, 365))
    })

db.invoices.insert_many(invoices)

# ---------------- PAYMENTS: 1800 ----------------
payments = []
for invoice in invoices:
    payments.append({
        "_id": ObjectId(),
        "invoice_id": invoice["_id"],
        "amount": invoice["total"],
        "method": choice(["cash", "card", "bank"]),
        "status": "completed",
        "date": invoice["date"]
    })

db.payments.insert_many(payments)

# ---------------- STOCK MOVEMENTS: 980 ----------------
movements = []
for i in range(980):
    product = choice(products)
    movements.append({
        "_id": ObjectId(),
        "product_id": product["_id"],
        "movement_type": choice(["in", "out"]),
        "quantity": randint(1, 20),
        "reference": f"STK-{i+1:05d}",
        "created_at": datetime.utcnow()
    })

db.stock_movements.insert_many(movements)

# ---------------- VERIFY TOTAL ----------------
print("\n========== COLLECTION COUNTS ==========")
total = 0

for name in COLLECTIONS:
    count = db[name].count_documents({})
    total += count
    print(f"{name}: {count}")

print("--------------------------------------")
print(f"TOTAL DOCUMENTS: {total}")
print("======================================")

if total == 10000:
    print("SUCCESS: Exactly 10,000 documents inserted!")
else:
    print("WARNING: Total is not 10,000.")
