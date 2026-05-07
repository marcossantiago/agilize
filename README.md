# Agilize

[![PyPI](https://badge.fury.io/py/Agilize.svg)](https://badge.fury.io/py/Agilize)
[![Coverage Status](https://coveralls.io/repos/github/lucasrcezimbra/agilize/badge.svg?branch=master)](https://coveralls.io/github/lucasrcezimbra/agilize?branch=master)

Unofficial client to access [Agilize](https://www.agilize.com.br/).


## Installation

```bash
pip install agilize
```


## How to Use

### High-level API

```python
from agilize import Agilize, Competence


agilize = Agilize(username='11222333000160', password='p4ssw0rd')


companies = agilize.companies()

for company in companies:
    print(company)


company = companies[0]

competence = Competence(year=2022, month=5)
prolabore = company.prolabores.get(competence)
print(prolabore)

with open(f'./prolabore_{competence}.pdf', 'wb') as f:
    f.write(prolabore.download())
```

### With MFA/2FA Authentication

If your account requires Multi-Factor Authentication (MFA), you need to generate the OTP code and provide it:

```python
import pyotp
from agilize import Agilize, Client

# Generate the OTP code from your MFA secret
totp = pyotp.TOTP('ABCDEFGHIGHEPOIE')
otp_code = totp.now()

# For accounts with MFA enabled
client = Client(
    username='11222333000160',
    password='p4ssw0rd',
    otp=otp_code  # Pass the generated OTP code
)

# Use the MFA-authenticated client with the high-level API
agilize = Agilize(
    username='11222333000160',
    password='p4ssw0rd',
    client=client
)

# Now you can access the API as usual
companies = agilize.companies()
for company in companies:
    print(company)
```

### Low-level API

```python
from agilize import Client
import pyotp

# Generate OTP code if needed
totp = pyotp.TOTP('ABCDEFGHIGHEPOIE')
otp_code = totp.now()

# Create client with OTP
agilize = Client(
    username='11222333000160',
    password='p4ssw0rd',
    otp=otp_code  # only if MFA is required
)

print(agilize.info)
company_id = agilize.info['party']['companies'][0]['__identity']

agilize.prolabores(company_id=company_id, year=2022)
```

### Company Invoices

You can retrieve and create company invoices using both the high-level and low-level APIs:

```python
from agilize import Agilize, CompanyInvoice
import pyotp

# Generate OTP if using MFA
totp = pyotp.TOTP('YOUR_MFA_SECRET_KEY')
otp_code = totp.now()

# High-level API
agilize = Agilize(username='11222333000160', password='p4ssw0rd')
companies = agilize.companies()
company = companies[0]

# Get company invoices for the company
company_invoices = company.company_invoices()

# Display invoice information
for invoice in company_invoices:
    print(f"Customer: {invoice.customer_name}")
    print(f"Number: {invoice.formatted_number}")
    print(f"Balance: {invoice.balance}")
    print(f"Tax amount: {invoice.valor_impostos}")
    print(f"Due in {invoice.due_days} days")
    print()

# Create a new company invoice
# Method 1: Using proper class-based approach (recommended)
from decimal import Decimal
from agilize import CompanyInvoiceCreate

# Create the invoice data
invoice_data = CompanyInvoiceCreate(
    economic_activity_id='sample-economic-activity-id',            # Economic activity ID
    date='2025-02-28T12:00:00+01:00',                             # Invoice date
    payment_terms='2025-02-28T12:00:00+01:00',                    # Payment terms date
    number='INV-0001',                                            # Invoice number
    description='Website maintenance services',                   # Description
    customer_name='ACME Corp',                                    # Customer name
    service_item_list_id='sample-service-item-list-id',
    item_cost=Decimal('2802.82'),
    item_description='Website maintenance services'
)

# Method 2: Using dictionary approach (legacy)
invoice_data_dict = {
    'economicActivity': 'sample-economic-activity-id',           # Economic activity ID
    'date': '2025-02-28T12:00:00+01:00',                         # Invoice date
    'paymentTerms': '2025-02-28T12:00:00+01:00',                 # Payment terms date
    'number': 'INV-0001',                                        # Invoice number
    'description': 'Website maintenance services',               # Description
    'customerName': 'ACME Corp',                                 # Customer name
    'serviceItemList': 'sample-service-item-list-id',
    'items': [
        {
            'cost': 2802.82,                                     # Cost amount
            'description': 'Website maintenance services'         # Item description
        }
    ]
}

# Optional: Include a PDF invoice file
with open('invoice.pdf', 'rb') as f:
    pdf_bytes = f.read()

invoice_file = ('invoice.pdf', pdf_bytes, 'application/pdf')

# Create the invoice with the class-based approach (with PDF file)
new_invoice = company.create_company_invoice(invoice_data, invoice_file)

# Alternatively, use the dictionary approach
# new_invoice = company.create_company_invoice(invoice_data_dict, invoice_file)

print(f"Created invoice: {new_invoice.formatted_number}")
print(f"Invoice ID: {new_invoice.id}")
```


## Contributing
Contributions are welcome, feel free to open an Issue or Pull Request.

Pull requests must be for the `develop` branch.

```bash
git clone https://github.com/lucasrcezimbra/agilize
cd agilize
git checkout develop
python -m venv .venv
pip install -r requirements-dev.txt
pre-commit install
pytest
```
