from decimal import Decimal

import pytest

from agilize.agilize import CompanyInvoiceCreate, CompanyInvoiceItem


def test_company_invoice_item():
    """Test CompanyInvoiceItem initialization and to_dict method"""
    item = CompanyInvoiceItem(
        cost=Decimal('100.50'),
        description='Test Item',
        quantity=2,
        tax=Decimal('10.5'),
        discount=Decimal('5')
    )
    
    # Test initialization
    assert item.cost == Decimal('100.50')
    assert item.description == 'Test Item'
    assert item.quantity == 2
    assert item.tax == Decimal('10.5')
    assert item.discount == Decimal('5')
    
    # Test to_dict method
    item_dict = item.to_dict()
    assert item_dict['cost'] == float(item.cost)
    assert item_dict['description'] == item.description
    assert item_dict['quantity'] == item.quantity
    assert item_dict['tax'] == str(item.tax)
    assert item_dict['discount'] == str(item.discount)


def test_company_invoice_item_defaults():
    """Test CompanyInvoiceItem with default values"""
    item = CompanyInvoiceItem(
        cost=Decimal('100.50'),
        description='Test Item'
    )
    
    # Test defaults
    assert item.quantity == 1
    assert item.tax == Decimal('0')
    assert item.discount == Decimal('0')
    
    # Test to_dict method includes defaults
    item_dict = item.to_dict()
    assert item_dict['quantity'] == 1
    assert item_dict['tax'] == '0'
    assert item_dict['discount'] == '0'


def test_company_invoice_create():
    """Test CompanyInvoiceCreate initialization and to_dict method"""
    item = CompanyInvoiceItem(
        cost=Decimal('100.50'),
        description='Test Item'
    )
    
    invoice = CompanyInvoiceCreate(
        economic_activity_id='abc-123',
        date='2025-02-28T12:00:00+01:00',
        payment_terms='2025-03-28T12:00:00+01:00',
        number='INV-1234',
        description='Test Invoice',
        customer_name='Test Customer',
        service_item_list_id='xyz-456',
        items=[item]
    )
    
    # Test initialization
    assert invoice.economic_activity_id == 'abc-123'
    assert invoice.date == '2025-02-28T12:00:00+01:00'
    assert invoice.payment_terms == '2025-03-28T12:00:00+01:00'
    assert invoice.number == 'INV-1234'
    assert invoice.description == 'Test Invoice'
    assert invoice.customer_name == 'Test Customer'
    assert invoice.service_item_list_id == 'xyz-456'
    assert len(invoice.items) == 1
    assert invoice.items[0] == item
    
    # Test to_dict method
    invoice_dict = invoice.to_dict()
    assert invoice_dict['economicActivity'] == invoice.economic_activity_id
    assert invoice_dict['date'] == invoice.date
    assert invoice_dict['paymentTerms'] == invoice.payment_terms
    assert invoice_dict['number'] == invoice.number
    assert invoice_dict['description'] == invoice.description
    assert invoice_dict['customerName'] == invoice.customer_name
    assert invoice_dict['serviceItemList'] == invoice.service_item_list_id
    assert len(invoice_dict['items']) == 1
    assert invoice_dict['items'][0] == item.to_dict()


def test_company_invoice_create_optional_fields():
    """Test CompanyInvoiceCreate with optional fields omitted"""
    invoice = CompanyInvoiceCreate(
        economic_activity_id='abc-123',
        date='2025-02-28T12:00:00+01:00',
        payment_terms='2025-03-28T12:00:00+01:00',
        number='INV-1234',
        description='Test Invoice',
        customer_name='Test Customer'
    )
    
    # Test optional fields
    assert invoice.service_item_list_id is None
    assert invoice.items == []
    
    # Test to_dict method with optional fields
    invoice_dict = invoice.to_dict()
    assert 'serviceItemList' not in invoice_dict
    assert 'items' not in invoice_dict


def test_invoice_with_raw_items():
    """Test CompanyInvoiceCreate with raw dictionary items"""
    raw_item = {
        'cost': 100.50,
        'description': 'Raw Item',
        'quantity': 3
    }
    
    invoice = CompanyInvoiceCreate(
        economic_activity_id='abc-123',
        date='2025-02-28T12:00:00+01:00',
        payment_terms='2025-03-28T12:00:00+01:00',
        number='INV-1234',
        description='Test Invoice',
        customer_name='Test Customer',
        items=[raw_item]
    )
    
    # Test to_dict method with raw items
    invoice_dict = invoice.to_dict()
    assert len(invoice_dict['items']) == 1
    assert invoice_dict['items'][0] == raw_item