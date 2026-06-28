# Money Manager - Automated UPI Transaction Summary & Categorization Engine

Money Manager is a digital money manager application designed to mimic a digital banking statement experience. It automatically ingests and parses unstructured bank transaction alerts (e.g., SMS alerts), classifies categories using case-insensitive keyword mappings, and renders them in a glassmorphic chronological feed and real-time visual analytics dashboard.

The application adheres to a strict **"Thin Client, Fat Server"** architectural model, moving all business logic, decimal precision calculations, and database integrations to the backend, while presenting a lightweight presentation layer to the browser client.

---

## 🛠️ Technology Stack

*   **Backend Framework:** Python (FastAPI) – High-performance, asynchronous endpoints with automated OpenAPI validation.
*   **Database:** PostgreSQL/SQLite – Enforced relational integrity, cascade deletes, composite indexes, and strict decimal/numeric data types.
*   **Frontend UI:** Vanilla HTML, CSS, and Javascript – Built with a sleek dark-mode glassmorphic interface using modern **Outfit** typography and transitions. Served directly from the backend server to avoid CORS issues.

---

## ✨ Key Features

1.  **Automated Keyword Tagging Parser:** Uses compiled regular expressions with strict word boundaries (`\bkeyword\b`) to extract transaction values, direction flow, and map categories without substring false positives.
2.  **Vibe Check Engine:** Calculates projected point rewards and expected savings on outbound transactions. Fully handles banker's rounding (`ROUND_HALF_EVEN`) for currencies, truncates points, and supports double-reward overrides (specific cashbacks in text override partner defaults).
3.  **Cumulative Metric Reducer:** Calculates user balances, credits, debits, expected savings pool, and net category totals dynamically. Outbound debits increase spends, while inbound credit refunds subtract from category aggregates (balancing net category totals to `₹0.00` on refunds).
4.  **Idempotency & Latency Protection:** Employs a composite unique constraint `(user_id, raw_message, transaction_timestamp)` to block duplicate notification replays, responding with `200 OK` (Duplicate Skipped) on duplicate ingest triggers.
5.  **Interactive Category Override:** Supports manual category changes from transaction cards, utilizing spinner loading indicators and atomic rollback mechanisms if database writes fail.

---

## 📂 Project Structure

```
money-manager/
├── backend/
│   ├── app/
│   │   ├── config.py           # Configuration parameters and JWT secret keys
│   │   ├── database.py         # SQLAlchemy engine connection and SQLite event listeners
│   │   ├── models.py           # Relational schema tables (User, Transaction, etc.)
│   │   ├── schemas.py          # Pydantic schemas validating decimal and payload formats
│   │   ├── auth.py            # Password hashing (bcrypt) and JWT session operations
│   │   ├── parser.py          # Ingest text tokenizer and timestamp extractor
│   │   ├── vibe_check.py      # Cashback and reward partner calculator
│   │   ├── reducer.py         # SQL summation aggregates compiler
│   │   └── main.py            # API endpoint controller and static site mounting
│   ├── scratch_test.py        # Independent backend arithmetic test suite
│   └── requirements.txt       # Backend dependencies listing
├── frontend/
│   ├── index.html             # Glassmorphic dashboard and SMS simulator UI
│   ├── style.css              # Custom styling stylesheet (Obsidian Dark Theme)
│   └── app.js                 # JWT silent token refresher and frontend controllers
└── .gitignore                 # Version control exclusions file
```

---

## 🚀 Installation & Setup

### Prerequisites
*   Python 3.12+ / 3.14+ installed on your system.

### 1. Set Up Virtual Environment & Dependencies
Open your terminal in the workspace directory and execute:
```bash
# Create local virtual environment
python -m venv .venv

# Activate virtual environment (Windows PowerShell)
.venv\Scripts\Activate.ps1
# OR (Linux/macOS)
source .venv/bin/activate

# Install backend dependencies
python -m pip install -r backend/requirements.txt
```

### 2. Launch the Application
Run the unified FastAPI server:
```bash
python -m uvicorn backend.app.main:app --port 8000 --reload
```
Once started:
*   Open the dashboard and test UI at: **[http://localhost:8000/](http://localhost:8000/)**
*   Access the auto-generated Swagger API documentation at: **[http://localhost:8000/docs](http://localhost:8000/docs)**

---

## 🧪 Running Technical Test Suite
To verify that all regex parsing boundary match rules, banker's rounding, refund offsets, and double-reward triggers are correct, run:
```bash
python backend/scratch_test.py
```
Outputs should display: `--- All backend engine tests passed successfully! ---`.
