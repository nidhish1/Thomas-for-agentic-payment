"""Trusted local store. Each write opens its own SQLite transaction."""
import json
import sqlite3
from contextlib import contextmanager
from dataclasses import asdict

from .messages import Denied, Order, Task, encode, load_public_key, verify


def validate_role_keys(task):
    keys = (task.owner, task.coordinator, task.buyer)
    material = {load_public_key(key).public_bytes_raw() for key in keys}
    if len(material) != len(keys):
        raise ValueError("Owner, coordinator and buyer require separate keys")


class Ledger:
    def __init__(self, path):
        self.path = path
        with self.transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS tasks (
                domain TEXT, id TEXT, policy BLOB NOT NULL, approved BLOB,
                revoked INTEGER DEFAULT 0, PRIMARY KEY(domain,id))""")
            db.execute("""CREATE TABLE IF NOT EXISTS task_consent (
                domain TEXT, task TEXT, revision INTEGER NOT NULL, held INTEGER NOT NULL,
                PRIMARY KEY(domain,task))""")
            db.execute("""CREATE TABLE IF NOT EXISTS balances (
                account TEXT, asset TEXT, units INTEGER NOT NULL
                CHECK(typeof(units)='integer' AND units>=0), PRIMARY KEY(account,asset))""")
            db.execute("""CREATE TABLE IF NOT EXISTS payments (
                domain TEXT, task TEXT, id TEXT PRIMARY KEY, grant_nonce TEXT,
                owner TEXT, permit_nonce TEXT, details BLOB NOT NULL,
                UNIQUE(domain,task), UNIQUE(domain,grant_nonce), UNIQUE(domain,owner,permit_nonce))""")

    @contextmanager
    def transaction(self):
        db = sqlite3.connect(self.path, timeout=10)
        try:
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        finally:
            db.close()  # Any uncommitted transaction rolls back.

    def register(self, task):
        if (type(task.limit) is not int or not 0 < task.limit <= 2**63 - 1
                or not all((task.domain, task.task_id, task.asset))):
            raise ValueError("Task requires a domain, ID, asset and positive integer limit")
        validate_role_keys(task)
        with self.transaction() as db:
            db.execute("INSERT INTO tasks(domain,id,policy) VALUES(?,?,?)",
                       (task.domain, task.task_id, encode(asdict(task))))

    @staticmethod
    def lookup(db, domain, task_id):
        row = db.execute("SELECT policy,approved,revoked FROM tasks WHERE domain=? AND id=?",
                         (domain, task_id)).fetchone()
        if not row or row[2]:
            raise Denied("Task is unknown or revoked")
        task = Task(**json.loads(row[0]))
        try:
            validate_role_keys(task)  # Older ledgers may predate byte-level enrollment checks.
        except ValueError as error:
            raise Denied("Invalid enrolled role keys") from error
        return task, Order(**json.loads(row[1])) if row[1] else None

    def record_approval(self, task, order):
        """Trusted owner-facing control plane only. One immutable order per task."""
        if (type(order.amount) is not int or not 0 < order.amount <= task.limit
                or not all(isinstance(s, str) and s.strip() for s in
                           (order.order_id, order.item, order.invoice, order.recipient))
                or order.recipient == task.owner):
            raise Denied("Order is incomplete or outside task policy")
        with self.transaction() as db:
            stored, approved = self.lookup(db, task.domain, task.task_id)
            if stored != task or (approved and approved != order):
                raise Denied("Task policy or previously approved order differs")
            db.execute("UPDATE tasks SET approved=? WHERE domain=? AND id=?",
                       (encode(asdict(order)), task.domain, task.task_id))

    def set_consent(self, domain, task_id, update):
        """Acknowledge a coordinator decision only after ordering it against settlement."""
        with self.transaction() as db:
            task, _ = self.lookup(db, domain, task_id)
            if not isinstance(update, dict) or not isinstance(update.get("body"), dict):
                raise Denied("Missing consent decision")
            body = update["body"]
            verify(task.coordinator, update.get("sig"), "consent-update", body)
            revision, held = body.get("revision"), body.get("held")
            if (body.get("domain") != domain or body.get("task") != task_id
                    or type(revision) is not int or not 0 < revision < 2**63 or type(held) is not bool):
                raise Denied("Invalid consent decision")
            paid = db.execute("SELECT details FROM payments WHERE domain=? AND task=?",
                              (domain, task_id)).fetchone()
            if paid:
                return {"status": "already_paid", "receipt": json.loads(paid[0])}
            return self._record_consent(db, domain, task_id, revision, held)

    def decide_consent(self, domain, task_id, held, sign_decision, *, revision):
        """Commit a coordinator decision before notification. Retry with the same revision."""
        if type(held) is not bool or type(revision) is not int or not 0 < revision < 2**63:
            raise ValueError("Expected a boolean decision and a positive integer revision")
        body = {"domain": domain, "task": task_id, "revision": revision, "held": held}
        signature = sign_decision("consent-update", dict(body))
        return self.set_consent(domain, task_id, {"body": body, "sig": signature})

    @staticmethod
    def _record_consent(db, domain, task_id, revision, held):
        previous = db.execute("SELECT revision,held FROM task_consent WHERE domain=? AND task=?",
                              (domain, task_id)).fetchone()
        if previous and (revision < previous[0] or (revision == previous[0] and held != previous[1])):
            raise Denied("Stale or conflicting consent revision")
        db.execute("INSERT OR REPLACE INTO task_consent VALUES(?,?,?,?)",
                   (domain, task_id, revision, held))
        return {"status": "held" if held else "released", "revision": revision}

    def revoke(self, task):
        with self.transaction() as db:
            paid = db.execute("SELECT details FROM payments WHERE domain=? AND task=?",
                              (task.domain, task.task_id)).fetchone()
            if paid:
                return {"status": "already_paid", "receipt": json.loads(paid[0])}
            result = db.execute("UPDATE tasks SET revoked=1 WHERE domain=? AND id=?",
                                (task.domain, task.task_id))
            return {"status": "canceled" if result.rowcount else "unknown"}

    def fund(self, account, asset, units):
        """Initialize a local test balance once. No external payment provider."""
        if type(units) is not int or not 0 <= units <= 2**63 - 1:
            raise ValueError("Invalid initial balance")
        with self.transaction() as db:
            db.execute("INSERT INTO balances VALUES(?,?,?)", (account, asset, units))

    def receipt(self, payment_id):
        with self.transaction() as db:
            row = db.execute("SELECT details FROM payments WHERE id=?", (payment_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def receipt_for_task(self, domain, task_id):
        """Look up a committed settlement using the application's stable task ID."""
        with self.transaction() as db:
            row = db.execute("SELECT details FROM payments WHERE domain=? AND task=?",
                             (domain, task_id)).fetchone()
        return json.loads(row[0]) if row else None
