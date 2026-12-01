
import sys
import os

sys.path.append(
    os.path.dirname(os.path.dirname(__file__))
)

from bson import ObjectId
from bson.decimal128 import Decimal128
from datetime import datetime

from app.config.database import db


def test_all_collections_exist():

    expected = {
        "users",
        "categories",
        "products",
        "customers",
        "invoices",
        "payments",
        "inventory",
        "stock_movements",
        "tax_rates"
    }

    actual = set(db.list_collection_names())

    assert expected.issubset(actual)


def test_products_exist():

    assert db.products.count_documents({}) >= 1000


def test_customers_exist():

    assert db.customers.count_documents({}) >= 100


def test_invoices_exist():

    assert db.invoices.count_documents({}) >= 1000


def test_invoice_has_embedded_items():

    invoice = db.invoices.find_one()

    assert invoice is not None
    assert isinstance(invoice["items"], list)
    assert len(invoice["items"]) > 0


def test_invoice_uses_decimal128():

    invoice = db.invoices.find_one()

    assert invoice is not None
    total_val = invoice.get("total") or invoice.get("grand_total")
    assert isinstance(
        total_val,
        Decimal128
    )


def test_product_reference():

    invoice = db.invoices.find_one()

    product_id = invoice["items"][0]["product_id"]

    product = db.products.find_one({
        "_id": product_id
    })

    assert product is not None


def test_indexes_exist():

    indexes = db.products.index_information()

    assert "idx_products_sku" in indexes
    assert "idx_products_text" in indexes
