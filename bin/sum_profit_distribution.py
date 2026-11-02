#!/usr/bin/env python3
"""
Fetch and sum all profit distribution (distribuição de lucros) transactions
from Agilize financeiro, across all months of a given year.

Usage:
    python bin/sum_profit_distribution.py [--year 2025] [--all]
"""
import argparse
import base64
import hashlib
import hmac
import json
import os
import sys
import time
from calendar import monthrange
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

API_BASE = "https://api-financeiro.agilize.com.br/api"
WEB_ORIGIN = "https://financeiro.agilize.com.br"
AUTH_URL = "https://sso.agilize.com.br/auth/realms/AgilizeAPPs/protocol/openid-connect/token"
ENV_FILE = Path(__file__).resolve().parent.parent / "bin" / ".env"
# Also try the conciliacao subfolder .env
ENV_FILE_CONCILIACAO = Path(__file__).resolve().parent / "conciliacao_agilize" / ".env"

# Keywords to match profit distribution transactions (case-insensitive)
PROFIT_KEYWORDS = ["lucro", "distribuiç", "distribuicao", "distribution"]

# Category classifications known to represent profit distribution
PROFIT_CATEGORIES = {"BR.3.1"}


def load_env_file():
    for env_path in [ENV_FILE_CONCILIACAO, ENV_FILE]:
        if not env_path.exists():
            continue
        with env_path.open("r", encoding="utf-8") as f:
            for raw_line in f:
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key = key.strip()
                value = value.strip().strip('"').strip("'")
                if key and key not in os.environ:
                    os.environ[key] = value
        print(f"Loaded env from: {env_path}")
        break


