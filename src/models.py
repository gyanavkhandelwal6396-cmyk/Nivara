"""Exact Pydantic v2 domain models for Nivara Autonomous Corporate Financial Controller."""

from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Any, Dict, List, Optional
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.errors import AccountingError
from src.money import Money, ZERO


class AccountType(str, Enum):
    ASSET = "ASSET"
    LIABILITY = "LIABILITY"
    EQUITY = "EQUITY"
    REVENUE = "REVENUE"
    COGS = "COGS"
    EXPENSE = "EXPENSE"
    CONTRA_ASSET = "CONTRA_ASSET"
    OTHER = "OTHER"


class NormalBalance(str, Enum):
    DEBIT = "DEBIT"
    CREDIT = "CREDIT"
    DEBIT_CREDIT = "DEBIT_CREDIT"


class TransactionDirection(str, Enum):
    INFLOW = "INFLOW"
    OUTFLOW = "OUTFLOW"


class PaymentMode(str, Enum):
    NEFT = "NEFT"
    RTGS = "RTGS"
    UPI = "UPI"
    IMPS = "IMPS"
    CORPORATE_CARD = "CORPORATE_CARD"
    CHEQUE = "CHEQUE"
    CASH = "CASH"
    GATEWAY = "GATEWAY"
    OTHER = "OTHER"


class ClassificationTier(str, Enum):
    TIER1_LEARNED = "TIER1_LEARNED"
    TIER2_GOVERNANCE = "TIER2_GOVERNANCE"
    TIER3_HEURISTIC = "TIER3_HEURISTIC"
    TIER4_LLM_RAG = "TIER4_LLM_RAG"


class ResolutionStatus(str, Enum):
    AUTO_RESOLVED = "AUTO_RESOLVED"
    EXCEPTION_QUEUE = "EXCEPTION_QUEUE"
    HUMAN_OVERRIDDEN = "HUMAN_OVERRIDDEN"
    BLOCKED = "BLOCKED"


class ControllerState(str, Enum):
    IDLE = "IDLE"
    ASSESSING_PERIOD = "ASSESSING_PERIOD"
    INGESTING = "INGESTING"
    NORMALIZING_VENDORS = "NORMALIZING_VENDORS"
    ANALYZING_TRANSACTIONS = "ANALYZING_TRANSACTIONS"
    AUTO_RESOLVING = "AUTO_RESOLVING"
    ESCALATING_EXCEPTIONS = "ESCALATING_EXCEPTIONS"
    RUNNING_RECONCILIATION = "RUNNING_RECONCILIATION"
    RUNNING_TAX_CONTROLS = "RUNNING_TAX_CONTROLS"
    CHECKING_SUBLEDGERS = "CHECKING_SUBLEDGERS"
    VERIFYING_LEDGER = "VERIFYING_LEDGER"
    EVALUATING_CLOSE_CONTROLS = "EVALUATING_CLOSE_CONTROLS"
    REMEDIATING_ALLOWED_ISSUES = "REMEDIATING_ALLOWED_ISSUES"
    REVALIDATING = "REVALIDATING"
    READY_FOR_CERTIFICATION = "READY_FOR_CERTIFICATION"
    CERTIFIED = "CERTIFIED"
    LOCKED = "LOCKED"
    BLOCKED = "BLOCKED"


class CostCenter(str, Enum):
    CC_ENGINEERING = "CC_ENGINEERING"
    CC_MARKETING = "CC_MARKETING"
    CC_OPERATIONS = "CC_OPERATIONS"
    CC_LEGAL_FINANCE = "CC_LEGAL_FINANCE"
    CC_EXECUTIVE = "CC_EXECUTIVE"
    CC_GENERAL = "CC_GENERAL"


class PurchaseOrderRecord(BaseModel):
    """Enterprise ERP Purchase Order (PO) record."""
    model_config = ConfigDict(arbitrary_types_allowed=True)

    po_number: str
    vendor_canonical: str
    vendor_gstin: str
    po_date: date
    item_description: str
    quantity: Decimal
    unit_price: Money
    total_amount: Money
    currency: str = "INR"
    cost_center: CostCenter = CostCenter.CC_GENERAL


class GoodsReceiptRecord(BaseModel):
    """Enterprise ERP Goods Receipt Note (GRN) record."""
    model_config = ConfigDict(arbitrary_types_allowed=True)

    grn_number: str
    po_number: str
    received_date: date
    received_quantity: Decimal
    accepted: bool = True
    delivery_note_ref: Optional[str] = None


class Account(BaseModel):
    code: str
    name: str
    type: AccountType
    normal_balance: NormalBalance
    parent: Optional[str] = None


