import argparse
import os
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, unquote, urljoin, urlparse, urlunparse
from urllib.request import Request, urlopen


SCRIPT_DIR = Path(__file__).resolve().parent

TOURNAMENTS = {
    "wc2022": {
        "urls": [
            "https://www.fifatrainingcentre.com/en/fwc2022/post-match-summaries/post-match-summary-reports.php",
        ],
        "output_dir": "adult_wc22",
        "expected_pdfs": 64,
    },
    "wc2026": {
        "urls": [
            "https://www.fifatrainingcentre.com/en/fifa-world-cup-2026/match-report-hub.php",
            "https://www.fifatrainingcentre.com/en/fifa-world-cup-2026/match-report-hub-knockout-stage.php",
        ],
        "output_dir": "adult_wc_2026",
        "expected_pdfs": 104,
    },
    "u17": {
        "urls": [
            "https://www.fifatrainingcentre.com/en/game/tournaments/fu17wc/2025/match-report-hub.php",
            "https://www.fifatrainingcentre.com/en/game/tournaments/fu17wc/2025/match-report-hub-part2.php",
        ],
        "output_dir": "U_17",
        "expected_pdfs": 104,
    },
}


class PdfLinkParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hrefs = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() != "a":
            return
        for name, value in attrs:
            if name.lower() == "href" and value:
                self.hrefs.append(value)


def fetch_url(url, timeout=20):
    request = Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urlopen(request, timeout=timeout) as response:
        return response.read()


def safe_url(url):
    parts = urlparse(url)
    return urlunparse(
        parts._replace(
            path=quote(unquote(parts.path), safe="/%:@"),
            query=quote(unquote(parts.query), safe="=&%"),
        )
    )


def normalized_filename(filename):
    """Normalize encoded legacy names without changing the filename on disk."""
    return " ".join(unquote(filename).split()).casefold()


def discover_pdf_links(page_urls):
    pdf_links = {}
    for page_url in page_urls:
        page_html = fetch_url(page_url, timeout=20).decode("utf-8", errors="ignore")
        parser = PdfLinkParser()
        parser.feed(page_html)

        page_links = set()
        for href in parser.hrefs:
            if urlparse(href).path.lower().endswith(".pdf"):
                page_links.add(urljoin(page_url, href))

        print(f"Found {len(page_links)} PDF links on {page_url}", flush=True)
        for pdf_url in sorted(page_links):
            filename = unquote(os.path.basename(urlparse(pdf_url).path))
            key = normalized_filename(filename)
            previous = pdf_links.get(key)
            if previous is not None and safe_url(previous) != safe_url(pdf_url):
                raise RuntimeError(
                    f"Two different PDF URLs resolve to the same filename {filename!r}: "
                    f"{previous} and {pdf_url}"
                )
            pdf_links[key] = pdf_url

    return pdf_links


def existing_pdf_names(output_dir):
    return {
        normalized_filename(path.name): path
        for path in output_dir.glob("*.pdf")
    }


def match_number_from_filename(filename):
    match = re.search(r"(?:^|[^a-z0-9])m0*(\d{1,3})(?:[^0-9]|$)", filename, re.IGNORECASE)
    return int(match.group(1)) if match else None


def existing_pdfs_by_match(existing):
    by_match = {}
    for path in existing.values():
        match_number = match_number_from_filename(path.name)
        if match_number is None:
            continue
        if match_number in by_match and by_match[match_number] != path:
            raise RuntimeError(
                f"Duplicate local PDFs for match {match_number}: "
                f"{by_match[match_number].name} and {path.name}"
            )
        by_match[match_number] = path
    return by_match


def next_archive_path(archive_dir, filename):
    candidate = archive_dir / filename
    counter = 1
    while candidate.exists():
        candidate = archive_dir / f"{Path(filename).stem}.{counter}{Path(filename).suffix}"
        counter += 1
    return candidate


