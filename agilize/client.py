import requests
from datetime import datetime

from agilize.keycloak import Keycloak


class URL:
    BASE = 'https://app.agilize.com.br/api/v1/'

    COMPANY_INVOICES = BASE + 'companies/{company_id}/company-invoices'
    COMPANY_INVOICES_CREATE = BASE + 'companies/{company_id}/company-invoices/simplified'
    DOWNLOAD_PROLABORE = BASE + 'companies/{company_id}/prolabore-anual/download'
    DOWNLOAD_TAX = BASE + 'companies/{company_id}/taxes/{tax_id}/billet'
    INFO = BASE + 'companies/security-user/info'
    INVOICES = BASE + 'companies/{company_id}/invoices'
    INVOICE_PAYMENT = BASE + 'companies/{company_id}/invoices/{invoice_id}'
    PARTNERS = BASE + 'companies/{company_id}/partners'
    PROLABORE = BASE + 'companies/{company_id}/prolabore-anual'
    TAXES = BASE + 'companies/{company_id}/taxes'
    UPLOAD_NFSE = BASE + 'companies/{company_id}/nfseimportresources'
    UPLOAD_NFSE2 = BASE + 'companies/{company_id}/nfses/importfromresource'


class AnonymousClient:
    @staticmethod
    def download(url):
        return requests.get(url).content


class Client(AnonymousClient):
    AUTH_URL = 'https://sso.agilize.com.br/auth/'
    CLIENT_ID = 'agilize-legacy-client'
    REALM_NAME = 'AgilizeAPPs'

    def __init__(self, username, password, otp=None, keycloak=None):
        self.username = username
        self.password = password
        self.otp = otp
        self.keycloak = keycloak or Keycloak(self.AUTH_URL, self.CLIENT_ID, self.REALM_NAME)
        self._access_token = None
        self._info = None

    @property
    def access_token(self):
        if not self._access_token:
            token = self.keycloak.token(self.username, self.password, self.otp)
            if 'access_token' not in token:
                error = token.get('error_description', token.get('error', 'Unknown error'))
                raise ValueError(f"Authentication failed: {error}")
            self._access_token = token['access_token']
        return self._access_token

    @property
    def info(self):
        if not self._info:
            response = requests.get(
                url=URL.INFO,
                headers=self.headers,
            )
            self._info = response.json()
        return self._info

    @property
    def headers(self):
        return {'Authorization': f'Bearer {self.access_token}'}

    def partners(self, company_id):
        response = requests.get(
            url=URL.PARTNERS.format(company_id=company_id),
            headers=self.headers,
        )
        return response.json()

    def prolabores(self, company_id, year):
        response = requests.get(
            url=URL.PROLABORE.format(company_id=company_id),
            params={'anoReferencia': f'{year}-01-01T00:00:00P'},
            headers=self.headers,
        )
        return response.json()

    def download_prolabore(self, company_id, partner_id, year, month):
        response = requests.get(
            url=URL.DOWNLOAD_PROLABORE.format(company_id=company_id),
            params={
                'competence': f'{year}-{month}-01T00:00:00-0300',
                'partner': partner_id,
            },
            headers=self.headers,
        )
        return response.content

    def taxes(self, company_id, year):
        response = requests.get(
            url=URL.TAXES.format(company_id=company_id),
            params={
                'blocking': True,
                'closed': True,
                'count': 3000,
                'direction': 'desc',
                'onlyTaxesNotProvisionedByRh': True,
                'page': 1,
                'sort': 'companyTax.competence',
                'year': year,
            },
            headers=self.headers,
        )
        return response.json()

    def download_tax(self, company_id, tax_id):
        response = requests.get(
            url=URL.DOWNLOAD_TAX.format(company_id=company_id, tax_id=tax_id),
            headers=self.headers,
        )
        return self.download(response.json()['url'])

    def invoices(self, company_id, year):
        response = requests.get(
            url=URL.INVOICES.format(company_id=company_id),
            params={
                'count': 3000,
                'page': 1,
                'year': year,
            },
            headers=self.headers,
        )
        return response.json()

    def invoice_payment(self, company_id, invoice_id):
        response = requests.get(
            url=URL.INVOICE_PAYMENT.format(company_id=company_id, invoice_id=invoice_id),
            headers=self.headers,
        )
        return response.json()

    def upload_nfse(self, company_id, filebytes):
        response = requests.post(
            url=URL.UPLOAD_NFSE.format(company_id=company_id),
            files={'resources[0]': ('whatever.xml', filebytes, 'text/xml')},
            headers=self.headers,
        )
        response2 = requests.post(
            url=URL.UPLOAD_NFSE2.format(company_id=company_id),
            json={'nfseImportResource': response.json()['__identity']},
            headers=self.headers,
        )
        return response2.json()

    def company_invoices(self, company_id, include_taxes=False):
        url = URL.COMPANY_INVOICES.format(company_id=company_id)
        params = {
            'presentWithTaxesValues': str(include_taxes).lower(),
            'sort': 'invoice.date'
        }
        response = requests.get(
            url=url,
            params=params,
            headers=self.headers,
        )
        return response.json()

    def _format_datetime(self, value):
        """Format datetime to API string format, or pass through if already string"""
        if isinstance(value, datetime):
            return value.strftime('%Y-%m-%dT%H:%M:%S%z')
        return value

    def _create_invoice_form_data(self, company_id: str, invoice_data: dict, invoice_file) -> dict:
        """
        Create multipart form data for invoice creation.

        Args:
            company_id: The company ID
            invoice_data: Dictionary containing invoice data
            invoice_file: Required invoice file tuple (filename, content, content_type)

        Returns:
            Dictionary containing the multipart form data with tuples for text fields
        """
        # Build form data with all required fields
        form_data = {
            'company': (None, company_id),
            'economicActivity': (None, invoice_data['economicActivity']),
            'date': (None, self._format_datetime(invoice_data['date'])),
            'paymentTerms': (None, self._format_datetime(invoice_data['paymentTerms'])),
            'number': (None, invoice_data['number']),
            'description': (None, invoice_data['description']),
            'customerName': (None, invoice_data['customerName']),
            'items[0][cost]': (None, str(invoice_data['items'][0]['cost'])),
            'items[0][description]': (None, invoice_data['items'][0]['description']),
            'invoiceFile': invoice_file,
        }

        # Add optional service item list
        if invoice_data.get('serviceItemList'):
            form_data['serviceItemList'] = (None, invoice_data['serviceItemList'])

        return form_data

    def create_company_invoice(self, company_id: str, invoice_data: dict, invoice_file):
        """
        Create a new company invoice

        Args:
            company_id (str): The company ID
            invoice_data (dict): Invoice data in API dictionary format
            invoice_file (tuple): Required invoice file tuple

        Returns:
            dict: The created invoice data
        """
        if not invoice_file:
            raise ValueError("invoice_file is required")

        # Create the form data
        form_data = self._create_invoice_form_data(company_id, invoice_data, invoice_file)

        # Make the API request
        response = requests.post(
            url=URL.COMPANY_INVOICES_CREATE.format(company_id=company_id),
            files=form_data,  # Using files parameter for multipart/form-data
            headers=self.headers,
        )

        # Handle the response
        if response.status_code >= 400:
            raise ValueError(f"Failed to create invoice: {response.text}")

        return response.json()
