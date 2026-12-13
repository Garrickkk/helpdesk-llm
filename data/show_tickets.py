"""Print one customer's tickets: python data/show_tickets.py --customer CUST-002

Stands in for the customer's ticket page and the staff view until the web UI exists.
"""
import argparse
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).parent / "bank.db"

parser = argparse.ArgumentParser()
parser.add_argument("--customer", required=True, help="e.g. CUST-002")
customer_id = parser.parse_args().customer

if not DB_PATH.exists():
    raise SystemExit("No database. Run: python data/seed.py")
with sqlite3.connect(DB_PATH) as db:
    rows = db.execute(
        "SELECT ticket_id, priority, subject, description, created_at FROM tickets"
        " WHERE customer_id = ? ORDER BY ticket_id",
        (customer_id,),
    ).fetchall()

print(f"{len(rows)} ticket(s) for {customer_id}")
for ticket_id, priority, subject, description, created_at in rows:
    print(f"\n#{ticket_id} [{priority}] {created_at} UTC\n  Subject: {subject}\n  {description}")
