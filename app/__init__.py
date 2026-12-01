from flask import (
    Flask,
    render_template,
    request,
    redirect,
    url_for,
    flash,
    jsonify,
    session,
    Response,
)
from bson import ObjectId, Decimal128
from decimal import Decimal
from datetime import datetime, timezone
import csv
import io
import math
import os
import json
import re
from werkzeug.security import check_password_hash

from app.config.database import db, to_decimal, get_db_status
from app.services.analytics import (
    get_kpi_summary,
    get_monthly_sales_tax_trends,
    get_top_selling_products,
    get_tax_bracket_breakdown,
    get_customer_clv_insights,
    get_inventory_valuation_and_alerts,
    get_category_wise_revenue,
    get_tax_collection_by_category,
)
from app.services.checkout import process_pos_checkout
from app.services.benchmark import get_database_overview, run_live_explain_benchmarks


def _parse_pagination_args(default_per_page=25, max_per_page=100):
    try:
        page = max(1, int(request.args.get("page", 1)))
    except (ValueError, TypeError):
        page = 1
    try:
        per_page = int(request.args.get("per_page", default_per_page))
        per_page = max(5, min(max_per_page, per_page))
    except (ValueError, TypeError):
        per_page = default_per_page
    return page, per_page


def _build_pagination(page, per_page, total_count):
    total_pages = max(1, math.ceil(total_count / per_page)) if total_count > 0 else 1
    page = min(page, total_pages)
    start_idx = ((page - 1) * per_page) + 1 if total_count > 0 else 0
    end_idx = min(page * per_page, total_count)

    # Compact page window around current page
    pages = []
    if total_pages <= 7:
        pages = list(range(1, total_pages + 1))
    else:
        pages = [1]
        if page > 3:
            pages.append(None)
        for p in range(max(2, page - 1), min(total_pages, page + 2)):
            pages.append(p)
        if page < total_pages - 2:
            pages.append(None)
        pages.append(total_pages)

    return {
        "page": page,
        "per_page": per_page,
        "total_count": total_count,
        "total_pages": total_pages,
        "has_prev": page > 1,
        "has_next": page < total_pages,
        "start_idx": start_idx,
        "end_idx": end_idx,
        "pages": pages,
    }


def _safe_regex(text):
    return {"$regex": re.escape(text), "$options": "i"}


