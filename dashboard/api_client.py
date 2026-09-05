"""Small authenticated client for the FastAPI financial-close source of truth."""

import os
from typing import Any, Dict, Optional

import httpx
import streamlit as st


class DashboardAPIError(RuntimeError):
    """A user-safe description of an API request failure."""


class DashboardAPI:
    def __init__(self, token: str, base_url: Optional[str] = None):
        self.base_url = (base_url or os.getenv("NIVARA_API_BASE_URL", "http://127.0.0.1:8000")).rstrip("/")
        self.headers = {"Authorization": f"Bearer {token}"}

    def request(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            response = httpx.request(
                method,
                f"{self.base_url}/api/v1{path}",
                headers=self.headers,
                timeout=30.0,
                **kwargs,
            )
        except httpx.HTTPError as exc:
            raise DashboardAPIError("The financial-close service is unavailable. Start the FastAPI backend and try again.") from exc

        if response.is_error:
            try:
                body = response.json()
                message = body.get("message") or body.get("detail") or "Request failed"
            except ValueError:
                message = "Request failed"
            raise DashboardAPIError(str(message))
        try:
            return response.json()
        except ValueError as exc:
            raise DashboardAPIError("The financial-close service returned an invalid response.") from exc

    @classmethod
    def login(cls, email: str, password: str, base_url: Optional[str] = None) -> Dict[str, Any]:
        url = (base_url or os.getenv("NIVARA_API_BASE_URL", "http://127.0.0.1:8000")).rstrip("/")
        try:
            response = httpx.post(f"{url}/api/v1/auth/login", json={"email": email, "password": password}, timeout=30.0)
        except httpx.HTTPError as exc:
            raise DashboardAPIError("The sign-in service is unavailable. Start the FastAPI backend and try again.") from exc
        if response.is_error:
            raise DashboardAPIError("Invalid email or password.")
        try:
            return response.json()
        except ValueError as exc:
            raise DashboardAPIError("The sign-in service returned an invalid response.") from exc

    def summary(self) -> Dict[str, Any]:
        return self.request("GET", "/summary")

    def close_status(self) -> Dict[str, Any]:
        return self.request("GET", "/close/status")

    def upload_statement(self, filename: str, content: bytes) -> Dict[str, Any]:
        return self.request("POST", "/transactions/upload", files={"file": (filename, content)})

    def start_close(self, period: str) -> Dict[str, Any]:
        return self.request("POST", "/close/run-async", json={"period": period, "enable_tier4_llm": True, "enable_ensemble": True})

    def close_task(self, task_id: str) -> Dict[str, Any]:
        return self.request("GET", f"/close/tasks/{task_id}")

    def cancel_close_task(self, task_id: str) -> Dict[str, Any]:
        return self.request("POST", f"/close/tasks/{task_id}/cancel")

    def retry_close_task(self, task_id: str) -> Dict[str, Any]:
        return self.request("POST", f"/close/tasks/{task_id}/retry")

    def close_history(self) -> list[Dict[str, Any]]:
        return self.request("GET", "/close/history")

    def exceptions(self) -> Dict[str, Any]:
        return self.request("GET", "/exceptions/")

    def approve_exception(self, transaction_id: str, auditor: str) -> Dict[str, Any]:
        return self.request("POST", f"/exceptions/{transaction_id}/approve", json={"auditor": auditor})

    def override_exception(self, transaction_id: str, category: str, account_code: str, reason: str, auditor: str) -> Dict[str, Any]:
        return self.request("POST", f"/exceptions/{transaction_id}/override", json={
            "corrected_category": category,
            "corrected_gl_code": account_code,
            "reason": reason,
            "auditor": auditor,
        })

    def reject_exception(self, transaction_id: str, reason: str) -> Dict[str, Any]:
        return self.request("POST", f"/exceptions/{transaction_id}/reject", json={"reason": reason})

    def journals(self, period: str) -> Dict[str, Any]:
        return self.request("GET", f"/reports/journals/{period}")

    def reconciliation(self, period: str) -> Dict[str, Any]:
        return self.request("GET", f"/close/reconciliation/{period}")

    def certify(self, auditor: str, notes: str) -> Dict[str, Any]:
        return self.request("POST", "/close/certify", json={"auditor": auditor, "notes": notes})

    def lock(self, actor: str) -> Dict[str, Any]:
        return self.request("POST", "/close/lock", json={"actor": actor})


def get_api() -> DashboardAPI:
    token = st.session_state.get("auth_token")
    if not token:
        raise DashboardAPIError("Your sign-in session has expired. Sign in again to continue.")
    return DashboardAPI(token)
