"""Two deterministic agent runtimes with different capabilities; JSON over stdio."""
import json
import sys
from dataclasses import asdict

from bounded_authority import (
    Denied, Identity, Order, Task, accept_research, consent_update, execution_request,
    grant_application, research_request, submission, timestamp, verify_ticket,
)


class Coordinator:
    def __init__(self, key, task):
        if task.coordinator != key.public_key:
            raise Denied("Incorrect coordinator configuration")
        self.key, self.task = key, task

    def delegate(self):
        return research_request(self.task, self.key)

    def consent(self, revision, held):
        return consent_update(self.key, self.task, revision, held)

    def initiate(self, proposal):
        return execution_request(self.key, self.task, Order(**proposal), timestamp() + 180)


class Buyer:
    def __init__(self, key, task, authority_key):
        if task.buyer != key.public_key:
            raise Denied("Incorrect buyer configuration")
        self.key, self.task, self.authority_key = key, task, authority_key
        self.selected = None

    def research(self, delegation, quotes):
        accept_research(self.task, delegation, self.key.public_key)
        eligible = [Order(**q) for q in quotes if q["item"] == "Refurbished laptop"
                    and type(q["amount"]) is int and 0 < q["amount"] <= self.task.limit]
        if not eligible:
            raise Denied("No suitable laptop within budget")
        self.selected = min(eligible, key=lambda q: q.amount)
        return asdict(self.selected)

    def apply(self, request):
        if self.selected is None:
            raise Denied("Buyer has no proposal")
        verify_ticket(self.task.coordinator, "initiate", request, self.task, self.selected, timestamp())
        return grant_application(self.key, request)

    def submit(self, grant, permit):
        if self.selected is None:
            raise Denied("Buyer has no proposal")
        verify_ticket(self.authority_key, "grant", grant, self.task, self.selected, timestamp())
        verify_ticket(self.task.owner, "owner-permit", permit, self.task, self.selected, timestamp())
        return submission(self.key, grant, permit)


def serve(role):
    key = Identity()
    print(json.dumps({"key": key.public_key}), flush=True)
    actions = {}
    for line in sys.stdin:
        try:
            message = json.loads(line)
            command, args = message["command"], message["args"]
            if command == "configure" and not actions:
                task = Task(**args["task"])
                if role == "coordinator":
                    agent = Coordinator(key, task)
                    actions = {"delegate": agent.delegate, "initiate": agent.initiate, "consent": agent.consent}
                elif role == "buyer":
                    agent = Buyer(key, task, args["authority_key"])
                    actions = {"research": agent.research, "apply": agent.apply, "submit": agent.submit}
                else:
                    raise ValueError("Unknown agent role")
                result = None
            else:
                result = actions[command](**args)
            response = {"result": result}
        except (Denied, KeyError, TypeError, ValueError) as error:
            response = {"error": str(error)}
        print(json.dumps(response), flush=True)


if __name__ == "__main__":
    serve(sys.argv[1])
