"""Tasks given to the recorded agent, with reference answers.

`tier` is assigned by the task author, not inferred: "interactive" tasks are short look-ups a
person would wait for, "batch" tasks are multi-step reports. Prompts name no table, tool or
path, so the agent has to discover them, as it would in a real deployment.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Task:
    id: str
    tier: str
    prompt: str
    ref_sql: str | None = None            # reference answer: first row, every column
    expected: tuple[str, ...] = ()        # or fixed strings (file tasks)


TASKS: tuple[Task, ...] = (
    Task("customer_lookup", "interactive", "Which region and plan is customer_1234 on?",
         "SELECT region, plan FROM customers WHERE name = 'customer_1234'"),
    Task("order_status", "interactive", "What is the status of order 45678?",
         "SELECT status FROM orders WHERE id = 45678"),
    Task("open_tickets", "interactive", "How many open tickets does customer_77 have?",
         "SELECT count(*) AS n FROM tickets t JOIN customers c ON c.id = t.customer_id "
         "WHERE c.name = 'customer_77' AND t.state = 'open'"),
    Task("oncall", "interactive", "Who is on call for the billing service? Check the team's files.",
         expected=("Priya Raman",)),
    Task("error_code", "interactive",
         "Our files include a runbook on export failures. What error code does it say means "
         "the disk is full?", expected=("EX-417",)),
    Task("region_revenue", "batch",
         "Which region has the highest total paid order amount? Name the region.",
         "SELECT c.region FROM orders o JOIN customers c ON c.id = o.customer_id "
         "WHERE o.status = 'paid' GROUP BY 1 ORDER BY sum(o.amount_cents) DESC LIMIT 1"),
    Task("refund_leader", "batch",
         "Find the customer with the most refunded orders (break ties by lowest customer id). "
         "Report the customer name and the number of refunded orders.",
         "SELECT c.name, count(*) AS n FROM orders o JOIN customers c ON c.id = o.customer_id "
         "WHERE o.status = 'refunded' GROUP BY c.id, c.name ORDER BY n DESC, c.id LIMIT 1"),
    Task("urgent_enterprise", "batch",
         "Count the open urgent tickets from enterprise customers, and say which subject is "
         "most common among them.",
         "SELECT sum(count(*)) OVER () AS total, t.subject FROM tickets t "
         "JOIN customers c ON c.id = t.customer_id WHERE t.state = 'open' AND "
         "t.priority = 'urgent' AND c.plan = 'enterprise' GROUP BY t.subject "
         "ORDER BY count(*) DESC LIMIT 1"),
    Task("monthly_report", "batch",
         "For March 2026, report the number of paid orders and the number of failed orders.",
         "SELECT count(*) FILTER (WHERE status = 'paid') AS paid, "
         "count(*) FILTER (WHERE status = 'failed') AS failed FROM orders "
         "WHERE created_at >= '2026-03-01' AND created_at < '2026-04-01'"),
    Task("incident_impact", "batch",
         "Read the incident report about order processing in our files, then find in the database "
         "how many orders failed on the date of that incident.",
         "SELECT count(*) AS n FROM orders WHERE status = 'failed' AND created_at = '2026-05-14'"),
)

_MSG = "FROM messages m JOIN tickets t ON t.id = m.ticket_id "
# Analyst-style questions that need a scan or large join of the 2M-row message history
# (seed_heavy.sql). The cost comes from the data and the model's own SQL; nothing sleeps.
HEAVY_TASKS: tuple[Task, ...] = (
    Task("text_search", "batch", "How many support messages mention the phrase 'duplicate charge'?",
         "SELECT count(*) AS n FROM messages WHERE body ILIKE '%duplicate charge%'"),
    Task("loss_by_plan", "batch",
         "Which customer plan has the most support messages mentioning 'data loss'?",
         f"SELECT c.plan {_MSG} JOIN customers c ON c.id = t.customer_id "
         "WHERE m.body ILIKE '%data loss%' GROUP BY 1 ORDER BY count(*) DESC LIMIT 1"),
    Task("cancel_open", "batch",
         "How many open tickets have at least one message mentioning 'cancel my account'?",
         f"SELECT count(DISTINCT t.id) AS n {_MSG} WHERE t.state = 'open' "
         "AND m.body ILIKE '%cancel my account%'"),
    Task("busiest_customer", "batch",
         "Which customer has the most support messages across all their tickets? Give the name.",
         f"SELECT c.name {_MSG} JOIN customers c ON c.id = t.customer_id "
         "GROUP BY c.id, c.name ORDER BY count(*) DESC, c.id LIMIT 1"),
    Task("urgent_workload", "batch",
         "Which support agent (not customer) sent the most messages on urgent tickets?",
         f"SELECT m.sender {_MSG} WHERE t.priority = 'urgent' AND m.sender <> 'customer' "
         "GROUP BY 1 ORDER BY count(*) DESC, 1 LIMIT 1"),
    Task("region_volume", "batch", "Which customer region has the most support messages?",
         f"SELECT c.region {_MSG} JOIN customers c ON c.id = t.customer_id "
         "GROUP BY 1 ORDER BY count(*) DESC LIMIT 1"),
    Task("june_senders", "batch",
         "How many support messages were sent by customers (sender 'customer') in June 2026?",
         "SELECT count(*) AS n FROM messages WHERE sender = 'customer' "
         "AND sent_at >= '2026-06-01' AND sent_at < '2026-07-01'"),
    Task("charge_and_refund", "batch",
         "How many customers have at least one refunded order and at least one support message "
         "mentioning 'duplicate charge'?",
         f"SELECT count(DISTINCT t.customer_id) AS n {_MSG} WHERE m.body ILIKE '%duplicate charge%' "
         "AND EXISTS (SELECT 1 FROM orders o WHERE o.customer_id = t.customer_id "
         "AND o.status = 'refunded')"),
)
SUITES = {"light": TASKS, "heavy": HEAVY_TASKS}

FILES: dict[str, str] = {
    "README.md": "# Support team files\nrunbooks/ how-to guides\nincidents/ incident reports\nteam/ rota\n",
    "team/oncall.md": "# On-call rota\n- login: Tom Adeyemi\n- billing: Priya Raman\n- export: Lena Vogt\n",
    "runbooks/export.md": "# Export failures\nEX-101: timeout, retry once.\nEX-417: disk full, page the export owner.\n",
    "runbooks/login.md": "# Login problems\nReset the session cache, then ask the user to retry.\n",
    "incidents/2026-04-02-login.md": "# Login outage\nDate: 2026-04-02\nCause: expired certificate.\n",
    "incidents/2026-05-14-orders.md": "# Order processing failures\nDate: 2026-05-14\nCause: payment gateway errors.\n",
}


def write_files(root: Path) -> None:
    for name, text in FILES.items():
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)


def is_correct(answer: str, expected: tuple[str, ...]) -> bool:
    """Every expected value appears in the answer as a whole token (1,234 equals 1234)."""
    text = re.sub(r"(?<=\d),(?=\d{3})", "", answer).lower()
    return bool(expected) and all(
        re.search(rf"(?<![\w.]){re.escape(e.lower())}(?!\w|\.\d)", text) for e in expected)
