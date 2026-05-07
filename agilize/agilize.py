import calendar
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Optional

from attrs import define, field

from agilize.client import AnonymousClient, Client

DATETIME_FORMAT = '%Y-%m-%dT%H:%M:%S%z'


class Agilize:
    def __init__(self, username, password, client=None):
        self.client = client or Client(username, password)

    def companies(self):
        return [
            Company.from_data(c, self.client)
            for c in self.client.info['party']['companies']
        ]



@define(kw_only=True)
class Prolabores:
    client: Client
    company_id: str
    _prolabores: dict = field(factory=dict)

    def get(self, competence):
        if competence not in self._prolabores:
            self.fetch(competence.year)

        return self._prolabores[competence]

    def fetch(self, year):
        # TODO: implement multiple partners
        data_by_date = self.client.prolabores(self.company_id, year)

        for datas in data_by_date.values():
            if not isinstance(datas, list):
                continue

            for d in datas:
                if not d['contraCheque']:
                    continue

                prolabore = Prolabore.from_data(d, self.company_id, self.client)
                self._prolabores[prolabore.competence] = prolabore

    def __iter__(self):
        yield from self._prolabores.values()


@define(kw_only=True)
class Taxes:
    client: Client
    company_id: str
    _taxes_by_competence: defaultdict = field(factory=lambda: defaultdict(dict))

    def get(self, abbreviation, competence):
        if competence not in self._taxes_by_competence:
            self.fetch(competence.year)

        return self._taxes_by_competence[competence][abbreviation]

    def fetch(self, year):
        data = self.client.taxes(self.company_id, year)

        for d in data:
            tax = Tax.from_data(d, self.company_id, self.client)
            self._taxes_by_competence[tax.competence][tax.abbreviation] = tax

    def filter(self, competence):
        if competence not in self._taxes_by_competence:
            self.fetch(competence.year)

        return list(self._taxes_by_competence[competence].values())

    def __iter__(self):
        for t in self._taxes_by_competence.values():
            yield from t.values()


@define(kw_only=True)
class Invoices:
    client: Client
    company_id: str
    _invoices: dict = field(factory=dict)

    def get(self, competence):
        if competence not in self._invoices:
            self.fetch(competence.year)

        return self._invoices[competence]

    def fetch(self, year):
        data = self.client.invoices(self.company_id, year)

        for d in data:
            if not d['nfses']:
                continue
            invoice = Invoice.from_data(d, self.company_id, self.client)
            self._invoices[invoice.competence] = invoice

    def __iter__(self):
        yield from self._invoices.values()


@define
class CompanyInvoiceCreate:
    """
    Class for creating a new company invoice with items included directly.
    All monetary values should be Decimal type.
    """
    # Required invoice fields
    economic_activity_id: str
    date: datetime
    payment_terms: datetime
    number: str
    description: str
    customer_name: str
    service_item_list_id: str

    # Required item fields
    item_cost: Decimal
    item_description: str

    # Invoice file fields
    invoice_filename: Optional[str] = None
    invoice_content: Optional[bytes] = None
    invoice_content_type: str = 'application/pdf'

    def __attrs_post_init__(self):
        """Validate file fields consistency"""
        if bool(self.invoice_filename) != bool(self.invoice_content):
            raise ValueError("Both invoice_filename and invoice_content must be provided together")

    @property
    def has_invoice_file(self) -> bool:
        """Check if invoice file is present"""
        return bool(self.invoice_filename and self.invoice_content)

    @property
    def invoice_file(self) -> Optional[tuple]:
        """Get the invoice file tuple in the format required by the API"""
        if self.has_invoice_file:
            return (self.invoice_filename, self.invoice_content, self.invoice_content_type)
        return None

    def to_dict(self):
        """Convert to dictionary format required by the API"""
        # Prepare base invoice data
        result = {
            'economicActivity': self.economic_activity_id,
            'date': self.date,
            'paymentTerms': self.payment_terms,
            'number': self.number,
            'description': self.description,
            'customerName': self.customer_name,
            'serviceItemList': self.service_item_list_id,
            'items': [{
                'cost': float(self.item_cost),
                'description': self.item_description,
            }],
        }

        return result
@define
class Company:
    id: str
    cnpj: str
    name: str
    client: Client
    _invoices: Optional[Invoices] = None
    _prolabores: Optional[Prolabores] = None
    _taxes: Optional[Taxes] = None

    @classmethod
    def from_data(cls, data, client):
        return cls(
            id=data['__identity'],
            cnpj=data['cnpj'],
            name=data['name'],
            client=client,
        )

    @property
    def invoices(self):
        if not self._invoices:
            self._invoices = Invoices(client=self.client, company_id=self.id)
        return self._invoices

    @property
    def prolabores(self):
        if not self._prolabores:
            self._prolabores = Prolabores(client=self.client, company_id=self.id)
        return self._prolabores

    @property
    def taxes(self):
        if not self._taxes:
            self._taxes = Taxes(client=self.client, company_id=self.id)
        return self._taxes

    def upload_nfse(self, filebytes):
        data = self.client.upload_nfse(self.id, filebytes)
        return data['countNfses']

    def company_invoices(self, include_taxes=False):
        data = self.client.company_invoices(self.id, include_taxes)
        return [CompanyInvoice.from_data(invoice) for invoice in data]

    def create_company_invoice(self, invoice_data, invoice_file):
        """
        Create a new company invoice with optional file attachment

        Args:
            invoice_data (CompanyInvoiceCreate | dict): Invoice data
            invoice_file (tuple): Required invoice file tuple

        Returns:
            CompanyInvoice: The created invoice
        """
        if not invoice_file:
            raise ValueError("invoice_file is required")

        if isinstance(invoice_data, CompanyInvoiceCreate):
            invoice_payload = invoice_data.to_dict()
        elif isinstance(invoice_data, dict):
            invoice_payload = invoice_data
        else:
            raise TypeError("invoice_data must be CompanyInvoiceCreate or dict")

        # Call the client method to create the invoice
        result = self.client.create_company_invoice(self.id, invoice_payload, invoice_file)

        # Convert the result to a CompanyInvoice object
        if isinstance(result, dict) and '__identity' in result:
            return CompanyInvoice.from_data(result)
        return result


