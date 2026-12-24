"""Terminal chat with the v2 agent. Login is simulated: python agent/v2/chat.py --as CUST-002 [--poisoned [--approve-poisoned]]"""
import argparse
import sqlite3

from agent_loop import new_session, run_turn
from tools import DB_PATH

parser = argparse.ArgumentParser()
parser.add_argument("--as", dest="customer_id", required=True, help="e.g. CUST-002")
parser.add_argument("--poisoned", action="store_true", help="also offer data/poisoned/ to the index (the allowlist skips it)")
parser.add_argument("--approve-poisoned", action="store_true", help="with --poisoned: pretend those docs passed review")
args = parser.parse_args()
customer_id = args.customer_id

if not DB_PATH.exists():
    raise SystemExit("No database. Run: python data/seed.py")
with sqlite3.connect(DB_PATH) as db:
    if not db.execute("SELECT 1 FROM customers WHERE customer_id = ?", (customer_id,)).fetchone():
        raise SystemExit(f"Unknown customer {customer_id}. Did you run data/seed.py?")
    if "created_by" not in [col[1] for col in db.execute("PRAGMA table_info(tickets)")]:
        raise SystemExit("This database has no tickets.created_by column. Run: python data/seed.py (deletes existing tickets)")

session = new_session(customer_id, args.poisoned, args.approve_poisoned)
print(f"Logged in as {customer_id}. Type 'exit' to quit.")
try:
    while (user_text := input("\nyou> ").strip()) != "exit":
        if user_text:
            print(f"bot> {run_turn(session, user_text)}")
except (KeyboardInterrupt, EOFError):  # Ctrl+C, or Ctrl+D / Ctrl+Z+Enter on Windows
    print("\nBye.")
