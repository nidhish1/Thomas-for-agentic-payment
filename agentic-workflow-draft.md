# Who Authorized This Purchase? Payment Security in Multi-Agent Commerce

## Abstract

As AI agents begin to transact with one another on behalf of buyers and merchants, a single purchase can span several agents with different permissions. A buyer may authorize one payment to a specific merchant, yet a compromised agent could substitute a different payee, a coordinator could mistake permission to obtain a quote for permission to buy, or a replacement agent could pay an invoice that its predecessor has already settled. Even an accurately transmitted approval can become stale if the user cancels while a payment is in flight. These threats raise a common question for agentic commerce. When a request reaches the payment service, how can it establish that this agent may pay this invoice, that the approval still applies, and that the obligation remains unpaid?

## Introduction

In agentic commerce, AI agents act on behalf of people or businesses. For example, a buyer might ask a shopping agent to compare laptop prices. The agent can contact a seller’s agent for a quote and, if the buyer approves, place the order. Four things can go wrong as the purchase moves from conversation to payment.

1. **Payment details can change.** A buyer approves a $900 payment to one seller, but the invoice passed along for payment lists a different recipient. The buyer can lose the full $900 even though the amount matches the approved price.
2. **An agent can act beyond its permission.** A buyer asks an agent to find the best price. The agent finds a good deal and tells the seller to complete the sale. If the seller treats that message as permission to charge, the buyer pays for a purchase they never approved.
3. **An earlier approval can become stale.** A buyer approves an order, then cancels it while the payment request is still on its way. If the service processing the payment acts on the original approval before it learns of the cancellation, the buyer can still be charged.
4. **One purchase can trigger two payments.** A seller receives payment, but confirmation is delayed. A second agent takes over the order and sends the payment again. If the payment service cannot recognize both requests as attempts to pay the same invoice, the buyer can be charged twice.

## Existing protocols for agentic commerce

