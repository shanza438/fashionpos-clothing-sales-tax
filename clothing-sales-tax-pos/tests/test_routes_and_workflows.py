import pytest
from bson import ObjectId
from app import create_app
from app.config.database import db


@pytest.fixture
def client():
    app = create_app()
    app.config["TESTING"] = True
    with app.test_client() as c:
        yield c


def test_all_pages_render_200(client):
    routes = [
        "/",
        "/pos",
        "/products",
        "/categories",
        "/inventory",
        "/invoices",
        "/payments",
        "/customers",
        "/tax-rates",
        "/reports",
        "/mongodb-lab",
        "/login",
    ]
    for route in routes:
        res = client.get(route)
        assert res.status_code == 200, f"Route {route} returned {res.status_code}"


def test_api_endpoints(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.get_json()["connected"] is True

    res = client.get("/api/products/search?q=Cotton")
    assert res.status_code == 200
    items = res.get_json()
    assert isinstance(items, list)
    assert len(items) > 0

    res = client.get("/api/customers/search?q=Ali")
    assert res.status_code == 200
    assert isinstance(res.get_json(), list)

    res = client.get("/api/reports/data")
    assert res.status_code == 200
    data = res.get_json()
    assert "monthly_trends" in data
    assert "category_revenue" in data

    res = client.get("/api/mongodb-lab/explain")
    assert res.status_code == 200
    bench = res.get_json()
    assert bench["success"] is True
    assert len(bench["benchmarks"]) >= 2

    res = client.get("/reports/export")
    assert res.status_code == 200
    assert "text/csv" in res.content_type


def test_login_and_logout_workflow(client):
    bad = client.post(
        "/login",
        data={"email": "admin@clothingpos.pk", "password": "WrongPassword"},
        follow_redirects=True,
    )
    assert bad.status_code == 200
    assert b"Invalid email or password" in bad.data

    good = client.post(
        "/login",
        data={"email": "admin@clothingpos.pk", "password": "Demo@12345"},
        follow_redirects=True,
    )
    assert good.status_code == 200
    assert b"Welcome back" in good.data

    out = client.get("/logout", follow_redirects=True)
    assert out.status_code == 200
    assert b"signed out safely" in out.data


def test_pagination_and_invoice_search(client):
    inv = db.invoices.find_one({}, {"invoice_no": 1})
    assert inv is not None
    inv_no = inv["invoice_no"]

    res = client.get(f"/invoices?q={inv_no}")
    assert res.status_code == 200
    assert inv_no.encode() in res.data

    res_page2 = client.get("/products?page=2&sort=price&order=desc")
    assert res_page2.status_code == 200
    assert b"Showing" in res_page2.data

    res_pay = client.get("/payments?method=mobile_pay")
    assert res_pay.status_code == 200


def test_category_crud_roundtrip(client):
    cat_name = f"QA Temp Category {ObjectId()}"
    res = client.post(
        "/categories/add",
        data={"name": cat_name, "description": "Temporary test category"},
        follow_redirects=True,
    )
    assert res.status_code == 200
    cat = db.categories.find_one({"name": cat_name})
    assert cat is not None

    updated_name = f"{cat_name} Updated"
    res = client.post(
        f"/categories/edit/{cat['_id']}",
        data={"name": updated_name, "description": "Updated desc"},
        follow_redirects=True,
    )
    assert res.status_code == 200
    assert db.categories.find_one({"_id": cat["_id"]})["name"] == updated_name

    res = client.post(f"/categories/delete/{cat['_id']}", follow_redirects=True)
    assert res.status_code == 200
    assert db.categories.find_one({"_id": cat["_id"]}) is None


def test_pos_checkout_and_receipt_roundtrip(client):
    inv_doc = db.inventory.find_one({"quantity": {"$gte": 5}})
    assert inv_doc is not None
    prod = db.products.find_one({"_id": inv_doc["product_id"]})
    assert prod is not None
    initial_qty = inv_doc["quantity"]

    res = client.post(
        "/pos/checkout",
        json={
            "cart": [{"product_id": str(prod["_id"]), "quantity": 2}],
            "payment_method": "card",
            "discount_percent": 10,
        },
    )
    assert res.status_code == 200
    payload = res.get_json()
    assert payload["success"] is True
    receipt = payload["receipt"]
    assert len(receipt["items"]) == 1
    assert receipt["discount_amount"] > 0

    inv_id = ObjectId(receipt["invoice_id"])
    after_qty = db.inventory.find_one({"product_id": prod["_id"]})["quantity"]
    assert after_qty == initial_qty - 2

    rec_res = client.get(f"/invoices/{inv_id}/receipt")
    assert rec_res.status_code == 200
    rec_json = rec_res.get_json()
    assert rec_json["invoice_no"] == receipt["invoice_no"]
    assert rec_json["discount_amount"] == receipt["discount_amount"]

    # Restore test transaction state cleanly
    db.invoices.delete_one({"_id": inv_id})
    db.payments.delete_one({"invoice_id": inv_id})
    db.stock_movements.delete_many({"invoice_id": inv_id})
    db.inventory.update_one({"product_id": prod["_id"]}, {"$set": {"quantity": initial_qty}})
