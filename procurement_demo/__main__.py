"""Run the procurement example with python -m procurement_demo."""
import argparse
import json
import subprocess
import sys
from contextlib import ExitStack
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory

from bounded_authority import (
    Authority, Denied, Identity, Ledger, Order, Router, Task, spending_permit, timestamp,
)

UNIT = 1_000_000
DOMAIN = "local:procurement/router-1"


class Worker:
    def __init__(self, role):
        self.child = subprocess.Popen([sys.executable, "-m", "procurement_demo.workers", role],
                                      stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.public_key = json.loads(self.child.stdout.readline())["key"]

    def call(self, command, **args):
        self.child.stdin.write(json.dumps({"command": command, "args": args}) + "\n")
        self.child.stdin.flush()
        response = json.loads(self.child.stdout.readline())
        if "error" in response:
            raise Denied(response["error"])
        return response["result"]

    def sign_consent(self, purpose, body):
        if purpose != "consent-update":
            raise ValueError("Expected a coordinator consent decision")
        return self.call("consent", revision=body["revision"], held=body["held"])["sig"]

    def close(self):
        self.child.stdin.close()
        self.child.wait()
        self.child.stdout.close()


def run(path, approval, *, hold_before_settlement=False):
    # The host owns enrollment, the approval UI, the ledger and its service keys.
    owner, issuer = Identity(), Identity()
    ledger = Ledger(path)
    authority = Authority(ledger, DOMAIN, issuer)
    router = Router(ledger, DOMAIN, issuer.public_key)
    with ExitStack() as stack:
        coordinator = Worker("coordinator")
        stack.callback(coordinator.close)
        buyer = Worker("buyer")
        stack.callback(buyer.close)

        task = Task(DOMAIN, "T42", owner.public_key, coordinator.public_key, buyer.public_key,
                    "demo-USDC", 100 * UNIT)
        ledger.register(task)
        ledger.fund(task.owner, task.asset, 150 * UNIT)
        for agent in (coordinator, buyer):
            agent.call("configure", task=asdict(task), authority_key=issuer.public_key)
        print("Alice authorized research and purchase preparation for task T42.")
        delegation = coordinator.call("delegate")
        catalog = [Order("O51", "Refurbished laptop", "INV51", "Vendor Y", 105 * UNIT),
                   Order("O42", "Refurbished laptop", "INV42", "Vendor X", 100 * UNIT)]
        proposal = buyer.call("research", delegation=delegation, quotes=[asdict(q) for q in catalog])
        order = Order(**proposal)
        print(f"Buyer verified the delegation and compared {len(catalog)} catalog quotes.")
        print(f"Approval requested for {task.task_id}/{order.order_id}: {order.item}, "
              f"{order.amount // UNIT} {task.asset} to {order.recipient}, invoice {order.invoice}.")
        if approval == "ask":
            accepted = input("Approve this exact simulated purchase? [y/N] ").strip().lower() in ("y", "yes")
        else:
            accepted = approval == "approve"
            print(f"Scripted owner decision: {approval}.")
        if not accepted:
            print("Owner declined. No payment recorded.")
            return

        ledger.record_approval(task, order)
        permit = spending_permit(owner, task, order, timestamp() + 180)
        request = coordinator.call("initiate", proposal=proposal)
        proof = buyer.call("apply", request=request)
        grant = authority.issue(task.task_id, request, proof)
        print("Authority verified the coordinator, buyer and stored approval, then issued its grant.")
        if hold_before_settlement:
            outcome = ledger.decide_consent(task.domain, task.task_id, True, coordinator.sign_consent, revision=1)
            print(f"Coordinator decision acknowledged: {outcome['status']}.")
        proof = buyer.call("submit", grant=grant, permit=permit)
        try:
            receipt = router.execute(task.task_id, grant, permit, proof)
        except Denied as error:
            if not hold_before_settlement or str(error) != "Purchase is on hold":
                raise
            print(f"Settlement denied: {error}")
            return
        # Simulated vendor reconciles the stored receipt against its own invoice.
        paid = ledger.receipt(receipt["id"])
        if paid["order"] != asdict(catalog[1]) or paid["asset"] != "demo-USDC":
            raise RuntimeError("Vendor invoice mismatch")
        print(f"Vendor X matched the payment to INV42. Order accepted. Delivery pending.\nReceipt {paid['id']}")


def main():
    p = argparse.ArgumentParser(description="Two agents purchase equipment using a local demo ledger.")
    p.add_argument("--approval", choices=["ask", "approve", "decline"], default="approve",
                   help="use ask for an interactive owner decision (default: scripted approval)")
    p.add_argument("--hold-before-settlement", action="store_true",
                   help="record a coordinator hold after grant issuance")
    p.add_argument("--ledger", type=Path, help="retain the run in a new SQLite file")
    args = p.parse_args()
    if args.ledger:
        try:
            args.ledger.touch(exist_ok=False)
        except FileExistsError:
            p.error("--ledger requires a new path; existing runs are preserved")
        run(args.ledger, args.approval, hold_before_settlement=args.hold_before_settlement)
    else:
        with TemporaryDirectory() as folder:
            run(Path(folder) / "orders.sqlite", args.approval, hold_before_settlement=args.hold_before_settlement)


if __name__ == "__main__":
    main()
