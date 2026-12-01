"""
FashionPOS - MongoDB Analytics & Aggregation Engine
Implements the 5 core aggregation pipelines required by rubric:
1. Sales & Tax Trends Pipeline (Monthly & Daily Revenue/Tax)
2. Best-Selling Products Pipeline ($unwind, $group, $lookup, $sort)
3. Sales Tax Bracket Breakdown Pipeline (Tax compliance by rate slabs)
4. Customer Lifetime Value (CLV) & Segmentation Pipeline (RFM analysis)
5. Inventory Health & Valuation Pipeline ($lookup, cost/retail valuation, alerts)
"""

from datetime import datetime, timezone
from decimal import Decimal
from bson import Decimal128, ObjectId
from app.config.database import db, to_decimal, serialize_doc


def get_kpi_summary():
    """
    Computes high-level retail KPIs across collections.
    Uses aggregation for instant multi-collection totals.
    """
    # Pipeline for invoice totals
    invoice_kpis = list(db.invoices.aggregate([
        {"$match": {"status": "paid"}},
        {
            "$group": {
                "_id": None,
                "total_revenue": {"$sum": "$total"},
                "tax_collected": {"$sum": "$tax_amount"},
                "taxable_sales": {"$sum": "$subtotal"},
                "order_count": {"$sum": 1},
                "avg_order_value": {"$avg": "$total"}
            }
        }
    ]))

    kpi = invoice_kpis[0] if invoice_kpis else {}

    total_revenue = to_decimal(kpi.get("total_revenue", 0))
    tax_collected = to_decimal(kpi.get("tax_collected", 0))
    taxable_sales = to_decimal(kpi.get("taxable_sales", 0))
    order_count = int(kpi.get("order_count", 0))
    avg_order_value = to_decimal(kpi.get("avg_order_value", 0))

    product_count = db.products.count_documents({})
    customer_count = db.customers.count_documents({})
    low_stock_count = db.inventory.count_documents({
        "$expr": {"$lte": ["$quantity", "$reorder_level"]}
    })

    return {
        "total_revenue": float(total_revenue),
        "tax_collected": float(tax_collected),
        "taxable_sales": float(taxable_sales),
        "order_count": order_count,
        "avg_order_value": float(avg_order_value),
        "product_count": product_count,
        "customer_count": customer_count,
        "low_stock_count": low_stock_count
    }


def get_monthly_sales_tax_trends():
    """
    AGGREGATION PIPELINE 1: Monthly Sales & Tax Revenue Over Time
    Demonstrates: $match, $project with date operators, $group by multi-key, $sort
    """
    pipeline = [
        {"$match": {"status": "paid"}},
        {
            "$project": {
                "year": {"$year": "$date"},
                "month": {"$month": "$date"},
                "total": "$total",
                "tax_amount": "$tax_amount",
                "subtotal": "$subtotal"
            }
        },
        {
            "$group": {
                "_id": {
                    "year": "$year",
                    "month": "$month"
                },
                "gross_revenue": {"$sum": "$total"},
                "tax_collected": {"$sum": "$tax_amount"},
                "taxable_sales": {"$sum": "$subtotal"},
                "order_count": {"$sum": 1}
            }
        },
        {
            "$sort": {
                "_id.year": 1,
                "_id.month": 1
            }
        }
    ]

    raw_results = list(db.invoices.aggregate(pipeline))

    month_names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    formatted = []
    
    for row in raw_results:
        y = row["_id"]["year"]
        m = row["_id"]["month"]
        label = f"{month_names[m-1]} {y}" if 1 <= m <= 12 else f"{m}/{y}"
        formatted.append({
            "period": label,
            "year": y,
            "month": m,
            "gross_revenue": float(to_decimal(row.get("gross_revenue", 0))),
            "tax_collected": float(to_decimal(row.get("tax_collected", 0))),
            "taxable_sales": float(to_decimal(row.get("taxable_sales", 0))),
            "order_count": row.get("order_count", 0)
        })

    return formatted


