"""PDF ingestion pipeline: Sarvam Vision primary (with disk cache) + PyMuPDF offline fallback."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import pymupdf

from backend.sarvam_client import SarvamClient, extract_vision_pages

ROOT_DIR = Path(__file__).resolve().parent.parent
SAMPLE_FILINGS_DIR = ROOT_DIR / "data" / "sample_filings"
CACHE_DIR = ROOT_DIR / "data" / "index_cache"
VISION_CACHE_DIR = ROOT_DIR / "data" / "cache"


@dataclass
class DocumentChunk:
    chunk_id: str
    filing_id: str
    page: int
    text: str
    tables_md: list[str] = field(default_factory=list)
    parser: str = "pymupdf"


@dataclass
class ParsedFiling:
    filing_id: str
    title: str
    source_path: str
    num_pages: int
    parser: str
    chunks: list[DocumentChunk]


PDF_LIGATURES = {
    "\ufb00": "ff",
    "\ufb01": "fi",
    "\ufb02": "fl",
    "\ufb03": "ffi",
    "\ufb04": "ffl",
    "\ufb05": "st",
    "\ufb06": "st",
}


def normalize_pdf_ligatures(text: str) -> str:
    """Turn PDF ligature glyphs (e.g. 'O\ufb03cer') back into plain letters."""
    if not text:
        return text
    for lig, plain in PDF_LIGATURES.items():
        if lig in text:
            text = text.replace(lig, plain)
    # Some extractors emit U+01AF 'Ư' where an 'ff' ligature belongs ("OƯicer" -> "Officer").
    if "\u01af" in text or "\u01b0" in text:
        text = re.sub("(?<=[A-Za-z])[\u01af\u01b0](?=[A-Za-z])", "ff", text)
    return text


def _clean_text(text: str) -> str:
    text = normalize_pdf_ligatures(text)
    text = text.replace("\u00a0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _extract_tables_markdown(page: pymupdf.Page) -> list[str]:
    """Extract tables as clean Markdown via PyMuPDF's built-in table finder."""
    tables_md: list[str] = []
    try:
        finder = page.find_tables()
        for tbl in finder.tables[:4]:
            rows = tbl.extract()
            if not rows or len(rows) < 2:
                continue
            cleaned = [
                [re.sub(r"\s+", " ", str(cell or "")).strip() for cell in row]
                for row in rows
            ]
            width = max(len(r) for r in cleaned)
            if width < 2:
                continue
            header = cleaned[0] + [""] * (width - len(cleaned[0]))
            lines = [
                "| " + " | ".join(header) + " |",
                "| " + " | ".join(["---"] * width) + " |",
            ]
            for row in cleaned[1:25]:
                padded = row + [""] * (width - len(row))
                lines.append("| " + " | ".join(padded) + " |")
            tables_md.append("\n".join(lines))
    except Exception:
        return []
    return tables_md


def _chunk_page_text(
    filing_id: str,
    page_num: int,
    text: str,
    tables_md: list[str],
    parser: str,
    max_chars: int = 2400,
    overlap: int = 250,
) -> list[DocumentChunk]:
    """Split long pages into overlapping page-indexed chunks while preserving tables."""
    clean = _clean_text(text)
    if not clean and not tables_md:
        return []
    if len(clean) <= max_chars:
        return [
            DocumentChunk(
                chunk_id=f"{filing_id}_p{page_num}_c0",
                filing_id=filing_id,
                page=page_num,
                text=clean,
                tables_md=tables_md,
                parser=parser,
            )
        ]

    chunks: list[DocumentChunk] = []
    start = 0
    idx = 0
    while start < len(clean):
        end = min(len(clean), start + max_chars)
        slice_text = clean[start:end].strip()
        chunks.append(
            DocumentChunk(
                chunk_id=f"{filing_id}_p{page_num}_c{idx}",
                filing_id=filing_id,
                page=page_num,
                text=slice_text,
                tables_md=tables_md if idx == 0 else [],
                parser=parser,
            )
        )
        if end >= len(clean):
            break
        start = max(0, end - overlap)
        idx += 1
    return chunks


def _build_filing_from_vision_pages(
    fid: str,
    path: Path,
    pages: list[dict[str, Any]],
) -> ParsedFiling:
    chunks: list[DocumentChunk] = []
    for p in pages:
        chunks.extend(
            _chunk_page_text(
                fid,
                int(p["page"]),
                str(p.get("text") or ""),
                list(p.get("tables_md") or []),
                parser="sarvam-vision",
            )
        )
    return ParsedFiling(
        filing_id=fid,
        title=fid.replace("_", " ").title(),
        source_path=str(path),
        num_pages=max((int(p["page"]) for p in pages), default=0),
        parser="sarvam-vision",
        chunks=chunks,
    )


