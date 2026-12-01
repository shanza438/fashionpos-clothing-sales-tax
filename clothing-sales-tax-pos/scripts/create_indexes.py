"""
FashionPOS - MongoDB Index Creation Script
Defines unique, single-field, compound, text, and sparse indexes across all 9 collections.
"""

import sys
import os

sys.path.append(os.path.dirname(os.path.dirname(__file__)))

from app.config.database import db, test_connection

if not test_connection():
    raise SystemExit("Database connection failed")


def create_all_indexes():
    print("--- Creating Production MongoDB Indexes ---")

    # 1. USERS
    db.users.create_index([("email", 1)], unique=True, name="idx_users_email")
    print("✓ Created idx_users_email (Unique)")

    # 2. CATEGORIES
    db.categories.create_index([("name", 1)], unique=True, name="idx_categories_name")
    print("✓ Created idx_categories_name (Unique)")

    # 3. PRODUCTS
    db.products.create_index([("sku", 1)], unique=True, name="idx_products_sku")
    print("✓ Created idx_products_sku (Unique)")

    db.products.create_index([("category_id", 1)], name="idx_products_category")
    print("✓ Created idx_products_category (Single field)")

    db.products.create_index([("name", "text")], name="idx_products_text")
    print("✓ Created idx_products_text (Full-Text Search)")

    # 4. CUSTOMERS
    db.customers.create_index([("phone", 1)], name="idx_customers_phone")
    db.customers.create_index([("email", 1)], sparse=True, name="idx_customers_email")
    print("✓ Created idx_customers_phone & idx_customers_email (Sparse)")

    # 5. INVOICES
    # Index both invoice_no and invoice_number for compatibility
    db.invoices.create_index([("invoice_no", 1)], unique=True, sparse=True, name="idx_invoice_no")
    db.invoices.create_index([("date", -1)], name="idx_invoice_date")
    db.invoices.create_index(
        [("customer_id", 1), ("date", -1)],
        name="idx_customer_invoice_date"
    )
    print("✓ Created idx_invoice_no (Unique) & idx_customer_invoice_date (Compound)")

    # 6. PAYMENTS
    db.payments.create_index([("invoice_id", 1)], name="idx_payment_invoice")
    print("✓ Created idx_payment_invoice (Single field)")

    # 7. INVENTORY
    db.inventory.create_index([("product_id", 1)], unique=True, name="idx_inventory_product")
    print("✓ Created idx_inventory_product (Unique)")

    # 8. STOCK MOVEMENTS
    db.stock_movements.create_index(
        [("product_id", 1), ("created_at", -1)],
        name="idx_stock_product_date"
    )
    print("✓ Created idx_stock_product_date (Compound)")

    # 9. TAX RATES
    db.tax_rates.create_index([("rate", 1), ("is_active", 1)], name="idx_tax_rate_active")
    print("✓ Created idx_tax_rate_active (Compound)")

    print("\nAll 9 collections indexed successfully!")


if __name__ == "__main__":
    create_all_indexes()
