# create_invoice.py

Simple CLI to list company invoices and create a new invoice in Agilize.

## Requirements

- Python virtual environment active (`.venv`)
- Root `.env` file at project root (`/agilize/.env`)

Required variables:

- `AGILIZE_USERNAME`
- `AGILIZE_PASSWORD`
- `AGILIZE_MFA_SECRET`
- `AGILIZE_INVOICE_DESCRIPTION`
- `AGILIZE_ECONOMIC_ACTIVITY_ID`
- `AGILIZE_SERVICE_ITEM_LIST_ID`

You can start from:

```bash
cp .env.example .env
```

## Usage

Show commands:

```bash
python bin/create_invoice.py --help
```

List invoices:

```bash
python bin/create_invoice.py list
```

Create invoice:

```bash
python bin/create_invoice.py create \
  --number INV-0001 \
  --customer "ACME Corp" \
  --cost 2802.82 \
  --invoice-pdf ~/Downloads/INV-0001.pdf
```
