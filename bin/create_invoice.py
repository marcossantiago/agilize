#!/usr/bin/env python3
"""
CLI tool for managing Agilize Company Invoices
"""
import pyotp
import click
import os
from agilize import Agilize, Client, CompanyInvoiceCreate
from decimal import Decimal
from datetime import datetime, timedelta, timezone
from prettytable import PrettyTable
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[0]
print(f"ROOT_DIR: {ROOT_DIR}, PATH: {Path(__file__).resolve().parents[0]}")
ENV_FILE = ROOT_DIR / '.env'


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
        raise click.ClickException(f'Missing required environment variable: {name}')
    return value


def get_settings():
    load_env_file()
    return {
        'username': get_required_env('AGILIZE_USERNAME'),
        'password': get_required_env('AGILIZE_PASSWORD'),
        'mfa_secret': get_required_env('AGILIZE_MFA_SECRET'),
        'invoice_description': get_required_env('AGILIZE_INVOICE_DESCRIPTION'),
        'economic_activity_id': get_required_env('AGILIZE_ECONOMIC_ACTIVITY_ID'),
        'service_item_list_id': get_required_env('AGILIZE_SERVICE_ITEM_LIST_ID'),
    }


def generate_otp(secret):
    """Generate a TOTP code from a secret key"""
    clean_secret = secret.replace(' ', '')
    totp = pyotp.TOTP(clean_secret)
    return totp.now()


def get_agilize_client():
    """Connect to Agilize using provided credentials and MFA secret"""
    settings = get_settings()
    otp_code = generate_otp(settings['mfa_secret'])
    click.echo(f"Generated OTP code: {otp_code}")

    click.echo("Connecting to Agilize...")

    # Create client with OTP
    client = Client(
        username=settings['username'],
        password=settings['password'],
        otp=otp_code
    )

    # Create Agilize client
    return Agilize(username=settings['username'], password=settings['password'], client=client)


def get_first_company(agilize):
    """Fetch the first company from Agilize"""
    companies = agilize.companies()

    if not companies:
        raise click.ClickException("No companies found.")

    # Use the first company
    return companies[0]


def display_invoices(invoices):
    """Display company invoice information in a formatted table"""
    if not invoices:
        click.echo("No company invoices found.")
        return

    # Create a PrettyTable object
    table = PrettyTable()
    table.field_names = ["Customer", "Number", "Balance", "Tax Amount", "Date"]

    for invoice in invoices:
        table.add_row([
            invoice.customer_name[:18],
            invoice.number,
            f"R$ {invoice.balance:.2f}",
            f"R$ {invoice.valor_impostos:.2f}",
            invoice.created_at.strftime('%Y-%m-%d')
        ])

    click.echo(f"\nFound {len(invoices)} company invoices:")
    click.echo(table)

    # Print some additional details for the first invoice
    if invoices:
        invoice = invoices[0]
        click.echo("\nDetails for first invoice:")
        click.echo(f"ID: {invoice.id}")
        click.echo(f"Created At: {invoice.created_at}")
        click.echo(f"Description: {invoice.description}")
        click.echo(f"Formatted Number: {invoice.formatted_number}")
        click.echo(f"Tax Amount: {invoice.valor_impostos}")
        click.echo(f"Year: {invoice.year}")


@click.group()
def cli():
    """Agilize Company Invoice Management CLI"""
    pass


@cli.command()
def list():
    """List all company invoices"""
    try:
        agilize = get_agilize_client()
        company = get_first_company(agilize)
        click.echo(f"\nCompany: {company.name}")

        click.echo("\nFetching company invoices...")
        invoices = company.company_invoices(include_taxes=False)
        display_invoices(invoices)

    except Exception as e:
        raise click.ClickException(str(e))


@cli.command()
@click.option('--number', required=True, help='Invoice number')
@click.option('--customer', required=True, help='Customer name')
@click.option('--cost', required=True, type=Decimal, help='Item cost')
@click.option('--invoice-pdf', required=True, type=click.Path(exists=True), help='Path to invoice PDF file')
def create(number, customer, cost, invoice_pdf):
    """Create a new company invoice"""
    try:
        agilize = get_agilize_client()
        company = get_first_company(agilize)
        click.echo(f"\nCompany: {company.name}")

        # Read PDF file
        pdf_path = Path(invoice_pdf)
        with open(pdf_path, 'rb') as f:
            pdf_content = f.read()

        # Get current date with timezone info for both date and payment_terms
        current_date = datetime.now(timezone(timedelta(hours=1)))

        # Create invoice data using CompanyInvoiceCreate
        settings = get_settings()
        invoice_data = CompanyInvoiceCreate(
            economic_activity_id=settings['economic_activity_id'],
            date=current_date,
            payment_terms=current_date,
            number=number,
            description=settings['invoice_description'],
            customer_name=customer,
            service_item_list_id=settings['service_item_list_id'],
            item_cost=cost,
            item_description=settings['invoice_description'],
            invoice_filename=pdf_path.name,
            invoice_content=pdf_content
        )

        # Create the invoice
        result = company.create_company_invoice(invoice_data, invoice_data.invoice_file)

        click.echo("\nInvoice created successfully!")
        click.echo(f"Invoice ID: {result.id}")
        click.echo(f"Number: {result.formatted_number}")
        click.echo(f"Customer: {result.customer_name}")
        click.echo(f"Description: {result.description}")
        click.echo(f"Balance: R$ {result.balance:.2f}")
        if hasattr(result, 'valor_impostos') and result.valor_impostos:
            click.echo(f"Tax Amount: R$ {result.valor_impostos:.2f}")

    except Exception as e:
        raise click.ClickException(str(e))


if __name__ == "__main__":
    cli()