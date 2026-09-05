"""Tests for multi-format BankStatementParser."""

import io
import pandas as pd
import pytest
from src.bank_parser import BankStatementParser
from src.models import PaymentMode


def test_parse_hdfc_format_csv():
    parser = BankStatementParser()
    csv_content = """Date,Narration,Chq./Ref.No.,Value Dt,Withdrawal Amt.,Deposit Amt.,Closing Balance
05/08/2026,UPI-RZP*AWS CLOUD EMEA,REF123456,05/08/2026,74210.00,,500000.00
12/08/2026,NEFT-OFFICE RENT AUG WEWORK,REF789012,12/08/2026,185000.00,,315000.00
"""
    txns = parser.parse_file(csv_content, filename="hdfc_statement.csv")
    assert len(txns) == 2
    assert txns[0].debit.amount == 74210
    assert txns[0].payment_mode == PaymentMode.UPI
    assert txns[1].debit.amount == 185000
    assert txns[1].payment_mode == PaymentMode.NEFT


def test_parse_icici_format_csv():
    parser = BankStatementParser()
    csv_content = """Transaction Date,Transaction Remarks,Cheque Number,Withdrawal Amount (INR),Deposit Amount (INR),Balance (INR)
2026-08-10,RTGS-CORP LEGAL ADVISORY,RTGS999,75000.00,,425000.00
"""
    txns = parser.parse_file(csv_content, filename="icici_statement.csv")
    assert len(txns) == 1
    assert txns[0].debit.amount == 75000
    assert txns[0].payment_mode == PaymentMode.RTGS


def test_infer_payment_modes():
    parser = BankStatementParser()
    assert parser._infer_payment_mode("UPI-12345-GOOGLE") == PaymentMode.UPI
    assert parser._infer_payment_mode("NEFT-WEWORK") == PaymentMode.NEFT
    assert parser._infer_payment_mode("RTGS-SALARY") == PaymentMode.RTGS
    assert parser._infer_payment_mode("IMPS-VENDOR") == PaymentMode.IMPS
    assert parser._infer_payment_mode("CORP CARD POS APPLE") == PaymentMode.CORPORATE_CARD
