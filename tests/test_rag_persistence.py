"""Tests for Persistent SQLite RAG Memory, TF-IDF Embeddings, and Affinity Re-Ranking."""

from pathlib import Path
import pytest
from src.hybrid_rag import HybridRAG


def test_sqlite_rag_persistence(tmp_path):
    db_path = tmp_path / "test_rag.db"
    rag = HybridRAG(db_path=db_path)

    # Initial document count should include Chart of Accounts
    initial_stats = rag.get_stats()
    assert initial_stats["coa_accounts"] > 0

    # Add verified memory
    rag.add_memory_entry({
        "transaction_id": "TXN_PERSIST_1",
        "counterparty": "CLEVERTAP INDIA",
        "canonical_vendor": "CleverTap",
        "particulars": "ENGAGEMENT SAAS SUBSCRIPTION",
        "category": "Software & SaaS",
        "account_code": "6110",
        "verified_by": "Senior Controller",
    })

    # Retrieve with affinity
    results = rag.retrieve("CleverTap subscription", top_k=1, preferred_vendor="CleverTap")
    assert len(results) > 0
    assert results[0]["category"] == "Software & SaaS"

    # Reload a fresh instance from the same SQLite database
    rag2 = HybridRAG(db_path=db_path)
    stats2 = rag2.get_stats()
    assert stats2["historical_memories"] >= 1
    results2 = rag2.retrieve("CleverTap engagement", top_k=1)
    assert len(results2) > 0
    assert "CleverTap" in results2[0]["text"]