def create_app():
    app = Flask(__name__)
    app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "clothing-pos-secret-key-2026")

    @app.context_processor
    def inject_helpers():
        def format_currency(val):
            d = to_decimal(val)
            return f"Rs. {d:,.2f}"

        return dict(
            format_currency=format_currency,
            current_user=session.get("user"),
            db_status=get_db_status(),
        )

    @app.route("/api/health")
    def api_health():
        status = get_db_status()
        code = 200 if status.get("connected") else 503
        return jsonify(status), code

    # =====================================
    # DASHBOARD
    # =====================================
    @app.route("/")
    def dashboard():
        try:
            kpis = get_kpi_summary()
            monthly_trends = get_monthly_sales_tax_trends()
            category_revenue = get_category_wise_revenue()

            recent_invoices_raw = list(
                db.invoices.aggregate([
                    {"$sort": {"date": -1}},
                    {"$limit": 8},
                    {
                        "$lookup": {
                            "from": "customers",
                            "localField": "customer_id",
                            "foreignField": "_id",
                            "as": "cust",
                        }
                    },
                    {"$unwind": {"path": "$cust", "preserveNullAndEmptyArrays": True}},
                    {
                        "$project": {
                            "_id": 1,
                            "invoice_no": 1,
                            "customer_name": {"$ifNull": ["$cust.name", "Walk-in Guest"]},
                            "date": 1,
                            "total": 1,
                            "tax_amount": 1,
                            "status": 1,
                            "items_count": {"$size": {"$ifNull": ["$items", []]}},
                        }
                    },
                ])
            )

            recent_invoices = []
            for inv in recent_invoices_raw:
                d = inv.get("date")
                date_str = d.strftime("%d %b %Y, %I:%M %p") if hasattr(d, "strftime") else "Recent"
                recent_invoices.append({
                    "id": str(inv["_id"]),
                    "invoice_no": inv.get("invoice_no", "N/A"),
                    "customer_name": inv.get("customer_name", "Walk-in Guest"),
                    "date": date_str,
                    "total": float(to_decimal(inv.get("total", 0))),
                    "tax": float(to_decimal(inv.get("tax_amount", 0))),
                    "status": inv.get("status", "paid"),
                    "items_count": inv.get("items_count", 0),
                })

            return render_template(
                "dashboard.html",
                kpis=kpis,
                monthly_trends=monthly_trends,
                category_revenue=category_revenue[:6],
                recent_invoices=recent_invoices,
            )
        except Exception as e:
            flash(f"Error loading dashboard: {e}", "error")
            return render_template(
                "dashboard.html",
                kpis={},
                monthly_trends=[],
                category_revenue=[],
                recent_invoices=[],
            )

    # =====================================
    # PRODUCTS - CRUD, SEARCH, FILTER, SORT, PAGINATE
    # =====================================
    @app.route("/products")
    def products():
        search_query = request.args.get("q", "").strip()
        selected_category = request.args.get("category", "").strip()
        stock_filter = request.args.get("stock_status", "").strip()
        sort_by = request.args.get("sort", "name").strip()
        sort_dir = request.args.get("order", "asc").strip().lower()
        page, per_page = _parse_pagination_args(default_per_page=25)

        sort_order = -1 if sort_dir == "desc" else 1
        sort_map = {
            "name": {"name": sort_order},
            "sku": {"sku": sort_order},
            "price": {"price": sort_order},
            "tax_rate": {"tax_rate": sort_order},
            "stock": {"quantity": sort_order, "name": 1},
        }

        match_filter = {}
        using_text_search = False

        if search_query:
            try:
                text_hits = db.products.count_documents({"$text": {"$search": search_query}})
                if text_hits > 0:
                    match_filter["$text"] = {"$search": search_query}
                    using_text_search = True
                else:
                    rx = _safe_regex(search_query)
                    match_filter["$or"] = [{"name": rx}, {"sku": rx}]
            except Exception:
                rx = _safe_regex(search_query)
                match_filter["$or"] = [{"name": rx}, {"sku": rx}]

        if selected_category:
            try:
                match_filter["category_id"] = ObjectId(selected_category)
            except Exception:
                pass

        base_pipeline = [
            {"$match": match_filter},
            {
                "$lookup": {
                    "from": "categories",
                    "localField": "category_id",
                    "foreignField": "_id",
                    "as": "category",
                }
            },
            {"$unwind": {"path": "$category", "preserveNullAndEmptyArrays": True}},
            {
                "$lookup": {
                    "from": "inventory",
                    "localField": "_id",
                    "foreignField": "product_id",
                    "as": "stock",
                }
            },
            {"$unwind": {"path": "$stock", "preserveNullAndEmptyArrays": True}},
            {
                "$project": {
                    "_id": 1,
                    "name": 1,
                    "sku": 1,
                    "price": 1,
                    "cost_price": 1,
                    "tax_rate": 1,
                    "category_id": 1,
                    "category_name": {"$ifNull": ["$category.name", "General"]},
                    "quantity": {"$ifNull": ["$stock.quantity", 0]},
                    "reorder_level": {"$ifNull": ["$stock.reorder_level", 10]},
                }
            },
        ]

        if stock_filter == "out":
            base_pipeline.append({"$match": {"quantity": {"$lte": 0}}})
        elif stock_filter == "low":
            base_pipeline.append({"$match": {"$expr": {"$and": [{"$gt": ["$quantity", 0]}, {"$lte": ["$quantity", "$reorder_level"]}]}}})
        elif stock_filter == "in":
            base_pipeline.append({"$match": {"$expr": {"$gt": ["$quantity", "$reorder_level"]}}})

        if using_text_search and sort_by == "name":
            sort_stage = {"$sort": {"score": {"$meta": "textScore"}, "name": 1}}
        else:
            sort_stage = {"$sort": sort_map.get(sort_by, {"name": 1})}

        count_res = list(db.products.aggregate(base_pipeline + [{"$count": "total"}]))
        total_count = count_res[0]["total"] if count_res else 0
        pagination = _build_pagination(page, per_page, total_count)
        skip = (pagination["page"] - 1) * per_page

        paged_pipeline = base_pipeline + [sort_stage, {"$skip": skip}, {"$limit": per_page}]
        products_list = list(db.products.aggregate(paged_pipeline))
        categories = list(db.categories.find().sort("name", 1))
        tax_rates = list(db.tax_rates.find({"is_active": True}).sort("rate", 1))

        formatted_products = []
        for p in products_list:
            qty = p.get("quantity", 0)
            reorder = p.get("reorder_level", 10)
            status = "Out of Stock" if qty <= 0 else ("Low Stock" if qty <= reorder else "In Stock")
            badge = "badge-danger" if qty <= 0 else ("badge-warning" if qty <= reorder else "badge-success")

            formatted_products.append({
                "id": str(p["_id"]),
                "name": p["name"],
                "sku": p["sku"],
                "category_id": str(p.get("category_id", "")),
                "category_name": p["category_name"],
                "price": float(to_decimal(p.get("price", 0))),
                "cost_price": float(to_decimal(p.get("cost_price", 0))),
                "tax_rate": float(p.get("tax_rate", 18)),
                "quantity": qty,
                "reorder_level": reorder,
                "status": status,
                "badge": badge,
            })

        return render_template(
            "products.html",
            products=formatted_products,
            categories=categories,
            tax_rates=tax_rates,
            search_query=search_query,
            selected_category=selected_category,
            stock_filter=stock_filter,
            sort_by=sort_by,
            sort_dir=sort_dir,
            using_text_search=using_text_search,
            pagination=pagination,
        )

    @app.route("/products/add", methods=["POST"])
    def add_product():
        try:
            name = request.form.get("name", "").strip()
            sku = request.form.get("sku", "").strip()
            category_id = request.form.get("category_id", "").strip()
            description = request.form.get("description", "").strip()
            initial_stock = int(request.form.get("stock", 50))

            if not name or not sku or not category_id:
                raise ValueError("Name, SKU, and Category are required.")

            price = Decimal(request.form.get("price", "0"))
            cost_price = Decimal(request.form.get("cost_price", "0"))
            tax_rate = Decimal(request.form.get("tax_rate", "18"))

            if price < 0 or cost_price < 0 or tax_rate < 0:
                raise ValueError("Prices and tax rates cannot be negative.")
            if initial_stock < 0:
                raise ValueError("Initial stock cannot be negative.")

            category_oid = ObjectId(category_id)
            if not db.categories.find_one({"_id": category_oid}):
                raise ValueError("Selected category does not exist.")

            if db.products.find_one({"sku": sku}):
                raise ValueError(f"SKU '{sku}' already exists.")

            product_id = ObjectId()
            now = datetime.now(timezone.utc)

            db.products.insert_one({
                "_id": product_id,
                "name": name,
                "sku": sku,
                "category_id": category_oid,
                "price": Decimal128(price),
                "cost_price": Decimal128(cost_price),
                "tax_rate": float(tax_rate),
                "description": description or "Quality apparel item.",
                "created_at": now,
            })

            db.inventory.insert_one({
                "_id": ObjectId(),
                "product_id": product_id,
                "quantity": max(0, initial_stock),
                "reorder_level": 10,
                "updated_at": now,
            })

            if initial_stock > 0:
                db.stock_movements.insert_one({
                    "_id": ObjectId(),
                    "product_id": product_id,
                    "change": initial_stock,
                    "reason": "initial_stock",
                    "created_at": now,
                })

            flash(f"Product '{name}' added successfully!", "success")
        except Exception as e:
            flash(f"Error adding product: {e}", "error")

        return redirect(url_for("products"))

    @app.route("/products/edit/<product_id>", methods=["POST"])
    def edit_product(product_id):
        try:
            prod_oid = ObjectId(product_id)
            name = request.form.get("name", "").strip()
            sku = request.form.get("sku", "").strip()
            category_id = request.form.get("category_id", "").strip()
            stock_qty = int(request.form.get("stock", 0))

            if not name or not sku or not category_id:
                raise ValueError("Name, SKU, and Category are required.")
            if stock_qty < 0:
                raise ValueError("Stock quantity cannot be negative.")

            price = Decimal(request.form.get("price", "0"))
            cost_price = Decimal(request.form.get("cost_price", "0"))
            tax_rate = Decimal(request.form.get("tax_rate", "18"))
            if price < 0 or cost_price < 0 or tax_rate < 0:
                raise ValueError("Prices and tax rates cannot be negative.")

            existing = db.products.find_one({"sku": sku, "_id": {"$ne": prod_oid}})
            if existing:
                raise ValueError(f"SKU '{sku}' is already in use by another product.")

            now = datetime.now(timezone.utc)
            db.products.update_one(
                {"_id": prod_oid},
                {
                    "$set": {
                        "name": name,
                        "sku": sku,
                        "category_id": ObjectId(category_id),
                        "price": Decimal128(price),
                        "cost_price": Decimal128(cost_price),
                        "tax_rate": float(tax_rate),
                        "updated_at": now,
                    }
                },
            )

            prev_inv = db.inventory.find_one({"product_id": prod_oid})
            prev_qty = prev_inv.get("quantity", 0) if prev_inv else 0
            delta = stock_qty - prev_qty

            db.inventory.update_one(
                {"product_id": prod_oid},
                {
                    "$set": {
                        "quantity": stock_qty,
                        "updated_at": now,
                    },
                    "$setOnInsert": {"reorder_level": 10},
                },
                upsert=True,
            )

            if delta != 0:
                db.stock_movements.insert_one({
                    "_id": ObjectId(),
                    "product_id": prod_oid,
                    "change": delta,
                    "reason": "catalog_edit_adjustment",
                    "created_at": now,
                })

            flash(f"Product '{name}' updated successfully!", "success")
        except Exception as e:
            flash(f"Could not update product: {e}", "error")

        return redirect(url_for("products"))

    @app.route("/products/delete/<product_id>", methods=["POST"])
    def delete_product(product_id):
        try:
            prod_oid = ObjectId(product_id)

            in_invoice = db.invoices.find_one({"items.product_id": prod_oid})
            if in_invoice:
                flash("Cannot delete product: Historical invoices reference this item for tax compliance.", "error")
                return redirect(url_for("products"))

            res = db.products.delete_one({"_id": prod_oid})
            if res.deleted_count > 0:
                db.inventory.delete_one({"product_id": prod_oid})
                flash("Product deleted successfully.", "success")
            else:
                flash("Product not found.", "error")
        except Exception as e:
            flash(f"Error deleting product: {e}", "error")

        return redirect(url_for("products"))

    @app.route("/api/products/<product_id>")
    def api_product_detail(product_id):
        """Fetches full product details including category, inventory, and sales statistics."""
        try:
            prod_oid = ObjectId(product_id)
            prod = db.products.find_one({"_id": prod_oid})
            if not prod:
                return jsonify({"error": "Product not found"}), 404

            cat = db.categories.find_one({"_id": prod.get("category_id")}) if prod.get("category_id") else None
            inv = db.inventory.find_one({"product_id": prod_oid})

            sales_stat = list(
                db.invoices.aggregate([
                    {"$match": {"items.product_id": prod_oid}},
                    {"$unwind": "$items"},
                    {"$match": {"items.product_id": prod_oid}},
                    {
                        "$group": {
                            "_id": None,
                            "total_sold": {"$sum": "$items.quantity"},
                            "total_revenue": {"$sum": "$items.subtotal"},
                        }
                    },
                ])
            )
            sold_qty = sales_stat[0]["total_sold"] if sales_stat else 0
            sold_rev = float(to_decimal(sales_stat[0]["total_revenue"])) if sales_stat else 0.0

            return jsonify({
                "id": str(prod["_id"]),
                "name": prod.get("name", "Product"),
                "sku": prod.get("sku", "-"),
                "category_name": cat.get("name", "General") if cat else "General",
                "price": float(to_decimal(prod.get("price", 0))),
                "cost_price": float(to_decimal(prod.get("cost_price", 0))),
                "tax_rate": float(prod.get("tax_rate", 18)),
                "quantity": inv.get("quantity", 0) if inv else 0,
                "reorder_level": inv.get("reorder_level", 10) if inv else 10,
                "description": prod.get("description", "Premium clothing item tailored to high quality standards."),
                "total_sold": sold_qty,
                "total_revenue": sold_rev,
            })
        except Exception as e:
            return jsonify({"error": str(e)}), 400

    # =====================================
    # CUSTOMERS - CRUD & PAGINATION
    # =====================================
    @app.route("/customers")
    def customers():
        search_query = request.args.get("q", "").strip()
        sort_by = request.args.get("sort", "name").strip()
        sort_dir = request.args.get("order", "asc").strip().lower()
        page, per_page = _parse_pagination_args(default_per_page=25)

        sort_order = -1 if sort_dir == "desc" else 1
        sort_map = {
            "name": {"name": sort_order},
            "orders": {"order_count": sort_order, "name": 1},
            "spend": {"total_purchases": sort_order, "name": 1},
        }

        match_filter = {}
        if search_query:
            rx = _safe_regex(search_query)
            match_filter["$or"] = [{"name": rx}, {"phone": rx}, {"email": rx}]

        total_count = db.customers.count_documents(match_filter)
        pagination = _build_pagination(page, per_page, total_count)
        skip = (pagination["page"] - 1) * per_page

        pipeline = [
            {"$match": match_filter},
            {
                "$lookup": {
                    "from": "invoices",
                    "localField": "_id",
                    "foreignField": "customer_id",
                    "as": "invoices",
                }
            },
            {
                "$project": {
                    "_id": 1,
                    "name": 1,
                    "email": {"$ifNull": ["$email", "N/A"]},
                    "phone": {"$ifNull": ["$phone", "N/A"]},
                    "address": {"$ifNull": ["$address", "N/A"]},
                    "order_count": {"$size": "$invoices"},
                    "total_purchases": {"$sum": "$invoices.total"},
                }
            },
            {"$sort": sort_map.get(sort_by, {"name": 1})},
            {"$skip": skip},
            {"$limit": per_page},
        ]

        raw_customers = list(db.customers.aggregate(pipeline))
        customer_list = []
        for c in raw_customers:
            customer_list.append({
                "id": str(c["_id"]),
                "name": c.get("name", "Unnamed"),
                "email": c.get("email", "-"),
                "phone": c.get("phone", "-"),
                "address": c.get("address", "-"),
                "order_count": c.get("order_count", 0),
                "total_purchases": float(to_decimal(c.get("total_purchases", 0))),
            })

        return render_template(
            "customers.html",
            customers=customer_list,
            search_query=search_query,
            sort_by=sort_by,
            sort_dir=sort_dir,
            pagination=pagination,
        )

    @app.route("/api/customers/search")
    def api_customers_search():
        q = request.args.get("q", "").strip()
        filt = {}
        if q:
            rx = _safe_regex(q)
            filt["$or"] = [{"name": rx}, {"phone": rx}, {"email": rx}]
        rows = list(db.customers.find(filt, {"name": 1, "phone": 1}).sort("name", 1).limit(50))
        return jsonify([
            {"id": str(c["_id"]), "name": c.get("name", "Customer"), "phone": c.get("phone", "-")}
            for c in rows
        ])

    @app.route("/customers/add", methods=["POST"])
    def add_customer():
        try:
            name = request.form.get("name", "").strip()
            email = request.form.get("email", "").strip()
            phone = request.form.get("phone", "").strip()
            address = request.form.get("address", "").strip()

            if not name or not phone:
                raise ValueError("Customer Name and Phone number are required.")

            if email:
                existing_email = db.customers.find_one({"email": email})
                if existing_email:
                    raise ValueError(f"Customer with email '{email}' already exists.")

            cust_id = ObjectId()
            db.customers.insert_one({
                "_id": cust_id,
                "name": name,
                "email": email or None,
                "phone": phone,
                "address": address or None,
                "created_at": datetime.now(timezone.utc),
            })

            flash(f"Customer '{name}' registered successfully!", "success")
        except Exception as e:
            flash(f"Error registering customer: {e}", "error")

        return redirect(url_for("customers"))

    @app.route("/customers/edit/<customer_id>", methods=["POST"])
    def edit_customer(customer_id):
        try:
            cust_oid = ObjectId(customer_id)
            name = request.form.get("name", "").strip()
            email = request.form.get("email", "").strip()
            phone = request.form.get("phone", "").strip()
            address = request.form.get("address", "").strip()

            if not name or not phone:
                raise ValueError("Name and phone are required.")

            if email:
                dup = db.customers.find_one({"email": email, "_id": {"$ne": cust_oid}})
                if dup:
                    raise ValueError(f"Email '{email}' belongs to another customer.")

            db.customers.update_one(
                {"_id": cust_oid},
                {
                    "$set": {
                        "name": name,
                        "email": email or None,
                        "phone": phone,
                        "address": address or None,
                        "updated_at": datetime.now(timezone.utc),
                    }
                },
            )
            flash("Customer updated successfully!", "success")
        except Exception as e:
            flash(f"Error updating customer: {e}", "error")

        return redirect(url_for("customers"))

    @app.route("/customers/delete/<customer_id>", methods=["POST"])
    def delete_customer(customer_id):
        try:
            cust_oid = ObjectId(customer_id)
            if db.invoices.find_one({"customer_id": cust_oid}):
                flash("Cannot delete customer with historical sales records.", "error")
                return redirect(url_for("customers"))

            res = db.customers.delete_one({"_id": cust_oid})
            if res.deleted_count > 0:
                flash("Customer deleted successfully.", "success")
            else:
                flash("Customer not found.", "error")
        except Exception as e:
            flash(f"Error deleting customer: {e}", "error")

        return redirect(url_for("customers"))

    # =====================================
    # POINT OF SALE (POS) & TRANSACTIONS
    # =====================================
    @app.route("/pos")
    def pos():
        pipeline = [
            {"$sort": {"name": 1}},
            {"$limit": 60},
            {
                "$lookup": {
                    "from": "inventory",
                    "localField": "_id",
                    "foreignField": "product_id",
                    "as": "inv",
                }
            },
            {"$unwind": {"path": "$inv", "preserveNullAndEmptyArrays": True}},
            {
                "$lookup": {
                    "from": "categories",
                    "localField": "category_id",
                    "foreignField": "_id",
                    "as": "cat",
                }
            },
            {"$unwind": {"path": "$cat", "preserveNullAndEmptyArrays": True}},
            {
                "$project": {
                    "_id": 1,
                    "name": 1,
                    "sku": 1,
                    "price": 1,
                    "tax_rate": 1,
                    "category_name": {"$ifNull": ["$cat.name", "General"]},
                    "quantity": {"$ifNull": ["$inv.quantity", 0]},
                }
            },
        ]

        products_list = list(db.products.aggregate(pipeline))
        formatted_products = [
            {
                "id": str(p["_id"]),
                "name": p["name"],
                "sku": p["sku"],
                "price": float(to_decimal(p.get("price", 0))),
                "tax_rate": float(p.get("tax_rate", 18)),
                "category": p["category_name"],
                "stock": p.get("quantity", 0),
            }
            for p in products_list
        ]

        categories = list(db.categories.find().sort("name", 1))
        customers = list(db.customers.find().sort("name", 1).limit(100))
        tax_rates = list(db.tax_rates.find({"is_active": True}).sort("rate", 1))

        return render_template(
            "pos.html",
            products=formatted_products,
            categories=categories,
            customers=customers,
            tax_rates=tax_rates,
        )

    @app.route("/api/products/search")
    def api_products_search():
        """Fast live search for POS using MongoDB $text index with regex fallback."""
        q = request.args.get("q", "").strip()
        cat_id = request.args.get("category", "").strip()

        match_filter = {}
        using_text = False
        if q:
            try:
                if db.products.count_documents({"$text": {"$search": q}}) > 0:
                    match_filter["$text"] = {"$search": q}
                    using_text = True
                else:
                    rx = _safe_regex(q)
                    match_filter["$or"] = [{"name": rx}, {"sku": rx}]
            except Exception:
                rx = _safe_regex(q)
                match_filter["$or"] = [{"name": rx}, {"sku": rx}]

        if cat_id:
            try:
                match_filter["category_id"] = ObjectId(cat_id)
            except Exception:
                pass

        pipeline = [{"$match": match_filter}]
        if using_text:
            pipeline.append({"$sort": {"score": {"$meta": "textScore"}}})
        else:
            pipeline.append({"$sort": {"name": 1}})

        pipeline.extend([
            {"$limit": 60},
            {
                "$lookup": {
                    "from": "inventory",
                    "localField": "_id",
                    "foreignField": "product_id",
                    "as": "inv",
                }
            },
            {"$unwind": {"path": "$inv", "preserveNullAndEmptyArrays": True}},
            {
                "$lookup": {
                    "from": "categories",
                    "localField": "category_id",
                    "foreignField": "_id",
                    "as": "cat",
                }
            },
            {"$unwind": {"path": "$cat", "preserveNullAndEmptyArrays": True}},
            {
                "$project": {
                    "_id": 1,
                    "name": 1,
                    "sku": 1,
                    "price": 1,
                    "tax_rate": 1,
                    "category": {"$ifNull": ["$cat.name", "General"]},
                    "stock": {"$ifNull": ["$inv.quantity", 0]},
                }
            },
        ])

        results = list(db.products.aggregate(pipeline))
        return jsonify([
            {
                "id": str(r["_id"]),
                "name": r["name"],
                "sku": r["sku"],
                "category": r.get("category", "General"),
                "price": float(to_decimal(r.get("price", 0))),
                "tax_rate": float(r.get("tax_rate", 18)),
                "stock": r.get("stock", 0),
            }
            for r in results
        ])

    @app.route("/pos/checkout", methods=["POST"])
    def pos_checkout():
        """Executes ACID Transaction for POS sale across invoices, payments, inventory, and stock_movements."""
        try:
            data = request.get_json(silent=True) or request.form

            cart_data = data.get("cart")
            if isinstance(cart_data, str):
                cart_items = json.loads(cart_data)
            else:
                cart_items = cart_data

            customer_id = data.get("customer_id") or None
            payment_method = data.get("payment_method", "cash")
            discount_percent = float(data.get("discount_percent", 0.0) or 0.0)
            cashier_id = (session.get("user") or {}).get("id")

            receipt = process_pos_checkout(
                cart_items=cart_items,
                customer_id=customer_id,
                payment_method=payment_method,
                cashier_id=cashier_id,
                discount_percent=discount_percent,
            )

            return jsonify({
                "success": True,
                "message": "Sale completed successfully via MongoDB Transaction!",
                "receipt": receipt,
            })
        except Exception as e:
            return jsonify({
                "success": False,
                "error": str(e),
            }), 400

    @app.route("/pos/customer/quick-add", methods=["POST"])
    def pos_quick_add_customer():
        """Allows instant registration of a customer directly from POS register."""
        try:
            data = request.get_json(silent=True) or request.form
            name = (data.get("name") or "").strip()
            phone = (data.get("phone") or "").strip()
            email = (data.get("email") or "").strip()
            address = (data.get("address") or "").strip()

            if not name or not phone:
                return jsonify({"success": False, "error": "Customer Name and Phone are required."}), 400

            if email and db.customers.find_one({"email": email}):
                return jsonify({"success": False, "error": f"Customer with email '{email}' already exists."}), 400

            cust_id = ObjectId()
            db.customers.insert_one({
                "_id": cust_id,
                "name": name,
                "phone": phone,
                "email": email or None,
                "address": address or None,
                "created_at": datetime.now(timezone.utc),
            })

            return jsonify({
                "success": True,
                "customer": {
                    "id": str(cust_id),
                    "name": name,
                    "phone": phone,
                },
            })
        except Exception as e:
            return jsonify({"success": False, "error": str(e)}), 400

    @app.route("/invoices/<invoice_id>/receipt")
    def view_receipt(invoice_id):
        """Fetches full receipt details for modal display and printing."""
        try:
            inv_oid = ObjectId(invoice_id)
            inv = db.invoices.find_one({"_id": inv_oid})
            if not inv:
                return jsonify({"error": "Invoice not found"}), 404

            cust = db.customers.find_one({"_id": inv.get("customer_id")}) if inv.get("customer_id") else None
            payment = db.payments.find_one({"invoice_id": inv_oid})

            d = inv.get("date")
            date_str = d.strftime("%d %b %Y, %I:%M %p") if hasattr(d, "strftime") else "Recent"

            formatted_items = []
            for it in inv.get("items", []):
                sub = float(to_decimal(it.get("subtotal", 0)))
                tax_amt = float(to_decimal(it.get("tax_amount", 0)))
                formatted_items.append({
                    "name": it.get("product_name", "Item"),
                    "sku": it.get("sku", "-"),
                    "quantity": it.get("quantity", 1),
                    "price": float(to_decimal(it.get("price", 0))),
                    "tax_rate": it.get("tax_rate", 0),
                    "tax_amount": tax_amt,
                    "subtotal": sub,
                    "line_total": round(sub + tax_amt, 2),
                })

            raw_method = (payment.get("method", "cash") if payment else "cash").lower()
            method_labels = {
                "cash": "Cash",
                "card": "Card",
                "mobile_pay": "Mobile Pay",
                "online": "Mobile Pay",
                "bank": "Bank Transfer",
            }

            return jsonify({
                "invoice_no": inv.get("invoice_no", "N/A"),
                "date": date_str,
                "customer_name": cust.get("name") if cust else "Walk-in Guest",
                "customer_phone": cust.get("phone", "-") if cust else "-",
                "payment_method": method_labels.get(raw_method, raw_method.capitalize()),
                "items": formatted_items,
                "subtotal": float(to_decimal(inv.get("subtotal", 0))),
                "discount_amount": float(to_decimal(inv.get("discount_amount", 0))),
                "discount_percent": float(inv.get("discount_percent", 0) or 0),
                "tax_amount": float(to_decimal(inv.get("tax_amount", 0))),
                "grand_total": float(to_decimal(inv.get("total", 0))),
            })
        except Exception as e:
            return jsonify({"error": str(e)}), 400

    # =====================================
    # REPORTS & ANALYTICS
    # =====================================
    @app.route("/reports")
    def reports():
        try:
            kpis = get_kpi_summary()
            monthly_trends = get_monthly_sales_tax_trends()
            top_products = get_top_selling_products(limit=10)
            tax_breakdown = get_tax_bracket_breakdown()
            customer_insights = get_customer_clv_insights(limit=12)
            inventory_health = get_inventory_valuation_and_alerts()
            category_revenue = get_category_wise_revenue()
            tax_by_category = get_tax_collection_by_category()

            return render_template(
                "reports.html",
                kpis=kpis,
                monthly_trends=monthly_trends,
                top_products=top_products,
                tax_breakdown=tax_breakdown,
                customer_insights=customer_insights,
                inventory_health=inventory_health,
                category_revenue=category_revenue,
                tax_by_category=tax_by_category,
            )
        except Exception as e:
            flash(f"Error loading reports: {e}", "error")
            return render_template(
                "reports.html",
                kpis={},
                monthly_trends=[],
                top_products=[],
                tax_breakdown=[],
                customer_insights=[],
                inventory_health={"low_stock_alerts": [], "total_retail_valuation": 0, "total_holding_cost": 0, "potential_margin": 0, "total_stock_units": 0},
                category_revenue=[],
                tax_by_category=[],
            )

    @app.route("/api/reports/data")
    def api_reports_data():
        """JSON endpoint returning data for interactive dynamic charts."""
        return jsonify({
            "monthly_trends": get_monthly_sales_tax_trends(),
            "top_products": get_top_selling_products(limit=10),
            "tax_breakdown": get_tax_bracket_breakdown(),
            "customer_clv": get_customer_clv_insights(limit=10),
            "category_revenue": get_category_wise_revenue(),
            "tax_by_category": get_tax_collection_by_category(),
        })

    @app.route("/reports/export")
    def export_reports_csv():
        """Exports FBR Sales Tax Audit & Monthly Revenue summary as CSV."""
        trends = get_monthly_sales_tax_trends()
        brackets = get_tax_bracket_breakdown()
        categories_rev = get_category_wise_revenue()

        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["LibasPOS - Sales Tax & Revenue Audit Report"])
        writer.writerow([])
        writer.writerow(["Monthly Sales & Tax Trends"])
        writer.writerow(["Period", "Orders", "Taxable Sales (PKR)", "Tax Collected (PKR)", "Gross Revenue (PKR)"])
        for t in trends:
            writer.writerow([t["period"], t["order_count"], t["taxable_sales"], t["tax_collected"], t["gross_revenue"]])

        writer.writerow([])
        writer.writerow(["Sales Tax Bracket Breakdown"])
        writer.writerow(["Tax Bracket", "Rate %", "Items Sold", "Taxable Base (PKR)", "Tax Collected (PKR)", "Share %"])
        for b in brackets:
            writer.writerow([b["bracket_name"], b["rate"], b["items_sold"], b["taxable_base"], b["tax_collected"], b["share_percentage"]])

        writer.writerow([])
        writer.writerow(["Category Revenue & Tax"])
        writer.writerow(["Category", "Units Sold", "Revenue (PKR)", "Tax (PKR)", "Share %"])
        for c in categories_rev:
            writer.writerow([c["category_name"], c["total_quantity"], c["total_revenue"], c["total_tax"], c["share_percentage"]])

        return Response(
            output.getvalue(),
            mimetype="text/csv",
            headers={"Content-Disposition": "attachment; filename=libaspos_tax_audit_report.csv"},
        )

    # =====================================
    # MONGODB ARCHITECTURE & EXPLAIN LAB
    # =====================================
    @app.route("/mongodb-lab")
    def mongodb_lab():
        overview = get_database_overview()
        return render_template("mongodb_lab.html", overview=overview)

    @app.route("/api/mongodb-lab/explain")
    def api_mongodb_explain():
        try:
            benchmarks = run_live_explain_benchmarks()
            return jsonify({"success": True, "benchmarks": benchmarks})
        except Exception as e:
            return jsonify({"success": False, "error": str(e)}), 500

    # =====================================
    # CATEGORIES - CRUD
    # =====================================
    @app.route("/categories")
    def categories():
        """Lists all categories with aggregated product counts."""
        try:
            search_query = request.args.get("q", "").strip()
            match_stage = {"$match": {"name": _safe_regex(search_query)}} if search_query else {"$match": {}}

            pipeline = [
                match_stage,
                {"$sort": {"name": 1}},
                {
                    "$lookup": {
                        "from": "products",
                        "localField": "_id",
                        "foreignField": "category_id",
                        "as": "products",
                    }
                },
                {
                    "$project": {
                        "_id": 1,
                        "name": 1,
                        "description": {"$ifNull": ["$description", "Clothing category"]},
                        "product_count": {"$size": "$products"},
                    }
                },
            ]
            cats = list(db.categories.aggregate(pipeline))
            formatted_cats = [
                {
                    "id": str(c["_id"]),
                    "name": c.get("name", "Unnamed"),
                    "description": c.get("description", ""),
                    "product_count": c.get("product_count", 0),
                }
                for c in cats
            ]
            return render_template("categories.html", categories=formatted_cats, search_query=search_query)
        except Exception as e:
            flash(f"Error loading categories: {e}", "error")
            return render_template("categories.html", categories=[], search_query="")

    @app.route("/categories/add", methods=["POST"])
    def add_category():
        try:
            name = request.form.get("name", "").strip()
            desc = request.form.get("description", "").strip()

            if not name:
                raise ValueError("Category name is required.")

            if db.categories.find_one({"name": {"$regex": f"^{re.escape(name)}$", "$options": "i"}}):
                raise ValueError(f"Category '{name}' already exists.")

            db.categories.insert_one({
                "_id": ObjectId(),
                "name": name,
                "description": desc,
                "created_at": datetime.now(timezone.utc),
            })
            flash(f"Category '{name}' created successfully!", "success")
        except Exception as e:
            flash(f"Error creating category: {e}", "error")

        return redirect(url_for("categories"))

    @app.route("/categories/edit/<category_id>", methods=["POST"])
    def edit_category(category_id):
        try:
            cat_oid = ObjectId(category_id)
            name = request.form.get("name", "").strip()
            desc = request.form.get("description", "").strip()

            if not name:
                raise ValueError("Category name is required.")

            existing = db.categories.find_one({
                "name": {"$regex": f"^{re.escape(name)}$", "$options": "i"},
                "_id": {"$ne": cat_oid},
            })
            if existing:
                raise ValueError(f"Another category with name '{name}' already exists.")

            db.categories.update_one(
                {"_id": cat_oid},
                {
                    "$set": {
                        "name": name,
                        "description": desc,
                        "updated_at": datetime.now(timezone.utc),
                    }
                },
            )
            flash(f"Category '{name}' updated successfully!", "success")
        except Exception as e:
            flash(f"Error updating category: {e}", "error")

        return redirect(url_for("categories"))

    @app.route("/categories/delete/<category_id>", methods=["POST"])
    def delete_category(category_id):
        try:
            cat_oid = ObjectId(category_id)
            prod_count = db.products.count_documents({"category_id": cat_oid})
            if prod_count > 0:
                flash(f"Cannot delete category: {prod_count} products are currently assigned to it.", "error")
                return redirect(url_for("categories"))

            res = db.categories.delete_one({"_id": cat_oid})
            if res.deleted_count > 0:
                flash("Category deleted successfully.", "success")
            else:
                flash("Category not found.", "error")
        except Exception as e:
            flash(f"Error deleting category: {e}", "error")

        return redirect(url_for("categories"))

    # =====================================
    # INVOICE MANAGEMENT (FIXED SEARCH + PAGINATION + SORT)
    # =====================================
    @app.route("/invoices")
    def invoices():
        """Lists, searches, filters, sorts, and paginates all historical invoices."""
        search_query = request.args.get("q", "").strip()
        status_filter = request.args.get("status", "").strip()
        sort_by = request.args.get("sort", "date").strip()
        sort_dir = request.args.get("order", "desc").strip().lower()
        page, per_page = _parse_pagination_args(default_per_page=25)

        sort_order = 1 if sort_dir == "asc" else -1
        sort_map = {
            "date": {"date": sort_order},
            "total": {"total": sort_order},
            "invoice_no": {"invoice_no": sort_order},
        }

        match_filter = {}
        if status_filter:
            match_filter["status"] = status_filter

        pipeline = [
            {"$match": match_filter},
            {
                "$lookup": {
                    "from": "customers",
                    "localField": "customer_id",
                    "foreignField": "_id",
                    "as": "cust",
                }
            },
            {"$unwind": {"path": "$cust", "preserveNullAndEmptyArrays": True}},
            {
                "$lookup": {
                    "from": "payments",
                    "localField": "_id",
                    "foreignField": "invoice_id",
                    "as": "pmt",
                }
            },
            {"$unwind": {"path": "$pmt", "preserveNullAndEmptyArrays": True}},
            {
                "$project": {
                    "_id": 1,
                    "invoice_no": 1,
                    "customer_name": {"$ifNull": ["$cust.name", "Walk-in Guest"]},
                    "customer_phone": {"$ifNull": ["$cust.phone", "-"]},
                    "date": 1,
                    "subtotal": 1,
                    "tax_amount": 1,
                    "total": 1,
                    "status": 1,
                    "payment_method": {"$ifNull": ["$pmt.method", "cash"]},
                    "items_count": {"$size": {"$ifNull": ["$items", []]}},
                }
            },
        ]

        if search_query:
            rx = _safe_regex(search_query)
            pipeline.append({
                "$match": {
                    "$or": [
                        {"invoice_no": rx},
                        {"customer_name": rx},
                        {"customer_phone": rx},
                    ]
                }
            })

        count_res = list(db.invoices.aggregate(pipeline + [{"$count": "total"}]))
        total_count = count_res[0]["total"] if count_res else 0
        pagination = _build_pagination(page, per_page, total_count)
        skip = (pagination["page"] - 1) * per_page

        paged_pipeline = pipeline + [
            {"$sort": sort_map.get(sort_by, {"date": -1})},
            {"$skip": skip},
            {"$limit": per_page},
        ]

        raw_invoices = list(db.invoices.aggregate(paged_pipeline))
        method_labels = {
            "cash": "Cash",
            "card": "Card",
            "mobile_pay": "Mobile Pay",
            "online": "Mobile Pay",
            "bank": "Bank Transfer",
        }
        invoice_list = []
        for inv in raw_invoices:
            d = inv.get("date")
            date_str = d.strftime("%d %b %Y, %I:%M %p") if hasattr(d, "strftime") else "Recent"
            raw_m = (inv.get("payment_method") or "cash").lower()
            invoice_list.append({
                "id": str(inv["_id"]),
                "invoice_no": inv.get("invoice_no", "N/A"),
                "customer_name": inv.get("customer_name", "Walk-in Guest"),
                "customer_phone": inv.get("customer_phone", "-"),
                "date": date_str,
                "subtotal": float(to_decimal(inv.get("subtotal", 0))),
                "tax": float(to_decimal(inv.get("tax_amount", 0))),
                "total": float(to_decimal(inv.get("total", 0))),
                "status": inv.get("status", "paid"),
                "payment_method": method_labels.get(raw_m, raw_m.capitalize()),
                "items_count": inv.get("items_count", 0),
            })

        return render_template(
            "invoices.html",
            invoices=invoice_list,
            search_query=search_query,
            status_filter=status_filter,
            sort_by=sort_by,
            sort_dir=sort_dir,
            pagination=pagination,
        )

    # =====================================
    # INVENTORY MANAGEMENT (SEARCH + FILTER + PAGINATION)
    # =====================================
    @app.route("/inventory")
    def inventory():
        """Tracks stock levels, valuations, and stock movement logs with search & pagination."""
        search_query = request.args.get("q", "").strip()
        filter_mode = request.args.get("filter", "").strip()
        show_low = filter_mode == "low"
        sort_by = request.args.get("sort", "quantity").strip()
        sort_dir = request.args.get("order", "asc").strip().lower()
        page, per_page = _parse_pagination_args(default_per_page=25)

        sort_order = -1 if sort_dir == "desc" else 1
        sort_map = {
            "quantity": {"quantity": sort_order, "product_name": 1},
            "name": {"product_name": sort_order},
            "sku": {"sku": sort_order},
        }

        pipeline = [
            {
                "$lookup": {
                    "from": "products",
                    "localField": "product_id",
                    "foreignField": "_id",
                    "as": "prod",
                }
            },
            {"$unwind": "$prod"},
            {
                "$lookup": {
                    "from": "categories",
                    "localField": "prod.category_id",
                    "foreignField": "_id",
                    "as": "cat",
                }
            },
            {"$unwind": {"path": "$cat", "preserveNullAndEmptyArrays": True}},
            {
                "$project": {
                    "_id": 1,
                    "product_id": 1,
                    "product_name": "$prod.name",
                    "sku": "$prod.sku",
                    "category_name": {"$ifNull": ["$cat.name", "General"]},
                    "quantity": 1,
                    "reorder_level": 1,
                    "cost_price": "$prod.cost_price",
                    "price": "$prod.price",
                    "is_low": {"$lte": ["$quantity", "$reorder_level"]},
                }
            },
        ]

        if show_low:
            pipeline.append({"$match": {"is_low": True}})
        elif filter_mode == "out":
            pipeline.append({"$match": {"quantity": {"$lte": 0}}})

        if search_query:
            rx = _safe_regex(search_query)
            pipeline.append({
                "$match": {
                    "$or": [
                        {"product_name": rx},
                        {"sku": rx},
                        {"category_name": rx},
                    ]
                }
            })

        count_res = list(db.inventory.aggregate(pipeline + [{"$count": "total"}]))
        total_count = count_res[0]["total"] if count_res else 0
        pagination = _build_pagination(page, per_page, total_count)
        skip = (pagination["page"] - 1) * per_page

        paged_pipeline = pipeline + [
            {"$sort": sort_map.get(sort_by, {"quantity": 1})},
            {"$skip": skip},
            {"$limit": per_page},
        ]

        raw_inv = list(db.inventory.aggregate(paged_pipeline))
        inv_list = []
        for row in raw_inv:
            qty = row.get("quantity", 0)
            reorder = row.get("reorder_level", 10)
            status = "Out of Stock" if qty <= 0 else ("Low Stock" if qty <= reorder else "Adequate")
            badge = "badge-danger" if qty <= 0 else ("badge-warning" if qty <= reorder else "badge-success")

            unit_cost = to_decimal(row.get("cost_price", 0))
            unit_retail = to_decimal(row.get("price", 0))
            holding = float(round(Decimal(str(qty)) * unit_cost, 2))
            retail = float(round(Decimal(str(qty)) * unit_retail, 2))

            inv_list.append({
                "id": str(row["_id"]),
                "product_id": str(row["product_id"]),
                "name": row.get("product_name", "Product"),
                "sku": row.get("sku", "-"),
                "category": row.get("category_name", "General"),
                "quantity": qty,
                "reorder_level": reorder,
                "cost_price": float(unit_cost),
                "price": float(unit_retail),
                "holding_cost": holding,
                "retail_value": retail,
                "status": status,
                "badge": badge,
            })

        movements_raw = list(
            db.stock_movements.aggregate([
                {"$sort": {"created_at": -1}},
                {"$limit": 20},
                {
                    "$lookup": {
                        "from": "products",
                        "localField": "product_id",
                        "foreignField": "_id",
                        "as": "prod",
                    }
                },
                {"$unwind": {"path": "$prod", "preserveNullAndEmptyArrays": True}},
                {
                    "$project": {
                        "_id": 1,
                        "product_name": {"$ifNull": ["$prod.name", "Product"]},
                        "sku": {"$ifNull": ["$prod.sku", "-"]},
                        "change": 1,
                        "quantity": 1,
                        "movement_type": 1,
                        "reason": 1,
                        "reference": 1,
                        "created_at": 1,
                    }
                },
            ])
        )

        movements = []
        for m in movements_raw:
            d = m.get("created_at")
            date_str = d.strftime("%d %b %Y, %I:%M %p") if hasattr(d, "strftime") else "Recent"
            if m.get("change") is not None:
                delta = int(m["change"])
            else:
                q_val = int(m.get("quantity", 0))
                delta = -q_val if m.get("movement_type") == "out" else q_val

            raw_reason = m.get("reason") or m.get("reference") or ("sale" if delta < 0 else "restock")
            clean_reason = str(raw_reason).replace("_", " ").title()

            movements.append({
                "name": m.get("product_name", "Product"),
                "sku": m.get("sku", "-"),
                "change": delta,
                "reason": clean_reason,
                "date": date_str,
            })

        return render_template(
            "inventory.html",
            inventory=inv_list,
            movements=movements,
            show_low=show_low,
            filter_mode=filter_mode,
            search_query=search_query,
            sort_by=sort_by,
            sort_dir=sort_dir,
            pagination=pagination,
        )

    @app.route("/inventory/adjust", methods=["POST"])
    def adjust_inventory():
        """Handles manual inventory restock or reduction with stock_movements audit record."""
        try:
            product_id = request.form.get("product_id")
            action = request.form.get("action")
            quantity = int(request.form.get("quantity", 0))
            reason = request.form.get("reason", "manual_adjustment").strip()

            if not product_id or quantity <= 0:
                raise ValueError("Valid product and positive quantity are required.")

            prod_oid = ObjectId(product_id)
            prod = db.products.find_one({"_id": prod_oid})
            if not prod:
                raise ValueError("Product not found.")

            change = quantity if action == "add" else -quantity

            if action == "reduce":
                inv = db.inventory.find_one({"product_id": prod_oid})
                cur = inv.get("quantity", 0) if inv else 0
                if cur < quantity:
                    raise ValueError(f"Cannot reduce by {quantity}. Current stock is only {cur}.")

            now = datetime.now(timezone.utc)
            db.inventory.update_one(
                {"product_id": prod_oid},
                {
                    "$inc": {"quantity": change},
                    "$set": {"updated_at": now},
                    "$setOnInsert": {"reorder_level": 10},
                },
                upsert=True,
            )

            db.stock_movements.insert_one({
                "_id": ObjectId(),
                "product_id": prod_oid,
                "change": change,
                "reason": reason,
                "created_at": now,
            })

            verb = "added to" if action == "add" else "deducted from"
            flash(f"Successfully {verb} stock for '{prod.get('name')}': {change:+d} units.", "success")
        except Exception as e:
            flash(f"Stock adjustment error: {e}", "error")

        return redirect(url_for("inventory"))

    # =====================================
    # CUSTOMER PURCHASE HISTORY API
    # =====================================
    @app.route("/api/customers/<customer_id>/history")
    def customer_purchase_history(customer_id):
        """Returns customer profile along with all historical invoices."""
        try:
            cust_oid = ObjectId(customer_id)
            cust = db.customers.find_one({"_id": cust_oid})
            if not cust:
                return jsonify({"error": "Customer not found"}), 404

            invoices = list(
                db.invoices.find({"customer_id": cust_oid}).sort("date", -1).limit(30)
            )

            history = []
            for inv in invoices:
                d = inv.get("date")
                date_str = d.strftime("%d %b %Y, %I:%M %p") if hasattr(d, "strftime") else "Recent"
                history.append({
                    "id": str(inv["_id"]),
                    "invoice_no": inv.get("invoice_no", "N/A"),
                    "date": date_str,
                    "items_count": len(inv.get("items", [])),
                    "total": float(to_decimal(inv.get("total", 0))),
                    "tax": float(to_decimal(inv.get("tax_amount", 0))),
                    "status": inv.get("status", "paid"),
                })

            return jsonify({
                "customer_name": cust.get("name", "Customer"),
                "phone": cust.get("phone", "-"),
                "email": cust.get("email", "-"),
                "total_invoices": len(history),
                "invoices": history,
            })
        except Exception as e:
            return jsonify({"error": str(e)}), 400

    # =====================================
    # TAX RATES MANAGEMENT - CRUD
    # =====================================
    @app.route("/tax-rates")
    def tax_rates():
        """Lists all tax rate slabs with count of products using each rate."""
        try:
            rates_raw = list(db.tax_rates.find().sort("rate", 1))
            formatted_rates = []
            for r in rates_raw:
                rate_val = float(r.get("rate", 0))
                prod_count = db.products.count_documents({"tax_rate": rate_val})
                formatted_rates.append({
                    "id": str(r["_id"]),
                    "name": r.get("name", "Tax Bracket"),
                    "rate": rate_val,
                    "is_active": r.get("is_active", True),
                    "product_count": prod_count,
                })
            return render_template("tax_rates.html", tax_rates=formatted_rates)
        except Exception as e:
            flash(f"Error loading tax rates: {e}", "error")
            return render_template("tax_rates.html", tax_rates=[])

    @app.route("/tax-rates/add", methods=["POST"])
    def add_tax_rate():
        try:
            name = request.form.get("name", "").strip()
            rate = float(request.form.get("rate", 0.0))
            is_active = request.form.get("is_active") in ["on", "true", "1"]

            if not name:
                raise ValueError("Tax rate name is required.")
            if rate < 0 or rate > 100:
                raise ValueError("Tax rate must be between 0% and 100%.")

            existing = db.tax_rates.find_one({"rate": rate})
            if existing:
                raise ValueError(f"A tax rate with {rate}% already exists.")

            db.tax_rates.insert_one({
                "_id": ObjectId(),
                "name": name,
                "rate": rate,
                "is_active": is_active,
                "created_at": datetime.now(timezone.utc),
            })
            flash(f"Tax rate '{name}' ({rate}%) added successfully!", "success")
        except Exception as e:
            flash(f"Error adding tax rate: {e}", "error")

        return redirect(url_for("tax_rates"))

    @app.route("/tax-rates/edit/<rate_id>", methods=["POST"])
    def edit_tax_rate(rate_id):
        try:
            r_oid = ObjectId(rate_id)
            name = request.form.get("name", "").strip()
            rate = float(request.form.get("rate", 0.0))
            is_active = request.form.get("is_active") in ["on", "true", "1"]

            if not name or rate < 0 or rate > 100:
                raise ValueError("Valid name and rate between 0% and 100% are required.")

            dup = db.tax_rates.find_one({"rate": rate, "_id": {"$ne": r_oid}})
            if dup:
                raise ValueError(f"Another tax rate with {rate}% already exists.")

            db.tax_rates.update_one(
                {"_id": r_oid},
                {
                    "$set": {
                        "name": name,
                        "rate": rate,
                        "is_active": is_active,
                        "updated_at": datetime.now(timezone.utc),
                    }
                },
            )
            flash("Tax rate updated successfully!", "success")
        except Exception as e:
            flash(f"Error updating tax rate: {e}", "error")

        return redirect(url_for("tax_rates"))

    @app.route("/tax-rates/delete/<rate_id>", methods=["POST"])
    def delete_tax_rate(rate_id):
        try:
            r_oid = ObjectId(rate_id)
            tax_doc = db.tax_rates.find_one({"_id": r_oid})
            if not tax_doc:
                flash("Tax rate not found.", "error")
                return redirect(url_for("tax_rates"))

            rate_val = float(tax_doc.get("rate", 0))
            assigned = db.products.count_documents({"tax_rate": rate_val})
            if assigned > 0:
                flash(f"Cannot delete: {assigned} products are currently assigned to this {rate_val}% tax rate.", "error")
                return redirect(url_for("tax_rates"))

            db.tax_rates.delete_one({"_id": r_oid})
            flash("Tax rate deleted successfully.", "success")
        except Exception as e:
            flash(f"Error deleting tax rate: {e}", "error")

        return redirect(url_for("tax_rates"))

    # =====================================
    # PAYMENTS MANAGEMENT (SEARCH + FILTER + PAGINATION)
    # =====================================
    @app.route("/payments")
    def payments():
        """Lists all payment transactions with invoice details, search, pagination, and tender summary."""
        method_filter = request.args.get("method", "").strip().lower()
        search_query = request.args.get("q", "").strip()
        page, per_page = _parse_pagination_args(default_per_page=25)

        match_filter = {}
        if method_filter == "mobile_pay":
            match_filter["method"] = {"$in": ["mobile_pay", "online", "bank"]}
        elif method_filter:
            match_filter["method"] = method_filter

        pipeline = [
            {"$match": match_filter},
            {
                "$lookup": {
                    "from": "invoices",
                    "localField": "invoice_id",
                    "foreignField": "_id",
                    "as": "inv",
                }
            },
            {"$unwind": {"path": "$inv", "preserveNullAndEmptyArrays": True}},
            {
                "$lookup": {
                    "from": "customers",
                    "localField": "inv.customer_id",
                    "foreignField": "_id",
                    "as": "cust",
                }
            },
            {"$unwind": {"path": "$cust", "preserveNullAndEmptyArrays": True}},
            {
                "$project": {
                    "_id": 1,
                    "invoice_id": 1,
                    "invoice_no": {"$ifNull": ["$inv.invoice_no", "N/A"]},
                    "customer_name": {"$ifNull": ["$cust.name", "Walk-in Guest"]},
                    "amount": 1,
                    "method": 1,
                    "status": 1,
                    "date": {"$ifNull": ["$created_at", "$date"]},
                }
            },
        ]

        if search_query:
            rx = _safe_regex(search_query)
            pipeline.append({
                "$match": {
                    "$or": [
                        {"invoice_no": rx},
                        {"customer_name": rx},
                    ]
                }
            })

        count_res = list(db.payments.aggregate(pipeline + [{"$count": "total"}]))
        total_count = count_res[0]["total"] if count_res else 0
        pagination = _build_pagination(page, per_page, total_count)
        skip = (pagination["page"] - 1) * per_page

        paged_pipeline = pipeline + [
            {"$sort": {"date": -1}},
            {"$skip": skip},
            {"$limit": per_page},
        ]

        raw_payments = list(db.payments.aggregate(paged_pipeline))
        method_labels = {
            "cash": "Cash",
            "card": "Card",
            "mobile_pay": "Mobile Pay",
            "online": "Mobile Pay",
            "bank": "Bank Transfer",
        }
        payment_list = []
        for p in raw_payments:
            d = p.get("date")
            date_str = d.strftime("%d %b %Y, %I:%M %p") if hasattr(d, "strftime") else "Recent"
            raw_m = (p.get("method") or "cash").lower()
            payment_list.append({
                "id": str(p["_id"]),
                "invoice_id": str(p.get("invoice_id", "")),
                "invoice_no": p.get("invoice_no", "N/A"),
                "customer_name": p.get("customer_name", "Walk-in Guest"),
                "amount": float(to_decimal(p.get("amount", 0))),
                "method": method_labels.get(raw_m, raw_m.capitalize()),
                "raw_method": raw_m,
                "status": p.get("status", "completed"),
                "date": date_str,
            })

        method_kpis = list(
            db.payments.aggregate([
                {
                    "$group": {
                        "_id": "$method",
                        "total_amount": {"$sum": "$amount"},
                        "count": {"$sum": 1},
                    }
                }
            ])
        )
        method_summary = {}
        digital_total = 0.0
        digital_count = 0
        grand_total = 0.0
        for m in method_kpis:
            key = (m["_id"] or "other").lower()
            amt = float(to_decimal(m["total_amount"]))
            cnt = int(m["count"])
            grand_total += amt
            method_summary[key] = {"total": amt, "count": cnt}
            if key in {"mobile_pay", "online", "bank"}:
                digital_total += amt
                digital_count += cnt

        method_summary["all"] = {"total": grand_total}
        method_summary["digital"] = {"total": digital_total, "count": digital_count}

        return render_template(
            "payments.html",
            payments=payment_list,
            method_summary=method_summary,
            selected_method=method_filter,
            search_query=search_query,
            pagination=pagination,
        )

    # =====================================
    # AUTHENTICATION
    # =====================================
    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            email = (request.form.get("email") or request.form.get("username") or "").strip().lower()
            password = request.form.get("password", "").strip()

            user = db.users.find_one({"email": {"$regex": f"^{re.escape(email)}$", "$options": "i"}}) if email else None
            if user and check_password_hash(user.get("password_hash", ""), password):
                session["user"] = {
                    "id": str(user["_id"]),
                    "name": user.get("name") or user.get("full_name") or "Staff User",
                    "email": user.get("email"),
                    "role": user.get("role", "cashier"),
                }
                flash(f"Welcome back, {session['user']['name']}!", "success")
                return redirect(url_for("dashboard"))

            flash("Invalid email or password. Try the demo credentials shown below.", "error")

        return render_template("login.html")

    @app.route("/logout")
    def logout():
        session.pop("user", None)
        flash("You have been signed out safely.", "success")
        return redirect(url_for("login"))

    return app
