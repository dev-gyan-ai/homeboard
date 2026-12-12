# S6-007: Optional card-fee pass-through and the platform application fee

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S6 / Phase 1 MVP build ("Get paid") |
| MVP module | M12 Online payments |
| Size | M |
| Dependencies | S6-006 |
| Branch | `ticket/S6-007-card-fee-pass-through-and-application-fee` |

---

## User story
As a **builder owner**, I want **the option to pass card processing fees on to my client, and to see exactly what fees apply**, so that **I decide who pays for cards and there are no hidden costs**.

## Context
MVP spec M12: "Option to pass card fees on to the client" and "Platform revenue: an optional small application fee per transaction on top of Stripe fees." Mission promise 5: honest, transparent pricing, no hidden fees. Recommended defaults: pass-through off; platform application fee 0 % at launch (the plan price pays for the platform), controlled by a platform-level setting that builders cannot edit but can always see when above zero. Money-handling and legal text are human decisions: card surcharging is restricted in some US states and by card-network rules, so the human confirms the wording and the default before the setting is allowed in live mode (Phase 2). Test mode only now. Touches the Payments settings screen, session creation and the payment fields built in S6-006, so it is built after it. Build with developer agents on opus (money).

## Acceptance criteria
- [ ] AC1: Given an Owner on Settings > Payments with an active connected account, then a "Pass card fees to my client" switch (default off) is shown with plain text: what the client will see, that bank (ACH) payments carry no fee, and a note to check local rules. Only the Owner (`billing.manage`) can change it; others get 403; the change is audited.
- [ ] AC2: Given the switch is off, then the client pays exactly the invoice balance by either method, and nothing else changes.
- [ ] AC3: Given the switch is on, then before going to Stripe the client chooses "Pay by bank transfer (no fee)" or "Pay by card (fee $X)". The card fee is calculated so the builder receives the full balance after card processing, using configured card rate and fixed amount (defaults 2.9 % + 0.30 USD, set in platform settings) rounded half-up to 2 decimals. Example: balance 1,000.00 gives a fee of 30.18 ((1,000.00 + 0.30) / 0.971 - 1,000.00 = 30.175 rounded half-up) and the client pays 1,030.18 by card. The fee is shown as its own line, on the Checkout page and on the receipt, and the invoice total and balance are not changed by it.
- [ ] AC4: Settlement (S6-006 AC34): the payment stores the invoice portion and the fee portion separately; the invoice balance reduces only by the invoice portion; the fee is never shown as income on the invoice or in "invoiced vs paid" (S6-004 Part C).
- [ ] AC5: Application fee: given a platform setting in basis points (default 0), when above zero, then each Checkout includes an application fee of amount x rate rounded half-up to 2 decimals on the invoice portion; the fee is stored on the payment; the Owner sees a read-only line "Platform fee: X % per online payment" in Settings > Payments. At 0 nothing is shown. A unit test shows 50 bps on 2,500.00 is 12.50 and on 0.01 is 0.00.
- [ ] AC6: The application fee setting cannot be changed through any builder or client endpoint; only environment configuration changes it, and a restart is required; a test asserts no endpoint writes it.
- [ ] AC7: Edge cases: a very small balance (0.01) and a very large balance (999,999.99) calculate without overflow or float error; the card fee on a balance of 0.00 is not requested; the switch turning on or off while a session is open does not alter that open session, only new ones.
- [ ] AC8: Disclosure: the client portal and invoice PDF text ("Card payments include a processing fee of $X") appear only when the switch is on and online payments are active.
- [ ] AC9: Tenancy: settings belong to the organization (another organization gets 404); registered in the isolation registry.
- [ ] AC10: Mobile: the settings switch and the client's payment-method choice are usable at 375 px with 44 px targets.

## Notes (decided by the human, 2026-12-12)
- **Platform application fee: 0 %** (decided by the human, 2026-12-12). Configured as `PLATFORM_APPLICATION_FEE_BPS=0` in every environment; at 0 no `application_fee_amount` is sent to Stripe and no "Platform fee" line is shown (AC5). The non-zero path stays built and unit-tested (AC5 50 bps example) so a later human decision needs only an env change, never code.
- Fee pass-through stays test-mode only until a lawyer reviews the card surcharging rules, before Phase 2 (live mode).

