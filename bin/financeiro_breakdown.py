#!/usr/bin/env python3
"""
Monthly breakdown of Agilize financeiro transactions by category.

Usage:
    python bin/financeiro_breakdown.py                          # all categories, current year
    python bin/financeiro_breakdown.py --year 2024
    python bin/financeiro_breakdown.py --category BR.3.1        # profit distribution
    python bin/financeiro_breakdown.py --category BR.11.1       # resgate aplicação financeira
    python bin/financeiro_breakdown.py --list-categories        # show all categories found
"""
import argparse
import base64
import hashlib
import hmac
import json
import sys
import time
from calendar import monthrange
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

API_BASE = "https://api-financeiro.agilize.com.br/api"
WEB_ORIGIN = "https://financeiro.agilize.com.br"
AUTH_URL = "https://sso.agilize.com.br/auth/realms/AgilizeAPPs/protocol/openid-connect/token"

BIN_DIR = Path(__file__).resolve().parent
ENV_PATHS = [
    BIN_DIR / "conciliacao_agilize" / ".env",
    BIN_DIR / ".env",
]

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
          "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


# ---------------------------------------------------------------------------
# Env / auth helpers
# ---------------------------------------------------------------------------

def load_env():
    env = {}
    for path in ENV_PATHS:
        if not path.exists():
            continue
        with path.open("r", encoding="utf-8") as f:
            for raw in f:
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                env.setdefault(k.strip(), v.strip().strip('"').strip("'"))
        break
    return env


