"""Issuance and settlement are separate enforcement points."""
import sqlite3
from dataclasses import asdict

from .messages import Denied, encode, receipt_id, ticket, timestamp, verify, verify_ticket


class Authority:
    def __init__(self, ledger, domain, signing_key, *, clock=timestamp):
        self.ledger, self.domain, self.key, self.clock = ledger, domain, signing_key, clock

    def issue(self, task_id, request, buyer_proof):
        with self.ledger.transaction() as db:
            task, order = self.ledger.lookup(db, self.domain, task_id)
            if not order:
                raise Denied("Owner has not approved an exact order")
            now = self.clock()
            intent = verify_ticket(task.coordinator, "initiate", request, task, order, now)
            verify(task.buyer, buyer_proof, "apply", request)
            if db.execute("SELECT 1 FROM payments WHERE domain=? AND task=?",
                          (self.domain, task_id)).fetchone():
                raise Denied("Already settled")
            return ticket(self.key, "grant", task, order, min(now + 60, intent["expires"]),
                          request_id=intent["nonce"])


class Router:
    def __init__(self, ledger, domain, authority_public_key, *, clock=timestamp):
        self.ledger, self.domain = ledger, domain
        self.authority_public_key, self.clock = authority_public_key, clock

    def execute(self, task_id, grant, permit, caller_proof):
        """Settle the exact approved order. Competing calls serialize with revocation."""
        with self.ledger.transaction() as db:
            task, order = self.ledger.lookup(db, self.domain, task_id)
            if not order:
                raise Denied("No approved order")
            now = self.clock()
            g = verify_ticket(self.authority_public_key, "grant", grant, task, order, now)
            p = verify_ticket(task.owner, "owner-permit", permit, task, order, now)
            verify(task.buyer, caller_proof, "submit", [grant, permit])
            decision = db.execute("SELECT held FROM task_consent WHERE domain=? AND task=?",
                                  (self.domain, task_id)).fetchone()
            if decision and decision[0]:
                raise Denied("Purchase is on hold")
            payment_id = receipt_id(task, order)
            receipt = {"id": payment_id, "domain": self.domain, "task": task_id,
                       "owner": task.owner, "asset": task.asset, "order": asdict(order)}
            try:
                db.execute("INSERT INTO payments VALUES(?,?,?,?,?,?,?)",
                           (self.domain, task_id, payment_id, g["nonce"], task.owner, p["nonce"], encode(receipt)))
            except sqlite3.IntegrityError as error:
                raise Denied("Order, grant or permit already consumed") from error
            debit = db.execute("""UPDATE balances SET units=units-?
                WHERE account=? AND asset=? AND units>=?""",
                               (order.amount, task.owner, task.asset, order.amount))
            if debit.rowcount != 1:
                raise Denied("Insufficient funds")
            db.execute("""INSERT INTO balances VALUES(?,?,?) ON CONFLICT(account,asset)
                DO UPDATE SET units=units+excluded.units""", (order.recipient, task.asset, order.amount))
            return receipt
