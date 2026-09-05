"""Tests for multi-period learning context persistence and hydration."""

from datetime import date
from decimal import Decimal
import pytest
from src.controller_agent import FinancialControllerAgent
from src.models import PaymentMode, RawTransaction
from src.money import Money
from src.period_context import PeriodContextManager


def test_save_and_hydrate_period_context(tmp_path):
    mgr = PeriodContextManager(base_dir=tmp_path)
    agent = FinancialControllerAgent(company_id="test_context_co")
    agent.period_context = mgr

    txns = [
        RawTransaction(
            date=date(2026, 8, 1),
            particulars="AWS CLOUD",
            debit=Money("50000.00"),
            payment_mode=PaymentMode.NEFT,
            vendor_raw="AWS",
        )
    ]

    agent.run_month_end("2026-08", txns)
    agent.certify_period(auditor="CFO")

    # Verify context file was written
    path = mgr._get_path("test_context_co")
    assert path.exists()

    # Hydrate into fresh agent
    fresh_agent = FinancialControllerAgent(company_id="test_context_co")
    fresh_agent.period_context = mgr
    loaded = mgr.load_context(fresh_agent)
    assert loaded is True
    assert fresh_agent.anomaly_detector._get_stats("AWS CLOUD").count > 0
