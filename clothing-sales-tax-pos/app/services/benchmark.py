"""
FashionPOS / LibasPOS - Live MongoDB Architecture & explain() Benchmark Service
Provides safe, real-time inspection of:
- Collection statistics across all 9 collections
- Active indexes per collection
- Live explain("executionStats") COLLSCAN vs IXSCAN / TEXT_MATCH comparison
"""

from app.config.database import db, get_db_status


COLLECTIONS = [
    ("products", "Catalog items, pricing, SKU & tax rates (Referenced to categories)"),
    ("categories", "Clothing departments & fabric classifications"),
    ("inventory", "1:1 high-concurrency stock counters per product"),
    ("invoices", "Immutable sales headers with embedded line items (Decimal128)"),
    ("payments", "Tender settlement records linked to invoice_id"),
    ("customers", "Customer directory & CRM contact profiles"),
    ("stock_movements", "Immutable inventory audit trail (sales, restocks, adjustments)"),
    ("tax_rates", "Configurable FBR GST tax brackets (0%, 5%, 10%, 18%, 20%)"),
    ("users", "POS staff & role-based accounts"),
]


def _extract_explain_summary(explain_doc):
    stats = explain_doc.get("executionStats", {})
    planner = explain_doc.get("queryPlanner", {})
    winning = planner.get("winningPlan", {})

    stages = []
    node = winning
    while isinstance(node, dict) and node:
        st = node.get("stage")
        if st:
            stages.append(st)
        if "inputStage" in node:
            node = node["inputStage"]
        elif "inputStages" in node and node["inputStages"]:
            node = node["inputStages"][0]
        else:
            break

    return {
        "stage": " -> ".join(stages) if stages else "UNKNOWN",
        "execution_time_ms": stats.get("executionTimeMillis", 0),
        "docs_examined": stats.get("totalDocsExamined", 0),
        "keys_examined": stats.get("totalKeysExamined", 0),
        "returned": stats.get("nReturned", 0),
    }


def get_database_overview():
    """Returns live counts, index inventory, and connection metadata."""
    status = get_db_status()
    collections_info = []
    total_docs = 0

    for coll_name, purpose in COLLECTIONS:
        count = db[coll_name].count_documents({})
        total_docs += count
        raw_indexes = db[coll_name].index_information()
        indexes = []
        for idx_name, idx_meta in raw_indexes.items():
            key_spec = ", ".join(f"{k}: {v}" for k, v in idx_meta.get("key", []))
            indexes.append({
                "name": idx_name,
                "keys": key_spec,
                "unique": bool(idx_meta.get("unique", False)),
                "sparse": bool(idx_meta.get("sparse", False)),
            })
        collections_info.append({
            "name": coll_name,
            "purpose": purpose,
            "count": count,
            "indexes": indexes,
        })

    return {
        "status": status,
        "total_documents": total_docs,
        "collection_count": len(COLLECTIONS),
        "collections": collections_info,
    }


def run_live_explain_benchmarks():
    """
    Executes live MongoDB explain("executionStats") comparisons safely using
    $natural scan (before/unindexed baseline) vs active index plan (after).
    """
    sample_prod = db.products.find_one()
    sample_sku = sample_prod["sku"] if sample_prod else "CLT-00001"

    sample_inv = db.invoices.find_one({"customer_id": {"$ne": None}})
    sample_cust_id = sample_inv["customer_id"] if sample_inv else None

    benchmarks = []

    # 1. Exact SKU Lookup (Unique Single-Field Index: idx_products_sku)
    q1_before = _extract_explain_summary(
        db.products.find({"sku": sample_sku}).hint([("$natural", 1)]).explain()
    )
    q1_after = _extract_explain_summary(
        db.products.find({"sku": sample_sku}).explain()
    )
    benchmarks.append({
        "title": "Exact SKU Lookup",
        "query": f"db.products.find({{ sku: '{sample_sku}' }})",
        "index_name": "idx_products_sku (Unique)",
        "before": q1_before,
        "after": q1_after,
        "reduction_pct": _calc_reduction(q1_before["docs_examined"], q1_after["docs_examined"]),
    })

    # 2. Customer Invoice History Sorted by Date (Compound Index: idx_customer_invoice_date)
    if sample_cust_id:
        q2_before = _extract_explain_summary(
            db.invoices.find({"customer_id": sample_cust_id}).sort("date", -1).hint([("$natural", 1)]).explain()
        )
        q2_after = _extract_explain_summary(
            db.invoices.find({"customer_id": sample_cust_id}).sort("date", -1).explain()
        )
        benchmarks.append({
            "title": "Customer Purchase History (Sorted)",
            "query": f"db.invoices.find({{ customer_id: ObjectId('{sample_cust_id}') }}).sort({{ date: -1 }})",
            "index_name": "idx_customer_invoice_date (Compound)",
            "before": q2_before,
            "after": q2_after,
            "reduction_pct": _calc_reduction(q2_before["docs_examined"], q2_after["docs_examined"]),
        })

    # 3. Full-Text Catalog Search (Text Index: idx_products_text)
    q3_before = _extract_explain_summary(
        db.products.find({"name": {"$regex": "Cotton", "$options": "i"}}).hint([("$natural", 1)]).explain()
    )
    q3_after = _extract_explain_summary(
        db.products.find({"$text": {"$search": "Cotton"}}).explain()
    )
    benchmarks.append({
        "title": "Full-Text Catalog Search",
        "query": "db.products.find({ $text: { $search: 'Cotton' } })",
        "index_name": "idx_products_text (Inverted Text Index)",
        "before": q3_before,
        "after": q3_after,
        "reduction_pct": _calc_reduction(q3_before["docs_examined"], q3_after["docs_examined"]),
    })

    return benchmarks


def _calc_reduction(before_docs, after_docs):
    if before_docs <= 0:
        return 0.0
    return round(max(0.0, ((before_docs - after_docs) / before_docs) * 100), 1)
