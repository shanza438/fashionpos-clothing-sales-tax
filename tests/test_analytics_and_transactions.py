import pytest
from app.config.database import db
from app.services.analytics import (
    get_kpi_summary,
    get_monthly_sales_tax_trends,
    get_top_selling_products,
    get_tax_bracket_breakdown,
    get_customer_clv_insights,
    get_inventory_valuation_and_alerts,
    get_category_wise_revenue
)
from app.services.checkout import process_pos_checkout


def test_kpi_summary():
    kpis = get_kpi_summary()
    assert kpis["total_revenue"] > 0
    assert kpis["order_count"] >= 1000
    assert kpis["product_count"] >= 1000


def test_pipeline_1_monthly_trends():
    trends = get_monthly_sales_tax_trends()
    assert isinstance(trends, list)
    assert len(trends) > 0
    first = trends[0]
    assert "gross_revenue" in first
    assert "tax_collected" in first
    assert "order_count" in first


def test_pipeline_2_top_products():
    top = get_top_selling_products(limit=5)
    assert len(top) <= 5
    first = top[0]
    assert "revenue" in first
    assert "quantity_sold" in first


def test_pipeline_3_tax_bracket_breakdown():
    breakdown = get_tax_bracket_breakdown()
    assert isinstance(breakdown, list)
    assert len(breakdown) >= 3
    rates = [b["rate"] for b in breakdown]
    assert 0 in rates or 5 in rates or 18 in rates


def test_pipeline_4_customer_clv():
    customers = get_customer_clv_insights(limit=10)
    assert len(customers) <= 10
    first = customers[0]
    assert "total_spend" in first
    assert "tier" in first


def test_pipeline_5_inventory_valuation():
    val = get_inventory_valuation_and_alerts()
    assert val["total_stock_units"] > 0
    assert val["total_retail_valuation"] > 0
    assert isinstance(val["low_stock_alerts"], list)


def test_pipeline_6_category_wise_revenue():
    cat_revenue = get_category_wise_revenue()
    assert isinstance(cat_revenue, list)
    assert len(cat_revenue) > 0
    first = cat_revenue[0]
    assert "category_name" in first
    assert "total_revenue" in first
    assert "total_quantity" in first
    assert first["total_revenue"] > 0


def test_pos_transaction_insufficient_stock_fails():
    product = db.products.find_one()
    with pytest.raises(ValueError, match="Insufficient stock"):
        process_pos_checkout([
            {
                "product_id": str(product["_id"]),
                "quantity": 9999999,
                "name": product["name"]
            }
        ])