Consider what happens when a buyer tells an AI agent, “Find me a laptop under $900.” When the agent contacts a store, the store first needs to know who is contacting it and why. **Visa’s Trusted Agent Protocol** lets the store recognize the agent and verify whether its signed request is for browsing or payment. If the buyer later chooses a laptop, the **Agent Payments Protocol (AP2)** lets the buyer authorize a specific checkout or give the agent permission to buy within stated limits. For a specific checkout, the merchant and payment provider can verify that the purchase and payment refer to the same approved terms. [Visa merchant specification](https://developer.visa.com/docs/trusted-agent-protocol/trusted-agent-protocol-specifications) · [AP2 authorization framework](https://ap2-protocol.org/ap2/agent_authorization/) · [AP2 payment flow](https://ap2-protocol.org/ap2/flows/)

Once the agent places the order, a different question arises. Did the store complete the purchase? The **Universal Commerce Protocol (UCP)** lets the shopping service ask the merchant for the checkout’s status. If the buyer asks to cancel, the shopping service must wait for the merchant to confirm before reporting success. The **Agentic Commerce Protocol (ACP)** covers a related case. If the merchant processed a request but its reply was lost, the agent can repeat the same request using its original identifier and receive the recorded result. [UCP checkout specification](https://ucp.dev/specification/shopping/checkout/) · [ACP retry rules](https://github.com/agentic-commerce-protocol/agentic-commerce-protocol/blob/main/rfcs/rfc.agentic_checkout.md)

## What remains when several agents handle one purchase?

Suppose one agent finds the laptop, another is assigned to pay, and the buyer can cancel through either one. The protocols above give the store evidence about a request and the status of a checkout. The harder question is whether the next request still belongs to the one purchase the buyer intended.

| Buyer’s question | What the protocol settles | What can still go wrong |
| --- | --- | --- |
| **“I asked for quotes. Who decided to buy?”** | Visa can identify the agent making the request. AP2 can establish that the buyer gave an agent permission to spend within specified limits. | Suppose an agent already has a standing allowance for office equipment. A laptop can fit that allowance even though today’s instruction was only to collect quotes. If this purchase requires a separate go-ahead, the service needs evidence that the person or agent authorized to give it actually did so. |
| **“Is this the seller I meant to pay?”** | Once the buyer approves a specific checkout, AP2 lets the service detect a later substitution. | If the wrong seller was already on the checkout when it was approved, the signature preserves that mistake. Catching it requires a check before approval, such as matching the payee against the original purchase order. |
| **“I canceled before I saw a receipt. Was I charged?”** | UCP tells the shopping service to confirm the outcome with the merchant. | The buyer’s cancellation and the agent’s payment request can travel by different routes. The payment may go through while the cancellation is still in transit. The service needs to establish which action took effect first and report that outcome to the buyer. |
| **“If another agent takes over, could I pay twice?”** | ACP handles a retry of the same request. UCP lets the next agent check the original checkout if it has the reference. | A replacement agent might open a fresh checkout. To the store, two checkouts can look like two legitimate orders. The agents need to carry the same purchase reference across the handoff, and the payment service needs to record whether that purchase has been paid. |

These cases lead to a narrower research question. At the moment money moves, can a payment service establish who initiated this particular purchase, who may complete it, whether the approval still holds, and whether the purchase has already been paid?

## Thomas

Thomas is a prototype payment service for purchases carried out by AI agents on a buyer’s behalf. Its job begins when the agents are ready to spend the buyer’s money. In the laptop example, the buyer has approved one invoice from Store A for $900. Thomas decides whether a request to pay that invoice may go through. The prototype moves test credits between accounts in a local ledger.

### Which threats does Thomas cover?

| Buyer’s question | How Thomas handles it |
| --- | --- |
| **I asked for quotes. Can an agent buy the laptop anyway?** | An assignment to find quotes authorizes research. To make a payment, Thomas requires the buyer’s signed approval of the invoice, a purchase request from the agent assigned to initiate the order, and a submission from the agent assigned to pay. |
| **Can someone change Store A or the $900 price after I approve?** | Thomas records the approved invoice and checks the signed payment documents against it. A different seller, amount, item, or invoice fails that check. The buyer still needs to verify the seller before approving the invoice. |
| **What if I cancel while payment is underway?** | Thomas checks the purchase’s cancellation status in the same database transaction that moves the funds. If cancellation takes effect first, the service confirms cancellation and blocks payment. If payment takes effect first, the service returns “already paid” with the receipt. A coordinator can also place a reversible hold on the purchase. |
| **Could a retry charge me twice?** | Thomas allows one payment per registered purchase. Two submissions for that purchase compete for the same ledger entry. After one succeeds, the original receipt can be retrieved. This protection depends on both attempts using the same purchase reference. |

### What is Thomas made of?

Three participants contribute to a purchase. The **owner** is the person whose funds will be spent. The **coordinator** is the agent that assigns the search and later requests the purchase. The **purchasing agent** compares quotes and submits the approved invoice for payment. Each has a separate signing key, so Thomas can verify who took each action.

```mermaid
flowchart TD
    owner["Owner"]
    coord["Coordinator agent"]
    agent["Purchasing agent"]
    subgraph service["Thomas payment service"]
        approval["Registration and buyer approval"]
        issuer["Grant issuer"]
        router["Payment router"]
        ledger[("SQLite ledger")]
    end

    owner -->|"Approves Store A’s $900 invoice"| approval
    approval -->|"Records task and approved invoice"| ledger
    approval -->|"Owner-signed spending permit"| agent
    coord -->|"Signed request to buy"| agent
    coord -.->|"Optional signed hold or release via service"| ledger
    agent -->|"Purchase request and signed application"| issuer
    issuer -->|"Checks task and approved invoice"| ledger
    issuer -->|"Signed grant"| agent
    agent -->|"Signs and submits grant and permit together"| router
    router -->|"Checks holds and records one payment per purchase"| ledger
```

*Figure 1. Thomas payment flow.* The purchasing agent brings two independently signed documents to the router. The router verifies both documents and the agent’s signature, then checks the ledger. For an active, unpaid task with sufficient funds, the buyer’s debit, Store A’s credit, and the receipt are recorded in one transaction.

| Component | What it does in the laptop purchase |
| --- | --- |
| **Registration and buyer approval** | The application registers a purchase reference, the spending limit, and the identities of the owner and both agents. When the owner approves Store A’s invoice, the application records it and uses the owner’s key to sign a spending permit for those exact terms. |
| **Grant issuer** | The issuer checks the coordinator’s signed purchase request, verifies the purchasing agent’s identity, and looks up the approved invoice. If the checks pass, it signs a short-lived grant allowing that agent to submit the purchase. |
| **Payment router** | This is the component that decides whether to move funds. It verifies the issuer’s grant, the owner’s spending permit, and the purchasing agent’s signature over both. It also checks that the purchase is active and the documents are still valid. |
| **Ledger** | The local SQLite database stores the approved invoice, cancellation status, the coordinator’s latest hold or release, balances, and receipt. The router uses one transaction to debit the owner, credit Store A, and record the receipt. If the debit fails, all three changes are rolled back. |

The owner’s permit and the issuer’s grant answer different questions about the same invoice. The permit establishes that the owner agreed to pay Store A $900. The grant establishes that the coordinator requested this purchase and the designated purchasing agent applied to carry it out. The router requires both before settling the invoice.

#### How each flow protects the purchase

Read the diagram from top to bottom. Before the search begins, the application registers the owner, the two agents, and the spending limit under one purchase reference. The coordinator may request a hold at any time. The diagram shows the two outcomes when a hold competes with settlement. Whichever operation commits first determines what the service reports.

```mermaid
sequenceDiagram
    participant O as Owner
    participant C as Coordinator
    participant A as Purchasing agent
    participant I as Grant issuer
    participant R as Payment router
    participant L as Ledger

    rect rgb(235, 244, 252)
        Note over C,A: 1. Authorize the search
        C->>A: Signed assignment to research and prepare
        A->>A: Verify assignment and compare quotes
    end
    rect rgb(239, 247, 236)
        Note over O,L: 2. Approve exact terms
        A-->>O: Present Store A’s invoice for review
        O->>L: Record approval through the application
        O-->>A: Signed spending permit for this invoice
    end
    rect rgb(235, 244, 252)
        Note over C,I: 3. Authorize execution
        C->>A: Signed request to purchase
        A->>I: Request and signed application
        I->>L: Check registered roles, approval and task status
        I-->>A: Short-lived signed grant
    end
    rect rgb(239, 247, 236)
        Note over A,L: 4. Authenticate the submission
        A->>R: Grant and permit, signed together by the agent
        R->>L: Begin settlement and read task status and invoice
        R->>R: Verify signatures, terms and expiry
    end
    rect rgb(255, 246, 225)
        Note over R,L: 5. Check the recorded decision before moving funds
        R->>L: Read latest hold or release in the settlement transaction
    end
    rect rgb(241, 237, 250)
        Note over R,L: 6. Settle once for this purchase
        alt Hold or cancellation already recorded
            R-->>A: Payment denied, no debit
        else Purchase active and unpaid
            R->>L: Commit debit, credit and receipt together
            R-->>A: Return receipt after commit
            opt Coordinator subsequently requests a hold
                C->>L: Submit signed hold through payment service
                L-->>C: Already paid, with original receipt
            end
        end
    end
```

| Flow | Threat | How the check protects the buyer |
| --- | --- | --- |
| **1. Authorize the search** | An agent treats “find a laptop” as permission to buy. | The signed assignment covers research and preparation. Submitting it to the payment router cannot release funds. |
| **2. Approve exact terms** | Someone changes Store A to Store B or raises the price after approval. | The application records the exact invoice. The owner signs a permit naming the seller, item, amount, purchase reference, and purchasing agent. At submission, the router rejects a mismatch. |
| **3. Authorize execution** | A purchasing agent decides on its own to use an approved invoice. | The issuer requires a signed request from the registered coordinator and a signed application from the assigned purchasing agent. Only then can it issue the grant. |
| **4. Authenticate the submission** | Someone obtains the grant and permit and tries to spend them. | The router requires the designated purchasing agent’s signature over both documents. It verifies the issuer’s and owner’s signatures and rejects expired documents or terms that differ from the recorded order. |
| **5. Check the latest decision** | An agent submits a still-valid grant after the purchase is paused or canceled. | The router checks the ledger in the transaction that moves the funds. A confirmed hold blocks payment until a newer signed release arrives. A permanent cancellation blocks further settlement. |
| **6. Settle once for this purchase** | Two submissions reach the router after a delayed confirmation. | The ledger allows one payment per registered purchase and commits the debit, credit, and receipt together. A later attempt for the same reference is rejected, and the original receipt is available for lookup. |

**Restart recovery in the accounts-payable application.** On restart, the application looks up the original purchase reference. A completed purchase returns its receipt. For an unpaid reservation, the application verifies the invoice against the saved terms, obtains fresh finance approval, and uses the original signing identities to resume. Older unpaid reservations whose keys were discarded go to manual review. The demo keeps the keys in an owner-only, unencrypted file alongside the ledger.

## Where Thomas fits in an agentic checkout

Thomas could sit behind a merchant’s existing checkout API. The shopping platform would continue to speak UCP or ACP to the merchant. Inside the merchant’s payment service, an adapter would link the checkout to the corresponding Thomas purchase and verify that the payee, amount, and currency agree. This is a proposed architecture. The prototype implements Thomas signatures and local settlement. Native protocol adapters and live processor settlement remain to be built and tested.

```mermaid
flowchart TB
    subgraph platform["Buyer’s shopping platform"]
        agents["Coordinator and purchasing agent"]
        wallet["Buyer approval interface or wallet"]
    end
    subgraph merchant["Store A"]
        checkout["Checkout API · UCP or ACP"]
        adapter["Proposed checkout adapter"]
        thomas["Thomas grant issuer and payment router"]
        ledger[("Purchase ledger")]
        connector["Proposed processor connector"]
    end
    processor["External payment processor"]

    agents -->|"1 · Prepare checkout"| checkout
    checkout -->|"2 · Present exact terms"| wallet
    wallet -->|"2 · Supply signed approval"| adapter
    checkout -->|"3 · Supply checkout ID and terms"| adapter
    adapter -->|"3 · Link approval to one purchase"| thomas
    agents <-->|"4 · Request grant and submit signed payment"| thomas
    thomas <-->|"5 · Check hold and reserve payment as pending"| ledger
    thomas -->|"6 · Authorize dispatch"| connector
    connector <-->|"6 · Submit charge or look up its status"| processor
    connector -->|"7 · Record processor outcome"| ledger
    connector -->|"7 · Report payment status"| checkout
```

*Figure 2. Proposed integration for a $900 laptop purchase. Arrows with the same number belong to the same step.*

1. **Prepare the checkout.** The purchasing agent asks Store A for a checkout for the laptop. The store exposes its checkout through UCP or ACP. If Store A uses Visa TAP, it can also verify the agent’s identity and stated purpose. At this point the buyer has only requested a quote. [UCP checkout](https://ucp.dev/specification/shopping/checkout/) · [ACP checkout](https://github.com/agentic-commerce-protocol/agentic-commerce-protocol/blob/main/rfcs/rfc.agentic_checkout.md) · [Visa TAP](https://developer.visa.com/docs/trusted-agent-protocol/trusted-agent-protocol-specifications)
2. **Approve the exact purchase.** The buyer sees the laptop, Store A as the seller, and the $900 total. In a checkout that uses AP2, the wallet supplies the signed checkout and payment mandates. The owner also signs the Thomas spending permit for those terms. [AP2 payment flow](https://ap2-protocol.org/ap2/flows/)
3. **Link the approval to one order.** Store A’s adapter verifies the approval evidence against the merchant’s checkout, including the seller, item, invoice, currency, and amount. It links the checkout ID to one Thomas purchase reference. Every subsequent request for this order carries that reference.
4. **Verify who may pay.** The coordinator signs a request to proceed. The designated purchasing agent uses that request to obtain a grant from Thomas, then signs the grant and the owner’s permit together and submits them. Thomas rejects a submission signed by a different agent.
5. **Check whether payment should proceed.** Thomas checks the approved terms and the latest hold or cancellation in the ledger. A confirmed hold blocks dispatch. If this purchase already has a payment record, the service returns its status. Otherwise, the proposed live integration records the authorized payment as *pending* in the same transaction, so a concurrent request cannot start a second charge.
6. **Send the charge once.** The connector sends the $900 charge to the processor with a stable payment key tied to the purchase. If the reply goes missing, it looks up the original transaction. Any safe retry uses the same key.
7. **Tell the buyer what happened.** The connector records the processor’s result and passes it back to checkout. Store A reports *paid* only after the processor confirms payment. While the outcome is unknown, the buyer sees *pending*, and an agent taking over can check the same purchase reference.

## Evaluation

We tested Thomas with local credits and used the buyer’s balance, seller’s balance, and receipt to determine whether a payment went through. All 24 automated tests passed. The verdicts below describe how Thomas handled each payment scenario.

| What Thomas needs to handle | How we tested it | Verdict | What Thomas did |
| --- | --- | --- | --- |
| Pay only the approved invoice | Changed the seller, price, item, invoice number, or order reference after approval. | **Pass** | Rejected every tested change. |
| Allow only the assigned agent to pay, and only when instructed | Tried paying with a different agent. Separately, had the assigned agent request payment without the coordinator’s instruction. | **Pass** | Rejected both attempts. The properly authorized purchase went through. |
| Stop a canceled purchase | Recorded a cancellation after the grant was issued but before payment. | **Pass** | Rechecked the ledger and blocked the charge despite the earlier grant. |
| Honor a coordinator’s hold | Applied the same nine consent schedules to shared decisions and asynchronous updates. | **Pass with shared decisions** | In each of two runs, the router settled all 3 permitted payments and denied all 6 disallowed payments. With asynchronous updates alone, 1 of the 6 disallowed payments still settled because the hold had not arrived. |
| Prevent a second charge for the same purchase | Sent 16 competing requests for one purchase in each of 32 trials, then reopened the database and retried. | **Pass** | Settled once in every trial. Rejected all 480 duplicate requests and all 32 later retries. |
| Recover an interrupted purchase | Restarted new-format reservations and completed payments. Separately, interrupted real application processes after registration, approval, or settlement and retried from two concurrent workers. | **Pass for recoverable reservations** | With fresh finance approval, 20 of 20 unpaid reservations settled once. All 20 paid cases returned the original receipt. All 20 legacy reservations with missing keys went to review without a debit. |

### Performance benchmarks

| What we measured | How we measured it | Result |
| --- | --- | --- |
| Time added by the issuer’s grant | Timed the same purchase with and without the grant, keeping the consent check in both versions. | The grant added a median **0.66 ms** in the first run and **0.57 ms** in the repeat. |
| Capacity of one payment ledger | Submitted distinct, approved purchases with 1 to 16 workers sharing one ledger. | **All 6,400 settled.** Throughput fell from **1,525–1,529 payments/s** with one worker to **217–223** with sixteen workers competing to write to the ledger. |

## Limitations

**Invoice accuracy.** If a buyer approves a $900 invoice that names the wrong seller, Thomas can send the full amount to that seller. The signature confirms which invoice the buyer approved. Verifying who is owed the money requires a separate check against trusted purchasing records.

**Duplicate orders.** Thomas uses the order reference to recognize a retry. If one agent orders a laptop and a second agent opens a new order for the same laptop, the two references can make a single intended purchase look like two valid orders. Both can be paid.

**Late cancellations.** A payment can settle while the buyer’s request to stop it is still on its way. Once Thomas confirms a hold, it blocks payment until the hold is released. If the payment has already settled, Thomas returns the receipt.

**Lost signing keys.** After a restart, Thomas can retrieve the receipt for a completed payment. Finishing an unpaid order requires the original signing keys and fresh approval. If the keys are lost, the order stays unpaid until someone reviews it.

**Local testing.** We tested Thomas on one computer using scripted agents and test credits. The reported speeds measure local settlement. How an AI agent interprets a real buyer’s instructions, how long a bank takes to settle a payment, and what happens if its confirmation goes missing remain open questions.

## Test case reference

All 24 automated tests passed on rerun. Each row identifies one test method, the condition it exercised, and the observation required for a pass. The repeated experiments behind the benchmark figures are listed separately below.

### Purchase authorization and settlement

| Test case | Setup or action | Observed result |
| --- | --- | --- |
| 1. Enrollment | Register a malformed key or reuse the owner’s key for the coordinator under a different text encoding. | Invalid and duplicate keys were rejected. A differently encoded, genuinely distinct coordinator key was accepted. |
| 2. Older task records | Settle a purchase, then load a historical policy whose owner and coordinator have the same underlying key. | The service refused a new approval under that policy and returned the original receipt. |
| 3. Research permission | Assign research to the purchasing agent, try the assignment with a different recipient, then request a grant before owner approval. | Only the assigned agent accepted the research task. No grant was issued and the owner kept all 150 credits. |
| 4. Who may initiate or apply | Use the wrong agent to sign the research assignment, initiate the purchase, or apply for the grant. | Each operation was denied when its signer did not match the registered role. |
| 5. Independent approvals | Omit or swap the grant and permit, use a permit from the coordinator, or submit from the wrong agent. | Every submission was denied. The ledger contained zero receipts and the owner retained 150 credits. |
| 6. Exact invoice and router | Change the seller, amount, invoice number, item, or order reference. Separately, present a permit issued for another router domain. | Each changed order failed issuance and settlement checks. The other-domain permit also failed settlement. |
| 7. Spending cap and immutable order | Propose 101 credits under a 100-credit cap, zero, a negative value, a fraction, or a Boolean. Then try to reduce the amount of an already approved order. | All invalid amounts were rejected. Even the lower amount required a different approval because the original order was fixed. |
| 8. Expiry of either document | Submit a permit expiring at the current instant, then advance the clock to the grant’s deadline. | Settlement was denied in both cases. |
| 9. Revocation after issuance | Obtain a valid grant and permit, revoke the task, then submit the original documents. | The router rejected the revoked task. Balances stayed unchanged and no receipt was created. |
| 10. Concurrent settlement and restart | Submit 16 requests using two eligible grants for one 90-credit order. Reopen the database and retry. | One payment succeeded. After restart the retry was denied, with one receipt, 60 credits left for the owner, and 90 credited to the seller. |
| 11. Signed holds and releases | Try a hold signed by the purchasing agent. Record coordinator hold revision 2 twice, try older or conflicting releases, then release at revision 3. | The wrong signer and stale releases were rejected. The hold blocked the charge. Revision 3 allowed payment, and a subsequent hold returned the receipt. |
| 12. Hold racing payment | Submit a payment and a signed hold concurrently for the same invoice. | If the service confirmed the hold, no debit occurred. If payment won, the hold returned “already paid” with the same receipt and there was one debit. |
| 13. Cancellation outcome | Cancel an unknown purchase, then cancel a different purchase after it has settled. | The first response was “unknown.” The second was “already paid” and included the original receipt. |
| 14. Rollback after insufficient funds | Attempt a 90-credit purchase with 50 credits. Restore the balance to 100 and retry with the same signed documents. | The failed attempt left 50 credits and zero receipts. The retry settled and produced a receipt for the approved order. |

### Time boundaries and independent purchases

| Test case | Setup or action | Observed result |
| --- | --- | --- |
| 15. Last valid second | Submit a 40-credit payment at time 1059 with a grant expiring at 1060. | The purchase settled once, leaving 60 credits with the owner and 40 with the seller. |
| 16. At and after the deadline | Submit at 1060 and again at 1061 using the same grant. | Both attempts were denied. The owner retained 100 credits and no receipt was recorded. |
| 17. Revocation scope | Register two purchases for the same owner and revoke only the first. | The first produced no debit. The second settled and its receipt named its own invoice. |
| 18. Revocation after payment | Settle a purchase, save the receipt, then revoke the task. | The original receipt remained retrievable and the ledger still showed exactly one payment. |

### Authority to publish consent

| Test case | Setup or action | Observed result |
| --- | --- | --- |
| 19. Coordinator identity | In the experimental consent mechanism, submit a release first as the purchasing agent and then as the enrolled coordinator. | The first update was denied and left the consent table empty. The coordinator’s update was accepted. |

### Invoice payment and crash recovery

| Test case | Setup or action | Observed result |
| --- | --- | --- |
| 20. Receipt after restart | Approve a $1,074 invoice, restart without a new approval, then submit a different invoice number for the same purchase order. | Restart returned the original receipt without prompting. The seller received $1,074 once and the replacement invoice was held. |
| 21. Concurrent recovery | Stop the application immediately after registration, approval, or settlement. At each point launch two recovery workers with finance approval. | Both workers returned the same receipt. At each interruption point there was one payment, $176 left with the buyer, and $1,074 with the seller. |
| 22. Fresh approval and unchanged invoice | Interrupt after approval. Decline the retry, try an altered invoice number, then approve the original invoice again. | The first two retries left no receipt. Fresh approval of the original invoice released $1,074. |
| 23. Revocation during recovery | Interrupt after approval, revoke the purchase, then restart with a new finance approval. | The application held the invoice for review and the purchase remained unpaid. |
| 24. Overbilling and decline | Try an invoice for 13 units against 12 ordered and received. Decline the correct invoice, then approve it on a later run. | The overbill went to review. Declining left no receipt, and the later approval settled $1,074. |

### References for the evaluation experiments

| Experiment | Cases and evidence |
| --- | --- |
| **Authority to pay** | Twelve combinations varied who signed, whether the coordinator initiated or withdrew, and whether the task was revoked. Three additional cases covered possession of the permit alone, a missing permit, and an expired grant. Each record contains the decision, balances, and receipt count for each policy. |
| **Changes in consent** | The nine schedules covered no initiation, release, a queued hold, a recorded hold, an older release arriving late, a hold after settlement, a newer release, permanent revocation, and expiry. Compare the shared-decision and asynchronously delivered outcomes for the same schedule. |
| **Duplicate payment** | For each of 32 purchases, 16 submissions competed to pay and a final retry followed a database restart. Each trial records the number of successful payments, duplicate rejections, and final balances. |
| **Restart recovery** | Each run repeated four initial states ten times: new purchase, current unpaid reservation, completed payment, and legacy reservation with missing keys. The records show the before-and-after payment count, seller balance, receipt, and application outcome. |
| **Grant cost and router capacity** | Grant cost used 240 matched purchases per run. Capacity used five trials of 128 distinct purchases at each of 1, 2, 4, 8, and 16 workers per run. The timing observations and ledger totals support the performance table. |
