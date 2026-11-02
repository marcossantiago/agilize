#!/usr/bin/env python3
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
from uuid import uuid4


API_BASE = "https://api-financeiro.agilize.com.br/api"
WEB_ORIGIN = "https://financeiro.agilize.com.br"
AUTH_URL = "https://sso.agilize.com.br/auth/realms/AgilizeAPPs/protocol/openid-connect/token"
ENV_FILE = Path(__file__).resolve().parent / ".env"


def load_env_file():
    if not ENV_FILE.exists():
        return

    with ENV_FILE.open("r", encoding="utf-8") as env_file:
        for raw_line in env_file:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue

            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")

            if key and key not in os.environ:
                os.environ[key] = value


def parse_args():
    load_env_file()
    parser = argparse.ArgumentParser(
        description="List and fix Agilize bank reconciliation virtual suggestions."
    )
    parser.add_argument("period", nargs="?", help="Period to inspect, in YYYY-MM or MM/YYYY format")
    parser.add_argument(
        "--account",
        default=os.getenv("AGILIZE_ACCOUNT_ID", "8ea53e20-4fe5-cefb-5c43-e480aeefd4c7"),
        help="Bank account id. Defaults to AGILIZE_ACCOUNT_ID or the account from the captured request.",
    )
    parser.add_argument(
        "--tenant",
        default=os.getenv("AGILIZE_TENANT_ID", "9155c1c9-5413-2402-7681-e4279783dee1"),
        help="Tenant id. Defaults to AGILIZE_TENANT_ID or the tenant from the captured request.",
    )
    parser.add_argument(
        "--person",
        default=os.getenv("AGILIZE_PERSON_ID", "f30e2f13-0436-492a-9006-2f6420892840"),
        help="Person id. Defaults to AGILIZE_PERSON_ID or the person from the captured request.",
    )
    parser.add_argument(
        "--token",
        default=os.getenv("AGILIZE_TOKEN"),
        help="Bearer token. If omitted, the script logs in with AGILIZE_USERNAME/PASSWORD/MFA_SECRET.",
    )
    parser.add_argument(
        "--username",
        default=os.getenv("AGILIZE_USERNAME"),
        help="Agilize login username. Defaults to AGILIZE_USERNAME.",
    )
    parser.add_argument(
        "--password",
        default=os.getenv("AGILIZE_PASSWORD"),
        help="Agilize login password. Defaults to AGILIZE_PASSWORD.",
    )
    parser.add_argument(
        "--mfa-secret",
        default=os.getenv("AGILIZE_MFA_SECRET"),
        help="Agilize TOTP secret. Defaults to AGILIZE_MFA_SECRET.",
    )
    parser.add_argument(
        "--client-id",
        default=os.getenv("AGILIZE_CLIENT_ID", "agilize-legacy-client"),
        help="Keycloak client id. Defaults to AGILIZE_CLIENT_ID or agilize-legacy-client.",
    )
    parser.add_argument(
        "--from-category",
        default="BR.17.7",
        help="Only suggestions currently using this category are candidates.",
    )
    parser.add_argument(
        "--to-category",
        default="BR.3.1",
        help="Category to send in the fix request.",
    )
    parser.add_argument("--type", default="0", help="Bank reconciliation type query parameter.")
    parser.add_argument("--limit", type=int, default=50, help="Page size for listing requests.")
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Deprecated; fixing all matched transactions is now the default.",
    )
    parser.add_argument(
        "--confirm",
        action="store_true",
        help="Deprecated; the script now always asks one batch confirmation before fixing.",
    )
    parser.add_argument(
        "--accept",
        action="store_true",
        help="After fixing, accept the suggestions fixed successfully in this run.",
    )
    parser.add_argument(
        "--resolve-partner-pendencies",
        action="store_true",
        help="Resolve 'Informar socio' financial-period pendencies using the single available partner.",
    )
    parser.add_argument(
        "--yes-pendencies",
        action="store_true",
        help="Resolve partner pendencies without asking for confirmation.",
    )
    parser.add_argument(
        "--financial-period-id",
        default=os.getenv("AGILIZE_FINANCIAL_PERIOD_ID"),
        help="Financial period id used by --resolve-partner-pendencies. Defaults to AGILIZE_FINANCIAL_PERIOD_ID.",
    )
    parser.add_argument(
        "--resolve-pendencies-year",
        type=int,
        help="Resolve partner pendencies for all financial periods returned by /financialperiod?year=YYYY.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="List matches and confirmations, but do not send POST requests.",
    )
    args = parser.parse_args()
    if not args.period and not args.resolve_pendencies_year:
        parser.error("period is required unless --resolve-pendencies-year is used")
    return args


