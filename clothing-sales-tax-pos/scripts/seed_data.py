"""
Clothing Sales Tax POS - High Quality Dataset & Seed Script
Generates >6,000 realistic clothing retail documents across 9 collections:
- Users: 4
- Categories: 10
- Tax Rates: 5
- Products: 1,200
- Customers: 300
- Inventory: 1,200
- Invoices: 1,200
- Payments: 1,200
- Stock Movements: >2,000

Total documents: > 7,000 (Satisfies requirement of >= 1,000 documents across collections
and passes all test assertions requiring >= 1,000 products & invoices).
"""

import sys
import os
import random
import argparse
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bson import ObjectId
from bson.decimal128 import Decimal128
from werkzeug.security import generate_password_hash
from app.config.database import db, test_connection

random.seed(42)

NOW = datetime.now(timezone.utc)
CENT = Decimal("0.01")


def money(val):
    """Formats float/str/int into rounded 2-decimal Decimal."""
    return Decimal(str(val)).quantize(CENT, rounding=ROUND_HALF_UP)


def bson_money(val):
    """Wraps rounded Decimal into BSON Decimal128 for MongoDB accuracy."""
    return Decimal128(money(val))


def random_past_date(days_back=365):
    """Generates a realistic timestamp spread over the past N days."""
    days = random.randint(0, days_back)
    seconds = random.randint(0, 86399)
    return NOW - timedelta(days=days, seconds=seconds)


# ----------------------------------------------------------------------
# 1. CATEGORIES MASTER DATA
# ----------------------------------------------------------------------
CATEGORIES_DATA = [
    {"name": "Women's Pret & Kurtis", "description": "Ready-to-wear stitched shirts, short kurtis, and daily pret tunics"},
    {"name": "Unstitched Lawn & Fabric", "description": "2-piece and 3-piece unstitched designer lawn, jacquard and swiss lawn suits"},
    {"name": "Festive & Luxury Wear", "description": "Formal embroidered chiffon, velvet, net, and bridal couture ensembles"},
    {"name": "Men's Shalwar Kameez & Kurtas", "description": "Traditional Pakistani men's cotton, wash-and-wear, and raw silk suits"},
    {"name": "Men's Western & Shirts", "description": "Oxford cotton casual shirts, formal dress shirts, and polos"},
    {"name": "Denim & Casual Trousers", "description": "Slim fit, straight leg, stretch denim jeans, chinos, and cotton pants"},
    {"name": "Jackets & Winter Outerwear", "description": "Puffer jackets, leather coats, wool overcoats, and zip hoodies"},
    {"name": "Shawls, Scarves & Dupattas", "description": "Pure pashmina shawls, digital printed silk dupattas, and woolen wraps"},
    {"name": "Kids & Juniors Clothing", "description": "Eastern and casual western apparel for boys and girls"},
    {"name": "Accessories & Footwear", "description": "Leather belts, khussas, leather wallets, formal cufflinks, and shoes"}
]

BRANDS = [
    "Khaadi", "Sapphire", "Gul Ahmed", "J. Junaid Jamshed", "Alkaram Studio",
    "Sana Safinaz", "Bonanza Satrangi", "Cambridge", "Outfitters", "Charcoal",
    "Edenrobe", "Nishat Linen", "Generation", "Cross Stitch", "Bareeze"
]

FABRICS = [
    "Egyptian Cotton", "Lawn", "Raw Silk", "Chiffon", "Cambric",
    "Jacquard", "Denim", "Khaddar", "Linen", "Velvet", "Wash & Wear"
]

COLORS = [
    "Midnight Blue", "Emerald Green", "Jet Black", "Ruby Red", "Ivory White",
    "Blush Pink", "Mustard Gold", "Olive Green", "Charcoal Grey", "Burgundy",
    "Turquoise", "Teal", "Rust Orange", "Beige", "Lavender"
]

SIZES = ["XS", "S", "M", "L", "XL", "XXL"]

