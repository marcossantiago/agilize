from datetime import datetime
from decimal import Decimal

import pytest

from agilize.agilize import CompanyInvoice, DATETIME_FORMAT


@pytest.fixture
def company_invoice_data():
    return {
        "__identity": "e456730c-1893-f17b-be34-60279fe8b8ba",
        "amountPaid": 0,
        "balance": 30481.4,
        "customerName": "RocketGenius",
        "createdAt": "2025-01-02T15:24:37-0300",
        "description": "Manutenção de páginas eletronicas",
        "dueDays": 57,
        "formattedNumber": "INV-1243/2025",
        "number": "INV-1243",
        "year": "25",
        "__meta": {
            "valorImpostos": 1780.84
        }
    }


def test_from_data(company_invoice_data):
    invoice = CompanyInvoice.from_data(company_invoice_data)
    
    assert invoice.id == company_invoice_data['__identity']
    assert invoice.customer_name == company_invoice_data['customerName']
    assert invoice.balance == Decimal(str(company_invoice_data['balance']))
    assert invoice.created_at == datetime.strptime(company_invoice_data['createdAt'], DATETIME_FORMAT)
    assert invoice.description == company_invoice_data['description']
    assert invoice.due_days == company_invoice_data['dueDays']
    assert invoice.formatted_number == company_invoice_data['formattedNumber']
    assert invoice.number == company_invoice_data['number']
    assert invoice.valor_impostos == Decimal(str(company_invoice_data['__meta']['valorImpostos']))
    assert invoice.year == company_invoice_data['year']


def test_from_data_with_missing_meta():
    # Test that the class handles missing __meta field
    data = {
        "__identity": "abc123",
        "customerName": "Test Customer",
        "balance": 1000.0,
        "createdAt": "2023-01-15T10:30:00-0300",
        "description": "Test Description",
        "dueDays": 30,
        "formattedNumber": "INV-123/2023",
        "number": "INV-123",
        "year": "23",
        # No __meta field
    }
    
    invoice = CompanyInvoice.from_data(data)
    
    assert invoice.id == "abc123"
    assert invoice.customer_name == "Test Customer"
    assert invoice.valor_impostos == Decimal('0')


def test_from_data_with_direct_valor_impostos():
    # Test that the class handles valorImpostos at the root level
    data = {
        "__identity": "abc123",
        "customerName": "Test Customer",
        "balance": 1000.0,
        "createdAt": "2023-01-15T10:30:00-0300",
        "description": "Test Description",
        "dueDays": 30,
        "formattedNumber": "INV-123/2023",
        "number": "INV-123",
        "year": "23",
        "valorImpostos": 100.50  # Direct field
    }
    
    invoice = CompanyInvoice.from_data(data)
    
    assert invoice.id == "abc123"
    assert invoice.valor_impostos == Decimal('100.50')


def test_from_data_with_tax_amount():
    # Test that the class handles taxAmount field
    data = {
        "__identity": "abc123",
        "customerName": "Test Customer",
        "balance": 1000.0,
        "createdAt": "2023-01-15T10:30:00-0300",
        "description": "Test Description",
        "dueDays": 30,
        "formattedNumber": "INV-123/2023",
        "number": "INV-123",
        "year": "23",
        "taxAmount": 200.75  # Tax amount field
    }
    
    invoice = CompanyInvoice.from_data(data)
    
    assert invoice.id == "abc123"
    assert invoice.valor_impostos == Decimal('200.75')