class JournalLine(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    account_code: str
    account_name: str
    debit: Money = Money(0)
    credit: Money = Money(0)
    narration: str = ""
    cost_center: Optional[CostCenter] = None
    currency: str = "INR"
    fx_rate: Decimal = Decimal("1.0000")
    base_currency_amount: Optional[Money] = None

    @model_validator(mode="after")
    def validate_single_sided(self) -> "JournalLine":
        dr_nonzero = not self.debit.is_zero()
        cr_nonzero = not self.credit.is_zero()
        if (dr_nonzero and cr_nonzero) or (not dr_nonzero and not cr_nonzero):
            raise AccountingError("Exactly one of debit or credit must be non-zero")
        if self.debit.is_negative() or self.credit.is_negative():
            raise AccountingError("Debit or credit cannot be negative in a journal line")
        return self


class JournalEntry(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    journal_id: str = Field(default_factory=lambda: f"JE_{uuid4().hex[:12].upper()}")
    transaction_id: str
    date: date
    narration: str
    lines: List[JournalLine]
    posted: bool = False
    period: Optional[str] = None
    erp_doc_number: Optional[str] = None
    reversal_of: Optional[str] = None
    is_reversal: bool = False

    @model_validator(mode="after")
    def validate_balance_and_non_zero(self) -> "JournalEntry":
        if not self.lines:
            raise AccountingError(f"Zero-value journals forbidden: {self.journal_id}")

        total_dr = Decimal("0.00")
        total_cr = Decimal("0.00")
        for line in self.lines:
            total_dr += line.debit.amount
            total_cr += line.credit.amount

        if total_dr == Decimal("0.00") and total_cr == Decimal("0.00"):
            raise AccountingError(f"Zero-value journals forbidden: {self.journal_id}")

        if total_dr != total_cr:
            raise AccountingError(
                f"Unbalanced journal {self.journal_id}: Dr ₹{total_dr:,.2f} != Cr ₹{total_cr:,.2f}"
            )
        return self

    @property
    def total(self) -> Money:
        total_dr = Decimal("0.00")
        for line in self.lines:
            total_dr += line.debit.amount
        return Money(total_dr)


class RawTransaction(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    transaction_id: str = Field(default_factory=lambda: f"TXN_{uuid4().hex[:10].upper()}")
    date: date
    particulars: str
    debit: Money = Money(0)
    credit: Money = Money(0)
    balance: Optional[Money] = None
    reference: Optional[str] = None
    payment_mode: PaymentMode = PaymentMode.OTHER
    vendor_raw: str = ""
    vendor_canonical: Optional[str] = None
    company_id: str = "demo_company"
    cost_center: Optional[CostCenter] = None
    currency: str = "INR"
    fx_rate: Decimal = Decimal("1.0000")
    base_currency_amount: Optional[Money] = None

    @property
    def amount(self) -> Money:
        if not self.debit.is_zero():
            return self.debit
        return self.credit

    @property
    def direction(self) -> TransactionDirection:
        if self.debit.is_positive():
            return TransactionDirection.OUTFLOW
        return TransactionDirection.INFLOW


class EvidenceFactors(BaseModel):
    f1_vendor_history: float = 0.50
    f2_sample_size: float = 0.00
    f3_semantic_similarity: float = 0.00
    f4_narration_fit: float = 0.50
    f5_amount_baseline: float = 0.50
    f6_payment_mode: float = 0.50
    f7_recurrence: float = 0.80
    f8_margin_gap: float = 0.50
    f9_tax_consistency: float = 1.00
    f10_override_rate: float = 1.00
    f11_batch_agreement: float = 0.60

    def weighted_score(self) -> float:
        raw = (
            self.f1_vendor_history * 0.20
            + self.f2_sample_size * 0.05
            + self.f3_semantic_similarity * 0.15
            + self.f4_narration_fit * 0.10
            + self.f5_amount_baseline * 0.10
            + self.f6_payment_mode * 0.05
            + self.f7_recurrence * 0.05
            + self.f8_margin_gap * 0.10
            + self.f9_tax_consistency * 0.05
            + self.f10_override_rate * 0.05
            + self.f11_batch_agreement * 0.10
        )
        return max(0.0, min(1.0, float(raw)))


class RiskPenalties(BaseModel):
    novelty: float = 0.0
    anomaly: float = 0.0
    ambiguity: float = 0.0
    contradiction: float = 0.0

    @property
    def delta(self) -> float:
        return self.novelty + self.anomaly + self.ambiguity + self.contradiction


class SubAllocation(BaseModel):
    """Sub-allocation for multi-line or split transactions."""
    model_config = ConfigDict(arbitrary_types_allowed=True)

    category: str
    account_code: str
    amount: Money
    tax_notes: Optional[str] = None
    cost_center: Optional[CostCenter] = None


class ClassificationProposal(BaseModel):
    transaction_id: str
    category: str
    account_code: str
    tier: ClassificationTier
    evidence_score: float
    risk_delta: float
    final_score: float
    why_chosen: List[str] = Field(default_factory=list)
    why_not: List[Dict[str, Any]] = Field(default_factory=list)
    status: ResolutionStatus = ResolutionStatus.EXCEPTION_QUEUE
    tax_notes: Optional[str] = None
    evidence_factors: Optional[EvidenceFactors] = None
    risk_penalties: Optional[RiskPenalties] = None
    allocations: Optional[List[SubAllocation]] = None
    model_id: Optional[str] = None
    inference_latency_ms: Optional[float] = None
    provenance: Optional[Dict[str, Any]] = None



class AuditBlock(BaseModel):
    block_id: int
    timestamp: str
    actor: str
    role: str
    action: str
    transaction_id: Optional[str] = None
    payload: Dict[str, Any]
    previous_block_hash: str
    block_hash: str
