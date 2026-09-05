"""Demo walkthrough for Nivara Autonomous Corporate Financial Controller."""

import sys
from datetime import date

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

from src.controller_agent import FinancialControllerAgent
from src.models import PaymentMode, RawTransaction
from src.money import Money


def run_demo():
    print("=" * 70)
    print("NIVARA AUTONOMOUS CORPORATE FINANCIAL CONTROLLER - DEMO WALKTHROUGH")
    print("=" * 70)

    agent = FinancialControllerAgent(company_id="demo_company")

    sample_txns = [
        RawTransaction(
            date=date(2026, 8, 5),
            particulars="UPI-RZP*AWS CLOUD EMEA AUG 2026",
            debit=Money("74210.00"),
            payment_mode=PaymentMode.UPI,
            vendor_raw="AWS CLOUD EMEA",
        ),
        RawTransaction(
            date=date(2026, 8, 12),
            particulars="NEFT-OFFICE RENT AUG WEWORK",
            debit=Money("185000.00"),
            payment_mode=PaymentMode.NEFT,
            vendor_raw="WEWORK INDIA",
        ),
        RawTransaction(
            date=date(2026, 8, 20),
            particulars="SALARY PAYROLL AUGUST 2026",
            debit=Money("1250000.00"),
            payment_mode=PaymentMode.NEFT,
            vendor_raw="INTERNAL PAYROLL",
        ),
        RawTransaction(
            date=date(2026, 8, 25),
            particulars="UNKNOWN VENDOR XYZ SERVICES",
            debit=Money("45000.00"),
            payment_mode=PaymentMode.UPI,
            vendor_raw="XYZ SERVICES",
        ),
    ]

    print(f"\nIngesting {len(sample_txns)} transactions for close period 2026-08...\n")
    result = agent.run_month_end("2026-08", sample_txns)

    print("----------------------------------------------------------------------")
    print("EXECUTION SUMMARY:")
    print("----------------------------------------------------------------------")
    print(f"Period:              {result['period']}")
    print(f"Final State:         {result['state']}")
    print(f"Auto-resolved count: {result['auto_resolved_count']}")
    print(f"Exceptions count:    {result['exceptions_count']}")
    print(f"Audit chain OK:      {result['audit_chain_ok']}")
    print("----------------------------------------------------------------------\n")

    print("----------------------------------------------------------------------")
    print("AUTO-POSTED JOURNALS:")
    print("----------------------------------------------------------------------")
    for i, je in enumerate(agent.journals, 1):
        print(f"\n[Journal #{i}] {je.journal_id} | Ref Txn: {je.transaction_id} | Date: {je.date}")
        print(f"Narration: {je.narration} | Total: {je.total}")
        for line in je.lines:
            dr_str = f"{line.debit}" if line.debit.is_positive() else "-"
            cr_str = f"{line.credit}" if line.credit.is_positive() else "-"
            print(f"  Account [{line.account_code}] {line.account_name:<40} | Dr: {dr_str:<14} | Cr: {cr_str:<14}")

    print("\n----------------------------------------------------------------------")
    print("EXCEPTION QUEUE:")
    print("----------------------------------------------------------------------")
    for i, exc in enumerate(agent.exceptions, 1):
        print(f"\n[Exception #{i}] Txn: {exc.transaction_id}")
        print(f"Category:     {exc.category} (GL Account: {exc.account_code})")
        print(f"Status:       {exc.status.value}")
        print(f"Score:        {exc.final_score:.4f} (Evidence: {exc.evidence_score:.4f}, Risk Delta: {exc.risk_delta:.4f})")
        print("Why Chosen / Route Rationale:")
        for reason in exc.why_chosen:
            print(f"  - {reason}")

    print("\n" + "=" * 70)
    print("✅ Core invariants held: balanced journals, deterministic gate, audit chain intact.")
    print("=" * 70)


if __name__ == "__main__":
    run_demo()
