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

from backend.rag import (
    COMPARE_CACHE_SCHEMA_VERSION,
    SCORECARD_CACHE_SCHEMA_VERSION,
    has_expected_script,
    is_latin_heavy_red_flags_payload,
    looks_like_raw_json,
    red_flags_payload_has_marker_leak,
)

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
    parts = [normalize_text(endpoint), "+".join(ids), q, lang]
    # v12.3: version Compare cache keys so stale bad Hindi/Indic answers cannot persist.
    if normalize_text(endpoint) == "compare":
        parts.append(normalize_text(COMPARE_CACHE_SCHEMA_VERSION))
    # v12.5: version Money Check / Claim Check keys so stale drifted Indic scorecards and
    # subsidiary-growth claim answers regenerate from the canonical verified scorecard.
    if normalize_text(endpoint) in {"money-check", "claim-check"}:
        parts.append(normalize_text(SCORECARD_CACHE_SCHEMA_VERSION))
    return "|".join(parts)


def is_valid_cacheable_response(
    endpoint: str,
    response: dict[str, Any] | None,
    language_code: str | None = "en-IN",
) -> bool:
    """Reject empty, offline, malformed, raw-JSON, or wrong-script responses from cache."""
    if not isinstance(response, dict):
        return False
    ep = normalize_text(endpoint)
    lang = language_code or response.get("language_code") or "en-IN"

    model = response.get("model")
    if model is None and isinstance(response.get("brief"), dict):
        model = response["brief"].get("model")
    if not model or model == "offline-extractive":
        return False

    if ep in {"ask", "compare"}:
        answer = str(response.get("answer") or "").strip()
        if not answer or looks_like_raw_json(answer):
            return False
        if not has_expected_script(answer, lang):
            return False
        # v12.3 Gap 1: never cache/serve Compare answers with failed grounding.
        if ep == "compare":
            grounding = response.get("grounding") if isinstance(response.get("grounding"), dict) else {}
            if grounding.get("hallucination_free") is False:
                return False
        return True

    if ep == "red flags" or ep == "red-flags":
        flags = response.get("flags")
        summary = str(response.get("spoken_summary") or "").strip()
        if not isinstance(flags, list) or len(flags) == 0:
            return False
        if not summary or looks_like_raw_json(summary):
            return False
        combined_parts = [summary]
        for item in flags:
            if not isinstance(item, dict):
                return False
            title = str(item.get("title") or "").strip()
            detail = str(item.get("detail") or "").strip()
            if not title or not detail:
                return False
            if looks_like_raw_json(title) or looks_like_raw_json(detail):
                return False
            combined_parts.append(f"{title} {detail}")
        if not has_expected_script(" ".join(combined_parts), lang):
            return False
        # v13.5: never cache or serve red flags that leak a translation marker such as "[9901-3.6%]".
        if red_flags_payload_has_marker_leak(response):
            return False
        # P0.3: never cache Roman Hinglish or other Latin-heavy non-English red flags.
        if is_latin_heavy_red_flags_payload(
            {"flags": flags, "spoken_summary": summary, "language_code": lang},
            lang,
        ):
            return False
        return True

    if ep == "audio brief" or ep == "audio-brief":
        brief = response.get("brief")
        if not isinstance(brief, dict):
            return False
        answer = str(brief.get("answer") or "").strip()
        if not answer or looks_like_raw_json(answer):
            return False
        return True

    if ep in {"claim check", "claim-check"}:
        verdict = str(response.get("verdict") or "").strip().upper()
        headline = str(response.get("headline") or "").strip()
        if verdict not in {"TRUE", "FALSE", "MISLEADING", "NOT STATED"} or not headline:
            return False
        if looks_like_raw_json(headline):
            return False
        return True

    if ep in {"money check", "money-check"}:
        items = response.get("items")
        if not isinstance(items, list) or len(items) == 0:
            return False
        return True

    return True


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
                ep = entry.get("endpoint", "")
                lang = entry.get("language_code", "en-IN")
                if not is_valid_cacheable_response(ep, entry.get("response"), lang):
                    continue
                key = make_key(
                    ep,
                    entry.get("filing_ids") or [],
                    entry.get("question", ""),
                    lang,
                )
                self._entries[key] = entry
                self._seed_keys.add(key)
            for entry in self._read(self.runtime_path):
                ep = entry.get("endpoint", "")
                lang = entry.get("language_code", "en-IN")
                if not is_valid_cacheable_response(ep, entry.get("response"), lang):
                    continue
                key = make_key(
                    ep,
                    entry.get("filing_ids") or [],
                    entry.get("question", ""),
                    lang,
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
            if not is_valid_cacheable_response(endpoint, entry.get("response"), language_code or entry.get("language_code")):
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
    ) -> bool:
        if not is_valid_cacheable_response(endpoint, response, language_code):
            return False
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
                return False
            self._entries[key] = entry
            self._persist_runtime_locked()
        return True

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
