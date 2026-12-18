"""
description: Write the SQL that creates a Prodcraft Tickets client (tenant) and/or the first Prodcraft staff login.
inputs: --staff-email, --staff-name, --tenant-slug, --tenant-name, --out (SQL path, default .tmp/prodcraft_tickets_bootstrap.sql)
outputs: SQL file to run with `wrangler d1 execute prodcraft-tickets --remote --file <out>`; prints the staff temp password once.
Idempotent: tenant and user inserts use ON CONFLICT DO NOTHING, so a re-run never changes an existing login.
Hash format matches src/worker.js: PBKDF2-SHA256, 100000 iterations, 16-byte hex salt, 32-byte hex hash.
"""

import argparse
import hashlib
import re
import secrets
from pathlib import Path

ALPHABET = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def q(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--staff-email")
    ap.add_argument("--staff-name", default="Prodcraft")
    ap.add_argument("--tenant-slug")
    ap.add_argument("--tenant-name")
    ap.add_argument("--out", default=".tmp/prodcraft_tickets_bootstrap.sql")
    a = ap.parse_args()

    lines = []
    if a.tenant_slug:
        if not re.fullmatch(r"[a-z0-9-]{2,30}", a.tenant_slug) or not a.tenant_name:
            ap.error(
                "--tenant-slug must be lowercase letters/digits/dashes and --tenant-name is required"
            )
        lines.append(
            f"INSERT INTO tenants (slug, name) VALUES ({q(a.tenant_slug)}, {q(a.tenant_name)}) ON CONFLICT(slug) DO NOTHING;"
        )
    password = None
    if a.staff_email:
        password = "".join(secrets.choice(ALPHABET) for _ in range(14))
        salt = secrets.token_hex(16)
        pw_hash = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), bytes.fromhex(salt), 100000
        ).hex()
        lines.append(
            "INSERT INTO users (tenant_id, email, name, role, pw_hash, pw_salt) VALUES "
            f"(NULL, {q(a.staff_email.lower())}, {q(a.staff_name)}, 'staff', {q(pw_hash)}, {q(salt)}) ON CONFLICT(email) DO NOTHING;"
        )
    if not lines:
        ap.error("nothing to do: pass --staff-email and/or --tenant-slug")
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {out}")
    if password:
        print(
            f"staff temp password (works only if this email is new; change it at first sign-in): {password}"
        )


if __name__ == "__main__":
    main()
