"""Tests for Ind AS 16 CapEx Capitalization & Substance-Over-Form Rules."""

from datetime import date
from decimal import Decimal
import pytest

from src.controller_agent import FinancialControllerAgent
from src.models import PaymentMode, RawTransaction
from src.money import Money
from src.nature_classifier import NatureClassifier


def test_ind_as_16_substance_overrides_vendor_name():
    """Verify that economic substance (e.g. MacBook Pro purchase from Amazon) overrides the vendor name."""
    classifier = NatureClassifier()

    # Vendor is Amazon (usually classified as Software/Office), but particulars are a physical asset > Rs 50,000
    txn = RawTransaction(
        date=date(2026, 8, 10),
        particulars="AMAZON INDIA MACBOOK PRO M3 MAX 64GB",
        debit=Money("285000.00"),
        vendor_raw="AMAZON SELLER SERVICES",
    )

    assert classifier.is_capex(txn) is True
    cat, code, note = classifier.classify(txn)
    assert cat == "Fixed Assets"
    assert code == "1500"
    assert "Ind AS 16" in note


def test_controller_agent_applies_substance_over_form():
    """Verify that FinancialControllerAgent routes high-value physical assets from Amazon/Croma to GL 1500."""
    agent = FinancialControllerAgent(company_id="test_substance_controller")

    txn_macbook = RawTransaction(
        date=date(2026, 8, 5),
        particulars="AMAZON INVOICE 10X APPLE MACBOOK LAPTOPS",
        debit=Money("250000.00"),
        payment_mode=PaymentMode.NEFT,
        vendor_raw="AMAZON INDIA",
    )

    res = agent.run_month_end("2026-08", [txn_macbook])
    assert res["auto_resolved_count"] == 1
    assert agent.journals[0].lines[0].account_code == "1500"
    assert "Fixed Assets" in agent.journals[0].narration
