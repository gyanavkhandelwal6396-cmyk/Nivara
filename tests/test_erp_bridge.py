"""Unit tests for ERP Bridge: SAP S/4HANA BAPI & NetSuite export."""

from datetime import date
from src.accounting_event import JournalDrafter
from src.erp_bridge import ERPBridge
from src.models import (
    ClassificationProposal,
    ClassificationTier,
    CostCenter,
    PaymentMode,
    RawTransaction,
    ResolutionStatus,
)
from src.money import Money


def test_sap_and_netsuite_export():
    drafter = JournalDrafter()
    bridge = ERPBridge(company_code="1000")

    txn = RawTransaction(
        date=date(2026, 8, 5),
        particulars="UPI-RZP*AWS CLOUD EMEA AUG 2026",
        debit=Money("74210.00"),
        payment_mode=PaymentMode.UPI,
        vendor_canonical="AWS",
        cost_center=CostCenter.CC_ENGINEERING,
    )

    proposal = ClassificationProposal(
        transaction_id=txn.transaction_id,
        category="Software & SaaS",
        account_code="6110",
        tier=ClassificationTier.TIER3_HEURISTIC,
        evidence_score=0.95,
        risk_delta=0.0,
        final_score=0.95,
        status=ResolutionStatus.AUTO_RESOLVED,
    )

    je = drafter.draft_payment(txn, proposal, cost_center=CostCenter.CC_ENGINEERING)
    je.posted = True
    je.period = "2026-08"

    # SAP BAPI export
    sap_payload = bridge.generate_sap_bapi_payload(je)
    assert sap_payload["DOCUMENTHEADER"]["COMP_CODE"] == "1000"
    assert sap_payload["DOCUMENTHEADER"]["DOC_TYPE"] == "KR"
    assert len(sap_payload["ACCOUNTGL"]) == 2
    assert sap_payload["ACCOUNTGL"][0]["COSTCENTER"] == "CC_ENGINEERING"

    # NetSuite export
    ns_payload = bridge.generate_netsuite_payload(je)
    assert ns_payload["subsidiary"]["id"] == "1000"
    assert len(ns_payload["line"]) == 2
    assert ns_payload["line"][0]["department"]["name"] == "CC_ENGINEERING"
