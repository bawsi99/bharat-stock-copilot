"""PDF ingestion pipeline: Sarvam Vision primary + PyMuPDF offline fallback."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import pymupdf

from backend.sarvam_client import SarvamClient

ROOT_DIR = Path(__file__).resolve().parent.parent
SAMPLE_FILINGS_DIR = ROOT_DIR / "data" / "sample_filings"
CACHE_DIR = ROOT_DIR / "data" / "index_cache"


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


def _clean_text(text: str) -> str:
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
    max_chars: int = 1800,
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


def parse_pdf_local(pdf_path: str | Path, filing_id: str | None = None) -> ParsedFiling:
    """Fast deterministic local PDF parser using PyMuPDF (offline/unit-test fallback)."""
    path = Path(pdf_path)
    fid = filing_id or path.stem
    doc = pymupdf.open(path)
    chunks: list[DocumentChunk] = []
    for i, page in enumerate(doc, start=1):
        text = page.get_text("text")
        tables_md = _extract_tables_markdown(page)
        chunks.extend(_chunk_page_text(fid, i, text, tables_md, parser="pymupdf"))
    num_pages = len(doc)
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
    """Ingest a PDF using Sarvam Vision when configured, with clean PyMuPDF fallback."""
    path = Path(pdf_path)
    fid = filing_id or path.stem
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_file = CACHE_DIR / f"{fid}.json"

    if cache_file.exists() and not force_refresh:
        return load_cached_filing(cache_file)

    sarvam = client or SarvamClient()
    parsed: ParsedFiling | None = None

    if use_vision and sarvam.is_configured:
        try:
            vision_res = await sarvam.parse_document_vision(path)
            if vision_res.pages:
                chunks: list[DocumentChunk] = []
                for p in vision_res.pages:
                    chunks.extend(
                        _chunk_page_text(
                            fid,
                            int(p["page"]),
                            str(p["text"]),
                            list(p.get("tables_md") or []),
                            parser="sarvam-vision",
                        )
                    )
                parsed = ParsedFiling(
                    filing_id=fid,
                    title=fid.replace("_", " ").title(),
                    source_path=str(path),
                    num_pages=max(p["page"] for p in vision_res.pages),
                    parser="sarvam-vision",
                    chunks=chunks,
                )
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
        cached = (CACHE_DIR / f"{fid}.json").exists()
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
