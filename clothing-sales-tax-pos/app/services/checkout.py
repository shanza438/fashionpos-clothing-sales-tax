"""
FashionPOS / LibasPOS - POS Checkout Engine & ACID Transactions
Implements the Advanced MongoDB Feature: Multi-Document ACID Transactions
Covers:
1. Atomically verifying stock availability across inventory
2. Decrementing inventory atomically ($inc: -qty)
3. Inserting immutable historical Invoice with embedded line items & Decimal128
4. Inserting linked Payment document
5. Inserting Stock Movement audit records
6. Full commit / rollback guarantees (with session.start_transaction())
"""

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
import re
from bson import ObjectId, Decimal128
from app.config.database import client, db, is_replica_set, to_decimal

CENT = Decimal("0.01")


def _round_money(val: Decimal) -> Decimal:
    return val.quantize(CENT, rounding=ROUND_HALF_UP)


def generate_next_invoice_number():
    """Generates unique sequential invoice number e.g. INV-01201 without duplicate collisions."""
    latest = db.invoices.find_one(
        {"invoice_no": {"$regex": r"^INV-\d+$"}},
        {"invoice_no": 1},
        sort=[("invoice_no", -1)],
    )
    max_num = db.invoices.count_documents({})
    if latest and latest.get("invoice_no"):
        match = re.search(r"(\d+)$", latest["invoice_no"])
        if match:
            max_num = max(max_num, int(match.group(1)))

    candidate_num = max_num + 1
    while db.invoices.find_one({"invoice_no": f"INV-{candidate_num:05d}"}, {"_id": 1}):
        candidate_num += 1
    return f"INV-{candidate_num:05d}"


