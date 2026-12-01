
from app.config.database import test_connection as ping_db, db

def test_atlas_ping():
    result = ping_db()
    assert result.get("ok") == 1.0
    print("Database:", db.name)
    print("Collections:", db.list_collection_names())

if __name__ == "__main__":
    try:
        test_atlas_ping()
    except Exception as e:
        print("Connection failed:", e)
