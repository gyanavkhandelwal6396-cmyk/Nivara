"""Enterprise ERP Connector & Bi-Directional Synchronization Bridge (SAP / NetSuite / Tally Prime / CSV)."""

import csv
import io
import json
from datetime import datetime
from typing import Any, Dict, List, Optional

from src.models import CostCenter, JournalEntry


class ERPBridge:
    """Translates Nivara double-entry journals into standard Enterprise ERP accounting documents."""

    def __init__(self, company_code: str = "1000", chart_of_accounts: str = "INT"):
        self.company_code = company_code
        self.chart_of_accounts = chart_of_accounts
        self._doc_sequence = 100000

    def generate_sap_bapi_payload(self, journal: JournalEntry) -> Dict[str, Any]:
        """Generate SAP S/4HANA BAPI_ACC_DOCUMENT_POST compliant JSON structure."""
        self._doc_sequence += 1
        sap_doc_num = f"SAP_{journal.period or '2026'}_{self._doc_sequence}"
        journal.erp_doc_number = sap_doc_num

        header = {
            "BUS_ACT": "RFBU",
            "USERNAME": "NIVARA_AI_CONTROLLER",
            "HEADER_TXT": journal.narration[:25],
            "COMP_CODE": self.company_code,
            "DOC_DATE": str(journal.date),
            "PSTNG_DATE": str(journal.date),
            "FIS_PERIOD": (journal.period.split("-")[1] if journal.period and "-" in journal.period else "08"),
            "DOC_TYPE": "KR",  # Vendor invoice / payment doc type
            "REF_DOC_NO": journal.transaction_id,
        }

        account_gl = []
        currency_amount = []

        for i, line in enumerate(journal.lines, 1):
            is_debit = line.debit.is_positive()
            amt = line.debit.amount if is_debit else line.credit.amount

            account_gl.append({
                "ITEMNO_ACC": i,
                "GL_ACCOUNT": line.account_code.zfill(10),
                "ITEM_TEXT": line.narration[:50],
                "COSTCENTER": (line.cost_center.value if line.cost_center else "CC_GENERAL"),
                "BUS_AREA": "1000",
            })

            currency_amount.append({
                "ITEMNO_ACC": i,
                "CURR_TYPE": "00",
                "CURRENCY": "INR",
                "AMT_DOCCUR": float(amt if is_debit else -amt),
            })

        return {
            "DOCUMENTHEADER": header,
            "ACCOUNTGL": account_gl,
            "CURRENCYAMOUNT": currency_amount,
            "ERP_DOC_NUMBER": sap_doc_num,
        }

    def generate_netsuite_payload(self, journal: JournalEntry) -> Dict[str, Any]:
        """Generate Oracle NetSuite SuiteTalk REST API Journal payload."""
        self._doc_sequence += 1
        ns_doc_num = f"NS_JE_{journal.period or '2026'}_{self._doc_sequence}"

        lines = []
        for line in journal.lines:
            lines.append({
                "account": {"id": line.account_code, "name": line.account_name},
                "debit": float(line.debit.amount) if line.debit.is_positive() else None,
                "credit": float(line.credit.amount) if line.credit.is_positive() else None,
                "memo": line.narration,
                "department": {"name": line.cost_center.value if line.cost_center else "CC_GENERAL"},
            })

        return {
            "tranId": ns_doc_num,
            "tranDate": str(journal.date),
            "memo": journal.narration,
            "subsidiary": {"id": self.company_code},
            "line": lines,
        }

    def generate_tally_xml_payload(self, journal: JournalEntry) -> str:
        """Generate Tally Prime XML Voucher payload for automated XML import."""
        self._doc_sequence += 1
        tally_doc_num = f"TALLY_VCH_{journal.period or '2026'}_{self._doc_sequence}"

        tally_date = journal.date.strftime("%Y%m%d")
        xml_lines = [
            "<ENVELOPE>",
            "  <HEADER>",
            "    <TALLYREQUEST>Import Data</TALLYREQUEST>",
            "  </HEADER>",
            "  <BODY>",
            "    <IMPORTDATA>",
            "      <REQUESTDESC>",
            "        <REPORTNAME>Vouchers</REPORTNAME>",
            "      </REQUESTDESC>",
            "      <REQUESTDATA>",
            f'        <TALLYMESSAGE xmlns:UDF="TallyUDF">',
            f'          <VOUCHER VCHTYPE="Journal" ACTION="Create" DATE="{tally_date}">',
            f"            <VOUCHERNUMBER>{tally_doc_num}</VOUCHERNUMBER>",
            f"            <DATE>{tally_date}</DATE>",
            f"            <NARRATION>{journal.narration}</NARRATION>",
        ]

        for line in journal.lines:
            is_debit = line.debit.is_positive()
            amt = float(line.debit.amount if is_debit else line.credit.amount)
            # Tally convention: positive is credit, negative is debit
            tally_amt = -amt if is_debit else amt
            is_debit_str = "Yes" if is_debit else "No"

            xml_lines.extend([
                "            <ALLLEDGERENTRIES.LIST>",
                f"              <LEDGERNAME>{line.account_name}</LEDGERNAME>",
                f"              <ISDEEMEDPOSITIVE>{is_debit_str}</ISDEEMEDPOSITIVE>",
                f"              <AMOUNT>{tally_amt:.2f}</AMOUNT>",
                "            </ALLLEDGERENTRIES.LIST>",
            ])

        xml_lines.extend([
            "          </VOUCHER>",
            "        </TALLYMESSAGE>",
            "      </REQUESTDATA>",
            "    </IMPORTDATA>",
            "  </BODY>",
            "</ENVELOPE>",
        ])

        return "\n".join(xml_lines)

    def export_batch(self, journals: List[JournalEntry], target_erp: str = "SAP") -> List[Any]:
        """Export a batch of posted journals to target ERP format."""
        results = []
        for je in journals:
            if target_erp.upper() == "SAP":
                results.append(self.generate_sap_bapi_payload(je))
            elif target_erp.upper() in ("NETSUITE", "ORACLE"):
                results.append(self.generate_netsuite_payload(je))
            elif target_erp.upper() == "TALLY":
                results.append({"voucher_xml": self.generate_tally_xml_payload(je)})
            else:
                results.append(self.generate_sap_bapi_payload(je))
        return results

    def generate_csv_export(self, journals: List[JournalEntry]) -> str:
        """Generate generic CSV general ledger export for standard ERPs/accounting software."""
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow([
            "Journal ID",
            "Transaction ID",
            "Date",
            "Period",
            "Account Code",
            "Account Name",
            "Debit",
            "Credit",
            "Currency",
            "Narration",
            "Cost Center",
        ])
        for j in journals:
            for line in j.lines:
                writer.writerow([
                    j.journal_id,
                    j.transaction_id,
                    str(j.date),
                    j.period,
                    line.account_code,
                    line.account_name,
                    f"{line.debit.amount:.2f}",
                    f"{line.credit.amount:.2f}",
                    "INR",
                    line.narration or j.narration,
                    line.cost_center.value if line.cost_center else "",
                ])
        return output.getvalue()

    def export_via_webhook(self, journals: List[JournalEntry], webhook_url: str, erp_type: str = "GENERIC") -> Dict[str, Any]:
        """Transmit journal entries batch via HTTPS webhook to target ERP system."""
        import httpx
        try:
            if erp_type.upper() == "CSV":
                payload = self.generate_csv_export(journals)
                headers = {"Content-Type": "text/csv"}
                resp = httpx.post(webhook_url, content=payload, headers=headers, timeout=15.0)
            else:
                payload = self.export_batch(journals, target_erp=erp_type)
                resp = httpx.post(webhook_url, json=payload, timeout=15.0)
            return {
                "status_code": resp.status_code,
                "success": 200 <= resp.status_code < 300,
                "journals_count": len(journals),
                "target_erp": erp_type,
            }
        except Exception as e:
            return {
                "status_code": 0,
                "success": False,
                "error": str(e),
                "journals_count": len(journals),
                "target_erp": erp_type,
            }
