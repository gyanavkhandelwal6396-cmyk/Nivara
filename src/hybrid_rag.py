"""Hybrid Dense-Sparse RAG Engine with SQLite Persistence, TF-IDF Embeddings, and Contextual Re-Ranking."""

import json
import math
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import numpy as np

from src.config import settings
from src.taxonomy import taxonomy


def _tokenize(text: str) -> List[str]:
    """Tokenize and normalize text into clean words."""
    cleaned = re.sub(r"[^a-zA-Z0-9\s]", " ", text.lower())
    return [w for w in cleaned.split() if len(w) > 1]


class BM25Retriever:
    """Sparse BM25 lexical retriever."""

    def __init__(self, k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self.corpus: List[Dict[str, Any]] = []
        self.doc_tokens: List[List[str]] = []
        self.doc_lens: List[int] = []
        self.avg_doc_len: float = 0.0
        self.df: Dict[str, int] = {}
        self.idf: Dict[str, float] = {}

    def index(self, documents: List[Dict[str, Any]], text_field: str = "text") -> None:
        """Index documents for BM25 search."""
        self.corpus = list(documents)
        self.doc_tokens = [_tokenize(doc.get(text_field, "")) for doc in self.corpus]
        self.doc_lens = [len(tokens) for tokens in self.doc_tokens]
        self.avg_doc_len = (sum(self.doc_lens) / len(self.doc_lens)) if self.doc_lens else 1.0

        self.df = {}
        n_docs = len(self.corpus)
        for tokens in self.doc_tokens:
            unique_tokens = set(tokens)
            for token in unique_tokens:
                self.df[token] = self.df.get(token, 0) + 1

        self.idf = {}
        for token, freq in self.df.items():
            self.idf[token] = math.log(1.0 + (n_docs - freq + 0.5) / (freq + 0.5))

    def add_document(self, doc: Dict[str, Any], text_field: str = "text") -> None:
        """Incrementally index a single document for BM25 search."""
        self.corpus.append(doc)
        tokens = _tokenize(doc.get(text_field, ""))
        self.doc_tokens.append(tokens)
        self.doc_lens.append(len(tokens))
        self.avg_doc_len = (sum(self.doc_lens) / len(self.doc_lens)) if self.doc_lens else 1.0
        n_docs = len(self.corpus)
        unique_tokens = set(tokens)
        for token in unique_tokens:
            self.df[token] = self.df.get(token, 0) + 1
            freq = self.df[token]
            self.idf[token] = math.log(1.0 + (n_docs - freq + 0.5) / (freq + 0.5))

    def search(self, query: str, top_k: int = 5) -> List[Tuple[Dict[str, Any], float]]:
        """Search indexed documents using BM25 scoring."""
        if not self.corpus:
            return []

        q_tokens = _tokenize(query)
        scores = []

        for idx, tokens in enumerate(self.doc_tokens):
            score = 0.0
            doc_len = self.doc_lens[idx]
            token_counts: Dict[str, int] = {}
            for t in tokens:
                token_counts[t] = token_counts.get(t, 0) + 1

            for q in q_tokens:
                if q not in token_counts:
                    continue
                tf = token_counts[q]
                idf = self.idf.get(q, 0.1)
                num = tf * (self.k1 + 1.0)
                den = tf + self.k1 * (1.0 - self.b + self.b * (doc_len / self.avg_doc_len))
                score += idf * (num / den)

            scores.append((self.corpus[idx], score))

        scores.sort(key=lambda x: x[1], reverse=True)
        return scores[:top_k]


class TFIDFDenseRetriever:
    """TF-IDF weighted semantic dense representation with character n-grams and cosine similarity."""

    def __init__(self, embedding_dim: int = 128):
        self.dim = embedding_dim
        self.corpus: List[Dict[str, Any]] = []
        self.embeddings: Optional[np.ndarray] = None
        self.idf_weights: Dict[str, float] = {}

    def _compute_idf(self, documents: List[Dict[str, Any]], text_field: str = "text") -> None:
        """Compute corpus-level token IDF weights."""
        doc_count = len(documents)
        df: Dict[str, int] = {}
        for doc in documents:
            tokens = set(_tokenize(doc.get(text_field, "")))
            for t in tokens:
                df[t] = df.get(t, 0) + 1

        self.idf_weights = {}
        for t, count in df.items():
            self.idf_weights[t] = math.log((doc_count + 1.0) / (count + 1.0)) + 1.0

    def _embed(self, text: str) -> np.ndarray:
        """Generate TF-IDF weighted normalized dense embedding."""
        tokens = _tokenize(text)
        vec = np.zeros(self.dim, dtype=np.float32)
        if not tokens:
            return vec

        for token in tokens:
            w = self.idf_weights.get(token, 1.0)
            h = hash(token) % self.dim
            vec[h] += float(w)

            # Character 3-grams
            for i in range(len(token) - 2):
                tri = token[i : i + 3]
                h_tri = hash(tri) % self.dim
                vec[h_tri] += float(w * 0.5)

        norm = np.linalg.norm(vec)
        if norm > 0:
            vec = vec / norm
        return vec

    def index(self, documents: List[Dict[str, Any]], text_field: str = "text") -> None:
        """Index corpus into dense vector space."""
        self.corpus = list(documents)
        if not self.corpus:
            self.embeddings = None
            return

        self._compute_idf(self.corpus, text_field=text_field)
        embeds = [self._embed(doc.get(text_field, "")) for doc in self.corpus]
        self.embeddings = np.stack(embeds)

    def add_document(self, doc: Dict[str, Any], text_field: str = "text") -> None:
        """Incrementally add a document and append its normalized dense embedding."""
        self.corpus.append(doc)
        text = doc.get(text_field, "")
        tokens = set(_tokenize(text))
        doc_count = len(self.corpus)
        for t in tokens:
            self.idf_weights[t] = math.log((doc_count + 1.0) / 2.0) + 1.0
        vec = self._embed(text)
        if self.embeddings is None:
            self.embeddings = vec.reshape(1, -1)
        else:
            self.embeddings = np.vstack([self.embeddings, vec.reshape(1, -1)])

    def search(self, query: str, top_k: int = 5) -> List[Tuple[Dict[str, Any], float]]:
        """Search documents by dense cosine similarity."""
        if self.embeddings is None or len(self.corpus) == 0:
            return []

        q_vec = self._embed(query)
        sims = np.dot(self.embeddings, q_vec)
        top_indices = np.argsort(-sims)[:top_k]

        return [(self.corpus[idx], float(sims[idx])) for idx in top_indices]


class HybridRAG:
    """Production-grade Hybrid Dense-Sparse RAG with SQLite persistence, RRF, decay, and affinity re-ranking."""

    def __init__(self, db_path: Optional[Path] = None, memory_path: Optional[Path] = None):
        self.db_path = db_path or (settings.data_dir / "rag_memory.db")
        self.legacy_json_path = memory_path or (settings.data_dir / "historical_memory.json")
        self._conn: Optional[sqlite3.Connection] = None
        self.bm25 = BM25Retriever()
        self.dense = TFIDFDenseRetriever()
        self.documents: List[Dict[str, Any]] = []
        self._doc_id_map: Dict[int, int] = {}
        self.query_logs: List[Dict[str, Any]] = []

        self._init_db()
        self._load_and_index()

    def _get_conn(self) -> sqlite3.Connection:
        if self._conn is None:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.execute("PRAGMA busy_timeout=5000")
        return self._conn

    def _init_db(self) -> None:
        """Initialize SQLite memory table and seed from legacy JSON if empty."""
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS rag_memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                transaction_id TEXT,
                counterparty TEXT,
                canonical_vendor TEXT,
                particulars TEXT,
                category TEXT,
                account_code TEXT,
                created_at TEXT,
                verified_by TEXT
            )
            """
        )
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_rag_txn_id ON rag_memories(transaction_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_rag_vendor ON rag_memories(canonical_vendor)")
        cursor.execute("SELECT COUNT(*) FROM rag_memories")
        count = cursor.fetchone()[0]

        if count == 0 and self.legacy_json_path.exists():
            try:
                with open(self.legacy_json_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    for e in data.get("entries", []):
                        cursor.execute(
                            """
                            INSERT INTO rag_memories (
                                transaction_id, counterparty, canonical_vendor,
                                particulars, category, account_code, created_at, verified_by
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                e.get("transaction_id", ""),
                                e.get("counterparty", ""),
                                e.get("canonical_vendor", ""),
                                e.get("particulars", ""),
                                e.get("category", ""),
                                e.get("account_code", ""),
                                e.get("created_at", "2026-01-01T00:00:00Z"),
                                e.get("verified_by", "SYSTEM_SEED"),
                            ),
                        )
            except Exception:
                pass
        conn.commit()

    def _load_and_index(self) -> None:
        """Load Chart of Accounts and SQLite verified memories into hybrid indexes."""
        docs = []

        # 1. Index Chart of Accounts (Immutable Ground Truth)
        for code in taxonomy.all_codes():
            acc = taxonomy.get(code)
            docs.append(
                {
                    "doc_type": "ACCOUNT",
                    "account_code": acc.code,
                    "account_name": acc.name,
                    "category": acc.name,
                    "text": f"Account {acc.code} {acc.name} Type {acc.type.value} Normal Balance {acc.normal_balance.value}",
                    "created_at": "2026-01-01T00:00:00Z",
                }
            )

        # 2. Index Verified Historical Memories from SQLite
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT transaction_id, counterparty, canonical_vendor, particulars, category, account_code, created_at
            FROM rag_memories ORDER BY id ASC
            """
        )
        for row in cursor.fetchall():
            docs.append(
                {
                    "doc_type": "HISTORICAL_TXN",
                    "transaction_id": row[0],
                    "counterparty": row[1],
                    "canonical_vendor": row[2],
                    "particulars": row[3],
                    "category": row[4],
                    "account_code": row[5],
                    "created_at": row[6],
                    "text": f"{row[1]} {row[2]} {row[3]} {row[4]} {row[5]}",
                }
            )

        self.documents = docs
        self._doc_id_map = {id(doc): idx for idx, doc in enumerate(docs)}
        self.bm25.index(docs, text_field="text")
        self.dense.index(docs, text_field="text")

    def _calculate_freshness(self, created_at: str, lambda_decay: float = 0.05) -> float:
        """Exponential freshness decay based on memory age in months."""
        try:
            ts = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
            now = datetime.now(timezone.utc)
            months_old = max(0.0, (now - ts).total_seconds() / (30.0 * 86400.0))
            return math.exp(-lambda_decay * months_old)
        except Exception:
            return 1.0

    def retrieve(
        self,
        query: str,
        top_k: int = 3,
        rrf_k: int = 60,
        preferred_vendor: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Retrieve top documents via Reciprocal Rank Fusion, temporal freshness, and affinity re-ranking."""
        sparse_results = self.bm25.search(query, top_k=top_k * 2)
        dense_results = self.dense.search(query, top_k=top_k * 2)

        rrf_scores: Dict[int, float] = {}

        for rank, (doc, _) in enumerate(sparse_results):
            doc_idx = self._doc_id_map.get(id(doc))
            if doc_idx is None:
                doc_idx = self.documents.index(doc) if doc in self.documents else -1
            if doc_idx >= 0:
                rrf_scores[doc_idx] = rrf_scores.get(doc_idx, 0.0) + (1.0 / (rrf_k + rank + 1))

        for rank, (doc, _) in enumerate(dense_results):
            doc_idx = self._doc_id_map.get(id(doc))
            if doc_idx is None:
                doc_idx = self.documents.index(doc) if doc in self.documents else -1
            if doc_idx >= 0:
                rrf_scores[doc_idx] = rrf_scores.get(doc_idx, 0.0) + (1.0 / (rrf_k + rank + 1))

        # Apply Freshness & Vendor Affinity Re-Ranking
        adjusted_scores: List[Tuple[int, float]] = []
        for idx, score in rrf_scores.items():
            doc = self.documents[idx]
            freshness = self._calculate_freshness(doc.get("created_at", "2026-01-01T00:00:00Z"))
            affinity_bonus = 1.0

            if preferred_vendor:
                v_canon = (doc.get("canonical_vendor") or "").upper()
                if v_canon and preferred_vendor.upper() in v_canon:
                    affinity_bonus = 1.25

            final_rrf = score * freshness * affinity_bonus
            adjusted_scores.append((idx, final_rrf))

        adjusted_scores.sort(key=lambda x: x[1], reverse=True)

        top_docs = []
        for idx, score in adjusted_scores[:top_k]:
            doc_copy = dict(self.documents[idx])
            doc_copy["rrf_score"] = round(score, 5)
            top_docs.append(doc_copy)

        self.query_logs.append({
            "query": query,
            "top_result": top_docs[0].get("category") if top_docs else None,
            "top_score": top_docs[0].get("rrf_score") if top_docs else 0.0,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })

        return top_docs

    def add_memory_entry(self, entry: Dict[str, Any]) -> None:
        """Persist verified transaction memory to SQLite and incrementally update indexes."""
        created_at = entry.get("created_at") or datetime.now(timezone.utc).isoformat()

        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO rag_memories (
                transaction_id, counterparty, canonical_vendor,
                particulars, category, account_code, created_at, verified_by
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                entry.get("transaction_id", ""),
                entry.get("counterparty", ""),
                entry.get("canonical_vendor", ""),
                entry.get("particulars", ""),
                entry.get("category", ""),
                entry.get("account_code", ""),
                created_at,
                entry.get("verified_by", "HUMAN_CONTROLLER"),
            ),
        )
        conn.commit()

        doc = {
            "doc_type": "HISTORICAL_TXN",
            "transaction_id": entry.get("transaction_id", ""),
            "counterparty": entry.get("counterparty", ""),
            "canonical_vendor": entry.get("canonical_vendor", ""),
            "account_code": entry.get("account_code", ""),
            "category": entry.get("category", ""),
            "created_at": created_at,
            "text": f"{entry.get('counterparty', '')} {entry.get('canonical_vendor', '')} {entry.get('particulars', '')} {entry.get('category', '')} {entry.get('account_code', '')}",
        }
        self.documents.append(doc)
        self._doc_id_map[id(doc)] = len(self.documents) - 1
        self.bm25.add_document(doc, text_field="text")
        self.dense.add_document(doc, text_field="text")

    def get_stats(self) -> Dict[str, Any]:
        """Return RAG memory index statistics."""
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM rag_memories")
        mem_count = cursor.fetchone()[0]

        return {
            "total_documents": len(self.documents),
            "historical_memories": mem_count,
            "coa_accounts": len(taxonomy.all_codes()),
            "total_queries_logged": len(self.query_logs),
        }
