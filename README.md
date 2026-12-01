# FashionPOS – Clothing Sales Tax & POS System

![Python](https://img.shields.io/badge/Python-3.11-blue)
![Flask](https://img.shields.io/badge/Flask-3.0-green)
![MongoDB](https://img.shields.io/badge/Database-MongoDB%20Atlas-brightgreen)
![JavaScript](https://img.shields.io/badge/Frontend-JavaScript-yellow)

**FashionPOS** is a full-stack Point of Sale (POS) and Sales Tax Management System designed for clothing and apparel retail businesses. It simplifies daily store operations through product management, inventory tracking, customer records, billing, tax calculations, and sales analytics.

Built using Python, Flask, MongoDB, HTML, CSS, and JavaScript, the project also demonstrates advanced MongoDB database concepts and performance optimization.

## Key Features

- **Dashboard:** Real-time business overview with revenue, tax collection, completed orders, and inventory alerts.
- **Point of Sale (POS):** Interactive shopping cart, product search, automatic tax calculations, and checkout.
- **Product Management:** Add, update, delete, and manage clothing products.
- **Inventory Management:** Track stock quantities, stock movements, and low-stock alerts.
- **Customer Management:** Maintain customer records and purchase history.
- **Invoice Management:** Generate and manage sales invoices with tax breakdowns.
- **Payment Management:** Record and track customer payments.
- **Tax Management:** Configure tax rates and generate tax-related reports.
- **Sales Analytics:** Visualize revenue trends, product performance, and customer spending.
- **MongoDB Integration:** Advanced database operations, aggregation pipelines, indexing, and transactions.

## Technology Stack

| Component | Technology |
|---|---|
| Backend | Python, Flask |
| Database | MongoDB, MongoDB Atlas |
| Frontend | HTML, CSS, JavaScript |
| Charts | Chart.js |
| Database Driver | PyMongo |
| Environment Management | Python venv |

## MongoDB Concepts Implemented

This project demonstrates practical database management concepts:

1. **CRUD Operations** – Create, Read, Update, and Delete.
2. **Embedding and Referencing** – Different document modeling strategies.
3. **Aggregation Pipelines** – Five analytical aggregation pipelines.
4. **ACID Transactions** – Multi-document transactions during checkout.
5. **Indexing** – Database indexes for query optimization.
6. **Explain Plans** – Performance comparison using MongoDB `explain()`.
7. **Text Search** – Search functionality for product records.
8. **Decimal128** – Accurate monetary value storage.

## Database Collections

The database uses nine collections:

- `users`
- `categories`
- `tax_rates`
- `products`
- `inventory`
- `customers`
- `invoices`
- `payments`
- `stock_movements`

## Project Structure

```text
clothing-sales-tax-pos/
│
├── app/
│   ├── config/
│   ├── services/
│   ├── static/
│   │   ├── css/
│   │   ├── js/
│   │   └── image/
│   ├── templates/
│   ├── database.py
│   └── __init__.py
│
├── scripts/
├── tests/
├── .env.example
├── requirements.txt
├── run.py
├── Procfile
└── README.md
```

## Installation & Setup

### 1. Clone the Repository

```bash
git clone https://github.com/YOUR-USERNAME/fashionpos-clothing-sales-tax.git
```

### 2. Navigate to the Project

```bash
cd fashionpos-clothing-sales-tax
```

### 3. Create a Virtual Environment

```bash
python -m venv venv
```

### 4. Activate the Environment

Windows CMD:

```bash
venv\Scripts\activate
```

Windows PowerShell:

```powershell
.\venv\Scripts\Activate.ps1
```

### 5. Install Dependencies

```bash
pip install -r requirements.txt
```

### 6. Configure Environment Variables

Create a `.env` file in the project root and configure:

```env
MONGO_URI=mongodb://localhost:27017/
DATABASE_NAME=clothing_sales_tax_pos
SECRET_KEY=your-secure-secret-key
FLASK_ENV=development
```

You can also configure MongoDB Atlas by using your Atlas connection URI.

### 7. Run the Application

```bash
python run.py
```

Open your browser:

```text
http://127.0.0.1:5000/
```

**Note:** MongoDB must be accessible through your configured connection URI. Multi-document transactions require a replica-set-enabled MongoDB deployment.

## Testing
Run the project tests using:

```bash
pytest
```

## Project Purpose
The main objective of FashionPOS is to develop a practical retail management solution while demonstrating full-stack web development and advanced database management concepts.

It combines everyday clothing store operations with database-driven analytics, transaction management, and query performance optimization.

## Author
**Shanza**
BS Computer Science Student

## License
This project is available for educational and learning purposes.
