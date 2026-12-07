"""
Daily Malaysian Labor Law Amendment Scanner & Auto-Indexer.

Uses headless Chromium (Playwright) to scan https://lom.agc.gov.my/ (Amendment Acts),
detects any new Amendment Acts for the 8 tracked Malaysian labor laws,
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
AMENDMENT_PORTAL_URL = (
    "https://lom.agc.gov.my/processFile.php?isDirect=1&token="
    "aHR0cHM6Ly9sb20uYWdjLmdvdi5teS9wcmluY2lwYWwucGhwP3R5cGU9YW1lbmRtZW50Jmxhbmd1YWdlPUJJ"
    "fGU0NGQyMzUzY2MyNjFmNjk1Njg2OWM2ZDk3YjJiZjQ2ODg4MzBiYzZiMTk0MGJlMDVkOWZhNmU5Y2FmZWQ2OWE%3D"
)


def normalize_title(text: str) -> str:
    """Normalize smart apostrophes and whitespace for reliable title matching."""
    return re.sub(r"\s+", " ", text.replace("’", "'").replace("‘", "'")).strip().upper()


def parse_act_number(act_cell: str) -> tuple[str, int] | None:
    """Extract ('A1805', 1805) from a cell like 'Act A1805' or 'A1805'."""
    m = re.search(r"A(\d+)", act_cell.upper())
    if not m:
        return None
    num = int(m.group(1))
    return f"A{num}", num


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


def scan_and_sync(dry_run: bool = False) -> int:
    state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    laws = state["laws"]

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    store_name = os.environ.get("FILE_SEARCH_STORE_NAME", "").strip()
    if not dry_run and (not api_key or not store_name):
        print("ERROR: GEMINI_API_KEY and FILE_SEARCH_STORE_NAME must be set unless --dry-run is used.")
        return 1

    new_count = 0
    AMENDMENTS_MD_DIR.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(accept_downloads=True)
        page = context.new_page()

        print("Opening lom.agc.gov.my Amendment Acts portal...")
        page.goto(AMENDMENT_PORTAL_URL, wait_until="networkidle", timeout=60_000)
        page.wait_for_selector("#data-amendment tbody tr", timeout=30_000)

        search_input = page.locator("#data-amendment_filter input[type='search']")

        for law in laws:
            keyword = law["search_keyword"]
            prefix = normalize_title(law["title_prefix"])
            latest_num = int(law["latest_amendment_num"])

            print(f"\nChecking {law['principal_act']} ({law['name']}) [latest > A{latest_num}]...")
            search_input.fill("")
            search_input.fill(keyword)
            search_input.press("Enter")
            page.wait_for_timeout(2000)

            rows = page.locator("#data-amendment tbody tr")
            row_count = rows.count()

            for i in range(row_count):
                row = rows.nth(i)
                cells = row.locator("td")
                if cells.count() < 6:
                    continue

                act_text = cells.nth(0).inner_text().strip()
                title_text = cells.nth(1).inner_text().strip()
                parsed = parse_act_number(act_text)
                if not parsed:
                    continue

                act_code, act_num = parsed
                norm_title = normalize_title(title_text)
                if not norm_title.startswith(prefix):
                    continue
                if act_num <= latest_num or act_code in law["known_amendments"]:
                    continue

                print(f"  -> NEW AMENDMENT FOUND: {act_code} - {title_text}")
                if dry_run:
                    new_count += 1
                    continue

                # Download the English PDF from the row's Download column
                dl_link = cells.nth(5).locator("a").first
                if dl_link.count() == 0:
                    print(f"  -> No download link found for {act_code}, skipping.")
                    continue

                with tempfile.TemporaryDirectory() as tmpdir:
                    with page.expect_download(timeout=60_000) as dl_info:
                        dl_link.click()
                    download = dl_info.value
                    pdf_path = Path(tmpdir) / f"Act {act_code} - {title_text}.pdf"
                    download.save_as(str(pdf_path))

                    safe_title = re.sub(r'[\\/:*?"<>|]+', "", title_text).strip()
                    md_filename = f"Act {act_code} - {safe_title}.md"
                    md_path = AMENDMENTS_MD_DIR / md_filename

                    pages, raw_c, clean_c = clean_pdf_to_markdown(pdf_path, md_path)
                    print(f"  -> Cleaned PDF ({pages} pages, {clean_c:,} chars) -> {md_filename}")

                    upload_to_file_search(
                        md_path=md_path,
                        display_name=f"Amendments/{md_filename}",
                        api_key=api_key,
                        store_name=store_name,
                    )
                    print(f"  -> Indexed {act_code} into Gemini File Search!")

                law["known_amendments"].append(act_code)
                if act_num > law["latest_amendment_num"]:
                    law["latest_amendment_num"] = act_num
                new_count += 1

        browser.close()

    state["last_checked_utc"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if not dry_run:
        STATE_FILE.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(f"\nSync finished. New Amendment Acts processed: {new_count}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Daily sync for Malaysian Labor Law Amendment Acts")
    parser.add_argument("--dry-run", action="store_true", help="Scan only without downloading or uploading")
    args = parser.parse_args()
    return scan_and_sync(dry_run=args.dry_run)


if __name__ == "__main__":
    sys.exit(main())