def download_pdfs(page_urls, output_dir, expected_pdfs=None, list_only=False):
    if isinstance(page_urls, str):
        page_urls = [page_urls]

    output_dir = Path(output_dir)
    if not output_dir.is_absolute():
        output_dir = SCRIPT_DIR / output_dir

    pdf_links = discover_pdf_links(page_urls)
    print(f"Found {len(pdf_links)} unique report PDFs across all hub pages", flush=True)
    if expected_pdfs is not None and len(pdf_links) != expected_pdfs:
        raise RuntimeError(
            f"Expected {expected_pdfs} unique PDF links, found {len(pdf_links)}. "
            "The FIFA hub may have changed; inspect with --list-only before downloading."
        )

    existing = existing_pdf_names(output_dir) if output_dir.exists() else {}
    existing_by_match = existing_pdfs_by_match(existing)
    missing = []
    replacements = []
    for key, pdf_url in pdf_links.items():
        if key in existing:
            continue
        filename = unquote(os.path.basename(urlparse(pdf_url).path))
        match_number = match_number_from_filename(filename)
        previous = existing_by_match.get(match_number)
        if previous is not None:
            replacements.append((previous, pdf_url))
        else:
            missing.append(pdf_url)
    print(
        f"Inventory: {len(existing)} existing PDF files; "
        f"{len(missing)} new reports and {len(replacements)} revised reports need downloading",
        flush=True,
    )

    if list_only:
        for pdf_url in missing:
            print(f"Missing: {unquote(os.path.basename(urlparse(pdf_url).path))}")
        for previous, pdf_url in replacements:
            filename = unquote(os.path.basename(urlparse(pdf_url).path))
            print(f"Revision: {previous.name} -> {filename}")
        return

    output_dir.mkdir(parents=True, exist_ok=True)
    failures = []
    for previous, pdf_url in [(None, url) for url in missing] + replacements:
        filename = unquote(os.path.basename(urlparse(pdf_url).path))
        filepath = output_dir / filename
        try:
            print(f"Downloading: {filename}", flush=True)
            filepath.write_bytes(fetch_url(safe_url(pdf_url), timeout=30))
            if previous is not None:
                archive_dir = output_dir / "_superseded"
                archive_dir.mkdir(exist_ok=True)
                archive_path = next_archive_path(archive_dir, previous.name)
                previous.replace(archive_path)
                print(f"Archived superseded report: {archive_path}", flush=True)
        except Exception as exc:
            failures.append((pdf_url, str(exc)))
            print(f"Failed to download {pdf_url}: {exc}", flush=True)

    if failures:
        raise RuntimeError(f"{len(failures)} PDF downloads failed.")

    final_names = existing_pdf_names(output_dir)
    missing_after = [key for key in pdf_links if key not in final_names]
    if missing_after:
        raise RuntimeError(
            f"Download finished, but {len(missing_after)} expected reports are still missing."
        )
    if expected_pdfs is not None and len(final_names) != expected_pdfs:
        raise RuntimeError(
            f"Expected {expected_pdfs} current PDFs in {output_dir}, found {len(final_names)}. "
            "Check for duplicate match reports before extraction."
        )
    print(f"Done. All {len(pdf_links)} expected reports are present in {output_dir}.", flush=True)


def tournament_names(value):
    return list(TOURNAMENTS) if value == "all" else [value]


def main():
    parser = argparse.ArgumentParser(
        description="Download and validate FIFA post-match report PDF inventories."
    )
    parser.add_argument(
        "--tournament",
        choices=[*TOURNAMENTS, "all"],
        default="wc2026",
        help="Known tournament preset. Presets include group and knockout hub pages.",
    )
    parser.add_argument(
        "--url",
        action="append",
        default=None,
        help="Custom report hub URL. Repeat for multiple pages; overrides the preset URLs.",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Custom PDF directory. Only valid for one tournament or custom URLs.",
    )
    parser.add_argument(
        "--expected-count",
        type=int,
        default=None,
        help="Expected number of unique PDF links for a custom URL set.",
    )
    parser.add_argument(
        "--list-only",
        action="store_true",
        help="Discover links and report missing files without downloading PDFs.",
    )
    args = parser.parse_args()

    if args.url:
        output_dir = args.output_dir or TOURNAMENTS[args.tournament]["output_dir"]
        download_pdfs(args.url, output_dir, args.expected_count, args.list_only)
        return

    selected = tournament_names(args.tournament)
    if args.output_dir and len(selected) != 1:
        parser.error("--output-dir cannot be used with --tournament all")
    if args.expected_count is not None and len(selected) != 1:
        parser.error("--expected-count cannot be used with --tournament all")

    for name in selected:
        config = TOURNAMENTS[name]
        print(f"\n[{name}]", flush=True)
        download_pdfs(
            config["urls"],
            args.output_dir or config["output_dir"],
            args.expected_count or config["expected_pdfs"],
            args.list_only,
        )


if __name__ == "__main__":
    main()
