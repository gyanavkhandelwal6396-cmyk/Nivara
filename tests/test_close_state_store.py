"""Durability and tenant-isolation tests for the active close snapshot."""

import json
from datetime import date

import pytest

from src.close_state_store import CloseStateStore
from src.controller_agent import FinancialControllerAgent
from src.errors import AuditIntegrityError
from src.models import ControllerState, PaymentMode, RawTransaction
from src.money import Money


def test_snapshot_restores_tenant_close_after_controller_restart(tmp_path):
    company_id = "tenant_resume"
    store = CloseStateStore(company_id, base_dir=tmp_path)
    original = FinancialControllerAgent(company_id=company_id)
    original.period = "2026-08"
    original.state = ControllerState.ESCALATING_EXCEPTIONS
    original.period_lock.set_state(original.period, original.state)
    original.transactions = [
        RawTransaction(
            transaction_id="TXN_RESUME_001",
            date=date(2026, 8, 15),
            particulars="Monthly cloud services",
            debit=Money("74210.00"),
            payment_mode=PaymentMode.NEFT,
            vendor_raw="Cloud Vendor",
            company_id=company_id,
        )
    ]

    persisted = store.save(original)
    restored = FinancialControllerAgent(company_id=company_id)

    assert store.load(restored) is True
    assert restored.period == "2026-08"
    assert restored.state == ControllerState.ESCALATING_EXCEPTIONS
    assert restored.transactions[0].transaction_id == "TXN_RESUME_001"
    assert restored.transactions[0].amount == Money("74210.00")
    assert store.status()["integrity"] == "VERIFIED"
    assert persisted["payload_sha256"]


def test_snapshot_rejects_tampering_before_hydrating_controller(tmp_path):
    company_id = "tenant_tamper"
    store = CloseStateStore(company_id, base_dir=tmp_path)
    original = FinancialControllerAgent(company_id=company_id)
    store.save(original)

    envelope = json.loads(store.path.read_text(encoding="utf-8"))
    envelope["payload"]["company_id"] = "another_tenant"
    store.path.write_text(json.dumps(envelope), encoding="utf-8")

    with pytest.raises(AuditIntegrityError):
        store.load(FinancialControllerAgent(company_id=company_id))
