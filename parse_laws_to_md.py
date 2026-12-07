"""
Convert Malaysian AGC Labor Law PDFs (8 Principal Acts + 5 Amendment Acts)
into clean, structured Markdown files optimized for RAG / Gemini File Search.
"""

from __future__ import annotations

import re
from pathlib import Path
import pdfplumber

BASE_DIR = Path(__file__).resolve().parent
OUT_DIR = BASE_DIR / "cleaned_markdown"

# Metadata for each PDF so every Markdown file carries clear version & amendment context
ACT_METADATA: dict[str, dict[str, str]] = {
    "Act 265 - Employment Act 1955 (Updated 2023).pdf": {
        "title": "Employment Act 1955 (Act 265)",
        "as_at": "1 August 2023 (incorporating up to Act A1651 w.e.f. 1 January 2023)",
        "amendment_note": "No un-incorporated Amendment Acts as of December 2026.",
    },
    "Act 177 - Industrial Relations Act 1967 (Updated 2021).pdf": {
        "title": "Industrial Relations Act 1967 (Act 177)",
        "as_at": "1 November 2021 (incorporating up to Act A1615)",
        "amendment_note": "No un-incorporated Amendment Acts as of December 2026.",
    },
    "Act 732 - National Wages Consultative Council Act 2011 (Updated 2015).pdf": {
        "title": "National Wages Consultative Council Act 2011 (Act 732)",
        "as_at": "1 August 2015",
        "amendment_note": (
            "IMPORTANT: Amended by Act A1748 (National Wages Consultative Council (Amendment) Act 2025, "
            "effective 1 August 2025). Always cross-check `Act A1748` before citing."
        ),
    },
    "Act 452 - Employees Provident Fund Act 1991 (Updated 2025).pdf": {
        "title": "Employees Provident Fund Act 1991 (Act 452)",
        "as_at": "1 October 2025 (incorporating up to Act A1760 w.e.f. 1 October 2025)",
        "amendment_note": "No un-incorporated Amendment Acts as of December 2026.",
    },
    "Act 4 - Employees Social Security Act 1969 (Updated 2024).pdf": {
        "title": "Employees' Social Security Act 1969 (Act 4)",
        "as_at": "1 October 2024 (incorporating up to Act A1724 w.e.f. 1 October 2024)",
        "amendment_note": (
            "IMPORTANT: Amended by Act A1788 (Employees' Social Security (Amendment) Act 2026, "
            "gazetted 5 March 2026). Always cross-check `Act A1788` before citing."
        ),
    },
    "Act 800 - Employment Insurance System Act 2017 (Updated 2022).pdf": {
        "title": "Employment Insurance System Act 2017 (Act 800)",
        "as_at": "1 September 2022 (incorporating up to Act A1657 w.e.f. 1 September 2022)",
        "amendment_note": (
            "IMPORTANT: Amended by Act A1725 (2024) and Act A1796 (2026, most provisions effective "
            "1 October 2026; s. 11 effective 2 January 2027). Always cross-check `Act A1725` and `Act A1796`."
        ),
    },
    "Act 514 - Occupational Safety and Health Act 1994 (Reprint 2006).pdf": {
        "title": "Occupational Safety and Health Act 1994 (Act 514)",
        "as_at": "1 January 2006 (Official Printed Reprint)",
        "amendment_note": (
            "CRITICAL: Majorly amended by Act A1648 (Occupational Safety and Health (Amendment) Act 2022, "
            "effective 1 June 2024). Always cross-check `Act A1648` for current penalties, duties, and scope."
        ),
    },
    "Act 753 - Minimum Retirement Age Act 2012 (Updated 2016).pdf": {
        "title": "Minimum Retirement Age Act 2012 (Act 753)",
        "as_at": "1 November 2016 (incorporating up to P.U.(A) 249/2016)",
        "amendment_note": "No un-incorporated Amendment Acts as of December 2026.",
    },
    "Act A1748 - National Wages Consultative Council (Amendment) Act 2025.pdf": {
        "title": "National Wages Consultative Council (Amendment) Act 2025 (Act A1748)",
        "as_at": "Gazetted 20 February 2025; Effective 1 August 2025",
        "amendment_note": "Amends Principal Act 732 (National Wages Consultative Council Act 2011).",
    },
    "Act A1788 - Employees Social Security (Amendment) Act 2026.pdf": {
        "title": "Employees' Social Security (Amendment) Act 2026 (Act A1788)",
        "as_at": "Royal Assent 23 February 2026; Gazetted 5 March 2026",
        "amendment_note": "Amends Principal Act 4 (Employees' Social Security Act 1969).",
    },
    "Act A1725 - Employment Insurance System (Amendment) Act 2024.pdf": {
        "title": "Employment Insurance System (Amendment) Act 2024 (Act A1725)",
        "as_at": "Royal Assent 11 September 2024; Gazetted 25 September 2024",
        "amendment_note": "Amends Principal Act 800 (Employment Insurance System Act 2017).",
    },
    "Act A1796 - Employment Insurance System (Amendment) Act 2026.pdf": {
        "title": "Employment Insurance System (Amendment) Act 2026 (Act A1796)",
        "as_at": "Gazetted 15 September 2026; Effective 1 October 2026 (except s. 11 on 2 January 2027)",
        "amendment_note": "Amends Principal Act 800 (Employment Insurance System Act 2017).",
    },
    "Act A1648 - Occupational Safety and Health (Amendment) Act 2022.pdf": {
        "title": "Occupational Safety and Health (Amendment) Act 2022 (Act A1648)",
        "as_at": "Gazetted 16 March 2022; Effective 1 June 2024 [P.U.(B) 128/2024]",
        "amendment_note": "Majorly amends Principal Act 514 (Occupational Safety and Health Act 1994).",
    },
}

