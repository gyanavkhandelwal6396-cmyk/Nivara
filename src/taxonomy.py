"""Chart of accounts taxonomy manager."""

import json
from pathlib import Path
from typing import Dict, List, Optional, Union

from src.config import settings
from src.errors import TaxonomyError
from src.models import Account, AccountType, NormalBalance


class Taxonomy:
    """Chart of accounts taxonomy service."""

    def __init__(self, json_path: Optional[Union[str, Path]] = None):
        path = Path(json_path) if json_path else (settings.data_dir / "taxonomy.json")
        if not path.exists():
            raise TaxonomyError(f"Taxonomy file not found at: {path}")

        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            raise TaxonomyError(f"Failed to load taxonomy JSON: {e}") from e

        self.version: str = data.get("version", "")
        self.currency: str = data.get("currency", "INR")
        self._accounts: Dict[str, Account] = {}
        for acc in data.get("accounts", []):
            account = Account(
                code=acc["code"],
                name=acc["name"],
                type=AccountType(acc["type"]),
                normal_balance=NormalBalance(acc["normal_balance"]),
                parent=acc.get("parent"),
            )
            self._accounts[account.code] = account

        self._categories: Dict[str, str] = data.get("categories", {})

    def get(self, code: str) -> Account:
        if code not in self._accounts:
            raise TaxonomyError(f"Account code not found in taxonomy: {code}")
        return self._accounts[code]

    def exists(self, code: str) -> bool:
        return code in self._accounts

    def resolve_category(self, category: str) -> str:
        if category not in self._categories:
            raise TaxonomyError(f"Category '{category}' not mapped in taxonomy")
        return self._categories[category]

    def all_codes(self) -> List[str]:
        return list(self._accounts.keys())

    def is_expense(self, code: str) -> bool:
        acc = self.get(code)
        return acc.type in (AccountType.EXPENSE, AccountType.COGS)

    def is_asset(self, code: str) -> bool:
        acc = self.get(code)
        return acc.type == AccountType.ASSET


taxonomy = Taxonomy()
