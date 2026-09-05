"""Multi-format corporate bank statement parser supporting HDFC, ICICI, SBI, Axis, and generic CSV/Excel."""

import csv
import io
import re
from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple, Union
import pandas as pd

from src.models import PaymentMode, RawTransaction, TransactionDirection
from src.money import Money


class BankStatementParser:
    """Parses raw Indian corporate bank statement files into standardized RawTransaction objects."""

    BANK_FORMATS = {
        "HDFC": ["Narration", "Chq./Ref.No.", "Value Dt", "Withdrawal Amt.", "Deposit Amt.", "Closing Balance"],
        "ICICI": ["Transaction Date", "Transaction Remarks", "Cheque Number", "Withdrawal Amount (INR)", "Deposit Amount (INR)", "Balance (INR)"],
        "SBI": ["Txn Date", "Description", "Ref No./Cheque No.", "Debit", "Credit", "Balance"],
        "AXIS": ["Tran Date", "PARTICULARS", "CHQNO", "DR", "CR", "BAL"],
    }

    def _infer_payment_mode(self, particulars: str) -> PaymentMode:
        """Infer payment instrument mode from narration text prefix or keywords."""
        p = particulars.upper()
        if p.startswith("UPI") or "/UPI/" in p:
            return PaymentMode.UPI
        elif p.startswith("NEFT") or "/NEFT/" in p:
            return PaymentMode.NEFT
        elif p.startswith("RTGS") or "/RTGS/" in p:
            return PaymentMode.RTGS
        elif p.startswith("IMPS") or "/IMPS/" in p:
            return PaymentMode.IMPS
        elif "CARD" in p or "POS" in p or "CORP CARD" in p:
            return PaymentMode.CORPORATE_CARD
        elif "CHQ" in p or "CHEQUE" in p:
            return PaymentMode.CHEQUE
        elif "CASH" in p:
            return PaymentMode.CASH
        return PaymentMode.OTHER

    def _parse_date(self, val: Any) -> datetime.date:
        """Parse various bank date formats (DD/MM/YYYY, YYYY-MM-DD, DD-MM-YYYY, DD/MM/YY)."""
        if isinstance(val, datetime):
            return val.date()
        s = str(val).strip()

        for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d/%m/%y", "%d-%b-%Y", "%d %b %Y"):
            try:
                return datetime.strptime(s, fmt).date()
            except ValueError:
                pass
        # Fallback to current year
        return datetime.now().date()

    def _parse_amount(self, val: Any) -> Decimal:
        """Parse currency amounts with commas and decimals."""
        if pd.isna(val) or val is None or val == "" or str(val).strip() in ("-", "—", "nil", "NIL"):
            return Decimal("0.00")
        s = str(val).replace(",", "").replace("₹", "").replace("INR", "").replace("Rs.", "").strip()
        try:
            return Decimal(s)
        except Exception:
            return Decimal("0.00")

    def parse_dataframe(self, df: pd.DataFrame, company_id: str = "demo_company") -> List[RawTransaction]:
        """Parse a pandas DataFrame into RawTransaction objects."""
        # Find column mappings
        cols = {str(c).strip().upper(): c for c in df.columns}

        # Date column
        date_col = next((cols[k] for k in cols if any(w in k for w in ("DATE", "DT", "VALUE DT", "TXN DATE"))), None)

        # Particulars/Narration column
        narration_col = next((cols[k] for k in cols if any(w in k for w in ("NARRATION", "PARTICULAR", "DESCRIPTION", "REMARK", "DETAILS"))), None)

        # Debit/Withdrawal column
        debit_col = next((cols[k] for k in cols if any(w in k for w in ("DEBIT", "WITHDRAWAL", "DR", "DR AMOUNT", "DEBIT AMOUNT"))), None)

        # Credit/Deposit column
        credit_col = next((cols[k] for k in cols if any(w in k for w in ("CREDIT", "DEPOSIT", "CR", "CR AMOUNT", "CREDIT AMOUNT"))), None)

        # Reference column
        ref_col = next((cols[k] for k in cols if any(w in k for w in ("REF", "CHQ", "CHEQUE", "UTR", "TRANSACTION ID"))), None)

        if not narration_col or not date_col:
            raise ValueError(f"Unable to detect required date and narration columns. Available columns: {list(df.columns)}")

        txns: List[RawTransaction] = []

        for _, row in df.iterrows():
            narration = str(row[narration_col]).strip() if pd.notna(row[narration_col]) else ""
            if not narration or narration.lower() in ("opening balance", "closing balance", "total", "nan"):
                continue

            txn_date = self._parse_date(row[date_col])
            dr_amt = self._parse_amount(row[debit_col]) if debit_col else Decimal("0.00")
            cr_amt = self._parse_amount(row[credit_col]) if credit_col else Decimal("0.00")

            if dr_amt == Decimal("0.00") and cr_amt == Decimal("0.00"):
                continue

            ref_val = str(row[ref_col]).strip() if ref_col and pd.notna(row[ref_col]) else None
            payment_mode = self._infer_payment_mode(narration)

            txns.append(
                RawTransaction(
                    date=txn_date,
                    particulars=narration,
                    debit=Money(dr_amt),
                    credit=Money(cr_amt),
                    reference=ref_val,
                    payment_mode=payment_mode,
                    vendor_raw=narration,
                    company_id=company_id,
                )
            )

        return txns

    def parse_file(self, file_content: Union[str, bytes, io.BytesIO], filename: str = "statement.csv", company_id: str = "demo_company") -> List[RawTransaction]:
        """Parse raw file content (CSV or Excel) into RawTransactions."""
        if filename.endswith(".xlsx") or filename.endswith(".xls"):
            if isinstance(file_content, (bytes, bytearray)):
                file_content = io.BytesIO(file_content)
            df = pd.read_excel(file_content)
        else:
            if isinstance(file_content, bytes):
                file_content = io.StringIO(file_content.decode("utf-8", errors="ignore"))
            elif isinstance(file_content, str):
                file_content = io.StringIO(file_content)
            df = pd.read_csv(file_content)

        return self.parse_dataframe(df, company_id=company_id)
