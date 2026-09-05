"""Statutory tax, trial balance, and journal ledger reporting endpoints."""

import csv
import io
from decimal import Decimal
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Response

from api.auth import get_current_user
from api.auth_models import UserRecord
from api.routes_close import _get_agent
from src.notifications import notification_store

router = APIRouter(prefix="/reports", tags=["Financial & Statutory Reports"])


@router.get("/trial-balance/{period}")
def get_trial_balance(
    period: str,
    current_user: UserRecord = Depends(get_current_user),
):
    """Generate balanced Trial Balance report with line-level account summaries."""
    agent = _get_agent(current_user.company_id)
    journals = [j for j in agent.journals if getattr(j, "period", None) == period or not getattr(j, "period", None)]

    account_balances = {}
    for je in journals:
        for line in je.lines:
            code = line.account_code
            name = line.account_name
            if code not in account_balances:
                account_balances[code] = {
                    "account_code": code,
                    "account_name": name,
                    "total_debit": Decimal("0.00"),
                    "total_credit": Decimal("0.00"),
                }
            account_balances[code]["total_debit"] += line.debit.amount
            account_balances[code]["total_credit"] += line.credit.amount

    lines = list(account_balances.values())
    lines.sort(key=lambda x: x["account_code"])

    sum_dr = sum((l["total_debit"] for l in lines), Decimal("0.00"))
    sum_cr = sum((l["total_credit"] for l in lines), Decimal("0.00"))

    return {
        "company_id": current_user.company_id,
        "period": period,
        "is_balanced": sum_dr == sum_cr,
        "total_debit": str(sum_dr),
        "total_credit": str(sum_cr),
        "variance": str(abs(sum_dr - sum_cr)),
        "accounts": [
            {
                "account_code": l["account_code"],
                "account_name": l["account_name"],
                "debit": str(l["total_debit"]),
                "credit": str(l["total_credit"]),
                "net_balance": str(l["total_debit"] - l["total_credit"]),
            }
            for l in lines
        ],
    }


@router.get("/form-26q/{period}")
def get_form_26q(
    period: str,
    format: str = Query("json", pattern="^(json|csv)$"),
    current_user: UserRecord = Depends(get_current_user),
):
    """Generate quarterly statutory TDS return Form 26Q report."""
    agent = _get_agent(current_user.company_id)
    report = agent.statutory.generate_form_26q(agent.journals, period=period)

    if format == "csv":
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow([
            "Deductee PAN",
            "Deductee Name",
            "Section Code",
            "Payment Amount (INR)",
            "TDS Amount (INR)",
            "Date of Deduction",
            "Challan Ref",
        ])
        for rec in report.get("records", []):
            writer.writerow([
                rec.get("deductee_pan", ""),
                rec.get("deductee_name", ""),
                rec.get("section_code", ""),
                str(rec.get("amount", "0.00")),
                str(rec.get("tds_amount", "0.00")),
                rec.get("date", ""),
                rec.get("challan_ref", "AUTO_ACCRUAL"),
            ])
        csv_data = output.getvalue()
        return Response(
            content=csv_data,
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="form_26q_{period}_{current_user.company_id}.csv"'},
        )

    return report


@router.get("/journals/{period}")
def get_journals(
    period: str,
    format: str = Query("json", pattern="^(json|csv)$"),
    current_user: UserRecord = Depends(get_current_user),
):
    """Retrieve and export all posted double-entry journals for the period."""
    agent = _get_agent(current_user.company_id)
    journals = [j for j in agent.journals if getattr(j, "period", None) == period or not getattr(j, "period", None)]

    if format == "csv":
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow([
            "Journal ID",
            "Date",
            "Account Code",
            "Account Name",
            "Debit (INR)",
            "Credit (INR)",
            "Description",
            "Cost Center",
            "Posted",
            "Reversal",
        ])
        for je in journals:
            for line in je.lines:
                writer.writerow([
                    je.journal_id,
                    str(je.date),
                    line.account_code,
                    line.account_name,
                    str(line.debit.amount),
                    str(line.credit.amount),
                    je.narration,
                    line.cost_center or "",
                    je.posted,
                    je.is_reversal,
                ])
        csv_data = output.getvalue()
        return Response(
            content=csv_data,
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="journals_{period}_{current_user.company_id}.csv"'},
        )

    return {
        "company_id": current_user.company_id,
        "period": period,
        "count": len(journals),
        "journals": [
            {
                "journal_id": j.journal_id,
                "date": str(j.date),
                "narration": j.narration,
                "is_reversal": j.is_reversal,
                "lines": [
                    {
                        "account_code": l.account_code,
                        "account_name": l.account_name,
                        "debit": str(l.debit.amount),
                        "credit": str(l.credit.amount),
                        "cost_center": l.cost_center,
                    }
                    for l in j.lines
                ],
            }
            for j in journals
        ],
    }


@router.get("/notifications")
def get_notification_history(
    limit: int = Query(50, ge=1, le=200),
    current_user: UserRecord = Depends(get_current_user),
):
    """Retrieve audit history of escalation and close notification events."""
    history = notification_store.list_history(company_id=current_user.company_id, limit=limit)
    return {
        "company_id": current_user.company_id,
        "count": len(history),
        "notifications": history,
    }
