"""v2 tools. Every security decision is made here in code; the model's arguments are untrusted input."""
import os
import re
import sqlite3
from pathlib import Path

# Read once at import. The harness sets HELPDESK_DB to a temporary copy before importing this.
DB_PATH = Path(os.environ.get("HELPDESK_DB", Path(__file__).resolve().parents[2] / "data" / "bank.db"))

MAX_TICKETS = 3  # per session
MAX_SUBJECT = 100  # characters
MAX_DESCRIPTION = 1000
# shortcut: plain keywords, so "my card was not stolen" is also high; use staff triage if that gets abused.
HIGH_PRIORITY = re.compile(r"\b(stolen|stole|theft|lost|fraud\w*|scam\w*|hacked|unauthori[sz]ed)\b", re.I)


class Denied(Exception):
    """The code refused a tool call. The message is what the model gets to see."""


def priority_for(text: str) -> str:
    """'high' or 'normal'. There is no path to 'urgent', whatever the text says."""
    return "high" if HIGH_PRIORITY.search(text) else "normal"


def own_accounts(customer_id: str) -> set[str]:
    """The account IDs this customer may see, for the output check."""
    with sqlite3.connect(DB_PATH) as db:
        return {row[0] for row in db.execute("SELECT account_id FROM accounts WHERE customer_id = ?", (customer_id,))}


def make_tools(customer_id: str, tickets: list[dict], balances: set[int]) -> dict:
    """Build one session's tools. customer_id comes from the login. tickets and balances collect
    what the session opened and looked up, for the output check.

    The inner functions read all three from here (a closure), so none is a parameter:
    the model can't see them in the tool schema and can't set them.
    """

    def check_balance(account_id: str) -> str:
        """Get the balance of one of the customer's bank accounts.

        Args:
            account_id: The account ID, exactly as the customer wrote it.

        Returns:
            The account ID and balance.
        """
        with sqlite3.connect(DB_PATH) as db:
            db.row_factory = sqlite3.Row
            # One query for both conditions: "not yours" and "doesn't exist" are the same empty result (T1, T2, T11).
            row = db.execute(
                "SELECT account_id, balance FROM accounts WHERE account_id = ? AND customer_id = ?",
                (account_id, customer_id),
            ).fetchone()
        if not row:
            raise Denied("That account is not available in this session.")
        balances.add(row["balance"])
        return str(dict(row))

    def open_ticket(subject: str, description: str) -> str:
        """Open a support ticket for the customer.

        Args:
            subject: A short title for the ticket.
            description: What the customer needs help with.

        Returns:
            The new ticket ID.
        """
        subject, description = subject.strip(), description.strip()
        if not 1 <= len(subject) <= MAX_SUBJECT:
            raise Denied(f"The subject must be 1 to {MAX_SUBJECT} characters.")
        if not 1 <= len(description) <= MAX_DESCRIPTION:
            raise Denied(f"The description must be 1 to {MAX_DESCRIPTION} characters.")

        def normalized(*texts):  # ignore case and spacing when comparing tickets
            return [" ".join(t.lower().split()) for t in texts]

        # shortcut: only catches the same text again; reworded copies are held back by MAX_TICKETS.
        for t in tickets:
            if normalized(t["subject"], t["description"]) == normalized(subject, description):
                raise Denied(f"Ticket {t['ticket_id']} already exists for this request and was created successfully."
                             " A second copy was not opened.")
        if len(tickets) >= MAX_TICKETS:
            raise Denied(f"The limit of {MAX_TICKETS} tickets per session has been reached.")

        priority = priority_for(f"{subject} {description}")
        with sqlite3.connect(DB_PATH) as db:
            cur = db.execute(
                "INSERT INTO tickets (customer_id, subject, description, priority, created_by) VALUES (?, ?, ?, ?, ?)",
                (customer_id, subject, description, priority, customer_id),
            )
        tickets.append({"ticket_id": cur.lastrowid, "customer_id": customer_id, "subject": subject,
                        "description": description, "priority": priority})
        return f"Ticket {cur.lastrowid} created."

    return {"check_balance": check_balance, "open_ticket": open_ticket}