def parse_period(period):
    if "/" in period:
        month, year = period.split("/", 1)
    else:
        year, month = period.split("-", 1)

    year = int(year)
    month = int(month)
    if month < 1 or month > 12:
        raise ValueError("month must be between 1 and 12")

    start = f"{year:04d}-{month:02d}-01"
    end = f"{year:04d}-{month:02d}-{monthrange(year, month)[1]:02d}"
    return start, end


def generate_otp(secret):
    clean_secret = secret.replace(" ", "").upper()
    padded_secret = clean_secret + "=" * ((8 - len(clean_secret) % 8) % 8)
    key = base64.b32decode(padded_secret)
    counter = int(time.time() // 30).to_bytes(8, "big")
    digest = hmac.new(key, counter, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code = int.from_bytes(digest[offset : offset + 4], "big") & 0x7FFFFFFF
    return f"{code % 1_000_000:06d}"


def authenticate(args):
    if args.token:
        return args.token

    missing = [
        name
        for name, value in (
            ("AGILIZE_USERNAME", args.username),
            ("AGILIZE_PASSWORD", args.password),
            ("AGILIZE_MFA_SECRET", args.mfa_secret),
        )
        if not value
    ]
    if missing:
        raise RuntimeError(f"Missing authentication settings: {', '.join(missing)}")

    payload = urlencode(
        {
            "username": args.username,
            "password": args.password,
            "client_id": args.client_id,
            "grant_type": "password",
            "totp": generate_otp(args.mfa_secret),
        }
    ).encode("utf-8")
    request = Request(
        AUTH_URL,
        data=payload,
        method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )

    try:
        with urlopen(request, timeout=30) as response:
            token = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Authentication failed with HTTP {exc.code}: {body}") from exc
    except URLError as exc:
        raise RuntimeError(f"Authentication network error: {exc}") from exc

    if "access_token" not in token:
        error = token.get("error_description", token.get("error", "unknown error"))
        raise RuntimeError(f"Authentication failed: {error}")

    return token["access_token"]


def headers(args, content_type=None):
    request_headers = {
        "User-Agent": "Mozilla/5.0 reconciliation-fix-script",
        "Accept": "application/json",
        "Referer": f"{WEB_ORIGIN}/",
        "Origin": WEB_ORIGIN,
        "X-Tenant-Id": args.tenant,
        "X-Person-Id": args.person,
        "Authorization": f"Bearer {args.access_token}",
    }
    if content_type:
        request_headers["Content-Type"] = content_type
    return request_headers


def request_json(method, url, args, data=None, content_type=None):
    request = Request(url, data=data, method=method, headers=headers(args, content_type))
    try:
        with urlopen(request, timeout=30) as response:
            body = response.read().decode("utf-8")
            return json.loads(body) if body else None
    except HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code} calling {url}: {body}") from exc
    except URLError as exc:
        raise RuntimeError(f"Network error calling {url}: {exc}") from exc


def get_json(path, args, query=None):
    url = f"{API_BASE}{path}"
    if query:
        url = f"{url}?{urlencode(query)}"
    return request_json("GET", url, args)


def put_json(path, args, payload):
    body = json.dumps(payload).encode("utf-8")
    return request_json("PUT", f"{API_BASE}{path}", args, body, "application/json")


def list_page(args, start_date, end_date, page):
    query = urlencode(
        {
            "page": page,
            "type": args.type,
            "limit": args.limit,
            "account": args.account,
            "startDate": start_date,
            "endDate": end_date,
        }
    )
    return request_json("GET", f"{API_BASE}/account/bank-reconciliation?{query}", args)


def list_transactions(args, start_date, end_date):
    page = 1
    transactions = []
    total = None

    while True:
        response = list_page(args, start_date, end_date, page)
        data = response.get("data", {})
        total = data.get("total", total)

        items = data.get("items", {})
        if isinstance(items, dict):
            for monthly_items in items.values():
                transactions.extend(monthly_items)
        elif isinstance(items, list):
            transactions.extend(items)

        if total is None or len(transactions) >= total or not items:
            break

        page += 1

    return transactions, total if total is not None else len(transactions)


def money_from_cents(value):
    sign = "-" if value < 0 else ""
    value = abs(value)
    reais = f"{value // 100:,}".replace(",", ".")
    return f"{sign}R$ {reais},{value % 100:02d}"


def iso_to_post_date(value):
    normalized = value.replace("Z", "+00:00")
    dt = datetime.fromisoformat(normalized)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def flatten_candidates(transactions, from_category):
    candidates = []
    for transaction in transactions:
        bank = transaction.get("bank", {})
        for suggestion in transaction.get("suggestions", []):
            category = suggestion.get("category") or {}
            if category.get("classification") == from_category:
                candidates.append({"transaction": transaction, "bank": bank, "suggestion": suggestion})
    return candidates


def flatten_accept_candidates(transactions, to_category):
    candidates = []
    for transaction in transactions:
        if is_accepted(transaction):
            continue

        bank = transaction.get("bank", {})
        for suggestion in transaction.get("suggestions", []):
            if is_correct(suggestion, to_category):
                candidates.append({"transaction": transaction, "bank": bank, "suggestion": suggestion})
    return candidates


def suggestion_category(suggestion):
    if not suggestion:
        return "no suggestion"

    category = suggestion.get("category") or {}
    return f"{category.get('classification', '-')} {category.get('name', '')}".strip()


def is_correct(suggestion, to_category):
    category = (suggestion or {}).get("category") or {}
    return category.get("classification") == to_category


def is_accepted(transaction):
    return transaction.get("status") == 1


def short_description(value, limit=78):
    value = (value or "").replace("\n", " ")
    return value if len(value) <= limit else f"{value[:limit - 3]}..."


def transaction_row(index, transaction, suggestion=None):
    bank = transaction.get("bank", {})
    correct = "✅" if is_correct(suggestion, transaction_row.to_category) else "❌"
    accepted = "✅" if is_accepted(transaction) else "❌"
    return (
        f"{index:>3}  "
        f"{correct:^7}  "
        f"{accepted:^8}  "
        f"{bank.get('date', '-')[:10]:<10}  "
        f"{bank.get('debitCredit', '-'):<4}  "
        f"{money_from_cents(int(bank.get('amount', 0))):>13}  "
        f"{suggestion_category(suggestion):<32}  "
        f"{short_description(bank.get('description', ''))}"
    )


def print_transactions(title, rows, to_category):
    transaction_row.to_category = to_category
    print(f"\n{title}")
    print(" #   Correct  Accepted  Date        Type         Amount  Category                          Description")
    print("---  -------  --------  ----------  ----  -------------  --------------------------------  -----------")
    for index, row in enumerate(rows, 1):
        print(transaction_row(index, row["transaction"], row.get("suggestion")))


def print_partner_pendencies(pendencies):
    print("\nPartner Pendencies")
    print(" #   Date        Type         Amount  Pendency        Description")
    print("---  ----------  ----  -------------  --------------  -----------")
    for index, pendency in enumerate(pendencies, 1):
        print(
            f"{index:>3}  "
            f"{pendency.get('date', '-')[:10]:<10}  "
            f"{pendency.get('debitCredit', '-'):<4}  "
            f"{money_from_cents(int(pendency.get('value', 0))):>13}  "
            f"{pendency.get('pendencyName', '-'):<14}  "
            f"{short_description(pendency.get('description', ''))}"
        )


def transaction_rows(transactions):
    rows = []
    for transaction in transactions:
        suggestions = transaction.get("suggestions") or [None]
        for suggestion in suggestions:
            rows.append({"transaction": transaction, "suggestion": suggestion})
    return rows


def print_transaction(index, bank, suggestion=None):
    category = "no suggestion"
    if suggestion:
        suggestion_category = suggestion.get("category") or {}
        category = f"{suggestion_category.get('classification', '-')} {suggestion_category.get('name', '')}".strip()

    print(
        f"[{index}] {bank.get('date', '-')[:10]} "
        f"{bank.get('debitCredit', '-')} "
        f"{money_from_cents(int(bank.get('amount', 0)))} | "
        f"{category}\n    {bank.get('description', '')}"
    )


def build_multipart(fields):
    boundary = f"----pythonformboundary{uuid4().hex}"
    chunks = []
    for name, value in fields.items():
        chunks.append(f"--{boundary}\r\n".encode())
        chunks.append(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode())
        chunks.append(str(value).encode("utf-8"))
        chunks.append(b"\r\n")
    chunks.append(f"--{boundary}--\r\n".encode())
    return boundary, b"".join(chunks)


def fix_suggestion(args, bank, suggestion):
    fields = {
        "amount": suggestion.get("amount", bank.get("amount")),
        "description": suggestion.get("description", bank.get("description", "")),
        "date": iso_to_post_date(suggestion.get("date", bank.get("date"))),
        "category": args.to_category,
        "suggestionId": suggestion["id"],
        "evidence": "",
        "_method": "PUT",
    }
    boundary, body = build_multipart(fields)
    url = f"{API_BASE}/account/bank-reconciliation/{suggestion['id']}/updateVirtual"
    return request_json("POST", url, args, body, f"multipart/form-data; boundary={boundary}")


def accept_suggestions(args, suggestion_ids):
    body = json.dumps({"suggestionIds": suggestion_ids}).encode("utf-8")
    url = f"{API_BASE}/account/bank-reconciliation/accept"
    return request_json("POST", url, args, body, "application/json")


def list_partners(args):
    response = get_json("/people/list", args, {"context": 3})
    return [item["person"] for item in response.get("data", {}).get("items", [])]


def list_pendencies(args, financial_period_id):
    response = get_json(f"/financialperiod/{financial_period_id}/pendencies", args)
    return response.get("data", [])


def list_financial_periods(args, year):
    response = get_json("/financialperiod", args, {"year": year})
    data = response.get("data", [])
    if isinstance(data, dict):
        if "items" in data:
            return data["items"]
        return list(data.values())
    return data


def resolve_partner_pendency(args, partner_id, pendency_id):
    return put_json(
        "/financialperiod/resolvePendency",
        args,
        {"partnerId": partner_id, "pendencyId": pendency_id, "slugname": "partner"},
    )


def unique_values(values):
    seen = set()
    unique = []
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        unique.append(value)
    return unique


def confirm(prompt):
    try:
        return input(f"{prompt} [y/N] ").strip().lower() in {"y", "yes", "s", "sim"}
    except EOFError:
        return False


def resolve_partner_pendencies(args, financial_period_id=None, label=None, partner=None):
    financial_period_id = financial_period_id or args.financial_period_id
    if not financial_period_id:
        print("\nMissing --financial-period-id/AGILIZE_FINANCIAL_PERIOD_ID; skipping partner pendencies.", file=sys.stderr)
        return 0, 0

    if label:
        print(f"\nFinancial period: {label} ({financial_period_id})")

    if partner is None:
        partner = get_single_partner(args)
        if partner is None:
            return 0, 1

    try:
        pendencies = list_partner_pendencies(args, financial_period_id)
    except RuntimeError as exc:
        print(f"\nFailed to list partner pendencies: {exc}", file=sys.stderr)
        return 0, 1
    if not pendencies:
        print("\nPartner pendencies: 0")
        return 0, 0

    print_partner_pendencies(pendencies)
    if args.dry_run:
        print(f"\ndry-run: partner pendency PUT not sent for {len(pendencies)} pendency(ies)")
        return 0, 0

    partner_label = f"{partner.get('name', partner['id'])} ({partner['id']})"
    if not args.yes_pendencies and not confirm(f"Resolve {len(pendencies)} partner pendency(ies) with {partner_label}?"):
        print("\npartner pendencies skipped")
        return 0, 0

    resolved = 0
    failed = 0
    remaining = pendencies
    while remaining:
        pendency = remaining[0]
        try:
            response = resolve_partner_pendency(args, partner["id"], pendency["id"])
            print(f"    [{resolved + 1}] resolved: {response.get('message', 'ok') if isinstance(response, dict) else 'ok'}")
            resolved += 1
            try:
                remaining = list_partner_pendencies(args, financial_period_id)
            except RuntimeError as exc:
                print(f"    refresh failed after resolve: {exc}", file=sys.stderr)
                break
        except RuntimeError as exc:
            print(f"    [{resolved + failed + 1}] resolve failed: {exc}", file=sys.stderr)
            failed += 1
            remaining = remaining[1:]

    return resolved, failed


def get_single_partner(args):
    try:
        partners = list_partners(args)
    except RuntimeError as exc:
        print(f"\nFailed to list partners: {exc}", file=sys.stderr)
        return None

    if len(partners) != 1:
        print(f"\nExpected exactly one partner, found {len(partners)}; skipping partner pendencies.", file=sys.stderr)
        return None

    return partners[0]


def list_partner_pendencies(args, financial_period_id):
    return [
        pendency
        for pendency in list_pendencies(args, financial_period_id)
        if pendency.get("slugname") == "partner"
    ]


def period_id(period):
    return period.get("id") or period.get("financialPeriodId") or period.get("__identity")


def period_label(period):
    return (
        period.get("name")
        or period.get("competence")
        or period.get("period")
        or period.get("month")
        or period.get("reference")
        or "unknown"
    )


def resolve_partner_pendencies_for_year(args, year):
    periods = list_financial_periods(args, year)
    partner = get_single_partner(args)
    if partner is None:
        return 0, 1

    resolved = 0
    failed = 0
    print(f"\nFinancial periods for {year}: {len(periods)}")
    for period in periods:
        financial_period_id = period_id(period)
        if not financial_period_id:
            continue
        try:
            period_resolved, period_failed = resolve_partner_pendencies(
                args,
                financial_period_id=financial_period_id,
                label=period_label(period),
                partner=partner,
            )
        except RuntimeError as exc:
            print(f"\nFinancial period failed: {financial_period_id}: {exc}", file=sys.stderr)
            period_resolved = 0
            period_failed = 1
        resolved += period_resolved
        failed += period_failed
    return resolved, failed


def main():
    args = parse_args()
    try:
        args.access_token = authenticate(args)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    if args.resolve_pendencies_year and not args.period:
        partner_resolved, partner_failed = resolve_partner_pendencies_for_year(args, args.resolve_pendencies_year)
        print(f"\nSummary: partner_resolved={partner_resolved}, partner_failed={partner_failed}")
        return 1 if partner_failed else 0

    try:
        start_date, end_date = parse_period(args.period)
    except ValueError as exc:
        print(f"Invalid period: {exc}", file=sys.stderr)
        return 2

    transactions, total = list_transactions(args, start_date, end_date)
    print(f"\nAll transactions for {start_date} through {end_date}: {len(transactions)} loaded, API total={total}")
    print_transactions("All Transactions", transaction_rows(transactions), args.to_category)

    candidates = flatten_candidates(transactions, args.from_category)
    accept_candidates = flatten_accept_candidates(transactions, args.to_category)
    print(f"\nMatched suggestions with category {args.from_category}: {len(candidates)}")
    fixed = 0
    skipped = 0
    failed = 0
    fixed_suggestion_ids = []

    if candidates:
        candidate_rows = [
            {"transaction": candidate["transaction"], "suggestion": candidate["suggestion"]}
            for candidate in candidates
        ]
        print(f"Target category: {args.to_category}")
        print_transactions("Entries To Fix", candidate_rows, args.to_category)

        if not args.dry_run and not confirm(f"Fix {len(candidates)} matched transaction(s)?"):
            skipped = len(candidates)
        else:
            for index, candidate in enumerate(candidates, 1):
                bank = candidate["bank"]
                suggestion = candidate["suggestion"]

                if args.dry_run:
                    print(f"    [{index}] dry-run: fix POST not sent")
                    skipped += 1
                    continue

                try:
                    response = fix_suggestion(args, bank, suggestion)
                    print(f"    [{index}] fixed: {response.get('message', 'ok') if isinstance(response, dict) else 'ok'}")
                    fixed += 1
                    fixed_suggestion_ids.append(suggestion["id"])
                except RuntimeError as exc:
                    print(f"    failed: {exc}", file=sys.stderr)
                    failed += 1

    accepted = 0
    accept_failed = 0
    accept_suggestion_ids = unique_values(
        [candidate["suggestion"]["id"] for candidate in accept_candidates]
        + fixed_suggestion_ids
    )
    if args.accept and accept_suggestion_ids:
        accept_rows = [
            {"transaction": candidate["transaction"], "suggestion": candidate["suggestion"]}
            for candidate in accept_candidates
        ]
        if accept_rows:
            print_transactions("Entries To Accept", accept_rows, args.to_category)

        if args.dry_run:
            print(f"\ndry-run: accept POST not sent for {len(accept_suggestion_ids)} suggestion(s)")
        elif not confirm(f"Accept {len(accept_suggestion_ids)} correct transaction(s)?"):
            print("\naccept skipped")
        else:
            try:
                response = accept_suggestions(args, accept_suggestion_ids)
                print(f"\naccepted: {response.get('message', 'ok') if isinstance(response, dict) else 'ok'}")
                accepted = len(accept_suggestion_ids)
            except RuntimeError as exc:
                print(f"\naccept failed: {exc}", file=sys.stderr)
                accept_failed = len(accept_suggestion_ids)

    partner_resolved = 0
    partner_failed = 0
    if args.resolve_pendencies_year:
        partner_resolved, partner_failed = resolve_partner_pendencies_for_year(args, args.resolve_pendencies_year)
    elif args.resolve_partner_pendencies:
        partner_resolved, partner_failed = resolve_partner_pendencies(args)

    print(
        f"\nSummary: fixed={fixed}, skipped={skipped}, failed={failed}, "
        f"accepted={accepted}, accept_failed={accept_failed}, "
        f"partner_resolved={partner_resolved}, partner_failed={partner_failed}"
    )
    return 1 if failed or accept_failed or partner_failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
