"""
Daily Malaysian Labor Law Amendment & P.U.(A) Subsidiary Legislation Scanner.

Uses headless Chromium (Playwright) to scan https://lom.agc.gov.my/:
1. Amendment Acts (principal.php?type=amendment&language=BI)
2. Subsidiary Legislation P.U.(A) (subsid.php?type=pua&language=BI)

Detects any new Amendment Acts or P.U.(A) orders for the tracked Malaysian labor laws,
downloads the English PDF, cleans it to Markdown, and uploads it to Gemini File Search.

Usage:
    python sync_amendments.py
    python sync_amendments.py --dry-run
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time

from google import genai
from playwright.sync_api import sync_playwright

from parse_laws_to_md import clean_pdf_to_markdown

BASE_DIR = Path(__file__).resolve().parent
STATE_FILE = BASE_DIR / "known_laws.json"
AMENDMENTS_MD_DIR = BASE_DIR / "cleaned_markdown" / "Amendments"
SUBSIDIARY_MD_DIR = BASE_DIR / "cleaned_markdown" / "Subsidiary"

AMENDMENT_PORTAL_URL = (
    "https://lom.agc.gov.my/processFile.php?isDirect=1&token="
    "aHR0cHM6Ly9sb20uYWdjLmdvdi5teS9wcmluY2lwYWwucGhwP3R5cGU9YW1lbmRtZW50Jmxhbmd1YWdlPUJJ"
    "fGU0NGQyMzUzY2MyNjFmNjk1Njg2OWM2ZDk3YjJiZjQ2ODg4MzBiYzZiMTk0MGJlMDVkOWZhNmU5Y2FmZWQ2OWE%3D"
)
PUA_PORTAL_URL = (
    "https://lom.agc.gov.my/processFile.php?isDirect=1&token="
    "aHR0cHM6Ly9sb20uYWdjLmdvdi5teS9zdWJzaWQucGhwP3R5cGU9cHVhJmxhbmd1YWdlPUJJ"
    "fDg4ZGQ5YWNiMzkzMmVjYWQ4YTNlMzkwYzFkMzQ2ZGRkNzM5YTMwODJhMGMyZTYzZTk1NmMyMjZhYjhjMjg2ZGE%3D"
)


def normalize_title(text: str) -> str:
    """Normalize smart apostrophes and whitespace for reliable title matching."""
    return re.sub(r"\s+", " ", text.replace("’", "'").replace("‘", "'")).strip().upper()


def sanitize_filename(text: str, max_len: int = 80) -> str:
    """Strip newlines, control chars, and invalid path characters for safe filenames & HTTP headers."""
    cleaned = re.sub(r'[\x00-\x1f\\/:*?"<>|]+', " ", text)
    return re.sub(r"\s+", " ", cleaned).strip()[:max_len].strip()


def parse_act_number(act_cell: str) -> tuple[str, int] | None:
    """Extract ('A1805', 1805) from a cell like 'Act A1805' or 'A1805'."""
    m = re.search(r"A(\d+)", act_cell.upper())
    if not m:
        return None
    num = int(m.group(1))
    return f"A{num}", num


def parse_pua_number(pu_cell: str) -> tuple[str, int] | None:
    """Extract ('P.U.(A) 376/2024', 2024) from a cell like 'P.U. (A) 376/2024'."""
    m = re.search(r"P\.?\s*U\.?\s*\(A\)\s*(\d+)\s*/\s*(\d{4})", pu_cell.upper())
    if not m:
        return None
    num, year = m.group(1), int(m.group(2))
    return f"P.U.(A) {num}/{year}", year


def upload_to_file_search(md_path: Path, display_name: str, api_key: str, store_name: str) -> None:
    """Upload a cleaned Markdown file to the existing Gemini File Search store."""
    client = genai.Client(api_key=api_key)
    operation = client.file_search_stores.upload_to_file_search_store(
        file=str(md_path),
        file_search_store_name=store_name,
        config={"display_name": display_name},
    )
    while not operation.done:
        time.sleep(3)
        operation = client.operations.get(operation)
    if getattr(operation, "error", None):
        raise RuntimeError(f"Gemini File Search indexing failed: {operation.error}")


def download_clean_and_upload(
    page,
    dl_link,
    pdf_name: str,
    out_dir: Path,
    md_filename: str,
    display_name: str,
    api_key: str,
    store_name: str,
) -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        with page.expect_download(timeout=60_000) as dl_info:
            dl_link.click()
        download = dl_info.value
        pdf_path = Path(tmpdir) / pdf_name
        download.save_as(str(pdf_path))

        md_path = out_dir / md_filename
        pages, _, clean_c = clean_pdf_to_markdown(pdf_path, md_path)
        print(f"  -> Cleaned PDF ({pages} pages, {clean_c:,} chars) -> {md_filename}")

        upload_to_file_search(
            md_path=md_path,
            display_name=display_name,
            api_key=api_key,
            store_name=store_name,
        )
        print(f"  -> Indexed into Gemini File Search: {display_name}")


def scan_amendments(page, laws: list[dict], api_key: str, store_name: str, dry_run: bool) -> int:
    new_count = 0
    print("Opening lom.agc.gov.my Amendment Acts portal...")
    page.goto(AMENDMENT_PORTAL_URL, wait_until="networkidle", timeout=60_000)
    page.wait_for_selector("#data-amendment tbody tr", timeout=30_000)
    search_input = page.locator("#data-amendment_filter input[type='search']")

    for law in laws:
        keyword = law["search_keyword"]
        prefix = normalize_title(law["title_prefix"])
        latest_num = int(law["latest_amendment_num"])

        print(f"\n[Amendment] {law['principal_act']} ({law['name']}) [> A{latest_num}]...")
        search_input.fill("")
        search_input.fill(keyword)
        search_input.press("Enter")
        page.wait_for_timeout(2000)

        rows = page.locator("#data-amendment tbody tr")
        for i in range(rows.count()):
            cells = rows.nth(i).locator("td")
            if cells.count() < 6:
                continue

            act_text = cells.nth(0).inner_text().strip()
            title_text = cells.nth(1).inner_text().strip()
            parsed = parse_act_number(act_text)
            if not parsed:
                continue

            act_code, act_num = parsed
            if not normalize_title(title_text).startswith(prefix):
                continue
            if act_num <= latest_num or act_code in law["known_amendments"]:
                continue

            print(f"  -> NEW AMENDMENT FOUND: {act_code} - {title_text}")
            if dry_run:
                new_count += 1
                continue

            dl_link = cells.nth(5).locator("a").first
            if dl_link.count() == 0:
                print(f"  -> No download link found for {act_code}, skipping.")
                continue

            safe_title = sanitize_filename(title_text, max_len=100)
            md_filename = f"Act {act_code} - {safe_title}.md"
            download_clean_and_upload(
                page=page,
                dl_link=dl_link,
                pdf_name=f"Act {act_code}.pdf",
                out_dir=AMENDMENTS_MD_DIR,
                md_filename=md_filename,
                display_name=f"Amendments/{md_filename}",
                api_key=api_key,
                store_name=store_name,
            )

            law["known_amendments"].append(act_code)
            if act_num > law["latest_amendment_num"]:
                law["latest_amendment_num"] = act_num
            new_count += 1

    return new_count


def scan_pua(page, watches: list[dict], api_key: str, store_name: str, dry_run: bool) -> int:
    if not watches:
        return 0
    new_count = 0
    print("\nOpening lom.agc.gov.my P.U.(A) Subsidiary Legislation portal...")
    page.goto(PUA_PORTAL_URL, wait_until="networkidle", timeout=60_000)
    page.wait_for_selector("#datatable1 tbody tr", timeout=30_000)
    search_input = page.locator("#datatable1_filter input[type='search']")

    for watch in watches:
        keyword = watch["search_keyword"]
        contains = normalize_title(watch["title_contains"])
        min_year = int(watch["min_year"])

        print(f"\n[P.U.(A)] {watch['name']} [year >= {min_year}]...")
        search_input.fill("")
        search_input.fill(keyword)
        search_input.press("Enter")
        page.wait_for_timeout(2000)

        rows = page.locator("#datatable1 tbody tr")
        for i in range(rows.count()):
            cells = rows.nth(i).locator("td")
            if cells.count() < 7:
                continue

            pu_text = cells.nth(1).inner_text().strip()
            title_text = cells.nth(2).inner_text().strip()
            parsed = parse_pua_number(pu_text)
            if not parsed:
                continue

            pu_code, pu_year = parsed
            if pu_year < min_year:
                continue
            if contains not in normalize_title(title_text):
                continue
            if pu_code in watch["known_pua"]:
                continue

            print(f"  -> NEW P.U.(A) FOUND: {pu_code} - {title_text}")
            if dry_run:
                new_count += 1
                continue

            dl_link = cells.nth(6).locator("a").first
            if dl_link.count() == 0:
                print(f"  -> No download link found for {pu_code}, skipping.")
                continue

            safe_pu = sanitize_filename(pu_code.replace("/", "-"), max_len=30)
            safe_title = sanitize_filename(title_text, max_len=80)
            md_filename = f"{safe_pu} - {safe_title}.md"
            download_clean_and_upload(
                page=page,
                dl_link=dl_link,
                pdf_name=f"{safe_pu}.pdf",
                out_dir=SUBSIDIARY_MD_DIR,
                md_filename=md_filename,
                display_name=f"Subsidiary/{md_filename}",
                api_key=api_key,
                store_name=store_name,
            )

            watch["known_pua"].append(pu_code)
            new_count += 1

    return new_count


def scan_and_sync(dry_run: bool = False) -> int:
    state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    laws = state.get("laws", [])
    watches = state.get("pua_watches", [])

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    store_name = os.environ.get("FILE_SEARCH_STORE_NAME", "").strip()
    if not dry_run and (not api_key or not store_name):
        print("ERROR: GEMINI_API_KEY and FILE_SEARCH_STORE_NAME must be set unless --dry-run is used.")
        return 1

    AMENDMENTS_MD_DIR.mkdir(parents=True, exist_ok=True)
    SUBSIDIARY_MD_DIR.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(accept_downloads=True)
        page = context.new_page()

        amend_count = scan_amendments(page, laws, api_key, store_name, dry_run)
        pua_count = scan_pua(page, watches, api_key, store_name, dry_run)

        browser.close()

    total = amend_count + pua_count
    state["last_checked_utc"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if not dry_run:
        STATE_FILE.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(f"\nSync finished. New Amendments: {amend_count}, New P.U.(A): {pua_count} (Total: {total})")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Daily sync for Malaysian Labor Law Amendments & P.U.(A)")
    parser.add_argument("--dry-run", action="store_true", help="Scan only without downloading or uploading")
    args = parser.parse_args()
    return scan_and_sync(dry_run=args.dry_run)


if __name__ == "__main__":
    sys.exit(main())