# Running header / print slug patterns found in AGC PDFs
NOISE_PATTERNS = [
    re.compile(r"^\s*\d+\s+Laws of Malaysia\s+ACT\s+[A-Z]?\d+\s*$", re.IGNORECASE),
    re.compile(r"^\s*Laws of Malaysia\s+ACT\s+[A-Z]?\d+\s+\d+\s*$", re.IGNORECASE),
    re.compile(
        r"^\s*(?:Employment|Industrial Relations|National Wages Consultative Council|"
        r"Employees Provident Fund|Employees[’']?\s*Social Security|"
        r"Employment Insurance System|Occupational Safety and Health|"
        r"Minimum Retirement Age)(?:\s*\(Amendment\))?\s+\d+\s*$",
        re.IGNORECASE,
    ),
    re.compile(r"^\s*(?:Act\s+)?[A-Z]?\d+\.indd\s+\d+.*$", re.IGNORECASE),
    re.compile(r"^\s*\d+\s*$"),  # standalone page numbers
]

PART_RE = re.compile(r"^\s*(PART\s+[IVXLCDM]+[A-Z]?)\s*$")
SCHEDULE_RE = re.compile(
    r"^\s*((?:FIRST|SECOND|THIRD|FOURTH|FIFTH|SIXTH|SEVENTH|EIGHTH|NINTH|TENTH)\s+SCHEDULE)\s*$"
)
SECTION_RE = re.compile(r"^(\d+[A-Z]{0,3})\.\s+(.*)$")


def is_noise_line(line: str) -> bool:
    return any(pat.match(line) for pat in NOISE_PATTERNS)


def format_line_markdown(line: str) -> str:
    stripped = line.strip()
    if not stripped:
        return ""
    if PART_RE.match(stripped):
        return f"\n## {stripped}\n"
    if SCHEDULE_RE.match(stripped):
        return f"\n## {stripped}\n"
    return stripped


def clean_pdf_to_markdown(pdf_path: Path, out_path: Path) -> tuple[int, int, int]:
    """Extract and clean text from a PDF into Markdown. Returns (pages, raw_chars, clean_chars)."""
    meta = ACT_METADATA.get(pdf_path.name, {
        "title": pdf_path.stem,
        "as_at": "Unknown",
        "amendment_note": "",
    })

    raw_chars = 0
    cleaned_pages: list[str] = []

    with pdfplumber.open(pdf_path) as pdf:
        total_pages = len(pdf.pages)
        for page in pdf.pages:
            # Crop out extreme bottom InDesign slug area (bottom 18pt) if present
            crop_box = (0, 0, page.width, max(page.height - 16, page.height * 0.95))
            cropped = page.crop(crop_box)
            text = cropped.extract_text(layout=False) or ""
            raw_chars += len(text)

            lines_out: list[str] = []
            for raw_line in text.splitlines():
                if is_noise_line(raw_line):
                    continue
                formatted = format_line_markdown(raw_line)
                if formatted:
                    lines_out.append(formatted)

            if lines_out:
                cleaned_pages.append("\n".join(lines_out))

    body = "\n\n".join(cleaned_pages)
    # Collapse excessive blank lines
    body = re.sub(r"\n{3,}", "\n\n", body).strip()

    header = (
        f"# {meta['title']}\n\n"
        f"- **Updated / Status**: {meta['as_at']}\n"
        f"- **Source File**: `{pdf_path.name}`\n"
        f"- **Amendment Note**: {meta['amendment_note']}\n\n"
        f"---\n\n"
    )

    full_md = header + body + "\n"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(full_md, encoding="utf-8")
    return total_pages, raw_chars, len(full_md)


def main() -> None:
    pdfs = sorted(BASE_DIR.rglob("*.pdf"))
    print(f"Found {len(pdfs)} PDF files. Converting to {OUT_DIR}...\n")
    total_raw = 0
    total_clean = 0
    for pdf_path in pdfs:
        rel = pdf_path.relative_to(BASE_DIR)
        out_path = (OUT_DIR / rel).with_suffix(".md")
        pages, raw_c, clean_c = clean_pdf_to_markdown(pdf_path, out_path)
        total_raw += raw_c
        total_clean += clean_c
        print(f"OK | {rel} ({pages} pages) -> {out_path.relative_to(BASE_DIR)} | {raw_c:,} -> {clean_c:,} chars")

    print(f"\nDone! Total chars: {total_raw:,} -> {total_clean:,} ({len(pdfs)} files)")


if __name__ == "__main__":
    main()
