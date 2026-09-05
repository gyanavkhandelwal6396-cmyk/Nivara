"""Transaction ingestion, bank statement upload, and query endpoints with authentication."""

from datetime import date
from decimal import Decimal
from typing import List, Optional
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel

from api.auth import get_current_user
from api.auth_models import UserRecord
from api.routes_close import _get_agent, _persist_agent
from src.bank_parser import BankStatementParser
from src.models import PaymentMode, RawTransaction
from src.money import Money

router = APIRouter(prefix="/transactions", tags=["Transactions"])
bank_parser = BankStatementParser()


class TransactionInput(BaseModel):
    date: str
    particulars: str
    debit: str = "0.00"
    credit: str = "0.00"
    payment_mode: str = "OTHER"
    vendor_raw: str = ""
    reference: Optional[str] = None


@router.post("/ingest")
def ingest_transactions(
    txns: List[TransactionInput],
    current_user: UserRecord = Depends(get_current_user),
):
    """Ingest raw bank statement transactions for the authenticated tenant."""
    agent = _get_agent(current_user.company_id)
    parsed = []
    for t in txns:
        raw = RawTransaction(
            date=date.fromisoformat(t.date),
            particulars=t.particulars,
            debit=Money(t.debit),
            credit=Money(t.credit),
            payment_mode=PaymentMode(t.payment_mode),
            vendor_raw=t.vendor_raw,
            reference=t.reference,
            company_id=current_user.company_id,
        )
        parsed.append(raw)

    agent.transactions.extend(parsed)
    persistence = _persist_agent(current_user.company_id)

    return {
        "status": "ingested",
        "count": len(parsed),
        "company_id": current_user.company_id,
        "transaction_ids": [t.transaction_id for t in parsed],
        "persistence": persistence,
    }


@router.post("/upload")
async def upload_bank_statement(
    file: UploadFile = File(...),
    current_user: UserRecord = Depends(get_current_user),
):
    """Upload CSV or Excel bank statement file (HDFC, ICICI, SBI, Axis) for autonomous parsing."""
    if not file.filename.endswith((".csv", ".xlsx", ".xls")):
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file extension '{file.filename}'. Must be .csv, .xlsx, or .xls",
        )

    content = await file.read()
    if len(content) == 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    try:
        txns = bank_parser.parse_file(
            file_content=content,
            filename=file.filename,
            company_id=current_user.company_id,
        )
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Bank statement parsing failed: {str(e)}")

    agent = _get_agent(current_user.company_id)
    agent.transactions.extend(txns)
    persistence = _persist_agent(current_user.company_id)

    return {
        "status": "uploaded_and_parsed",
        "filename": file.filename,
        "count": len(txns),
        "company_id": current_user.company_id,
        "transaction_ids": [t.transaction_id for t in txns],
        "persistence": persistence,
    }


@router.get("/")
def list_transactions(
    page: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(50, ge=1, le=500, description="Items per page"),
    payment_mode: Optional[str] = Query(None, description="Filter by payment mode (UPI, NEFT, RTGS, etc.)"),
    start_date: Optional[str] = Query(None, description="Start date (YYYY-MM-DD)"),
    end_date: Optional[str] = Query(None, description="End date (YYYY-MM-DD)"),
    min_amount: Optional[float] = Query(None, description="Minimum transaction amount"),
    current_user: UserRecord = Depends(get_current_user),
):
    """List and paginate ingested transactions with flexible filters for the current tenant."""
    agent = _get_agent(current_user.company_id)
    txns = agent.transactions

    # Filters
    if payment_mode:
        txns = [t for t in txns if t.payment_mode.value == payment_mode.upper()]
    if start_date:
        d_start = date.fromisoformat(start_date)
        txns = [t for t in txns if t.date >= d_start]
    if end_date:
        d_end = date.fromisoformat(end_date)
        txns = [t for t in txns if t.date <= d_end]
    if min_amount is not None:
        min_dec = Decimal(str(min_amount))
        txns = [t for t in txns if t.amount >= min_dec]

    total = len(txns)
    start_idx = (page - 1) * page_size
    end_idx = start_idx + page_size
    page_txns = txns[start_idx:end_idx]

    return {
        "company_id": current_user.company_id,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": (total + page_size - 1) // page_size if total > 0 else 1,
        "transactions": [
            {
                "transaction_id": t.transaction_id,
                "date": str(t.date),
                "particulars": t.particulars,
                "debit": str(t.debit),
                "credit": str(t.credit),
                "payment_mode": t.payment_mode.value,
                "vendor_canonical": t.vendor_canonical or t.vendor_raw,
                "cost_center": t.cost_center,
                "reference": t.reference,
            }
            for t in page_txns
        ],
    }