## Out of scope
- Different fees by amount or plan, builder-editable platform fee, ACH fee pass-through, sales tax on fees, fee reports, live-mode legal review (human, Phase 2).

## Dependencies
- **Depends on:** S6-006 (settings screen, session creation, payment fields).
- **Blocks:** nothing (the demo e2e S6-016 uses defaults, fee off).
- **Can be built in parallel with:** subs track (S6-008, S6-009, S6-010), billing track (S6-011 to S6-015), S6-014. Not with S6-006 (shared files).

---

## Technical approach
*(cto-architect)*

Built after S6-006 on the same files (sequential, never in parallel with it). Opus (money). Owns `payments/fees.py`, `CardFeeSettingSlot.tsx`, `tests/payments/test_fees*.py`, section `payments_fees.py`; edits S6-006's `connect/router.py`, `connect/service.py`, `checkout/service.py`, `checkout/router.py`, `PaySlot.tsx`, S6-003's PDF render key and template, and the receipt template.

### Data / migrations
None. `connected_accounts.pass_card_fees*` (S6-006) and `payments.card_fee_amount` / `application_fee_amount` (S6-004) and `checkout_sessions.card_fee_amount` / `application_fee_amount` (S6-006) already exist. Card rate, fixed fee and platform basis points come only from env settings (`CARD_FEE_PERCENT`, `CARD_FEE_FIXED`, `PLATFORM_APPLICATION_FEE_BPS`, S6-001). **Human decision 2026-12-12: the platform fee is 0 %**, so `PLATFORM_APPLICATION_FEE_BPS=0` is the settings default, the `.env.example` value and the value for every deployed environment; the setting validates `0 <= bps <= 1000`. With 0, `application_fee()` is never called by checkout (no `payment_intent_data.application_fee_amount`, stored `application_fee_amount = 0.00`) and `FeesOut.platform_fee_label` is null. The > 0 path is covered only by unit and fake-Stripe tests (settings overridden in the test), never enabled in an environment without a new human decision. Card-fee pass-through remains test-mode only until a lawyer reviews surcharge rules (live keys are refused anyway, DR-0025).

### Backend
**`payments/fees.py` (pure; Decimal only; `localcontext(prec=34)` for the division):**
```python
def card_fee_gross_up(balance: Decimal, *, percent: Decimal, fixed: Decimal) -> Decimal
    # balance > 0 else ValueError; round_half_up((balance + fixed) / (1 - percent/100) - balance)
    # 1,000.00 at 2.9 % + 0.30 -> 1000.30 / 0.971 = 1030.1750… -> fee 30.18 (Stripe's fee on 1,030.18 is 30.18, so the builder nets 1,000.00)
def application_fee(amount: Decimal, *, bps: int) -> Decimal      # round_half_up(amount * bps / 10000); 50 bps: 2,500.00 -> 12.50, 0.01 -> 0.00
@dataclass(frozen=True) class PaymentQuote: method: PaymentMethod | None; invoice_amount; card_fee_amount; application_fee_amount; amount_total
def quote(balance: Decimal, *, method: Literal["card","ach"] | None, pass_card_fees: bool, settings) -> PaymentQuote
```
- `checkout.service.create_checkout` (edited): reads `connected_accounts.pass_card_fees` **at session creation**; when on, `method` is required (422 `method_required`); `quote(...)` gives the amounts; card -> `payment_method_types=["card"]` and a second line item "Card processing fee"; ach -> `["us_bank_account"]`, fee 0; off -> `method` ignored, both types, fee 0 (AC2). `application_fee_amount` is sent only when the computed fee > 0.00 (AC5). Session reuse compares `invoice_amount`, `method_choice` and `card_fee_amount`, so toggling the switch never alters an open session; the next press supersedes it (AC7). A balance of 0.00 never reaches `quote` (409 earlier).
- Settlement (S6-006) already subtracts `checkout.card_fee_amount` from the gross and stores both fee columns (AC4); the receipt template gains a "Card processing fee" line when > 0.
- **Endpoints:**