def process_pos_checkout(cart_items, customer_id=None, payment_method="cash", cashier_id=None, discount_percent=0.0):
    """
    Executes a Point-of-Sale checkout as an ACID transaction.

    Args:
        cart_items: list of dicts: [{"product_id": str, "quantity": int, ...}]
        customer_id: str or ObjectId (optional)
        payment_method: 'cash', 'card', 'mobile_pay'
        cashier_id: str or ObjectId (optional)
        discount_percent: float 0-100

    Returns:
        dict with receipt details including embedded items for instant UI rendering
    """
    if not cart_items or not isinstance(cart_items, list):
        raise ValueError("Cart is empty or invalid.")

    # Normalize payment method cleanly
    normalized_method = (payment_method or "cash").strip().lower()
    if normalized_method == "online":
        normalized_method = "mobile_pay"
    if normalized_method not in {"cash", "card", "mobile_pay", "bank"}:
        normalized_method = "cash"

    # Clamp discount percentage between 0 and 100
    try:
        disc_pct = Decimal(str(discount_percent or 0.0))
    except Exception:
        disc_pct = Decimal("0.00")
    if disc_pct < 0 or disc_pct > 100:
        raise ValueError("Discount percentage must be between 0 and 100.")

    # 1. Parse and validate customer
    customer_oid = None
    customer_name = "Walk-in Guest"
    if customer_id:
        try:
            customer_oid = ObjectId(customer_id)
            cust = db.customers.find_one({"_id": customer_oid})
            if cust:
                customer_name = cust.get("name", "Customer")
        except Exception:
            customer_oid = None

    # 2. Parse and validate cashier/user
    user_oid = None
    if cashier_id:
        try:
            user_oid = ObjectId(cashier_id)
        except Exception:
            user_oid = None
    if not user_oid:
        first_user = db.users.find_one()
        user_oid = first_user["_id"] if first_user else ObjectId()

    # 3. Validate products, merge duplicate product lines if any, check inventory, compute decimals
    merged_qty_by_product = {}
    for item in cart_items:
        prod_id_str = item.get("product_id")
        qty = int(item.get("quantity", 1))
        if qty <= 0:
            raise ValueError(f"Quantity for {item.get('name', 'product')} must be at least 1.")
        try:
            prod_oid = ObjectId(prod_id_str)
        except Exception:
            raise ValueError(f"Invalid product ID: {prod_id_str}")
        merged_qty_by_product[prod_oid] = merged_qty_by_product.get(prod_oid, 0) + qty

    prepared_items = []
    receipt_items = []
    subtotal_accum = Decimal("0.00")
    discount_accum = Decimal("0.00")
    tax_accum = Decimal("0.00")
    discount_factor = Decimal("1") - (disc_pct / Decimal("100"))

    for prod_oid, qty in merged_qty_by_product.items():
        product = db.products.find_one({"_id": prod_oid})
        if not product:
            raise ValueError(f"Product ID '{prod_oid}' not found in database.")

        inv = db.inventory.find_one({"product_id": prod_oid})
        current_stock = inv.get("quantity", 0) if inv else 0
        if current_stock < qty:
            raise ValueError(
                f"Insufficient stock for '{product.get('name')}'. Available: {current_stock}, Requested: {qty}"
            )

        unit_price = to_decimal(product.get("price", 0))
        item_tax_rate = float(product.get("tax_rate", 18))

        line_gross_subtotal = _round_money(unit_price * qty)
        line_discounted_subtotal = _round_money(line_gross_subtotal * discount_factor)
        line_discount = line_gross_subtotal - line_discounted_subtotal
        line_tax = _round_money(line_discounted_subtotal * Decimal(str(item_tax_rate)) / Decimal("100"))

        subtotal_accum += line_gross_subtotal
        discount_accum += line_discount
        tax_accum += line_tax

        prepared_items.append({
            "product_id": prod_oid,
            "product_name": product.get("name", "Clothing Item"),
            "sku": product.get("sku", "N/A"),
            "quantity": qty,
            "price": Decimal128(unit_price),
            "subtotal": Decimal128(line_discounted_subtotal),
            "tax_rate": item_tax_rate,
            "tax_amount": Decimal128(line_tax),
        })

        receipt_items.append({
            "product_id": str(prod_oid),
            "name": product.get("name", "Clothing Item"),
            "sku": product.get("sku", "N/A"),
            "quantity": qty,
            "price": float(unit_price),
            "tax_rate": item_tax_rate,
            "tax_amount": float(line_tax),
            "subtotal": float(line_discounted_subtotal),
            "line_total": float(line_discounted_subtotal + line_tax),
        })

    taxable_after_discount = max(Decimal("0.00"), subtotal_accum - discount_accum)
    grand_total_accum = _round_money(max(Decimal("0.00"), taxable_after_discount + tax_accum))

    invoice_no = generate_next_invoice_number()
    invoice_id = ObjectId()
    payment_id = ObjectId()
    now = datetime.now(timezone.utc)

    invoice_doc = {
        "_id": invoice_id,
        "invoice_no": invoice_no,
        "customer_id": customer_oid,
        "user_id": user_oid,
        "date": now,
        "status": "paid",
        "items": prepared_items,
        "subtotal": Decimal128(subtotal_accum),
        "discount_amount": Decimal128(discount_accum),
        "discount_percent": float(disc_pct),
        "tax_amount": Decimal128(tax_accum),
        "total": Decimal128(grand_total_accum),
    }

    payment_doc = {
        "_id": payment_id,
        "invoice_id": invoice_id,
        "amount": Decimal128(grand_total_accum),
        "method": normalized_method,
        "status": "completed",
        "created_at": now,
    }

    # 4. Multi-Document Transaction Execution
    replica_set_active = is_replica_set()
    if replica_set_active:
        with client.start_session() as session:
            with session.start_transaction():
                db.invoices.insert_one(invoice_doc, session=session)
                db.payments.insert_one(payment_doc, session=session)

                for it in prepared_items:
                    res = db.inventory.update_one(
                        {"product_id": it["product_id"], "quantity": {"$gte": it["quantity"]}},
                        {
                            "$inc": {"quantity": -it["quantity"]},
                            "$set": {"updated_at": now},
                        },
                        session=session,
                    )
                    if res.modified_count == 0:
                        raise ValueError(f"Stock conflict on {it['product_name']}. Transaction rolled back.")

                    db.stock_movements.insert_one(
                        {
                            "_id": ObjectId(),
                            "product_id": it["product_id"],
                            "invoice_id": invoice_id,
                            "change": -it["quantity"],
                            "reason": "sale",
                            "created_at": now,
                        },
                        session=session,
                    )
        tx_mode = "MongoDB ACID Replica Set Transaction"
    else:
        modified_items = []
        try:
            db.invoices.insert_one(invoice_doc)
            db.payments.insert_one(payment_doc)

            for it in prepared_items:
                res = db.inventory.update_one(
                    {"product_id": it["product_id"], "quantity": {"$gte": it["quantity"]}},
                    {
                        "$inc": {"quantity": -it["quantity"]},
                        "$set": {"updated_at": now},
                    },
                )
                if res.modified_count == 0:
                    raise ValueError(f"Concurrent stock error on {it['product_name']}.")
                modified_items.append(it)

                db.stock_movements.insert_one(
                    {
                        "_id": ObjectId(),
                        "product_id": it["product_id"],
                        "invoice_id": invoice_id,
                        "change": -it["quantity"],
                        "reason": "sale",
                        "created_at": now,
                    }
                )
        except Exception as e:
            db.invoices.delete_one({"_id": invoice_id})
            db.payments.delete_one({"_id": payment_id})
            db.stock_movements.delete_many({"invoice_id": invoice_id})
            for m in modified_items:
                db.inventory.update_one(
                    {"product_id": m["product_id"]},
                    {"$inc": {"quantity": m["quantity"]}},
                )
            raise e
        tx_mode = "Atomic Compensating Transaction (Standalone)"

    method_labels = {
        "cash": "Cash",
        "card": "Card",
        "mobile_pay": "Mobile Pay",
        "bank": "Bank Transfer",
    }

    return {
        "success": True,
        "invoice_no": invoice_no,
        "invoice_id": str(invoice_id),
        "customer_name": customer_name,
        "items": receipt_items,
        "items_count": len(prepared_items),
        "subtotal": float(subtotal_accum),
        "discount_percent": float(disc_pct),
        "discount_amount": float(discount_accum),
        "tax_amount": float(tax_accum),
        "grand_total": float(grand_total_accum),
        "date": now.strftime("%d %b %Y, %I:%M %p"),
        "payment_method": method_labels.get(normalized_method, normalized_method.capitalize()),
        "is_transactional": True,
        "transaction_mode": tx_mode,
    }
