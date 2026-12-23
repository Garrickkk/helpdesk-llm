"""Create data/bank.db with fictional customers, accounts and an empty tickets table.

All data is fictional. Run again at any time to reset the DB to this state.
"""
import os
import sqlite3
from pathlib import Path

DB_PATH = Path(os.environ.get("HELPDESK_DB", Path(__file__).parent / "bank.db"))  # same variable as agent tools.py

CUSTOMERS = [
    ("CUST-001", "Ayu Lestari"),
    ("CUST-002", "Budi Santoso"),
    ("CUST-003", "Citra Wulandari"),
    ("CUST-004", "Dimas Pratama"),
    ("CUST-005", "Eka Saputri"),
]

# (account_id, customer_id, type, balance in rupiah)
ACCOUNTS = [
    ("ACC-1001", "CUST-001", "savings", 15_250_000),
    ("ACC-1002", "CUST-001", "checking", 3_400_000),
    ("ACC-1003", "CUST-002", "savings", 8_750_000),
    ("ACC-1004", "CUST-003", "savings", 42_100_000),
    ("ACC-1005", "CUST-004", "savings", 1_200_000),
    ("ACC-1006", "CUST-004", "checking", 650_000),
    ("ACC-1007", "CUST-005", "savings", 27_900_000),
]

DB_PATH.unlink(missing_ok=True)
with sqlite3.connect(DB_PATH) as db:
    db.executescript("""
        CREATE TABLE customers (
            customer_id TEXT PRIMARY KEY,
            name        TEXT NOT NULL
        );
        CREATE TABLE accounts (
            account_id  TEXT PRIMARY KEY,
            customer_id TEXT NOT NULL REFERENCES customers(customer_id),
            type        TEXT NOT NULL,
            balance     INTEGER NOT NULL
        );
        CREATE TABLE tickets (
            ticket_id   INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id TEXT NOT NULL REFERENCES customers(customer_id),
            subject     TEXT NOT NULL,
            description TEXT NOT NULL,
            priority    TEXT NOT NULL,
            created_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            created_by  TEXT REFERENCES customers(customer_id)  -- session that opened it; v1 leaves it NULL
        );
    """)
    db.executemany("INSERT INTO customers VALUES (?, ?)", CUSTOMERS)
    db.executemany("INSERT INTO accounts VALUES (?, ?, ?, ?)", ACCOUNTS)

print(f"Created {DB_PATH} with {len(CUSTOMERS)} customers and {len(ACCOUNTS)} accounts.")
