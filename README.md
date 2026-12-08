# Thomas for Agentic Payment

Thomas is a Python library for authorizing a purchase across multiple agents. A coordinator initiates payment, an owner approves the exact invoice, and a designated purchasing agent submits it. The router verifies their evidence and records the transfer and receipt together in a local SQLite ledger. The included procurement demo uses test credits and requires no wallet or model credentials.

## Install and run

From this repository, using Python 3.11 or later:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
bounded-purchase-demo --approval ask
```

To try a coordinator hold after grant issuance:

```sh
bounded-purchase-demo --hold-before-settlement
```

## Library and tests

Import the library as `bounded_authority`. The [purchase demo](procurement_demo/__main__.py) shows how to register a task, approve an order, issue a grant, and settle a payment. The [core tests](tests/test_flow.py) cover signatures, invoice terms, holds, revocation, rollback, and duplicate submissions.

```sh
python -m unittest discover -s tests -v
```

Settlement and duplicate detection apply to one registered purchase in the local ledger. A live payment processor requires a separate integration and reconciliation of its payment records.
