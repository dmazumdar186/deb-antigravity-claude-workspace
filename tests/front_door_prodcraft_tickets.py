"""Front-door synthetic for the Prodcraft Tickets Worker (execution/crm_and_pm/prodcraft_tickets, workers_dev = true).

Offline by default. Live: python3 tests/front_door_prodcraft_tickets.py --live [--url SITE_URL]
Read-only: the sign-in page loads (200), and an unauthenticated /api/me is refused (401). No credentials sent.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _front_door_probe import main  # noqa: E402

CHECKS = [
    {"method": "GET", "path": "/", "expect_status": 200},
    {"method": "GET", "path": "/api/me", "expect_status": 401, "expect_body": "Please sign in."},
]

if __name__ == "__main__":
    sys.exit(main("prodcraft_tickets", "https://prodcraft-tickets.prodcraft.workers.dev", CHECKS))