def generate_otp(secret):
    clean_secret = secret.replace(" ", "").upper()
    padded = clean_secret + "=" * ((8 - len(clean_secret) % 8) % 8)
    key = base64.b32decode(padded)
    counter = int(time.time() // 30).to_bytes(8, "big")
    digest = hmac.new(key, counter, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code = int.from_bytes(digest[offset: offset + 4], "big") & 0x7FFFFFFF
    return f"{code % 1_000_000:06d}"


def authenticate(username, password, mfa_secret, client_id="agilize-legacy-client"):
    otp = generate_otp(mfa_secret)
    print(f"Generated OTP: {otp}")
    payload = urlencode({
        "username": username,
        "password": password,
        "client_id": client_id,
        "grant_type": "password",
        "totp": otp,
    }).encode("utf-8")
    req = Request(AUTH_URL, data=payload, method="POST",
                  headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urlopen(req, timeout=30) as resp:
            token = json.loads(resp.read().decode("utf-8"))
    except HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Auth failed HTTP {exc.code}: {body}") from exc
    if "access_token" not in token:
        raise RuntimeError(f"Auth failed: {token.get('error_description', token)}")
    return token["access_token"]


def make_headers(access_token, tenant_id, person_id):
    return {
        "User-Agent": "Mozilla/5.0 profit-distribution-script",
        "Accept": "application/json",
        "Referer": f"{WEB_ORIGIN}/",
        "Origin": WEB_ORIGIN,
        "X-Tenant-Id": tenant_id,
        "X-Person-Id": person_id,
        "Authorization": f"Bearer {access_token}",
    }


def get_json(url, headers_dict):
    req = Request(url, method="GET", headers=headers_dict)
    try:
        with urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code} {url}: {body}") from exc
    except URLError as exc:
        raise RuntimeError(f"Network error {url}: {exc}") from exc


def list_transactions_for_month(headers_dict, account_id, year, month, limit=200):
    last_day = monthrange(year, month)[1]
    start = f"{year:04d}-{month:02d}-01"
    end = f"{year:04d}-{month:02d}-{last_day:02d}"

    page = 1
    all_items = []
    total = None

    while True:
        query = urlencode({
            "page": page,
            "type": "1",  # type=1 returns accepted/reconciled transactions
            "limit": limit,
            "account": account_id,
            "startDate": start,
            "endDate": end,
        })
        url = f"{API_BASE}/account/bank-reconciliation?{query}"
        resp = get_json(url, headers_dict)
        data = resp.get("data", {})
        total = data.get("total", total)

        items = data.get("items", {})
        if isinstance(items, dict):
            for monthly_items in items.values():
                all_items.extend(monthly_items)
        elif isinstance(items, list):
            all_items.extend(items)

        if total is None or len(all_items) >= total or not items:
            break
        page += 1

    return all_items


def is_profit_distribution(transaction):
    """Return True if the transaction looks like a profit distribution."""
    bank = transaction.get("bank", {})
    description = (bank.get("description") or "").lower()

    # Match by description keyword
    for kw in PROFIT_KEYWORDS:
        if kw in description:
            return True, "description"

    # Match by suggestion category
    for suggestion in transaction.get("suggestions") or []:
        cat = (suggestion.get("category") or {})
        classification = cat.get("classification", "")
        name = (cat.get("name") or "").lower()

        if classification in PROFIT_CATEGORIES:
            return True, f"category:{classification}"
        for kw in PROFIT_KEYWORDS:
            if kw in name:
                return True, f"category-name:{name}"

    return False, None


def cents_to_decimal(cents_value):
    """Convert integer cents to a float amount."""
    return int(cents_value) / 100.0


def format_brl(amount):
    """Format as BRL currency string."""
    sign = "-" if amount < 0 else ""
    abs_val = abs(amount)
    reais = int(abs_val)
    centavos = round((abs_val - reais) * 100)
    formatted = f"{reais:,}".replace(",", ".")
    return f"{sign}R$ {formatted},{centavos:02d}"


def main():
    load_env_file()

    parser = argparse.ArgumentParser(description="Sum profit distribution transactions from Agilize financeiro.")
    parser.add_argument("--year", type=int, default=2025, help="Year to analyse (default: 2025)")
    parser.add_argument("--all", dest="all_months", action="store_true",
                        help="Include months up to December, even future ones")
    parser.add_argument("--dump", action="store_true",
                        help="Also dump ALL transactions with their categories (for exploration)")
    args = parser.parse_args()

    username = os.getenv("AGILIZE_USERNAME") or ""
    password = os.getenv("AGILIZE_PASSWORD") or ""
    mfa_secret = os.getenv("AGILIZE_MFA_SECRET") or ""
    account_id = os.getenv("AGILIZE_ACCOUNT_ID", "8ea53e20-4fe5-cefb-5c43-e480aeefd4c7")
    tenant_id = os.getenv("AGILIZE_TENANT_ID", "9155c1c9-5413-2402-7681-e4279783dee1")
    person_id = os.getenv("AGILIZE_PERSON_ID", "f30e2f13-0436-492a-9006-2f6420892840")

    if not all([username, password, mfa_secret]):
        print("ERROR: Missing AGILIZE_USERNAME / AGILIZE_PASSWORD / AGILIZE_MFA_SECRET", file=sys.stderr)
        return 1

    print("Authenticating...")
    access_token = authenticate(username, password, mfa_secret)
    print("Authenticated ✓\n")

    hdrs = make_headers(access_token, tenant_id, person_id)

    now = datetime.now()
    max_month = 12 if args.all_months or args.year < now.year else now.month

    profit_transactions = []
    all_transactions_dump = []

    print(f"Fetching transactions for {args.year} (months 1–{max_month})...\n")

    for month in range(1, max_month + 1):
        label = f"{args.year}-{month:02d}"
        try:
            txns = list_transactions_for_month(hdrs, account_id, args.year, month)
            print(f"  {label}: {len(txns)} transactions fetched")
        except RuntimeError as exc:
            print(f"  {label}: ERROR – {exc}", file=sys.stderr)
            continue

        for txn in txns:
            if args.dump:
                all_transactions_dump.append((label, txn))

            matched, reason = is_profit_distribution(txn)
            if matched:
                profit_transactions.append((label, txn, reason))

    print()

    if args.dump:
        print("=" * 80)
        print("ALL TRANSACTIONS (for exploration)")
        print("=" * 80)
        for label, txn in all_transactions_dump:
            bank = txn.get("bank", {})
            desc = (bank.get("description") or "").replace("\n", " ")[:70]
            amount = cents_to_decimal(bank.get("amount", 0))
            dc = bank.get("debitCredit", "?")
            cats = []
            for s in txn.get("suggestions") or []:
                cat = s.get("category") or {}
                cats.append(f"{cat.get('classification','-')} {cat.get('name','')}".strip())
            cat_str = " | ".join(cats) if cats else "no suggestion"
            print(f"  [{label}] {dc:4s} {format_brl(amount):>18}  {cat_str:<40}  {desc}")
        print()

    print("=" * 80)
    print(f"PROFIT DISTRIBUTION TRANSACTIONS ({args.year})")
    print("=" * 80)

    if not profit_transactions:
        print("No profit distribution transactions found.")
        print("\nTip: run with --dump to see all transactions and categories.")
        return 0

    # Print header
    print(f"{'Month':<10} {'Type':<5} {'Amount':>18}  {'Category/Reason':<40}  Description")
    print("-" * 110)

    total_credit = 0.0
    total_debit = 0.0

    for label, txn, reason in profit_transactions:
        bank = txn.get("bank", {})
        amount = cents_to_decimal(bank.get("amount", 0))
        dc = bank.get("debitCredit", "?")
        desc = (bank.get("description") or "").replace("\n", " ")[:55]
        date = (bank.get("date") or label)[:10]

        cats = []
        for s in txn.get("suggestions") or []:
            cat = s.get("category") or {}
            cats.append(f"{cat.get('classification','-')} {cat.get('name','')}".strip())
        cat_str = " | ".join(cats)[:38] if cats else f"matched: {reason}"

        print(f"  {date:<10} {dc:<5} {format_brl(amount):>18}  {cat_str:<40}  {desc}")

        if dc == "C":
            total_credit += amount
        else:
            total_debit += abs(amount)

    print("-" * 110)
    print(f"\n  Total transactions  : {len(profit_transactions)}")
    if total_credit:
        print(f"  Total CREDIT (C)    : {format_brl(total_credit)}")
    if total_debit:
        print(f"  Total DEBIT  (D)    : {format_brl(total_debit)}")
    net = total_credit - total_debit
    print(f"  NET                 : {format_brl(net)}")
    print("=" * 80)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
