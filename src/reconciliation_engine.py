"""Enterprise 4-Way Reconciliation Engine (PO <-> GRN <-> Vendor Invoice <-> Bank <-> GSTR-2B)."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Optional

from src.config import settings
from src.models import GoodsReceiptRecord, PurchaseOrderRecord, RawTransaction
from src.money import Money, ZERO


class MatchStatus(str, Enum):
    MATCHED = "MATCHED"
    MATCHED_4WAY = "MATCHED_4WAY"
    MICRO_VARIANCE = "MICRO_VARIANCE"
    PRICE_VARIANCE = "PRICE_VARIANCE"
    QUANTITY_VARIANCE = "QUANTITY_VARIANCE"
    MISSING_INVOICE = "MISSING_INVOICE"
    MISSING_GSTR2B = "MISSING_GSTR2B"
    MISSING_PO = "MISSING_PO"
    MISSING_GRN = "MISSING_GRN"


@dataclass
class InvoiceRecord:
    """Vendor purchase invoice record."""
    invoice_number: str
    gstin: str
    vendor_name: str
    invoice_date: date
    total_amount: Money
    tax_amount: Money
    quantity: Optional[Decimal] = None
    po_number: Optional[str] = None


@dataclass
class GSTR2BRecord:
    """Government GST portal GSTR-2B auto-drafted ITC record."""
    invoice_number: str
    supplier_gstin: str
    filing_period: str
    itc_available: bool
    taxable_value: Money
    tax_amount: Money


@dataclass
class ReconciliationReport:
    """Summary of 3-way or 4-way reconciliation check."""
    status: MatchStatus
    bank_amount: Money
    invoice_amount: Optional[Money]
    gstr2b_tax: Optional[Money]
    variance: Money
    notes: str
    bank_txn_id: str
    invoice_ref: Optional[str] = None
    po_ref: Optional[str] = None
    grn_ref: Optional[str] = None


class ReconciliationEngine:
    """Engine for performing 3-way and 4-way enterprise automated matching."""

    def reconcile_3way(
        self,
        txn: RawTransaction,
        invoice: Optional[InvoiceRecord] = None,
        gstr2b: Optional[GSTR2BRecord] = None,
    ) -> ReconciliationReport:
        """Perform automated 3-way match across bank outflow, invoice, and GSTR-2B ITC."""
        if invoice is None:
            return ReconciliationReport(
                status=MatchStatus.MISSING_INVOICE,
                bank_amount=txn.amount,
                invoice_amount=None,
                gstr2b_tax=None,
                variance=txn.amount,
                notes="Unmatched bank entry: Missing corresponding vendor invoice.",
                bank_txn_id=txn.transaction_id,
            )

        variance_dec = abs(txn.amount.amount - invoice.total_amount.amount)
        variance = Money(variance_dec)
        micro_limit = settings.micro_variance_limit_inr

        if gstr2b is None:
            return ReconciliationReport(
                status=MatchStatus.MISSING_GSTR2B,
                bank_amount=txn.amount,
                invoice_amount=invoice.total_amount,
                gstr2b_tax=None,
                variance=variance,
                notes="Invoice matched to bank entry, but missing in GSTR-2B. ITC eligible on provisional basis.",
                bank_txn_id=txn.transaction_id,
                invoice_ref=invoice.invoice_number,
            )

        if not gstr2b.itc_available:
            return ReconciliationReport(
                status=MatchStatus.MISSING_GSTR2B,
                bank_amount=txn.amount,
                invoice_amount=invoice.total_amount,
                gstr2b_tax=gstr2b.tax_amount,
                variance=variance,
                notes="Invoice present in GSTR-2B but marked as ITC Ineligible by supplier.",
                bank_txn_id=txn.transaction_id,
                invoice_ref=invoice.invoice_number,
            )

        if variance_dec == 0:
            status = MatchStatus.MATCHED
            notes = "3-Way Match Verified: Bank, Invoice, and GSTR-2B ITC fully reconciled."
        elif variance_dec <= micro_limit:
            status = MatchStatus.MICRO_VARIANCE
            notes = f"Micro variance ₹{variance_dec:,.2f} within permitted rounding tolerance (₹{micro_limit:,.2f})."
        else:
            status = MatchStatus.PRICE_VARIANCE
            notes = f"Price variance ₹{variance_dec:,.2f} exceeds micro tolerance limit (₹{micro_limit:,.2f})."

        return ReconciliationReport(
            status=status,
            bank_amount=txn.amount,
            invoice_amount=invoice.total_amount,
            gstr2b_tax=gstr2b.tax_amount,
            variance=variance,
            notes=notes,
            bank_txn_id=txn.transaction_id,
            invoice_ref=invoice.invoice_number,
        )

    def reconcile_4way(
        self,
        txn: RawTransaction,
        invoice: Optional[InvoiceRecord] = None,
        po: Optional[PurchaseOrderRecord] = None,
        grn: Optional[GoodsReceiptRecord] = None,
        gstr2b: Optional[GSTR2BRecord] = None,
    ) -> ReconciliationReport:
        """Perform enterprise 4-way match: PO <-> GRN <-> Vendor Invoice <-> Bank Outflow."""
        if po is None:
            # Fall back to 3-way match
            r3 = self.reconcile_3way(txn, invoice, gstr2b)
            r3.notes += " (PO missing: bypassed 4-way check)"
            return r3

        if invoice is None:
            return ReconciliationReport(
                status=MatchStatus.MISSING_INVOICE,
                bank_amount=txn.amount,
                invoice_amount=None,
                gstr2b_tax=None,
                variance=txn.amount,
                notes=f"Missing vendor invoice for PO #{po.po_number}",
                bank_txn_id=txn.transaction_id,
                po_ref=po.po_number,
            )

        if grn is None:
            return ReconciliationReport(
                status=MatchStatus.MISSING_GRN,
                bank_amount=txn.amount,
                invoice_amount=invoice.total_amount,
                gstr2b_tax=None,
                variance=txn.amount,
                notes=f"Goods Receipt Note missing for PO #{po.po_number}. Goods delivery unconfirmed.",
                bank_txn_id=txn.transaction_id,
                invoice_ref=invoice.invoice_number,
                po_ref=po.po_number,
            )

        # 1. Quantity validation (GRN vs Invoiced)
        if invoice.quantity is not None and grn.received_quantity != invoice.quantity:
            qty_diff = abs(grn.received_quantity - invoice.quantity)
            return ReconciliationReport(
                status=MatchStatus.QUANTITY_VARIANCE,
                bank_amount=txn.amount,
                invoice_amount=invoice.total_amount,
                gstr2b_tax=gstr2b.tax_amount if gstr2b else None,
                variance=Money(Decimal("0.00")),
                notes=f"Quantity mismatch: GRN received {grn.received_quantity} units vs Invoiced {invoice.quantity} units (diff: {qty_diff}).",
                bank_txn_id=txn.transaction_id,
                invoice_ref=invoice.invoice_number,
                po_ref=po.po_number,
                grn_ref=grn.grn_number,
            )

        # 2. Amount validation (PO total vs Invoice total)
        po_diff = abs(po.total_amount.amount - invoice.total_amount.amount)
        if po_diff > settings.micro_variance_limit_inr:
            return ReconciliationReport(
                status=MatchStatus.PRICE_VARIANCE,
                bank_amount=txn.amount,
                invoice_amount=invoice.total_amount,
                gstr2b_tax=gstr2b.tax_amount if gstr2b else None,
                variance=Money(po_diff),
                notes=f"Price mismatch: PO total {po.total_amount} vs Invoice total {invoice.total_amount} (diff: ₹{po_diff:,.2f}).",
                bank_txn_id=txn.transaction_id,
                invoice_ref=invoice.invoice_number,
                po_ref=po.po_number,
                grn_ref=grn.grn_number,
            )

        # 3. Bank Outflow vs Invoiced
        bank_diff = abs(txn.amount.amount - invoice.total_amount.amount)
        if bank_diff == 0:
            return ReconciliationReport(
                status=MatchStatus.MATCHED_4WAY,
                bank_amount=txn.amount,
                invoice_amount=invoice.total_amount,
                gstr2b_tax=gstr2b.tax_amount if gstr2b else None,
                variance=Money(Decimal("0.00")),
                notes=f"4-Way Match Verified: PO #{po.po_number} <-> GRN #{grn.grn_number} <-> Inv #{invoice.invoice_number} <-> Bank ₹{txn.amount}.",
                bank_txn_id=txn.transaction_id,
                invoice_ref=invoice.invoice_number,
                po_ref=po.po_number,
                grn_ref=grn.grn_number,
            )
        elif bank_diff <= settings.micro_variance_limit_inr:
            return ReconciliationReport(
                status=MatchStatus.MICRO_VARIANCE,
                bank_amount=txn.amount,
                invoice_amount=invoice.total_amount,
                gstr2b_tax=gstr2b.tax_amount if gstr2b else None,
                variance=Money(bank_diff),
                notes=f"4-Way Micro variance ₹{bank_diff:,.2f} within permitted rounding limit.",
                bank_txn_id=txn.transaction_id,
                invoice_ref=invoice.invoice_number,
                po_ref=po.po_number,
                grn_ref=grn.grn_number,
            )
        else:
            return ReconciliationReport(
                status=MatchStatus.PRICE_VARIANCE,
                bank_amount=txn.amount,
                invoice_amount=invoice.total_amount,
                gstr2b_tax=gstr2b.tax_amount if gstr2b else None,
                variance=Money(bank_diff),
                notes=f"Bank outflow ₹{txn.amount} differs from invoice total {invoice.total_amount}.",
                bank_txn_id=txn.transaction_id,
                invoice_ref=invoice.invoice_number,
                po_ref=po.po_number,
                grn_ref=grn.grn_number,
            )
