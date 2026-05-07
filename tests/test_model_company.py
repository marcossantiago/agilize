from decimal import Decimal

import pytest

from agilize import Company, Competence, Invoice, Prolabore, Tax


def test_from_data(company_data):
    client = object

    company = Company.from_data(company_data, client)

    assert company.id == company_data['__identity']
    assert company.cnpj == company_data['cnpj']
    assert company.name == company_data['name']
    assert company.client == client


def test_prolabores(company, prolabores_data):
    company.client.prolabores.return_value = prolabores_data
    competence = Competence.from_data(list(prolabores_data.keys())[0])

    prolabore = company.prolabores.get(competence)

    data = list(prolabores_data.values())[0][0]
    assert prolabore == Prolabore(
        client=company.client,
        company_id=company.id,
        competence=Competence.from_data(data['competence']),
        inss=Decimal(str(data['iNSS'])),
        irpf=Decimal(str(data['iRPJFolha'])),
        net_value=Decimal(str(data['valorLiquido'])),
        partner_id=data['partner']['__identity'],
        paycheck_id=data['contraCheque']['__identity'],
        total_value=Decimal(str(data['valor'])),
    )


def test_taxes(company, taxes_data):
    company.client.taxes.return_value = taxes_data
    abbreviation = taxes_data[0]['taxAbbreviation']
    competence = Competence.from_data(taxes_data[0]['competence'])

    tax = company.taxes.get(abbreviation, competence)

    data = taxes_data[0]
    assert tax == Tax.from_data(data, company.id, company.client)


def test_invoices(company, invoices_data):
    company.client.invoices.return_value = invoices_data
    data = invoices_data[0]
    competence = Competence.from_data(data['competence'])

    invoice = company.invoices.get(competence)

    assert invoice == Invoice.from_data(data, company.id, company.client)


def test_upload_nfse(company):
    count = 1
    company.client.upload_nfse.return_value = {
        'countNfses': count,
        'createdAt': '2022-10-29T14:40:00-0300',
        'nfses': [],
    }

    assert company.upload_nfse(b'') == count


def test_create_company_invoice_with_dict(company, mocker):
    from agilize import CompanyInvoice
    from uuid import uuid4
    from decimal import Decimal
    
    # Mock invoice data as regular dict (old way)
    invoice_data = {
        'economicActivity': 'whatever-economic-activity-id',
        'date': '2025-02-28T12:00:00+01:00',
        'paymentTerms': '2025-02-28T12:00:00+01:00',
        'number': 'INV-0001',
        'description': 'Whatever service description',
        'customerName': 'Whatever Company',
        'items': [
            {
                'cost': 2802.82,
                'description': 'Whatever service description'
            }
        ]
    }
    
    # Mock file data
    invoice_file = ('invoice.pdf', b'%PDF-1.5\n%%EOF', 'application/pdf')
    
    # Mock API response
    invoice_id = str(uuid4())
    company.client.create_company_invoice.return_value = {
        '__identity': invoice_id,
        'customerName': 'Whatever Company',
        'balance': 2802.82,
        'createdAt': '2025-02-28T12:00:00+0100',
        'description': 'Whatever service description',
        'dueDays': 30,
        'formattedNumber': 'INV-0001/2025',
        'number': 'INV-0001',
        'year': '25'
    }
    
    # Create the invoice
    result = company.create_company_invoice(invoice_data, invoice_file)
    
    # Verify the client method was called with correct parameters
    company.client.create_company_invoice.assert_called_once_with(
        company.id, invoice_data, invoice_file
    )
    
    # Verify the result is a CompanyInvoice instance
    assert isinstance(result, CompanyInvoice)
    assert result.id == invoice_id
    assert result.customer_name == 'Whatever Company'
    assert result.balance == Decimal('2802.82')
    

def test_create_company_invoice_with_class(company, mocker):
    from agilize import CompanyInvoice, CompanyInvoiceCreate
    from uuid import uuid4
    from decimal import Decimal

    invoice_data = CompanyInvoiceCreate(
        economic_activity_id='whatever-economic-activity-id',
        date='2025-02-28T12:00:00+01:00',
        payment_terms='2025-02-28T12:00:00+01:00',
        number='INV-0001',
        description='Whatever service description',
        customer_name='Whatever Company',
        service_item_list_id='whatever-service-item-list-id',
        item_cost=Decimal('2802.82'),
        item_description='Whatever service description',
        invoice_filename='invoice.pdf',
        invoice_content=b'%PDF-1.5\n%%EOF'
    )
    
    # Convert to dict to simulate API call
    invoice_dict = invoice_data.to_dict()
    
    # Mock file data
    invoice_file = ('invoice.pdf', b'%PDF-1.5\n%%EOF', 'application/pdf')
    
    # Mock API response
    invoice_id = str(uuid4())
    company.client.create_company_invoice.return_value = {
        '__identity': invoice_id,
        'customerName': 'Whatever Company',
        'balance': 2802.82,
        'createdAt': '2025-02-28T12:00:00+0100',
        'description': 'Whatever service description',
        'dueDays': 30,
        'formattedNumber': 'INV-0001/2025',
        'number': 'INV-0001',
        'year': '25'
    }
    
    # Create the invoice
    result = company.create_company_invoice(invoice_data, invoice_file)
    
    # Verify the client method was called with correct parameters
    company.client.create_company_invoice.assert_called_once_with(
        company.id, invoice_dict, invoice_file
    )
    
    # Verify the result is a CompanyInvoice instance
    assert isinstance(result, CompanyInvoice)
    assert result.id == invoice_id
    assert result.customer_name == 'Whatever Company'
    assert result.balance == Decimal('2802.82')


def test_create_company_invoice_requires_invoice_file(company):
    invoice_data = {
        'economicActivity': 'whatever-economic-activity-id',
        'date': '2025-02-28T12:00:00+01:00',
        'paymentTerms': '2025-02-28T12:00:00+01:00',
        'number': 'INV-0001',
        'description': 'Whatever service description',
        'customerName': 'Whatever Company',
        'items': [{'cost': 2802.82, 'description': 'Whatever service description'}],
    }

    with pytest.raises(ValueError, match='invoice_file is required'):
        company.create_company_invoice(invoice_data, None)
