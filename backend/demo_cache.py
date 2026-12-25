"""Deterministic zero-credit response cache for sample and repeated demo queries.

Lookup key = normalized endpoint + filing id(s) + question + language.
Seeded from ``data/demo_cache.json`` (committed, recorded live Sarvam responses).
Runtime live responses are kept in memory and mirrored to a file-backed runtime
cache (``DEMO_CACHE_RUNTIME_PATH``, default ``data/demo_cache_runtime.json``).
"""

from __future__ import annotations

import copy
import json
import os
import re
import threading
import unicodedata
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
SEED_CACHE_PATH = ROOT_DIR / "data" / "demo_cache.json"

_PUNCT_RE = re.compile(r"[\s\.,;:!?\"'\u2018\u2019\u201c\u201d\u0964\u0965()\[\]{}]+")


def normalize_text(value: str | None) -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).casefold()
    text = _PUNCT_RE.sub(" ", text)
    return re.sub(r"\s+", " ", text).strip()


def make_key(endpoint: str, filing_ids: list[str] | str, question: str | None, language_code: str | None) -> str:
    if isinstance(filing_ids, str):
        filing_ids = [filing_ids]
    ids = [normalize_text(f) for f in filing_ids]
    if endpoint == "compare":
        # Comparison order does not change the substance of the answer.
        ids = sorted(set(ids))
    lang = normalize_text(language_code) or "en-in"
    q = "" if endpoint in {"red-flags", "audio-brief"} else normalize_text(question)
    return "|".join([normalize_text(endpoint), "+".join(ids), q, lang])


class DemoCache:
    def __init__(self, seed_path: Path = SEED_CACHE_PATH, runtime_path: Path | None = None) -> None:
        self.seed_path = Path(seed_path)
        env_runtime = os.getenv("DEMO_CACHE_RUNTIME_PATH", "").strip()
        self.runtime_path = Path(runtime_path) if runtime_path else (
            Path(env_runtime) if env_runtime else ROOT_DIR / "data" / "demo_cache_runtime.json"
        )
        self._lock = threading.Lock()
        self._entries: dict[str, dict[str, Any]] = {}
        self._seed_keys: set[str] = set()
        self.reload()

    @staticmethod
    def _read(path: Path) -> list[dict[str, Any]]:
        if not path.exists():
            return []
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return []
        entries = raw.get("entries", []) if isinstance(raw, dict) else raw
        return [e for e in entries if isinstance(e, dict) and isinstance(e.get("response"), dict)]

    def reload(self) -> None:
        with self._lock:
            self._entries = {}
            self._seed_keys = set()
            for entry in self._read(self.seed_path):
                key = make_key(
                    entry.get("endpoint", ""),
                    entry.get("filing_ids") or [],
                    entry.get("question", ""),
                    entry.get("language_code", "en-IN"),
                )
                self._entries[key] = entry
                self._seed_keys.add(key)
            for entry in self._read(self.runtime_path):
                key = make_key(
                    entry.get("endpoint", ""),
                    entry.get("filing_ids") or [],
                    entry.get("question", ""),
                    entry.get("language_code", "en-IN"),
                )
                self._entries.setdefault(key, entry)

    def get(
        self,
        endpoint: str,
        filing_ids: list[str] | str,
        question: str | None,
        language_code: str | None,
    ) -> dict[str, Any] | None:
        key = make_key(endpoint, filing_ids, question, language_code)
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            resp = copy.deepcopy(entry["response"])
        resp["cached"] = True
        return resp

    def put(
        self,
        endpoint: str,
        filing_ids: list[str] | str,
        question: str | None,
        language_code: str | None,
        response: dict[str, Any],
    ) -> None:
        if isinstance(filing_ids, str):
            filing_ids = [filing_ids]
        stored = copy.deepcopy(response)
        stored.pop("cached", None)
        entry = {
            "endpoint": endpoint,
            "filing_ids": list(filing_ids),
            "question": "" if endpoint in {"red-flags", "audio-brief"} else (question or ""),
            "language_code": language_code or "en-IN",
            "source": "runtime",
            "response": stored,
        }
        key = make_key(endpoint, filing_ids, question, language_code)
        with self._lock:
            if key in self._seed_keys:
                return
            self._entries[key] = entry
            self._persist_runtime_locked()

    def _persist_runtime_locked(self) -> None:
        if os.getenv("DEMO_CACHE_PERSIST", "1").strip() == "0":
            return
        runtime_entries = [e for k, e in self._entries.items() if k not in self._seed_keys]
        try:
            self.runtime_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.runtime_path.with_suffix(".tmp")
            tmp.write_text(
                json.dumps({"version": 1, "entries": runtime_entries}, ensure_ascii=False), encoding="utf-8"
            )
            tmp.replace(self.runtime_path)
        except Exception:
            # Read-only filesystem: the in-memory cache still works.
            pass

    def cached_filing_ids(self) -> list[str]:
        with self._lock:
            ids: set[str] = set()
            for entry in self._entries.values():
                ids.update(entry.get("filing_ids") or [])
            return sorted(ids)

    def size(self) -> int:
        with self._lock:
            return len(self._entries)


demo_cache = DemoCache()
