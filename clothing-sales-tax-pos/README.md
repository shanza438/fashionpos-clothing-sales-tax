# FashionPOS — Clothing Sales Tax & POS System

[![Python](https://img.shields.io/badge/Python-3.11-blue.svg)](https://www.python.org/)
[![Flask](https://img.shields.io/badge/Flask-3.0-green.svg)](https://palletsprojects.com/p/flask/)
[![MongoDB](https://img.shields.io/badge/MongoDB-Atlas%20%7C%20Local-forestgreen.svg)](https://www.mongodb.com/)
[![License](https://img.shields.io/badge/License-MIT-purple.svg)](LICENSE)

A high-performance, full-stack **Point of Sale (POS) and Sales Tax Management System** engineered for clothing and apparel retail boutiques. Built with **Flask** and **MongoDB**, featuring seeded big-data performance testing across **10,000+ real documents**, **5 complex MongoDB aggregation pipelines**, **ACID multi-document transactions**, **text search**, and **`explain()` indexing benchmarks**.

---

## 📋 Table of Contents
1. [Key Features](#-key-features)
2. [Database Schema & Data Modeling](#-database-schema--data-modeling)
   - [ER Diagram (Mermaid)](#er-diagram)
   - [Embedding vs. Referencing Justification](#embedding-vs-referencing-justification)
   - [Data Dictionary (9 Collections)](#data-dictionary)
3. [MongoDB Advanced Concepts Implemented](#-mongodb-advanced-concepts-implemented)
   - [1. ACID Multi-Document Transactions](#1-acid-multi-document-transactions)
   - [2. The 5 Aggregation Pipelines](#2-the-5-aggregation-pipelines)
   - [3. Indexing Architecture & `explain()` Benchmark](#3-indexing-architecture--explain-benchmark)
4. [Application Walkthrough & Screenshots](#-application-walkthrough)
5. [Installation & Setup Guide](#-installation--setup-guide)
6. [Deployment Guide (Render / Railway / Atlas)](#-deployment-guide)
7. [Viva / Defense Exam Preparation (Q&A)](#-viva--defense-exam-preparation)

---

## 🌟 Key Features

- **Point of Sale Register (POS):**
  - Instant live product search with debounced text search queries.
  - Interactive shopping cart with real-time tax calculation, category filters, and live stock limits.
  - One-click checkout executing an **atomic ACID transaction** across 4 collections (`invoices`, `payments`, `inventory`, `stock_movements`).
  - Printable customer invoice receipt modal with VAT/GST breakdown and NTN tax registration details.
- **Executive Analytics Dashboard:**
  - Dynamic KPI metric cards (Gross Revenue, Sales Tax Collected, Completed Orders, Low Stock Alerts) evaluated in real-time via MongoDB Aggregations.
  - Dual-axis revenue & tax timeline chart (Chart.js).
  - Recent transactions table with invoice audit lookup.
- **Tax Auditing & Compliance (Reports):**
  - **Pipeline 1:** Monthly gross sales and sales tax collection trends.
  - **Pipeline 2:** Top 10 best-selling clothing products by revenue and volume sold.
  - **Pipeline 3:** Sales tax bracket audit (0% Zero-rated, 5% Special, 10% Reduced, 18% Standard GST, 20% Luxury).
  - **Pipeline 4:** Customer Lifetime Value (CLV) & RFM Segmentation (Platinum VIP, Gold, Silver, Regular).
  - **Pipeline 5:** Warehouse inventory holding cost vs. retail turnover valuation with low-stock alerts.
- **Product & Inventory Management (CRUD):**
  - Complete product lifecycle management with duplicate SKU prevention.
  - Strict referential integrity: prevents deletion of items tied to historical tax invoices.
- **Customer Relationship Management (CRM):**
  - Customer directory with live search, purchase aggregation, and contact details.

---

## 🗄️ Database Schema & Data Modeling

### ER Diagram

```mermaid
erDiagram
    CATEGORIES ||--o{ PRODUCTS : "classifies"
    PRODUCTS ||--|| INVENTORY : "tracks stock"
    PRODUCTS ||--o{ STOCK_MOVEMENTS : "records history"
    CUSTOMERS ||--o{ INVOICES : "places"
    USERS ||--o{ INVOICES : "creates (cashier)"
    INVOICES ||--|| PAYMENTS : "settles"
    INVOICES ||--o{ STOCK_MOVEMENTS : "triggers"
    TAX_RATES ||--o{ PRODUCTS : "governs"

    CATEGORIES {
        ObjectId _id PK
        string name UK
        string description
        datetime created_at
    }

    TAX_RATES {
        ObjectId _id PK
        string name
        number rate
        boolean is_active
    }

    PRODUCTS {
        ObjectId _id PK
        string sku UK
        string name
        ObjectId category_id FK
        Decimal128 price
        Decimal128 cost_price
        number tax_rate
        datetime created_at
    }

    INVENTORY {
        ObjectId _id PK
        ObjectId product_id FK,UK
        int quantity
        int reorder_level
        datetime updated_at
    }

    CUSTOMERS {
        ObjectId _id PK
        string name
        string email
        string phone
        string address
        datetime created_at
    }

    USERS {
        ObjectId _id PK
        string email UK
        string name
        string password_hash
        string role
        datetime created_at
    }

    INVOICES {
        ObjectId _id PK
        string invoice_no UK
        ObjectId customer_id FK
        ObjectId user_id FK
        datetime date
        string status
        array items "EMBEDDED LINE ITEMS"
        Decimal128 subtotal
        Decimal128 tax_amount
        Decimal128 total
    }

    PAYMENTS {
        ObjectId _id PK
        ObjectId invoice_id FK
        Decimal128 amount
        string method
        string status
        datetime created_at
    }

    STOCK_MOVEMENTS {
        ObjectId _id PK
        ObjectId product_id FK
        ObjectId invoice_id FK
        int change
        string reason
        datetime created_at
    }
```

---

### Embedding vs. Referencing Justification

| Relationship | Modeling Pattern | Technical Justification |
| :--- | :---: | :--- |
| **Invoice Line Items** inside `invoices` | **EMBEDDED** (`items: [{product_id, name, sku, price, qty, tax_rate, tax_amount, subtotal}]`) | **1. Historical Immutability:** If a product's price or tax rate changes next week, old tax invoices must never reflect the new price. Embedding freezes the historical financial snapshot.<br>**2. Read Optimization:** 100% of receipt generation queries retrieve invoice headers and items together, avoiding expensive relational `$lookup` joins.<br>**3. Atomicity:** An invoice and its items are read and written in a single document write. |
| **Category & Customer** to `products` / `invoices` | **REFERENCED** (`category_id`, `customer_id` via `ObjectId`) | **1. 1:N Unbounded Growth:** A boutique customer can have thousands of purchases over years; embedding invoices into customer documents would exceed the 16MB BSON limit.<br>**2. Normalization:** Updating a customer's phone number or a category's name updates exactly one record. |
| **Inventory** to `products` | **REFERENCED** (`inventory.product_id` 1:1) | **High Concurrency Stock Updates:** High-volume checkout operations execute high-frequency atomic decrements (`$inc: {quantity: -qty}`). Separating inventory prevents write contention on product catalog documents. |
| **Financial Accuracy** | **BSON `Decimal128`** | Standard floating point arithmetic produces rounding errors (e.g., `0.1 + 0.2 = 0.30000000000000004`). In compliance with IEEE 754-2008 decimal floating-point, all monetary fields (`subtotal`, `tax_amount`, `total`, `price`) utilize BSON `Decimal128` to avoid rounding discrepancies. |

---

## ⚡ MongoDB Advanced Concepts Implemented

### 1. ACID Multi-Document Transactions
Located in `app/services/checkout.py`. When a checkout is submitted from the POS interface, an atomic transaction executes:

```python
with client.start_session() as session:
    with session.start_transaction():
        # 1. Atomically verify inventory and decrement stock
        db.inventory.update_one(
            {"product_id": item["product_id"], "quantity": {"$gte": item["quantity"]}},
            {"$inc": {"quantity": -item["quantity"]}},
            session=session
        )
        # 2. Insert invoice with embedded items and Decimal128
        db.invoices.insert_one(invoice_doc, session=session)
        # 3. Insert payment record linked to invoice_id
        db.payments.insert_one(payment_doc, session=session)
        # 4. Record stock movement audit entry
        db.stock_movements.insert_one(movement_doc, session=session)
```
*If any product has insufficient stock or a write conflict occurs, all updates abort and roll back automatically.*

---

### 2. The 5 Aggregation Pipelines
Located in `app/services/analytics.py`:

1. **Pipeline 1: Monthly Sales & Tax Timeline**
   - **Stages:** `$match` (paid) $\rightarrow$ `$project` (extract year, month) $\rightarrow$ `$group` (by year/month, `$sum` total, `$sum` tax_amount) $\rightarrow$ `$sort`.
   - Powers the revenue and tax trend graph on the Dashboard and Reports.
2. **Pipeline 2: Best-Selling Clothing Products**
   - **Stages:** `$match` $\rightarrow$ `$unwind` (`$items`) $\rightarrow$ `$group` (by `product_id`, `$sum` quantity, `$sum` revenue) $\rightarrow$ `$lookup` (`products`) $\rightarrow$ `$lookup` (`categories`) $\rightarrow$ `$sort` $\rightarrow$ `$limit` (10).
   - Generates the top revenue products bar chart.
3. **Pipeline 3: Sales Tax Bracket Breakdown**
   - **Stages:** `$match` $\rightarrow$ `$unwind` (`$items`) $\rightarrow$ `$group` (by `items.tax_rate`, calculating taxable base, tax collected, transaction count) $\rightarrow$ `$project` $\rightarrow$ `$sort`.
   - Powers the tax compliance doughnut chart and FBR tax audit table.
4. **Pipeline 4: Customer Lifetime Value (CLV) & RFM Segmentation**
   - **Stages:** `$match` $\rightarrow$ `$group` (by `customer_id`, total spend, average order value, order count, latest date) $\rightarrow$ `$lookup` (`customers`) $\rightarrow$ `$sort` by spend $\rightarrow$ `$limit` (15).
   - Segments customers into Platinum VIP, Gold, Silver, and Regular tiers.
5. **Pipeline 5: Warehouse Inventory Valuation & Low-Stock Alerts**
   - **Stages:** `$lookup` (`products`) $\rightarrow$ `$project` (holding cost = `qty * cost_price`, retail turnover = `qty * price`) $\rightarrow$ `$facet` (computes warehouse totals while simultaneously isolating low-stock items where `qty <= reorder_level`).
   - Powers the warehouse health KPI cards and restock alerts table.

---

### 3. Indexing Architecture & `explain()` Benchmark

#### Indexes Defined (`scripts/create_indexes.py`):
- `idx_users_email`: Unique single-field index on `users.email`.
- `idx_categories_name`: Unique single-field index on `categories.name`.
- `idx_products_sku`: Unique single-field index on `products.sku`.
- `idx_products_text`: **Full-Text Inverted Search Index** on `products.name` for fast POS search.
- `idx_customer_invoice_date`: **Compound Index** on `invoices (customer_id: 1, date: -1)`.
- `idx_inventory_product`: Unique index on `inventory.product_id`.
- `idx_stock_product_date`: Compound index on `stock_movements (product_id: 1, created_at: -1)`.

#### Benchmark Results on 10,000 Documents (`scripts/benchmark_indexes.py`):

| Query / Operation | Index Applied | Before Index (`COLLSCAN`) | After Index (`IXSCAN`) | Performance Gain |
| :--- | :--- | :--- | :--- | :--- |
| **1. Exact SKU Search** | `idx_products_sku` (Unique) | `COLLSCAN`<br>**1,800 docs examined** | `EXPRESS_IXSCAN`<br>**1 doc examined** | **99.9% fewer docs scanned** ($O(N) \to O(\log N)$) |
| **2. Customer Invoice History** | `idx_customer_invoice_date` (Compound) | `SORT -> COLLSCAN`<br>**1,801 docs examined** | `FETCH -> IXSCAN`<br>**1 doc examined** | **99.9% reduction** & **Eliminated in-memory sort** |
| **3. Catalog Keyword Search** | `idx_products_text` (Text Search) | `COLLSCAN` (Regex)<br>**1,800 docs examined** | `TEXT_MATCH`<br>**Direct inverted index** | **100% targeted keyword lookup** |

*To run the live benchmark:*
```bash
python scripts/benchmark_indexes.py
```

---

## 🚀 Installation & Setup Guide

### 1. Prerequisites
- Python 3.11+
- MongoDB (Local standalone or MongoDB Atlas cluster M0)

### 2. Clone & Setup Virtual Environment
```bash
git clone https://github.com/<your-username>/clothing-sales-tax-pos.git
cd clothing-sales-tax-pos

# Create virtual environment
python -m venv venv

# Activate virtual environment
# Windows:
.\venv\Scripts\activate
# Linux/macOS:
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

### 3. Environment Configuration
Copy `.env.example` to `.env`:
```bash
cp .env.example .env
```
Update `.env` with your settings:
```ini
MONGO_URI=mongodb://localhost:27017/
DATABASE_NAME=clothing_sales_tax_pos
SECRET_KEY=your-secure-random-secret-key
```

### 4. Seed 10,000 Documents & Build Indexes
```bash
# Seed 10,000 documents across 9 collections
python seed_10000.py

# Create all production MongoDB indexes
python scripts/create_indexes.py

# Run explain() benchmark
python scripts/benchmark_indexes.py
```

### 5. Run the Application
```bash
python run.py
```
Open your browser and navigate to: **`http://127.0.0.1:5000`**

### 6. Run Test Suite
```bash
pytest -v
```

---

## ☁️ Deployment Guide

### Deploying to Render (Free Tier)
1. Push your repository to **GitHub**.
2. Go to [Render Dashboard](https://dashboard.render.com/) $\rightarrow$ Click **New Web Service**.
3. Select your GitHub repository.
4. Render automatically detects `render.yaml` or set:
   - **Environment:** `Python 3`
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `gunicorn run:app`
5. Under **Environment Variables**, add:
   - `MONGO_URI`: `mongodb+srv://<user>:<password>@cluster0.mongodb.net/?retryWrites=true&w=majority`
   - `DATABASE_NAME`: `clothing_pos_db`
   - `SECRET_KEY`: `any-secure-random-string`
6. Click **Deploy**. Your app will be live at `https://clothing-sales-tax-pos.onrender.com`.

---

## 🎓 Viva / Defense Exam Preparation

**Q1: Why did you choose MongoDB over a Relational SQL database for this POS project?**
> *Answer:* Retail clothing products have dynamic, evolving attributes (sizes, fabric compositions, season collections, varying tax rates). MongoDB's flexible schema handles this without migration downtime. Furthermore, embedding invoice line items provides a historical snapshot and read optimization that eliminates expensive multi-table joins during high-traffic checkout.

**Q2: What is the difference between Embedding and Referencing in your schema?**
> *Answer:* We embedded line items inside invoices because line items are retrieved with the invoice 100% of the time, and their prices and tax rates must be frozen historically. We referenced customers and categories via `ObjectId` because customers have an unbounded 1:N relationship with invoices (embedding invoices into customers would breach the 16MB document limit) and customer details require normalized single-record updates.

**Q3: Why did you use `Decimal128` instead of standard floats?**
> *Answer:* Standard IEEE 754 binary floating-point numbers cannot accurately represent base-10 fractions (e.g., `0.1 + 0.2 = 0.30000000000000004`). In a sales tax POS application, fractional cent rounding errors accumulate across thousands of transactions, creating tax compliance liabilities. BSON `Decimal128` ensures exact decimal arithmetic according to IEEE 754-2008.

**Q4: How does your POS Checkout implement ACID Transactions?**
> *Answer:* We utilize `client.start_session()` with `session.start_transaction()`. When a sale occurs, we update inventory (`$inc: {quantity: -qty}`), insert the invoice, insert the payment, and record a stock movement log. If any item has insufficient stock or an error occurs, the entire transaction rolls back, guaranteeing zero partial states.

**Q5: What did your `explain()` benchmark reveal about your compound index?**
> *Answer:* When querying customer purchases sorted by date, without an index MongoDB executed a full collection scan (`COLLSCAN` examining all 1,800+ documents) followed by a memory-heavy `SORT` stage. With our compound index `{customer_id: 1, date: -1}`, MongoDB used an `IXSCAN` examining only the 1 matching document, completely eliminating the in-memory sort stage because the B-tree keys were already ordered physically.

---

## 📄 License
This project is licensed under the MIT License — see the [LICENSE](LICENSE) file for details.
