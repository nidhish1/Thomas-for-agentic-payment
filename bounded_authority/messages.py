"""Signed messages for the local protocol. All amounts are integer base units."""
import json
import secrets
from dataclasses import asdict, dataclass
from hashlib import sha256
from time import time

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey


class Denied(Exception):
    """The requested action failed an authorization or settlement check."""


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode("ascii")


def signing_bytes(purpose, body):
    return encode(["bounded-authority/local/v1", purpose, body])


class Identity:
    """A signing key held by its runtime. Only public_key is sent to peers."""
    def __init__(self, *, private_key=None):
        self._key = Ed25519PrivateKey.generate() if private_key is None else private_key
        self.public_key = self._key.public_key().public_bytes_raw().hex()

    def sign(self, purpose, body):
        return self._key.sign(signing_bytes(purpose, body)).hex()


def load_public_key(encoded):
    if not isinstance(encoded, str):
        raise ValueError("Public key must be a hexadecimal string")
    return Ed25519PublicKey.from_public_bytes(bytes.fromhex(encoded))


def verify(public_key, signature, purpose, body):
    try:
        key = load_public_key(public_key)
        key.verify(bytes.fromhex(signature), signing_bytes(purpose, body))
    except (InvalidSignature, ValueError, TypeError) as error:
        raise Denied(f"Invalid signature for {purpose}") from error


def nonce():
    return secrets.token_hex(16)


def timestamp():
    return int(time())


@dataclass(frozen=True)
class Task:
    domain: str
    task_id: str
    owner: str
    coordinator: str
    buyer: str
    asset: str
    limit: int


@dataclass(frozen=True)
class Order:
    order_id: str
    item: str
    invoice: str
    recipient: str
    amount: int


def research_request(task, coordinator):
    body = {"task": asdict(task), "actions": ["research", "prepare_purchase"]}
    return coordinator.sign("delegate", body)


def accept_research(task, signature, buyer_key):
    if task.buyer != buyer_key:
        raise Denied("Research assigned to another buyer")
    body = {"task": asdict(task), "actions": ["research", "prepare_purchase"]}
    verify(task.coordinator, signature, "delegate", body)


def ticket(signer, purpose, task, order, deadline, *, request_id=None):
    body = {"task": asdict(task), "order": asdict(order), "expires": deadline, "nonce": nonce()}
    if request_id is not None:
        body["request_id"] = request_id
    return {"body": body, "sig": signer.sign(purpose, body)}


def verify_ticket(public_key, purpose, ticket_data, task, order, now):
    if type(ticket_data) is not dict or type(ticket_data.get("body")) is not dict:
        raise Denied(f"Missing {purpose}")
    body = ticket_data["body"]
    verify(public_key, ticket_data.get("sig"), purpose, body)
    if encode(body.get("task")) != encode(asdict(task)) or encode(body.get("order")) != encode(asdict(order)):
        raise Denied(f"{purpose} does not match the approved task and order")
    if type(body.get("expires")) is not int or body["expires"] <= now:
        raise Denied(f"{purpose} has expired")
    if not isinstance(body.get("nonce"), str) or not body["nonce"]:
        raise Denied(f"Missing {purpose} nonce")
    return body


def spending_permit(owner, task, order, deadline):
    return ticket(owner, "owner-permit", task, order, deadline)


def execution_request(coordinator, task, order, deadline):
    return ticket(coordinator, "initiate", task, order, deadline)


def grant_application(buyer, request):
    return buyer.sign("apply", request)


def submission(buyer, grant, permit):
    return buyer.sign("submit", [grant, permit])


def receipt_id(task, order):
    return sha256(encode([asdict(task), asdict(order)])).hexdigest()


def consent_update(coordinator, task, revision, held):
    """Sign an ordered, task-specific hold or release for the payment service."""
    body = {"domain": task.domain, "task": task.task_id, "revision": revision, "held": held}
    return {"body": body, "sig": coordinator.sign("consent-update", body)}
