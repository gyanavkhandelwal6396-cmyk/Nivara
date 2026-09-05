"""Unit tests for enterprise 4-Way Matching (PO <-> GRN <-> Invoice <-> Bank)."""

from datetime import date
from decimal import Decimal
from src.models import (
    GoodsReceiptRecord,
    PaymentMode,
    PurchaseOrderRecord,
    RawTransaction,
)
from src.money import Money
from src.reconciliation_engine import (
    GSTR2BRecord,
    InvoiceRecord,
    MatchStatus,
    ReconciliationEngine,
)


def test_clean_four_way_match():
    engine = ReconciliationEngine()

    po = PurchaseOrderRecord(
        po_number="PO_2026_1001",
        vendor_canonical="DELL INDIA",
        vendor_gstin="29AAACD1234F1Z5",
        po_date=date(2026, 8, 1),
        item_description="Dell PowerEdge Server R750",
        quantity=Decimal("2"),
        unit_price=Money("150000.00"),
        total_amount=Money("300000.00"),
    )

    grn = GoodsReceiptRecord(
        grn_number="GRN_2026_501",
        po_number="PO_2026_1001",
        received_date=date(2026, 8, 5),
        received_quantity=Decimal("2"),
        accepted=True,
    )

    inv = InvoiceRecord(
        invoice_number="INV_DELL_889",
        gstin="29AAACD1234F1Z5",
        vendor_name="DELL INDIA",
        invoice_date=date(2026, 8, 5),
        total_amount=Money("300000.00"),
        tax_amount=Money("54000.00"),
        quantity=Decimal("2"),
        po_number="PO_2026_1001",
    )

    txn = RawTransaction(
        date=date(2026, 8, 10),
        particulars="NEFT-DELL INDIA SERVER PURCHASE PO 1001",
        debit=Money("300000.00"),
        payment_mode=PaymentMode.NEFT,
        vendor_canonical="DELL INDIA",
    )

    report = engine.reconcile_4way(txn, invoice=inv, po=po, grn=grn)
    assert report.status == MatchStatus.MATCHED_4WAY
    assert report.po_ref == "PO_2026_1001"
    assert report.grn_ref == "GRN_2026_501"
    assert report.invoice_ref == "INV_DELL_889"


def test_four_way_quantity_discrepancy():
    engine = ReconciliationEngine()

    po = PurchaseOrderRecord(
        po_number="PO_2026_1002",
        vendor_canonical="APPLE INDIA",
        vendor_gstin="27AAACA9999F1Z1",
        po_date=date(2026, 8, 1),
        item_description="MacBook Pro M3 Max",
        quantity=Decimal("5"),
        unit_price=Money("250000.00"),
        total_amount=Money("1250000.00"),
    )

    # Received only 3 units instead of 5 billed
    grn = GoodsReceiptRecord(
        grn_number="GRN_2026_502",
        po_number="PO_2026_1002",
        received_date=date(2026, 8, 5),
        received_quantity=Decimal("3"),
        accepted=True,
    )

    inv = InvoiceRecord(
        invoice_number="INV_APPLE_123",
        gstin="27AAACA9999F1Z1",
        vendor_name="APPLE INDIA",
        invoice_date=date(2026, 8, 5),
        total_amount=Money("1250000.00"),
        tax_amount=Money("225000.00"),
        quantity=Decimal("5"),
    )

    txn = RawTransaction(
        date=date(2026, 8, 10),
        particulars="APPLE MACBOOK INVOICE",
        debit=Money("1250000.00"),
        payment_mode=PaymentMode.NEFT,
    )

    report = engine.reconcile_4way(txn, invoice=inv, po=po, grn=grn)
    assert report.status == MatchStatus.QUANTITY_VARIANCE
    assert "Quantity mismatch" in report.notes


def test_four_way_missing_grn():
    engine = ReconciliationEngine()

    po = PurchaseOrderRecord(
        po_number="PO_2026_1003",
        vendor_canonical="CISCO",
        vendor_gstin="29AAACC5555F1Z2",
        po_date=date(2026, 8, 1),
        item_description="Cisco Switch Catalyst 9300",
        quantity=Decimal("1"),
        unit_price=Money("450000.00"),
        total_amount=Money("450000.00"),
    )

    inv = InvoiceRecord(
        invoice_number="INV_CISCO_001",
        gstin="29AAACC5555F1Z2",
        vendor_name="CISCO",
        invoice_date=date(2026, 8, 5),
        total_amount=Money("450000.00"),
        tax_amount=Money("81000.00"),
    )

    txn = RawTransaction(
        date=date(2026, 8, 10),
        particulars="CISCO NETWORK EQUIPMENT",
        debit=Money("450000.00"),
        payment_mode=PaymentMode.RTGS,
    )

    # GRN is None -> goods delivery unconfirmed
    report = engine.reconcile_4way(txn, invoice=inv, po=po, grn=None)
    assert report.status == MatchStatus.MISSING_GRN
    assert "Goods Receipt Note missing" in report.notes