def get_top_selling_products(limit=10):
    """
    AGGREGATION PIPELINE 2: Best-Selling Products by Revenue & Volume
    Demonstrates: $match, $unwind on embedded items, $group by product ID, 
                  $lookup (join with products & categories), $project, $sort, $limit
    """
    pipeline = [
        {"$match": {"status": "paid"}},
        {"$unwind": "$items"},
        {
            "$group": {
                "_id": "$items.product_id",
                "product_name": {"$first": "$items.product_name"},
                "total_quantity_sold": {"$sum": "$items.quantity"},
                "total_revenue": {"$sum": "$items.subtotal"},
                "total_tax_generated": {"$sum": "$items.tax_amount"}
            }
        },
        {
            "$lookup": {
                "from": "products",
                "localField": "_id",
                "foreignField": "_id",
                "as": "product_info"
            }
        },
        {"$unwind": {"path": "$product_info", "preserveNullAndEmptyArrays": True}},
        {
            "$lookup": {
                "from": "categories",
                "localField": "product_info.category_id",
                "foreignField": "_id",
                "as": "category_info"
            }
        },
        {"$unwind": {"path": "$category_info", "preserveNullAndEmptyArrays": True}},
        {
            "$project": {
                "_id": 1,
                "name": {"$ifNull": ["$product_info.name", "$product_name"]},
                "sku": {"$ifNull": ["$product_info.sku", "N/A"]},
                "category": {"$ifNull": ["$category_info.name", "Uncategorized"]},
                "total_quantity_sold": 1,
                "total_revenue": 1,
                "total_tax_generated": 1
            }
        },
        {"$sort": {"total_revenue": -1}},
        {"$limit": limit}
    ]

    raw_results = list(db.invoices.aggregate(pipeline))
    return [
        {
            "product_id": str(r["_id"]),
            "name": r.get("name", "Unknown Product"),
            "sku": r.get("sku", "N/A"),
            "category": r.get("category", "General"),
            "quantity_sold": r.get("total_quantity_sold", 0),
            "revenue": float(to_decimal(r.get("total_revenue", 0))),
            "tax": float(to_decimal(r.get("total_tax_generated", 0)))
        }
        for r in raw_results
    ]


def get_tax_bracket_breakdown():
    """
    AGGREGATION PIPELINE 3: Sales Tax Liability by Slab / Bracket
    Demonstrates: $unwind, $group by rate slab, $project percentage calculation, $sort
    Essential for clothing retail sales tax compliance (0%, 5%, 10%, 18%, 20%).
    """
    pipeline = [
        {"$match": {"status": "paid"}},
        {"$unwind": "$items"},
        {
            "$group": {
                "_id": "$items.tax_rate",
                "taxable_base": {"$sum": "$items.subtotal"},
                "tax_collected": {"$sum": "$items.tax_amount"},
                "items_sold": {"$sum": "$items.quantity"},
                "transaction_hits": {"$sum": 1}
            }
        },
        {"$sort": {"_id": 1}}
    ]

    raw_results = list(db.invoices.aggregate(pipeline))
    total_tax_all = sum([float(to_decimal(r.get("tax_collected", 0))) for r in raw_results]) or 1.0

    formatted = []
    for r in raw_results:
        tax_rate = r["_id"] if r["_id"] is not None else 0
        tax_collected = float(to_decimal(r.get("tax_collected", 0)))
        taxable_base = float(to_decimal(r.get("taxable_base", 0)))
        
        # Label according to standard retail sales tax classification
        if tax_rate == 0:
            bracket_name = "Zero Rated (0%)"
        elif tax_rate <= 5:
            bracket_name = f"Special Reduced ({tax_rate}%)"
        elif tax_rate <= 10:
            bracket_name = f"Reduced Tier ({tax_rate}%)"
        elif tax_rate <= 18:
            bracket_name = f"Standard GST ({tax_rate}%)"
        else:
            bracket_name = f"Luxury / High Rate ({tax_rate}%)"

        formatted.append({
            "rate": tax_rate,
            "bracket_name": bracket_name,
            "taxable_base": taxable_base,
            "tax_collected": tax_collected,
            "items_sold": r.get("items_sold", 0),
            "share_percentage": round((tax_collected / total_tax_all) * 100, 2)
        })

    return formatted