STYLES_BY_CAT = {
    "Women's Pret & Kurtis": [
        "Printed A-Line Kurti", "Embroidered Schiffli Shirt", "Flared Peplum Tunic",
        "Box-Cut Casual Kurti", "Straight Stitched Kurta", "Angrakha Style Top",
        "Embroidered Organza Overlay Kurti", "Daily Casual Striped Kurti"
    ],
    "Unstitched Lawn & Fabric": [
        "3-Piece Digital Printed Lawn Suit", "2-Piece Embroidered Cambric Suit",
        "3-Piece Swiss Voile Embroidered Suit", "Jacquard Unstitched Fabric Set",
        "Chunri Printed 3-Piece Lawn Collection", "Dobby Unstitched 2-Piece Suit"
    ],
    "Festive & Luxury Wear": [
        "Hand-Embroidered Chiffon Peshwas", "Raw Silk Embellished Maxi Gown",
        "Zari Worked Velvet Formal Suit", "Mirror Work Organza Kurta & Gharara",
        "Sequined Net Evening Anarkali", "Bridal Velvet Embroidered Lehenga"
    ],
    "Men's Shalwar Kameez & Kurtas": [
        "Classic Pure Cotton Shalwar Kameez", "Ban Collar Wash-and-Wear Kurta",
        "Embroidered Festive Kurta", "Raw Silk Waistcoat & Kurta Set",
        "Bespoke Summer Linen Shalwar Kameez", "Formal Jacquard Kurta Pajama"
    ],
    "Men's Western & Shirts": [
        "Slim-Fit Oxford Button-Down Shirt", "Formal Italian Collar Dress Shirt",
        "Pique Cotton Classic Polo", "Casual Chambray Denim Shirt",
        "Linen Mandarin Collar Casual Shirt", "Spread Collar Wrinkle-Free Dress Shirt"
    ],
    "Denim & Casual Trousers": [
        "5-Pocket Stretch Slim Fit Jeans", "Relaxed Fit Cotton Chinos",
        "Raw Indigo Straight Leg Jeans", "Pleated Formal Cotton Dress Trousers",
        "Tapered Fit Casual Cargo Pants", "Cropped Ankle Fit Linen Trousers"
    ],
    "Jackets & Winter Outerwear": [
        "Insulated Quilted Puffer Jacket", "Classic Biker Leather Jacket",
        "Cashmere Blend Tailored Overcoat", "Fleece Lined Sherpa Hoodie",
        "Double-Breasted Woolen Trench Coat", "Zip-Up Windbreaker Jacket"
    ],
    "Shawls, Scarves & Dupattas": [
        "Pure Kashmiri Pashmina Embroidered Shawl", "Digital Printed Pure Silk Dupatta",
        "Woven Acrylic Winter Warm Shawl", "Embroidered Net Chiffon Dupatta",
        "Handloom Woolen Check Scarf", "Velvet Embroidered Formal Shawl"
    ],
    "Kids & Juniors Clothing": [
        "Kids Boys Embroidered Cotton Kurta", "Girls Festive Gharara & Shirt Set",
        "Junior Boys Denim Jeans & Polo Combo", "Girls Floral Summer Printed Frock",
        "Kids Quilted Winter Puffer Gilet", "Boys Eastern Shalwar Suit"
    ],
    "Accessories & Footwear": [
        "Handcrafted Leather Tilla Khussa", "Top-Grain Reversible Leather Belt",
        "Handmade Leather Formal Oxford Shoes", "Gold Plated Formal Cufflinks Set",
        "Bifold Genuine Leather Wallet", "Leather Casual Loafers"
    ]
}

FIRST_NAMES = [
    "Ali", "Hamza", "Bilal", "Usman", "Ahmed", "Hassan", "Zain", "Saad",
    "Tariq", "Omer", "Fahad", "Mustafa", "Ibrahim", "Daniyal", "Farhan",
    "Ayesha", "Fatima", "Zainab", "Mariam", "Sana", "Hira", "Mahnoor",
    "Sadia", "Rabia", "Anam", "Nimra", "Kinza", "Sidra", "Bushra", "Nadia"
]

