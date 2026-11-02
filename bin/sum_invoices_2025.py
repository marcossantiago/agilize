#!/usr/bin/env python3
"""
List and sum all company invoices registered in 2025.
"""
import pyotp
import os
from decimal import Decimal
from pathlib import Path
from prettytable import PrettyTable

from agilize import Agilize, Client

ROOT_DIR = Path(__file__).resolve().parent
ENV_FILE = ROOT_DIR / '.env'

TARGET_YEAR = 2025


def load_env_file():
    """Load key=value pairs from .env into os.environ if missing."""
    if not ENV_FILE.exists():
        return

    with ENV_FILE.open('r', encoding='utf-8') as env_file:
        for raw_line in env_file:
            line = raw_line.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue

            key, value = line.split('=', 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")

            if key and key not in os.environ:
                os.environ[key] = value


def get_required_env(name):
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f'Missing required environment variable: {name}')
    return value


def generate_otp(secret):
    totp = pyotp.TOTP(secret.replace(' ', ''))
    return totp.now()


def get_agilize_client():
    load_env_file()
    username = get_required_env('AGILIZE_USERNAME')
    password = get_required_env('AGILIZE_PASSWORD')
    mfa_secret = get_required_env('AGILIZE_MFA_SECRET')

    otp_code = generate_otp(mfa_secret)
    print(f"Generated OTP code: {otp_code}")
    print("Connecting to Agilize...")

    client = Client(username=username, password=password, otp=otp_code)
    return Agilize(username=username, password=password, client=client)


def main():
    agilize = get_agilize_client()

    companies = agilize.companies()
    if not companies:
        raise RuntimeError("No companies found.")

    company = companies[0]
    print(f"\nCompany: {company.name}")
    print(f"\nFetching all invoices and filtering for {TARGET_YEAR}...")

    all_invoices = company.company_invoices(include_taxes=True)

    invoices_2025 = [
        inv for inv in all_invoices
        if inv.created_at.year == TARGET_YEAR
    ]

    if not invoices_2025:
        print(f"No invoices found for {TARGET_YEAR}.")
        return

    # Sort by date
    invoices_2025.sort(key=lambda inv: inv.created_at)

    # Build table
    table = PrettyTable()
    table.field_names = ["#", "Date", "Customer", "Number", "Balance (R$)", "Taxes (R$)"]
    table.align["Customer"] = "l"
    table.align["Balance (R$)"] = "r"
    table.align["Taxes (R$)"] = "r"

    total_balance = Decimal('0')
    total_taxes = Decimal('0')

    for i, inv in enumerate(invoices_2025, start=1):
        total_balance += inv.balance
        total_taxes += inv.valor_impostos
        table.add_row([
            i,
            inv.created_at.strftime('%Y-%m-%d'),
            inv.customer_name[:30],
            inv.number,
            f"{inv.balance:,.2f}",
            f"{inv.valor_impostos:,.2f}",
        ])

    print(table)

    print(f"\n{'='*60}")
    print(f"  Total invoices in {TARGET_YEAR}: {len(invoices_2025)}")
    print(f"  Total balance :  R$ {total_balance:>12,.2f}")
    print(f"  Total taxes   :  R$ {total_taxes:>12,.2f}")
    print(f"  Net (balance - taxes): R$ {(total_balance - total_taxes):>12,.2f}")
    print(f"{'='*60}")


if __name__ == "__main__":
    main()