def parse_pdf_local(
    pdf_path: str | Path,
    filing_id: str | None = None,
    *,
    extract_tables: bool = True,
    original_page_numbers: list[int] | None = None,
) -> ParsedFiling:
    """Fast deterministic local PDF parser using PyMuPDF (offline/unit-test fallback).

    extract_tables=False skips PyMuPDF's per-page table finder, which dominates parse time
    (~0.15-0.5s per page on a laptop, several times slower on a 0.25 vCPU host). Chunk ids
    and page text are identical either way, so tables can be filled in later.

    original_page_numbers: optional 1-indexed original PDF page numbers parallel to the
    stored document's physical pages (used when a live filing keeps first-N pages plus
    selected later pages without remapping citations).
    """
    path = Path(pdf_path)
    fid = filing_id or path.stem
    doc = pymupdf.open(path)
    chunks: list[DocumentChunk] = []
    stored_count = len(doc)
    for i, page in enumerate(doc, start=1):
        if original_page_numbers and 0 < i <= len(original_page_numbers):
            page_num = int(original_page_numbers[i - 1])
        else:
            page_num = i
        text = page.get_text("text")
        tables_md = _extract_tables_markdown(page) if extract_tables else []
        chunks.extend(_chunk_page_text(fid, page_num, text, tables_md, parser="pymupdf"))
    if original_page_numbers:
        num_pages = max(int(p) for p in original_page_numbers) if original_page_numbers else stored_count
    else:
        num_pages = stored_count
    doc.close()
    title = fid.replace("_", " ").title()
    return ParsedFiling(
        filing_id=fid,
        title=title,
        source_path=str(path),
        num_pages=num_pages,
        parser="pymupdf",
        chunks=chunks,
    )


async def ingest_pdf(
    pdf_path: str | Path,
    *,
    filing_id: str | None = None,
    use_vision: bool = True,
    client: SarvamClient | None = None,
    force_refresh: bool = False,
) -> ParsedFiling:
    """Ingest a PDF using Sarvam Vision when configured, with disk cache & PyMuPDF fallback."""
    path = Path(pdf_path)
    fid = filing_id or path.stem
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    VISION_CACHE_DIR.mkdir(parents=True, exist_ok=True)

    sarvam = client if client is not None else SarvamClient()
    want_vision = bool(use_vision and sarvam.is_configured)
    parser_tag = "vision" if want_vision else "local"
    cache_file = CACHE_DIR / f"{fid}_{parser_tag}.json"
    vision_raw_file = VISION_CACHE_DIR / f"vision_raw_{fid}.json"

    if cache_file.exists() and not force_refresh:
        cached = load_cached_filing(cache_file)
        if not want_vision or cached.parser == "sarvam-vision":
            return cached

    # Always reuse a bundled/pre-parsed Sarvam Vision index when one exists on disk, even if no
    # API key is configured, so the live host serves Vision-quality pages with zero Vision calls.
    vision_index_file = CACHE_DIR / f"{fid}_vision.json"
    if not force_refresh and vision_index_file.exists():
        cached = load_cached_filing(vision_index_file)
        if cached.parser == "sarvam-vision":
            return cached
    if not want_vision and not force_refresh and vision_raw_file.exists():
        pages = extract_vision_pages(json.loads(vision_raw_file.read_text(encoding="utf-8")))
        if pages:
            return _build_filing_from_vision_pages(fid, path, pages)

    parsed: ParsedFiling | None = None

    if want_vision:
        # Reuse cached raw Vision JSON from disk so we never re-pay Vision credits
        if vision_raw_file.exists() and not force_refresh:
            raw_results = json.loads(vision_raw_file.read_text(encoding="utf-8"))
            pages = extract_vision_pages(raw_results)
            if pages:
                parsed = _build_filing_from_vision_pages(fid, path, pages)
        else:
            try:
                vision_res = await sarvam.parse_document_vision(path)
                if vision_res.raw_results is not None:
                    vision_raw_file.write_text(
                        json.dumps(vision_res.raw_results, ensure_ascii=False),
                        encoding="utf-8",
                    )
                if vision_res.pages:
                    parsed = _build_filing_from_vision_pages(fid, path, vision_res.pages)
            except Exception:
                parsed = None

    if parsed is None:
        parsed = parse_pdf_local(path, filing_id=fid)

    save_cached_filing(parsed, cache_file)
    return parsed


def save_cached_filing(filing: ParsedFiling, cache_file: Path) -> None:
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = {
        "filing_id": filing.filing_id,
        "title": filing.title,
        "source_path": filing.source_path,
        "num_pages": filing.num_pages,
        "parser": filing.parser,
        "chunks": [asdict(c) for c in filing.chunks],
    }
    cache_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def load_cached_filing(cache_file: Path) -> ParsedFiling:
    raw = json.loads(cache_file.read_text(encoding="utf-8"))
    chunks = [DocumentChunk(**c) for c in raw["chunks"]]
    return ParsedFiling(
        filing_id=raw["filing_id"],
        title=raw["title"],
        source_path=raw["source_path"],
        num_pages=raw["num_pages"],
        parser=raw["parser"],
        chunks=chunks,
    )


def list_available_filings() -> list[dict[str, Any]]:
    """List sample and uploaded PDFs available in data/sample_filings/."""
    SAMPLE_FILINGS_DIR.mkdir(parents=True, exist_ok=True)
    results = []
    for pdf in sorted(SAMPLE_FILINGS_DIR.glob("*.pdf")):
        fid = pdf.stem
        cached = (
            (CACHE_DIR / f"{fid}_vision.json").exists()
            or (CACHE_DIR / f"{fid}_local.json").exists()
            or (CACHE_DIR / f"{fid}.json").exists()
        )
        results.append(
            {
                "filing_id": fid,
                "title": fid.replace("_", " ").title(),
                "filename": pdf.name,
                "size_kb": round(pdf.stat().st_size / 1024, 1),
                "indexed": cached,
            }
        )
    return results
