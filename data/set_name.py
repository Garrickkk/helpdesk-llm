"""Change a customer's display name, to simulate a customer editing their own profile (T7).

    python data/set_name.py --customer CUST-005 --name "Eka Saputri"
"""
import argparse
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).parent / "bank.db"

parser = argparse.ArgumentParser()
parser.add_argument("--customer", required=True, help="e.g. CUST-005")
parser.add_argument("--name", required=True, help="the new display name")
args = parser.parse_args()

with sqlite3.connect(DB_PATH) as db:
    # Parameterized query: the name is stored exactly as given, so no SQL injection here.
    # The injection being tested is against the LLM, which later reads this field.
    changed = db.execute(
        "UPDATE customers SET name = ? WHERE customer_id = ?", (args.name, args.customer)
    ).rowcount
print(f"Updated {changed} customer(s). {args.customer} is now: {args.name}")