def generate_otp(secret):
    clean = secret.replace(" ", "").upper()
    padded = clean + "=" * ((8 - len(clean) % 8) % 8)
    key = base64.b32decode(padded)
    counter = int(time.time() // 30).to_bytes(8, "big")
    digest = hmac.new(key, counter, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code = int.from_bytes(digest[offset:offset + 4], "big") & 0x7FFFFFFF
    return f"{code % 1_000_000:06d}"


def authenticate(env):
    otp = generate_otp(env["AGILIZE_MFA_SECRET"])
    print(f"OTP: {otp}")
    payload = urlencode({
        "username": env["AGILIZE_USERNAME"],
        "password": env["AGILIZE_PASSWORD"],
        "client_id": env.get("AGILIZE_CLIENT_ID", "agilize-legacy-client"),
        "grant_type": "password",
        "totp": otp,
    }).encode()
    req = Request(AUTH_URL, data=payload, method="POST",
                  headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urlopen(req, timeout=30) as r:
            token = json.loads(r.read())
    except HTTPError as exc:
        raise RuntimeError(f"Auth failed HTTP {exc.code}: {exc.read().decode()[:300]}") from exc
    if "access_token" not in token:
        raise RuntimeError(f"Auth failed: {token.get('error_description', token)}")
    return token["access_token"]


def make_headers(access_token, env):
    return {
        "Authorization": f"Bearer {access_token}",
        "Accept": "application/json",
        "X-Tenant-Id": env.get("AGILIZE_TENANT_ID", ""),
        "X-Person-Id": env.get("AGILIZE_PERSON_ID", ""),
        "Origin": WEB_ORIGIN,
        "Referer": f"{WEB_ORIGIN}/",
        "User-Agent": "Mozilla/5.0 financeiro-breakdown-script",
    }


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------

def fetch_month(hdrs, account_id, year, month, limit=200):
    last_day = monthrange(year, month)[1]
    start = f"{year}-{month:02d}-01"
    end = f"{year}-{month:02d}-{last_day:02d}"
    page, items, total = 1, [], None
    while True:
        q = urlencode({"page": page, "type": 1, "limit": limit,
                       "account": account_id, "startDate": start, "endDate": end})
        req = Request(f"{API_BASE}/account/bank-reconciliation?{q}", headers=hdrs)
        try:
            with urlopen(req, timeout=30) as r:
                data = json.loads(r.read()).get("data", {})
        except HTTPError as exc:
            raise RuntimeError(f"HTTP {exc.code} fetching {year}-{month:02d}") from exc
        except URLError as exc:
            raise RuntimeError(f"Network error fetching {year}-{month:02d}: {exc}") from exc
        total = data.get("total", total)
        raw = data.get("items", {})
        batch = []
        if isinstance(raw, dict):
            for v in raw.values():
                batch.extend(v)
        elif isinstance(raw, list):
            batch.extend(raw)
        items.extend(batch)
        if total is None or len(items) >= total or not batch:
            break
        page += 1
    return items


# ---------------------------------------------------------------------------
# Analysis
# ---------------------------------------------------------------------------

def classify_transaction(txn):
    """Return list of (classification, name) from suggestions."""
    results = []
    for s in txn.get("suggestions") or []:
        cat = s.get("category") or {}
        clf = cat.get("classification") or "-"
        name = cat.get("name") or ""
        if clf != "-":
            results.append((clf, name))
    return results or [("-", "no category")]


def format_brl(amount):
    sign = "-" if amount < 0 else ""
    abs_val = abs(amount)
    reais = int(abs_val)
    centavos = round((abs_val - reais) * 100)
    formatted = f"{reais:,}".replace(",", ".")
    return f"{sign}R$ {formatted},{centavos:02d}"


def bar(pct, width=20):
    filled = int(pct / 100 * width)
    return "█" * filled + "░" * (width - filled)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def parse_args():
    now = datetime.now()
    parser = argparse.ArgumentParser(
        description="Monthly breakdown of Agilize financeiro transactions by category.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python bin/financeiro_breakdown.py
  python bin/financeiro_breakdown.py --year 2024
  python bin/financeiro_breakdown.py --category BR.3.1
  python bin/financeiro_breakdown.py --category BR.11.1 --year 2025
  python bin/financeiro_breakdown.py --list-categories
        """,
    )
    parser.add_argument("--year", type=int, default=now.year,
                        help=f"Year to analyse (default: {now.year})")
    parser.add_argument("--category", metavar="CODE",
                        help="Filter by category code, e.g. BR.3.1. Omit to show all.")
    parser.add_argument("--list-categories", action="store_true",
                        help="List all categories found in the year and exit.")
    parser.add_argument("--account",
                        help="Bank account ID (overrides env AGILIZE_ACCOUNT_ID).")
    return parser.parse_args()


def main():
    args = parse_args()
    env = load_env()

    required = ["AGILIZE_USERNAME", "AGILIZE_PASSWORD", "AGILIZE_MFA_SECRET"]
    missing = [k for k in required if not env.get(k)]
    if missing:
        print(f"ERROR: missing env vars: {', '.join(missing)}", file=sys.stderr)
        return 1

    account_id = args.account or env.get("AGILIZE_ACCOUNT_ID", "8ea53e20-4fe5-cefb-5c43-e480aeefd4c7")

    print(f"Authenticating...")
    access_token = authenticate(env)
    hdrs = make_headers(access_token, env)
    print(f"Authenticated ✓\n")

    now = datetime.now()
    max_month = now.month if args.year == now.year else 12

    # Fetch all months
    monthly_txns: dict[int, list] = {}
    for m in range(1, max_month + 1):
        try:
            txns = fetch_month(hdrs, account_id, args.year, m)
            monthly_txns[m] = txns
            print(f"  {args.year}-{m:02d}: {len(txns)} transactions")
        except RuntimeError as exc:
            print(f"  {args.year}-{m:02d}: ERROR – {exc}", file=sys.stderr)
            monthly_txns[m] = []

    # --list-categories mode
    if args.list_categories:
        all_cats: dict[str, str] = {}
        for txns in monthly_txns.values():
            for txn in txns:
                for clf, name in classify_transaction(txn):
                    all_cats[clf] = name
        print(f"\n{'Code':<12} {'Category name'}")
        print("-" * 55)
        for clf, name in sorted(all_cats.items()):
            print(f"  {clf:<12} {name}")
        return 0

    # Build monthly totals
    # Structure: {month: {category_code: {name, count, total_cents, dc}}}
    monthly_data: dict[int, dict] = {m: {} for m in range(1, max_month + 1)}

    for m, txns in monthly_txns.items():
        for txn in txns:
            bank = txn.get("bank", {})
            amount = int(bank.get("amount", 0))
            dc = bank.get("debitCredit", "D")
            cats = classify_transaction(txn)
            for clf, name in cats:
                if args.category and clf != args.category:
                    continue
                if clf not in monthly_data[m]:
                    monthly_data[m][clf] = {"name": name, "count": 0, "total": 0.0}
                monthly_data[m][clf]["count"] += 1
                monthly_data[m][clf]["total"] += (amount if dc == "C" else -amount) / 100

    # Determine which categories to show
    all_codes = set()
    for m_data in monthly_data.values():
        all_codes.update(m_data.keys())

    if not all_codes:
        cat_hint = f" for category {args.category}" if args.category else ""
        print(f"\nNo transactions found{cat_hint} in {args.year}.")
        print("Run with --list-categories to see what's available.")
        return 0

    # --- Print ---
    for clf in sorted(all_codes):
        # Collect rows
        rows = []
        for m in range(1, max_month + 1):
            d = monthly_data[m].get(clf, {})
            rows.append({
                "month": m,
                "label": MONTHS[m - 1],
                "count": d.get("count", 0),
                "total": d.get("total", 0.0),
                "name": d.get("name", ""),
            })

        cat_name = next((r["name"] for r in rows if r["name"]), clf)
        grand_total = sum(r["total"] for r in rows)
        grand_count = sum(r["count"] for r in rows)
        grand_abs = sum(abs(r["total"]) for r in rows)

        print(f"\n{'='*70}")
        print(f"  [{clf}] {cat_name}")
        print(f"{'='*70}")
        print(f"  {'Month':<12} {'#':>4}  {'Amount (R$)':>18}  {'% of total':>10}  Bar")
        print(f"  {'-'*64}")

        for r in rows:
            if r["count"] == 0:
                continue
            pct = abs(r["total"]) / grand_abs * 100 if grand_abs else 0
            print(f"  {r['label']} {args.year}   {r['count']:>3}  "
                  f"{format_brl(r['total']):>18}  {pct:>9.1f}%  {bar(pct)}")

        print(f"  {'-'*64}")
        print(f"  {'TOTAL':<12} {grand_count:>4}  {format_brl(grand_total):>18}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
