"""Runtime for an explicitly approved local LoRA financial-classification adapter.

The optional ML dependencies are imported only when an approved adapter is
actually enabled. This keeps the API usable in its deterministic-safe mode on
ordinary deployments.
"""

import json
import logging
from pathlib import Path
from threading import RLock
from typing import Any, Dict, Optional

from src.config import settings
from src.model_schema import financial_response_json_schema

logger = logging.getLogger("nivara.fine_tuned_llm")


class FineTunedModelRuntime:
    """Lazy local inference for a reviewed and promoted PEFT/LoRA adapter."""

    def __init__(self, company_id: Optional[str] = None, registry_path: Optional[Path] = None):
        # An adapter is tenant-scoped.  There is deliberately no global
        # fallback registry: cross-tenant training requires a separate,
        # explicit redaction and approval workflow.
        self.company_id = company_id
        self.registry_path = registry_path or (
            settings.data_dir / "models" / "financial_classifier" / "tenants" / str(company_id) / "current.json"
            if company_id else Path("__disabled_without_tenant__")
        )
        self._lock = RLock()
        self._model: Any = None
        self._tokenizer: Any = None
        self._metadata: Optional[Dict[str, Any]] = None

    def approved_metadata(self) -> Optional[Dict[str, Any]]:
        """Return metadata only when the adapter meets the promotion contract."""
        if settings.llm_backend != "approved_lora" or not self.registry_path.exists():
            return None
        try:
            metadata = json.loads(self.registry_path.read_text(encoding="utf-8"))
            metrics = metadata.get("metrics", {})
            if metadata.get("status") != "approved":
                return None
            if metadata.get("tenant_id") != self.company_id:
                return None
            if float(metrics.get("exact_match_accuracy", 0.0)) < settings.llm_min_exact_match_accuracy:
                return None
            if float(metrics.get("category_accuracy", 0.0)) < settings.llm_min_exact_match_accuracy:
                return None
            if float(metrics.get("gl_code_accuracy", 0.0)) < settings.llm_min_exact_match_accuracy:
                return None
            if float(metrics.get("valid_json_rate", 0.0)) < 1.0:
                return None
            if float(metrics.get("taxonomy_valid_rate", 0.0)) < 1.0:
                return None
            if float(metrics.get("unknown_vendor_accuracy", 0.0)) < 0.90:
                return None
            if float(metrics.get("time_period_accuracy", 0.0)) < 0.90:
                return None
            if float(metrics.get("adversarial_exact_match_accuracy", 0.0)) < 0.90:
                return None
            adapter_path = Path(metadata["adapter_path"]).resolve()
            data_root = settings.data_dir.resolve()
            adapter_path.relative_to(data_root)
            if not adapter_path.exists():
                return None
            if not metadata.get("base_model"):
                return None
            if settings.llm_require_schema_enforcement and not metadata.get("schema_enforced", False):
                return None
            if not all(metadata.get(field) for field in ("dataset_sha256", "evaluation_report", "approval_id", "rollback_target")):
                return None
            return metadata
        except (KeyError, TypeError, ValueError, OSError, json.JSONDecodeError):
            logger.warning("Rejected invalid or unapproved local model registry", exc_info=True)
            return None

    @property
    def is_available(self) -> bool:
        return self.approved_metadata() is not None

    def _ensure_loaded(self) -> bool:
        if self._model is not None and self._tokenizer is not None:
            return True
        metadata = self.approved_metadata()
        if not metadata:
            return False
        with self._lock:
            if self._model is not None and self._tokenizer is not None:
                return True
            try:
                import torch
                from peft import PeftModel
                from transformers import AutoModelForCausalLM, AutoTokenizer

                kwargs: Dict[str, Any] = {"local_files_only": settings.llm_local_files_only}
                if torch.cuda.is_available():
                    kwargs["torch_dtype"] = torch.float16
                    kwargs["device_map"] = "auto"
                base_model = AutoModelForCausalLM.from_pretrained(metadata["base_model"], **kwargs)
                self._tokenizer = AutoTokenizer.from_pretrained(
                    metadata["base_model"], local_files_only=settings.llm_local_files_only
                )
                if self._tokenizer.pad_token is None:
                    self._tokenizer.pad_token = self._tokenizer.eos_token
                self._model = PeftModel.from_pretrained(base_model, metadata["adapter_path"])
                self._model.eval()
                self._metadata = metadata
                logger.info("Loaded approved financial LoRA adapter %s", metadata.get("model_version", "unknown"))
                return True
            except ImportError:
                logger.warning("ML runtime unavailable. Install requirements-ml.txt to enable the approved adapter.")
            except Exception:
                logger.exception("Approved adapter could not be loaded; using deterministic fallback")
            self._model = None
            self._tokenizer = None
            return False

    def generate(self, system_prompt: str, user_prompt: str) -> Optional[str]:
        """Generate a response locally. Returns None rather than weakening fallback safety."""
        if not self._ensure_loaded():
            return None
        try:
            import torch
            try:
                from lmformatenforcer import JsonSchemaParser
                from lmformatenforcer.integrations.transformers import build_transformers_prefix_allowed_tokens_fn
            except ImportError:
                if settings.llm_require_schema_enforcement:
                    logger.warning("Schema-constrained decoding unavailable; using deterministic fallback.")
                    return None
                JsonSchemaParser = None
                build_transformers_prefix_allowed_tokens_fn = None

            messages = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ]
            generation_kwargs: Dict[str, Any] = {
                "max_new_tokens": settings.llm_max_new_tokens,
                "do_sample": False,
                "pad_token_id": self._tokenizer.eos_token_id,
            }
            if JsonSchemaParser and build_transformers_prefix_allowed_tokens_fn:
                parser = JsonSchemaParser(financial_response_json_schema())
                generation_kwargs["prefix_allowed_tokens_fn"] = build_transformers_prefix_allowed_tokens_fn(
                    self._tokenizer, parser
                )
            if hasattr(self._tokenizer, "apply_chat_template") and self._tokenizer.chat_template:
                input_ids = self._tokenizer.apply_chat_template(
                    messages, add_generation_prompt=True, return_tensors="pt"
                )
                device = next(self._model.parameters()).device
                input_ids = input_ids.to(device)
                prompt_length = input_ids.shape[-1]
                output_ids = self._model.generate(input_ids=input_ids, **generation_kwargs)
            else:
                prompt = f"SYSTEM: {system_prompt}\nUSER: {user_prompt}\nASSISTANT:"
                encoded = self._tokenizer(prompt, return_tensors="pt")
                device = next(self._model.parameters()).device
                encoded = {key: value.to(device) for key, value in encoded.items()}
                prompt_length = encoded["input_ids"].shape[-1]
                output_ids = self._model.generate(**encoded, **generation_kwargs)
            return self._tokenizer.decode(output_ids[0][prompt_length:], skip_special_tokens=True).strip()
        except Exception:
            logger.exception("Approved adapter inference failed; using deterministic fallback")
            return None