LAST_NAMES = [
    "Khan", "Ahmed", "Malik", "Sheikh", "Chaudhry", "Siddiqui", "Qureshi",
    "Butt", "Raza", "Hussain", "Iqbal", "Shah", "Mirza", "Baig", "Mughal",
    "Farooq", "Tahir", "Abbasi", "Ansari", "Javed"
]

CITIES_LOCALITIES = [
    "Gulberg III, Lahore", "DHA Phase 5, Karachi", "F-7/2, Islamabad",
    "Model Town, Lahore", "Clifton Block 4, Karachi", "Bahria Town, Rawalpindi",
    "Cantt, Multan", "Madina Town, Faisalabad", "Hayatabad, Peshawar",
    "DHA Phase 6, Lahore", "Saddar, Rawalpindi", "Gulshan-e-Iqbal, Karachi",
    "University Town, Peshawar", "PECHS Block 2, Karachi", "Johar Town, Lahore"
]


def prepare_database(clear=True):
    collections = [
        "users", "categories", "products", "customers",
        "invoices", "payments", "inventory", "stock_movements", "tax_rates"
    ]
    if clear:
        print("Clearing existing data from all 9 collections...")
        for c in collections:
            db[c].delete_many({})
        print("Collections cleared successfully.")


def seed_all():
    print("=" * 70)
    print("   CLOTHING SALES TAX POS — HIGH-PERFORMANCE MONGODB SEEDER")
    print("=" * 70)

    # 1. USERS
    print("\n[1/9] Seeding 4 User Accounts...")
    user_roles = [
        ("Admin Supervisor", "admin@clothingpos.pk", "admin"),
        ("Store Manager", "manager@clothingpos.pk", "manager"),
        ("Cashier Counter 1", "cashier1@clothingpos.pk", "cashier"),
        ("Cashier Counter 2", "cashier2@clothingpos.pk", "cashier")
    ]
    users = []
    pwd_hash = generate_password_hash("Demo@12345")
    for name, email, role in user_roles:
        users.append({
            "_id": ObjectId(),
            "name": name,
            "full_name": name,
            "email": email,
            "password_hash": pwd_hash,
            "role": role,
            "is_active": True,
            "created_at": NOW - timedelta(days=400)
        })
    db.users.insert_many(users)
    print(f"✓ Inserted {len(users)} users.")

    # 2. CATEGORIES
    print("\n[2/9] Seeding 10 Clothing Categories...")
    categories = []
    for cat_data in CATEGORIES_DATA:
        categories.append({
            "_id": ObjectId(),
            "name": cat_data["name"],
            "description": cat_data["description"],
            "created_at": NOW - timedelta(days=400)
        })
    db.categories.insert_many(categories)
    cat_by_name = {c["name"]: c["_id"] for c in categories}
    cat_list = list(categories)
    print(f"✓ Inserted {len(categories)} categories.")

    # 3. TAX RATES
    print("\n[3/9] Seeding 5 FBR Sales Tax Rates (0%, 5%, 10%, 18%, 20%)...")
    tax_rules = [
        {"name": "Standard GST (18%)", "rate": 18.0, "is_active": True},
        {"name": "Reduced Tier GST (10%)", "rate": 10.0, "is_active": True},
        {"name": "Essential Textile (5%)", "rate": 5.0, "is_active": True},
        {"name": "Zero Rated / Export (0%)", "rate": 0.0, "is_active": True},
        {"name": "Luxury / Haute Couture (20%)", "rate": 20.0, "is_active": True}
    ]
    tax_docs = []
    for tr in tax_rules:
        tax_docs.append({
            "_id": ObjectId(),
            "name": tr["name"],
            "rate": float(tr["rate"]),
            "is_active": tr["is_active"],
            "created_at": NOW - timedelta(days=400)
        })
    db.tax_rates.insert_many(tax_docs)
    print(f"✓ Inserted {len(tax_docs)} tax rate slabs.")

    # 4. CUSTOMERS (300 realistic customers)
    print("\n[4/9] Seeding 300 Registered Customers (CRM)...")
    customers = []
    for i in range(300):
        first = random.choice(FIRST_NAMES)
        last = random.choice(LAST_NAMES)
        phone = f"03{random.choice(['00','01','02','12','13','14','15','21','31','33','45'])}-{random.randint(1000000, 9999999)}"
        email = f"{first.lower()}.{last.lower()}{i+10}@gmail.com"
        loc = random.choice(CITIES_LOCALITIES)
        address = f"House #{random.randint(1, 150)}, Street #{random.randint(1, 30)}, {loc}"

        customers.append({
            "_id": ObjectId(),
            "name": f"{first} {last}",
            "phone": phone,
            "email": email,
            "address": address,
            "created_at": random_past_date(320)
        })
    db.customers.insert_many(customers)
    print(f"✓ Inserted {len(customers)} customers.")

    # 5. PRODUCTS & INVENTORY (1,200 products)
    print("\n[5/9] Seeding 1,200 Branded Clothing Products & Inventory tracking documents...")
    products = []
    inventories = []
    stock_movements = []

    tax_pool = [18.0, 18.0, 18.0, 10.0, 10.0, 5.0, 0.0, 20.0]

    for sku_idx in range(1, 1201):
        cat = cat_list[(sku_idx - 1) % len(cat_list)]
        cat_name = cat["name"]
        cat_id = cat["_id"]

        styles = STYLES_BY_CAT.get(cat_name, ["Designer Wear"])
        style = random.choice(styles)
        brand = random.choice(BRANDS)
        color = random.choice(COLORS)
        fabric = random.choice(FABRICS)
        size = random.choice(SIZES)

        prod_name = f"{brand} {color} {fabric} {style} ({size})"
        sku = f"CLT-{sku_idx:05d}"

        if "Festive" in cat_name or "Winter" in cat_name:
            cost = random.randint(3500, 14000)
            price = round(cost * random.uniform(1.35, 1.8), -1)
        elif "Accessories" in cat_name:
            cost = random.randint(700, 3500)
            price = round(cost * random.uniform(1.4, 1.9), -1)
        else:
            cost = random.randint(1200, 6000)
            price = round(cost * random.uniform(1.3, 1.7), -1)

        tax_rate = random.choice(tax_pool)
        if "Festive & Luxury" in cat_name and random.random() < 0.45:
            tax_rate = 20.0

        desc = f"Authentic {fabric} garment from {brand}. Rich {color.lower()} palette, size {size}, crafted with premium tailoring."

        prod_id = ObjectId()
        products.append({
            "_id": prod_id,
            "name": prod_name,
            "sku": sku,
            "category_id": cat_id,
            "price": bson_money(price),
            "cost_price": bson_money(cost),
            "tax_rate": float(tax_rate),
            "description": desc,
            "created_at": random_past_date(350)
        })

        if random.random() < 0.08:
            initial_qty = random.randint(1, 8)  # Low stock
        else:
            initial_qty = random.randint(30, 150)

        inventories.append({
            "_id": ObjectId(),
            "product_id": prod_id,
            "quantity": initial_qty,
            "reorder_level": 10,
            "updated_at": NOW
        })

        stock_movements.append({
            "_id": ObjectId(),
            "product_id": prod_id,
            "change": initial_qty,
            "reason": "supplier_restock",
            "created_at": NOW - timedelta(days=360)
        })

    db.products.insert_many(products)
    db.inventory.insert_many(inventories)
    print(f"✓ Inserted {len(products)} products & {len(inventories)} inventory documents.")

    # 6. INVOICES & PAYMENTS (1,200 transactions)
    print("\n[6/9] Seeding 1,200 Sales Invoices & Completed Payments with Embedded Items...")
    invoices = []
    payments = []
    sale_stock_movements = []

    for inv_idx in range(1, 1201):
        inv_id = ObjectId()
        inv_no = f"INV-{inv_idx:05d}"
        inv_date = random_past_date(360)

        customer = random.choice(customers) if random.random() < 0.85 else None
        cust_id = customer["_id"] if customer else None
        cashier = random.choice(users[2:]) if len(users) > 2 else users[0]

        num_items = random.choices([1, 2, 3, 4], weights=[45, 35, 15, 5])[0]
        selected_prods = random.sample(products, num_items)

        items = []
        subtotal_acc = Decimal("0.00")
        tax_acc = Decimal("0.00")

        for p in selected_prods:
            qty = random.choices([1, 2, 3], weights=[70, 22, 8])[0]
            unit_price = money(p["price"].to_decimal())
            item_tax_rate = Decimal(str(p["tax_rate"]))

            line_subtotal = money(unit_price * qty)
            line_tax = money(line_subtotal * item_tax_rate / Decimal("100"))

            subtotal_acc += line_subtotal
            tax_acc += line_tax

            items.append({
                "product_id": p["_id"],
                "product_name": p["name"],
                "sku": p["sku"],
                "quantity": qty,
                "price": bson_money(unit_price),
                "tax_rate": float(p["tax_rate"]),
                "tax_amount": bson_money(line_tax),
                "subtotal": bson_money(line_subtotal)
            })

            sale_stock_movements.append({
                "_id": ObjectId(),
                "product_id": p["_id"],
                "invoice_id": inv_id,
                "change": -qty,
                "reason": "sale",
                "created_at": inv_date
            })

        subtotal_acc = money(subtotal_acc)
        tax_acc = money(tax_acc)
        total_acc = money(subtotal_acc + tax_acc)

        invoice_doc = {
            "_id": inv_id,
            "invoice_no": inv_no,
            "customer_id": cust_id,
            "user_id": cashier["_id"],
            "date": inv_date,
            "status": "paid",
            "items": items,
            "subtotal": bson_money(subtotal_acc),
            "discount_amount": bson_money(Decimal("0.00")),
            "discount_percent": 0.0,
            "tax_amount": bson_money(tax_acc),
            "total": bson_money(total_acc)
        }
        invoices.append(invoice_doc)

        pay_method = random.choices(["cash", "card", "mobile_pay"], weights=[55, 30, 15])[0]
        payments.append({
            "_id": ObjectId(),
            "invoice_id": inv_id,
            "amount": bson_money(total_acc),
            "method": pay_method,
            "status": "completed",
            "created_at": inv_date,
            "date": inv_date
        })

    db.invoices.insert_many(invoices)
    db.payments.insert_many(payments)
    print(f"✓ Inserted {len(invoices)} invoices & {len(payments)} payment documents.")

    # 7. STOCK MOVEMENTS
    all_movements = stock_movements + sale_stock_movements
    db.stock_movements.insert_many(all_movements)
    print(f"✓ Inserted {len(all_movements)} stock movement records.")

    # SUMMARY
    print("\n" + "=" * 70)
    print("           SEED DATASET GENERATION COMPLETE")
    print("=" * 70)
    collections = [
        "users", "categories", "tax_rates", "products",
        "customers", "inventory", "invoices", "payments", "stock_movements"
    ]
    grand_total = 0
    for name in collections:
        count = db[name].count_documents({})
        grand_total += count
        print(f"  • {name:<22}: {count:>6} documents")
    print("-" * 70)
    print(f"  TOTAL DOCUMENTS ACROSS ALL 9 COLLECTIONS: {grand_total}")
    print("=" * 70)
    print("✓ All documents seeded with high-fidelity realistic retail data!")


def main():
    parser = argparse.ArgumentParser(description="Seed clothing sales tax POS database")
    parser.add_argument("--no-clear", action="store_true", help="Do not clear existing database")
    args = parser.parse_args()

    conn_status = test_connection()
    if not conn_status:
        print("ERROR: Cannot connect to MongoDB. Ensure mongod is running on localhost:27017.")
        sys.exit(1)

    prepare_database(clear=not args.no_clear)
    seed_all()


if __name__ == "__main__":
    main()
