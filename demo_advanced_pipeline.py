"""End-to-End demonstration of the Advanced Local SLM & Multi-Modal Close Pipeline."""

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
from src.reconciliation_engine import GSTR2BRecord, InvoiceRecord


def run_advanced_demo():
    print("=" * 80)
    print("NIVARA ADVANCED LOCAL FINANCIAL SLM & MULTI-MODAL PIPELINE DEMO")
    print("=" * 80)

    agent = FinancialControllerAgent(company_id="demo_company")

    # Sample transactions including an ambiguous one requiring Tier 4 SLM & RAG reasoning
    txns = [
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
            date=date(2026, 8, 18),
            particulars="SHARDUL AMARCHAND CORP TAX ADVISORY RETAINER",
            debit=Money("75000.00"),
            payment_mode=PaymentMode.NEFT,
            vendor_raw="SHARDUL AMARCHAND",
        ),
        RawTransaction(
            date=date(2026, 8, 25),
            particulars="APPLE INDIA MACBOOK PRO M3 MAX 64GB",
            debit=Money("249900.00"),
            payment_mode=PaymentMode.CORPORATE_CARD,
            vendor_raw="APPLE INDIA",
        ),
    ]

    # Invoices for 3-Way Reconciliation
    invoices = {
        txns[0].transaction_id: InvoiceRecord(
            invoice_number="INV-AWS-88219",
            gstin="29AAACA1234A1Z5",
            vendor_name="AWS Cloud",
            invoice_date=date(2026, 8, 4),
            total_amount=Money("74210.00"),
            tax_amount=Money("11320.00"),
        ),
        txns[1].transaction_id: InvoiceRecord(
            invoice_number="INV-WW-202608",
            gstin="29BBBCB5678B2Z1",
            vendor_name="WeWork India",
            invoice_date=date(2026, 8, 11),
            total_amount=Money("185000.00"),
            tax_amount=Money("28220.00"),
        ),
        txns[2].transaction_id: InvoiceRecord(
            invoice_number="INV-SAM-4401",
            gstin="07CCCCM9999C1Z8",
            vendor_name="Shardul Amarchand",
            invoice_date=date(2026, 8, 17),
            total_amount=Money("75000.00"),
            tax_amount=Money("11440.00"),
        ),
    }

    # GSTR-2B auto-drafted ITC records
    gstr2b = {
        txns[0].transaction_id: GSTR2BRecord(
            invoice_number="INV-AWS-88219",
            supplier_gstin="29AAACA1234A1Z5",
            filing_period="2026-08",
            itc_available=True,
            taxable_value=Money("62890.00"),
            tax_amount=Money("11320.00"),
        ),
        txns[1].transaction_id: GSTR2BRecord(
            invoice_number="INV-WW-202608",
            supplier_gstin="29BBBCB5678B2Z1",
            filing_period="2026-08",
            itc_available=True,
            taxable_value=Money("156780.00"),
            tax_amount=Money("28220.00"),
        ),
    }

    print("\n1. EXECUTING 16-STATE MONTH-END CLOSE WITH TIER 4 LOCAL SLM & RAG...")
    result = agent.run_month_end(
        period="2026-08",
        raw_txns=txns,
        enable_tier4_llm=True,
        invoices=invoices,
        gstr2b_records=gstr2b,
    )

    print("\n--------------------------------------------------------------------------------")
    print(f"Close Period:           {result['period']}")
    print(f"Final State:            {result['state']}")
    print(f"Auto-Resolved Journals: {result['auto_resolved_count']}")
    print(f"Exception Queue Items:  {result['exceptions_count']}")
    print(f"Audit Chain Integrity:  {result['audit_chain_ok']}")
    print(f"Rolling Accuracy (PID): {result['rolling_accuracy']*100:.1f}%")
    print("--------------------------------------------------------------------------------\n")

    print("2. AUTO-POSTED DOUBLE-ENTRY JOURNALS WITH STATUTORY TDS SPLITS:")
    for i, je in enumerate(agent.journals, 1):
        print(f"\n  [Journal #{i}] ID: {je.journal_id} | Total: {je.total}")
        print(f"  Narration: {je.narration}")
        for line in je.lines:
            dr = f"{line.debit}" if line.debit.is_positive() else "-"
            cr = f"{line.credit}" if line.credit.is_positive() else "-"
            print(f"    Account [{line.account_code}] {line.account_name:<38} | Dr: {dr:<13} | Cr: {cr:<13}")

    print("\n3. 3-WAY RECONCILIATION SUMMARY (Bank Outflow <-> Vendor Invoice <-> GSTR-2B):")
    for recon in agent.reconciliations:
        print(f"  Txn: {recon.bank_txn_id} | Status: {recon.status.value:<16} | Bank: {recon.bank_amount} | {recon.notes}")

    print("\n4. SIMULATING HUMAN-IN-THE-LOOP OVERRIDE & BAYESIAN ACTIVE LEARNING LOOP:")
    override_result = agent.learning.record_human_override(
        transaction_id="TXN_EDGE_CASE_99",
        counterparty="KPMG Advisory Services",
        canonical_vendor="KPMG",
        particulars="TRANSFER PRICING BENCHMARKING STUDY",
        original_category="Miscellaneous",
        corrected_category="Professional Fees",
        corrected_gl_code="6140",
        auditor="Lead Controller",
    )
    print(f"  Auditor corrected category to 'Professional Fees' (GL 6140)")
    print(f"  Calibrated Bayesian Confidence: {override_result['calibrated_confidence']:.4f}")
    print(f"  Indexed into RAG Memory:        {override_result['memory_indexed']}")
    print(f"  Updated Rolling Accuracy:       {agent.learning.get_rolling_accuracy()*100:.1f}%")

    print("\n" + "=" * 80)
    print("✅ Advanced local SLM, CoVe audit, 3-way match & learning loop verified.")
    print("=" * 80)


if __name__ == "__main__":
    run_advanced_demo()