| Method and path | Body | Response | Permission |
|---|---|---|---|
| `PUT /api/v1/payments/settings` | `{pass_card_fees: bool}` | `ConnectAccountOut` | `billing.manage`; 409 `connect_not_active` without an active account; audit `payments.pass_card_fees_changed {from, to}` |
| `GET /api/v1/payments/fees` | | `FeesOut{platform_fee_bps, platform_fee_label ("0.50%" or null at 0), card_fee_percent, card_fee_fixed}` | `billing.manage` |
| `GET /api/v1/portal/orgs/{organization_id}/projects/{project_id}/invoices/{invoice_id}/payment-options` | | `PaymentOptionsOut{pass_card_fees, options: [{method, label, fee, total}]}` | `CurrentPortalProject` (same checks as checkout) |

- Disclosure (AC8): `PortalInvoiceOut` gains `card_fee_note: str | None` ("Card payments include a processing fee of $30.18") only when the switch is on and online payments are active; the PDF shows the same sentence; S6-003's `render_key` gains `pf0`/`pf1` so the PDF updates when the switch changes.
- AC6: no request schema anywhere has a platform-fee field; the setting is read only from `Settings`.

### Frontend
- `CardFeeSettingSlot.tsx` (Owner, active account only): switch "Pass card fees to my client" with text: what the client sees ("Pay by card (fee $X)"), "Bank (ACH) payments have no fee", "Check your state's rules on card surcharges before turning this on"; read-only line "Platform fee: X % per online payment" only when `platform_fee_label` is not null.
- `PaySlot.tsx`: when `pass_card_fees`, a radio group ("Pay by bank transfer (no fee)" / "Pay by card (fee $30.18, total $1,030.18)") from `payment-options`, then Pay; 44 px targets at 375 px; amounts are server strings.

### Security and tenancy
- Only `billing.manage` changes the switch; the platform fee is environment-only. Fee math runs only on the server; the browser shows strings.
- Settings live on the organization's `connected_accounts` row; another organization gets 404.

### Tests to write
| AC | Tests |
|---|---|
| AC1 | `tests/payments/test_fee_settings.py` (Owner toggles, PM/Office/Field 403, audit, 409 without account) |
| AC2 | `test_checkout_fees.py::test_off_pays_balance_both_methods` |
| AC3 | `test_fees.py` (1,000.00 -> 30.18; 0.01; 999,999.99; result restores the balance after Stripe's rate within 0.01 for 10,000 random balances); `test_checkout_fees.py::test_card_choice_adds_fee_line`, `::test_ach_choice_no_fee`, `::test_method_required_when_on` |
| AC4 | `test_settlement_fees.py` (signed event with gross incl. fee: payment `amount` = balance, `card_fee_amount` stored, invoice Paid; project summary excludes the fee) |
| AC5 | `test_fees.py::test_application_fee_bps` (50 bps: 12.50 and 0.00); `test_checkout_fees.py::test_application_fee_sent_only_when_positive` |
| AC6 | `test_platform_fee_not_writable.py` (walks OpenAPI request schemas for fee fields; none) |
| AC7 | `::test_toggle_does_not_alter_open_session`; small and large balances, no float (grep test) |
| AC8 | `test_portal_fee_note.py`, PDF text test; FE `PaySlot.test.tsx` note shown only when on |
| AC9 | section `payments_fees.py` (`ApiAction` settings, `ScopedRoute` payment-options with proof) |
| AC10 | FE `CardFeeSettingSlot.test.tsx` and `PaySlot` at 375 px |

### Risks / open questions
1. AC3 example corrected by product-manager to **30.18** ((1,000.00 + 0.30) / 0.971 - 1,000.00 = 30.175…, half-up); `test_fees.py` asserts exactly 30.18.
2. **Legal and card-network rules (human decision before any live use):** card networks cap surcharges (currently around 3 %, and 2.9 % + 0.30 grossed up exceeds 3 % on small balances), surcharging debit or prepaid cards is not allowed, and some states restrict surcharges. Recommendation: keep pass-through test-mode only, and before Phase 2 decide between a capped surcharge with card-brand detection or a flat "convenience fee" reviewed by counsel.
3. Stripe's real fee can differ (international cards, Amex); the builder may net slightly less than the balance. The settings text says the fee is an estimate of standard card pricing.

### Work split and order
1. backend-dev (opus): fees module, checkout and settlement edits, endpoints, PDF key and text, receipt line, tests.
2. frontend-dev (opus): setting slot, method choice in the Pay slot, tests.
3. After S6-006; parallel with S6-014, S6-016 and the subs and billing tracks.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