def get_customer_clv_insights(limit=15):
    """
    AGGREGATION PIPELINE 4: Customer Lifetime Value (CLV) & RFM Segmentation
    Demonstrates: $match, $group by customer, $lookup customer document, 
                  $project with mathematical averages, $sort by monetary value
    """
    pipeline = [
        {"$match": {"status": "paid", "customer_id": {"$ne": None}}},
        {
            "$group": {
                "_id": "$customer_id",
                "total_spend": {"$sum": "$total"},
                "total_tax_paid": {"$sum": "$tax_amount"},
                "order_count": {"$sum": 1},
                "avg_order_value": {"$avg": "$total"},
                "last_purchase_date": {"$max": "$date"}
            }
        },
        {
            "$lookup": {
                "from": "customers",
                "localField": "_id",
                "foreignField": "_id",
                "as": "customer_info"
            }
        },
        {"$unwind": {"path": "$customer_info", "preserveNullAndEmptyArrays": True}},
        {
            "$project": {
                "_id": 1,
                "name": {"$ifNull": ["$customer_info.name", "Walk-in Guest"]},
                "email": {"$ifNull": ["$customer_info.email", "N/A"]},
                "phone": {"$ifNull": ["$customer_info.phone", "N/A"]},
                "total_spend": 1,
                "total_tax_paid": 1,
                "order_count": 1,
                "avg_order_value": 1,
                "last_purchase_date": 1
            }
        },
        {"$sort": {"total_spend": -1}},
        {"$limit": limit}
    ]

    raw_results = list(db.invoices.aggregate(pipeline))
    formatted = []
    
    for r in raw_results:
        spend = float(to_decimal(r.get("total_spend", 0)))
        orders = r.get("order_count", 0)
        
        # Tier classification logic
        if spend >= 50000:
            tier = "Platinum VIP"
            badge = "badge-purple"
        elif spend >= 25000:
            tier = "Gold Member"
            badge = "badge-blue"
        elif spend >= 10000:
            tier = "Silver"
            badge = "badge-green"
        else:
            tier = "Regular"
            badge = "badge-secondary"

        last_date = r.get("last_purchase_date")
        date_str = last_date.strftime("%d %b %Y") if hasattr(last_date, "strftime") else "Recent"

        formatted.append({
            "customer_id": str(r["_id"]),
            "name": r.get("name", "Guest"),
            "email": r.get("email", "-"),
            "phone": r.get("phone", "-"),
            "total_spend": spend,
            "orders": orders,
            "avg_order": float(to_decimal(r.get("avg_order_value", 0))),
            "last_purchase": date_str,
            "tier": tier,
            "tier_badge": badge
        })

    return formatted


def get_inventory_valuation_and_alerts():
    """
    AGGREGATION PIPELINE 5: Inventory Valuation, Margin Potential & Low-Stock Alerts
    Demonstrates: $lookup between inventory and products, $project cost & retail values,
                  $facet for simultaneous warehouse valuation totals and critical alerts
    """
    pipeline = [
        {
            "$lookup": {
                "from": "products",
                "localField": "product_id",
                "foreignField": "_id",
                "as": "product"
            }
        },
        {"$unwind": "$product"},
        {
            "$project": {
                "product_id": 1,
                "product_name": "$product.name",
                "sku": "$product.sku",
                "quantity": "$quantity",
                "reorder_level": "$reorder_level",
                "cost_price": "$product.cost_price",
                "retail_price": "$product.price",
                "tax_rate": "$product.tax_rate",
                "is_low_stock": {"$lte": ["$quantity", "$reorder_level"]}
            }
        },
        {
            "$facet": {
                "warehouse_valuation": [
                    {
                        "$project": {
                            "holding_cost": {"$multiply": ["$quantity", {"$toDouble": "$cost_price"}]},
                            "retail_valuation": {"$multiply": ["$quantity", {"$toDouble": "$retail_price"}]},
                            "total_units": "$quantity"
                        }
                    },
                    {
                        "$group": {
                            "_id": None,
                            "total_holding_cost": {"$sum": "$holding_cost"},
                            "total_retail_valuation": {"$sum": "$retail_valuation"},
                            "total_stock_units": {"$sum": "$total_units"}
                        }
                    }
                ],
                "low_stock_alerts": [
                    {"$match": {"is_low_stock": True}},
                    {"$sort": {"quantity": 1}},
                    {"$limit": 10}
                ]
            }
        }
    ]

    agg_list = list(db.inventory.aggregate(pipeline))
    facet_result = agg_list[0] if agg_list else {"warehouse_valuation": [], "low_stock_alerts": []}

    val_data = facet_result.get("warehouse_valuation", [{}])
    val = val_data[0] if val_data else {}

    holding_cost = round(val.get("total_holding_cost", 0), 2)
    retail_valuation = round(val.get("total_retail_valuation", 0), 2)
    potential_margin = round(retail_valuation - holding_cost, 2)
    total_units = int(val.get("total_stock_units", 0))

    alerts = []
    for item in facet_result.get("low_stock_alerts", []):
        alerts.append({
            "product_id": str(item["product_id"]),
            "name": item.get("product_name", "Product"),
            "sku": item.get("sku", "N/A"),
            "quantity": item.get("quantity", 0),
            "reorder_level": item.get("reorder_level", 10),
            "retail_price": float(to_decimal(item.get("retail_price", 0))),
            "status": "Out of Stock" if item.get("quantity", 0) <= 0 else "Critical Low"
        })

    return {
        "total_holding_cost": holding_cost,
        "total_retail_valuation": retail_valuation,
        "potential_margin": potential_margin,
        "total_stock_units": total_units,
        "low_stock_alerts": alerts
    }


