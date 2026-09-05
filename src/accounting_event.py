"""Journal entry drafting and accounting event generation with compound split support."""

from datetime import date
from typing import Optional

from src.models import (
    ClassificationProposal,
    CostCenter,
    JournalEntry,
    JournalLine,
    RawTransaction,
)
from src.money import Money, ZERO
from src.tax_engine import TaxEngine
from src.taxonomy import taxonomy


class JournalDrafter:
    """Drafts double-entry compliant journal entries for business transactions."""

    def __init__(self, tax_engine: Optional[TaxEngine] = None):
        self.tax_engine = tax_engine or TaxEngine()

    def draft_payment(
        self,
        txn: RawTransaction,
        proposal: ClassificationProposal,
        bank_account: str = "1010",
        tds_amount: Optional[Money] = None,
        tds_section: str = "",
        cost_center: Optional[CostCenter] = None,
    ) -> JournalEntry:
        """Draft double-entry payment journal with optional TDS statutory withholding."""
        dr_account = taxonomy.get(proposal.account_code)
        bank_acc = taxonomy.get(bank_account)
        cc = cost_center or txn.cost_center or CostCenter.CC_GENERAL

        if tds_amount is None:
            tds_amt, sec, _ = self.tax_engine.assess_tds(txn, proposal.category)
            if tds_amt.is_positive():
                tds_amount = tds_amt
                tds_section = sec
            else:
                tds_amount = ZERO

        lines = [
            JournalLine(
                account_code=proposal.account_code,
                account_name=dr_account.name,
                debit=txn.amount,
                credit=ZERO,
                narration=f"{proposal.category} - {txn.particulars}",
                cost_center=cc,
            )
        ]

        if tds_amount.is_positive():
            tds_account = taxonomy.get("2310")
            net_payment = txn.amount - tds_amount
            lines.append(
                JournalLine(
                    account_code="2310",
                    account_name=tds_account.name,
                    debit=ZERO,
                    credit=tds_amount,
                    narration=f"TDS withheld under Section {tds_section or '194'}",
                    cost_center=cc,
                )
            )
            lines.append(
                JournalLine(
                    account_code=bank_account,
                    account_name=bank_acc.name,
                    debit=ZERO,
                    credit=net_payment,
                    narration=f"Net payment via {txn.payment_mode.value}",
                    cost_center=cc,
                )
            )
        else:
            lines.append(
                JournalLine(
                    account_code=bank_account,
                    account_name=bank_acc.name,
                    debit=ZERO,
                    credit=txn.amount,
                    narration=f"Payment via {txn.payment_mode.value}",
                    cost_center=cc,
                )
            )

        return JournalEntry(
            transaction_id=txn.transaction_id,
            date=txn.date,
            narration=f"{proposal.category} - {txn.particulars}",
            lines=lines,
            posted=False,
        )

    def draft_compound_payment(
        self,
        txn: RawTransaction,
        proposal: ClassificationProposal,
        base_amount: Money,
        gst_input_tax: Money,
        tds_amount: Money = ZERO,
        tds_section: str = "",
        bank_account: str = "1010",
        cost_center: Optional[CostCenter] = None,
    ) -> JournalEntry:
        """Draft compound journal splitting Base Expense + Input GST Credit + TDS + Bank Outflow.

        Invariant: Base Expense (Dr) + Input GST (Dr) == TDS (Cr) + Bank Net (Cr).
        """
        dr_account = taxonomy.get(proposal.account_code)
        gst_acc = taxonomy.get("1350")
        bank_acc = taxonomy.get(bank_account)
        cc = cost_center or txn.cost_center or CostCenter.CC_GENERAL

        lines = [
            JournalLine(
                account_code=proposal.account_code,
                account_name=dr_account.name,
                debit=base_amount,
                credit=ZERO,
                narration=f"Base Expense: {proposal.category}",
                cost_center=cc,
            )
        ]

        if gst_input_tax.is_positive():
            lines.append(
                JournalLine(
                    account_code="1350",
                    account_name=gst_acc.name,
                    debit=gst_input_tax,
                    credit=ZERO,
                    narration="Input GST Credit Receivable (GSTR-2B eligible)",
                    cost_center=cc,
                )
            )

        if tds_amount.is_positive():
            tds_acc = taxonomy.get("2310")
            lines.append(
                JournalLine(
                    account_code="2310",
                    account_name=tds_acc.name,
                    debit=ZERO,
                    credit=tds_amount,
                    narration=f"Statutory TDS Withholding Sec {tds_section or '194'}",
                    cost_center=cc,
                )
            )

        net_bank = (base_amount + gst_input_tax) - tds_amount
        lines.append(
            JournalLine(
                account_code=bank_account,
                account_name=bank_acc.name,
                debit=ZERO,
                credit=net_bank,
                narration=f"Net Bank Settlement via {txn.payment_mode.value}",
                cost_center=cc,
            )
        )

        return JournalEntry(
            transaction_id=txn.transaction_id,
            date=txn.date,
            narration=f"Compound Split: {proposal.category} - {txn.particulars}",
            lines=lines,
            posted=False,
        )

    def draft_depreciation(
        self,
        asset_tag: str,
        asset_name: str,
        monthly_depr: Money,
        as_of: date,
        cost_center: CostCenter = CostCenter.CC_OPERATIONS,
    ) -> JournalEntry:
        """Draft fixed asset monthly depreciation entry."""
        dr_acc = taxonomy.get("6200")
        cr_acc = taxonomy.get("1590")

        lines = [
            JournalLine(
                account_code="6200",
                account_name=dr_acc.name,
                debit=monthly_depr,
                credit=ZERO,
                narration=f"Monthly depreciation for {asset_name} ({asset_tag})",
                cost_center=cost_center,
            ),
            JournalLine(
                account_code="1590",
                account_name=cr_acc.name,
                debit=ZERO,
                credit=monthly_depr,
                narration=f"Accum depr for {asset_name} ({asset_tag})",
                cost_center=cost_center,
            ),
        ]

        return JournalEntry(
            transaction_id=f"DEPR_{asset_tag}_{as_of.strftime('%Y%m')}",
            date=as_of,
            narration=f"Depreciation: {asset_name} ({asset_tag})",
            lines=lines,
            posted=False,
        )

    def draft_reversal(
        self,
        original: JournalEntry,
        reversal_date: Optional[date] = None,
        reason: str = "Human controller override correction",
    ) -> JournalEntry:
        """Draft an immutable reversing journal entry by strictly swapping Debit and Credit lines."""
        rev_lines = []
        for line in original.lines:
            rev_lines.append(
                JournalLine(
                    account_code=line.account_code,
                    account_name=line.account_name,
                    debit=line.credit,  # Swap
                    credit=line.debit,  # Swap
                    narration=f"REVERSAL: {line.narration} ({reason})",
                    cost_center=line.cost_center,
                )
            )

        return JournalEntry(
            transaction_id=original.transaction_id,
            date=reversal_date or original.date,
            narration=f"REVERSAL OF {original.journal_id}: {reason}",
            lines=rev_lines,
            posted=False,
            period=original.period,
            reversal_of=original.journal_id,
            is_reversal=True,
        )