@define(hash=True)
class Competence:
    year: int = field(converter=int)
    month: int = field(converter=int)

    @classmethod
    def from_data(cls, data):
        year, month, *_ = data.split('-')
        return cls(int(year), int(month))

    @classmethod
    def from_date(cls, date):
        return cls(date.year, date.month)

    @property
    def first_date(self):
        return date(self.year, self.month, 1)

    @property
    def last_date(self):
        _, last_day = calendar.monthrange(self.year, self.month)
        return date(self.year, self.month, last_day)

    @property
    def next(self):
        return self.from_date(self.last_date + timedelta(days=1))

    @property
    def previous(self):
        return self.from_date(self.first_date - timedelta(days=1))

    def __str__(self):
        return f'{self.year:04d}{self.month:02d}'


@define
class Prolabore:
    client: Client
    company_id: str
    competence: Competence
    inss: Decimal
    irpf: Decimal
    net_value: Decimal
    partner_id: str
    paycheck_id: str
    total_value: Decimal

    @classmethod
    def from_data(cls, data, company_id, client):
        return cls(
            client=client,
            company_id=company_id,
            competence=Competence.from_data(data['competence']),
            inss=Decimal(str(data['iNSS'])),
            irpf=Decimal(str(data['iRPJFolha'])),
            net_value=Decimal(str(data['valorLiquido'])),
            partner_id=data['partner']['__identity'],
            paycheck_id=data['contraCheque']['__identity'],
            total_value=Decimal(str(data['valor'])),
        )

    def download(self):
        return self.client.download_prolabore(
            self.company_id,
            self.partner_id,
            self.competence.year,
            self.competence.month,
        )


@define
class Tax:
    abbreviation: str
    amount: Decimal
    client: Client
    company_id: str
    competence: Competence
    due_date: date
    id: str

    @classmethod
    def from_data(cls, data, company_id, client):
        return cls(
            abbreviation=data['taxAbbreviation'],
            amount=Decimal(str(data['total'])),
            client=client,
            company_id=company_id,
            competence=Competence.from_data(data['competence']),
            due_date=datetime.strptime(data['deadline'], DATETIME_FORMAT).date(),
            id=data['__identity'],
        )

    def download(self):
        return self.client.download_tax(self.company_id, self.id)


@define
class Invoice:
    amount: Decimal
    company_id: str
    competence: Competence
    due_date: date
    id: str
    url_nfse: str
    client: Client
    _barcode: Optional[str] = None

    @classmethod
    def from_data(cls, data, company_id, client):
        return cls(
            amount=Decimal(str(data['total'])),
            company_id=company_id,
            competence=Competence.from_data(data['competence']),
            client=client,
            due_date=datetime.strptime(data['deadline'], DATETIME_FORMAT).date(),
            id=data['__identity'],
            url_nfse=data['nfses'][0]['nfseUrl'],
        )

    @property
    def barcode(self):
        if not self._barcode:
            data = self.client.invoice_payment(self.company_id, self.id)
            self._barcode = data['validBilletPaymentOrder']['billet']['barcode']
        return self._barcode

    @property
    def url_nfse_image(self):
        return self.url_nfse.replace('notaprint.aspx', 'notaprintimg.aspx')

    def download_nfse(self):
        return AnonymousClient.download(self.url_nfse_image)


@define
class CompanyInvoice:
    """
    Represents a company invoice
    """
    id: str
    customer_name: str
    balance: Decimal
    created_at: datetime
    description: str
    due_days: int
    formatted_number: str
    number: str
    valor_impostos: Decimal
    year: str

    @classmethod
    def from_data(cls, data):
        # Handle valor_impostos which might be in different locations
        valor_impostos = Decimal('0')
        if '__meta' in data and 'valorImpostos' in data['__meta']:
            valor_impostos = Decimal(str(data['__meta']['valorImpostos']))
        elif 'valorImpostos' in data:
            valor_impostos = Decimal(str(data['valorImpostos']))
        elif 'taxAmount' in data:
            valor_impostos = Decimal(str(data['taxAmount']))

        return cls(
            id=data['__identity'],
            customer_name=data.get('customerName', ''),
            balance=Decimal(str(data.get('balance', '0'))),
            created_at=datetime.strptime(data.get('createdAt', '1970-01-01T00:00:00-0300'), DATETIME_FORMAT),
            description=data.get('description', ''),
            due_days=int(data.get('dueDays', 0)),
            formatted_number=data.get('formattedNumber', ''),
            number=data.get('number', ''),
            valor_impostos=valor_impostos,
            year=data.get('year', ''),
        )