def get_category_wise_revenue():
    """
    AGGREGATION PIPELINE 6 (Category-wise Revenue & Sales Volume):
    Fulfills requirement: Category-wise Revenue (Revenue by category, Sales quantity by category)
    Demonstrates: $match, $unwind on items, $lookup products, $unwind prod,
                  $lookup categories, $unwind cat, $group by category name, $sort by revenue
    """
    pipeline = [
        {"$match": {"status": "paid"}},
        {"$unwind": "$items"},
        {
            "$lookup": {
                "from": "products",
                "localField": "items.product_id",
                "foreignField": "_id",
                "as": "prod"
            }
        },
        {"$unwind": "$prod"},
        {
            "$lookup": {
                "from": "categories",
                "localField": "prod.category_id",
                "foreignField": "_id",
                "as": "cat"
            }
        },
        {"$unwind": "$cat"},
        {
            "$group": {
                "_id": "$cat.name",
                "category_id": {"$first": "$cat._id"},
                "total_revenue": {"$sum": "$items.subtotal"},
                "total_quantity": {"$sum": "$items.quantity"},
                "total_tax": {"$sum": "$items.tax_amount"},
                "line_items_count": {"$sum": 1}
            }
        },
        {"$sort": {"total_revenue": -1}}
    ]

    raw_results = list(db.invoices.aggregate(pipeline))
    all_revenue = sum([float(to_decimal(r.get("total_revenue", 0))) for r in raw_results]) or 1.0

    formatted = []
    for r in raw_results:
        rev = float(to_decimal(r.get("total_revenue", 0)))
        tax = float(to_decimal(r.get("total_tax", 0)))
        qty = int(r.get("total_quantity", 0))
        share = round((rev / all_revenue) * 100, 2)
        formatted.append({
            "category_name": r["_id"],
            "category_id": str(r.get("category_id", "")),
            "total_revenue": rev,
            "total_quantity": qty,
            "total_tax": tax,
            "share_percentage": share
        })

    return formatted


def get_tax_collection_by_category():
    """
    AGGREGATION PIPELINE: Tax Collection by Clothing Category
    Required for Tax Collection Analysis: Tax collected monthly, Tax collected by category, Total tax revenue.
    Demonstrates: $match, $unwind items, $lookup products, $lookup categories,
                  $group by category name, $project tax and base, $sort
    """
    pipeline = [
        {"$match": {"status": "paid"}},
        {"$unwind": "$items"},
        {
            "$lookup": {
                "from": "products",
                "localField": "items.product_id",
                "foreignField": "_id",
                "as": "prod"
            }
        },
        {"$unwind": "$prod"},
        {
            "$lookup": {
                "from": "categories",
                "localField": "prod.category_id",
                "foreignField": "_id",
                "as": "cat"
            }
        },
        {"$unwind": "$cat"},
        {
            "$group": {
                "_id": "$cat.name",
                "total_tax": {"$sum": "$items.tax_amount"},
                "taxable_sales": {"$sum": "$items.subtotal"},
                "items_sold": {"$sum": "$items.quantity"}
            }
        },
        {"$sort": {"total_tax": -1}}
    ]

    raw_results = list(db.invoices.aggregate(pipeline))
    all_tax = sum([float(to_decimal(r.get("total_tax", 0))) for r in raw_results]) or 1.0

    formatted = []
    for r in raw_results:
        tax = float(to_decimal(r.get("total_tax", 0)))
        sales = float(to_decimal(r.get("taxable_sales", 0)))
        share = round((tax / all_tax) * 100, 2)
        formatted.append({
            "category_name": r["_id"],
            "total_tax": tax,
            "taxable_sales": sales,
            "items_sold": int(r.get("items_sold", 0)),
            "share_percentage": share
        })

    return formatted


