#!/usr/bin/env python3
"""
NewsAPI /v2/everything — text search only. For screenshots: OCR → text → this API.

  python3 newsapi_claims.py
  python3 newsapi_claims.py "one shot query"
  python3 newsapi_claims.py "/path/to/Screenshot.png"     # needs tesseract (brew install tesseract)
  python3 newsapi_claims.py shot1.png shot2.png --ocr-lang eng

Put NEWSAPI_KEY in .env. For Persian/Arabic OCR: brew install tesseract-lang (then e.g. --ocr-lang fas).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

API = "https://newsapi.org/v2/everything"


def load_dotenv(path: str) -> None:
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, val = line.partition("=")
                key, val = key.strip(), val.strip().strip("\"'")
                if key and key not in os.environ:
                    os.environ[key] = val
    except OSError:
        pass


def resolve_image_path(token: str) -> str | None:
    """Return path if file exists (handles macOS screenshot names with U+202F before AM/PM)."""
    expanded = os.path.expanduser(token)
    if os.path.isfile(expanded):
        return expanded
    fixed = expanded.replace(" PM", "\u202fPM").replace(" AM", "\u202fAM")
    if fixed != expanded and os.path.isfile(fixed):
        return fixed
    return None


def run_tesseract(image_path: str, lang: str) -> str:
    if not shutil.which("tesseract"):
        print(
            "Install Tesseract to OCR images:  brew install tesseract",
            file=sys.stderr,
        )
        sys.exit(1)
    r = subprocess.run(
        ["tesseract", image_path, "stdout", "-l", lang],
        capture_output=True,
        text=True,
        timeout=120,
    )
    if r.returncode != 0:
        print(r.stderr or r.stdout, file=sys.stderr)
        sys.exit(1)
    return r.stdout


def ocr_text_to_query(ocr: str, max_chars: int = 240) -> str:
    """Turn noisy OCR into a line suitable for NewsAPI `q` (drops short / UI junk)."""
    noise = ("original audio", "watch on", "reply", "likes", "follow")
    lines: list[str] = []
    for raw in ocr.splitlines():
        s = " ".join(raw.split())
        if len(s) < 18:
            continue
        lo = s.lower()
        if lo.startswith("@"):
            continue
        if any(n in lo for n in noise) and len(s) < 55:
            continue
        if len(s.split()) < 5 and len(s) < 50:
            continue
        lines.append(s)
    q = " ".join(lines).strip()
    return q[:max_chars] if q else ""


def search(api_key: str, query: str, page_size: int) -> dict:
    params = {
        "q": query,
        "language": "en",
        "pageSize": str(min(max(page_size, 1), 100)),
        "sortBy": "publishedAt",
        "apiKey": api_key,
    }
    url = f"{API}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"User-Agent": "newsapi-simple/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def print_articles(query: str, data: dict) -> None:
    if data.get("status") != "ok":
        print(json.dumps(data, indent=2))
        return

    articles = data.get("articles") or []
    print(f"\nQuery: {query!r}  |  totalResults: {data.get('totalResults')}  |  showing: {len(articles)}\n")

    for i, a in enumerate(articles, 1):
        src = (a.get("source") or {}).get("name") or "?"
        title = a.get("title") or ""
        img = a.get("urlToImage")
        link = a.get("url") or ""

        print(f"--- {i}. {src}")
        print(f"title: {title}")
        print(f"urlToImage: {img if img else '(none)'}")
        print(f"url: {link}\n")


def loop(api_key: str, page_size: int) -> None:
    print(
        "Enter a search query (words you’d type in Google). Empty line = quit.\n"
        "Tip: from a screenshot, copy odd words from the headline.\n",
    )
    while True:
        try:
            line = input("query> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not line:
            break
        try:
            print_articles(line, search(api_key, line, page_size))
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="replace")
            print(f"HTTP {e.code}: {body}\n", file=sys.stderr)
        except OSError as e:
            print(f"Request failed: {e}\n", file=sys.stderr)


def main() -> None:
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
    key = os.environ.get("NEWSAPI_KEY", "").strip()
    if not key:
        print("Set NEWSAPI_KEY in .env", file=sys.stderr)
        sys.exit(1)

    p = argparse.ArgumentParser(description="NewsAPI everything — interactive queries.")
    p.add_argument("query", nargs="*", help="words to search, or path(s) to screenshot images")
    p.add_argument("--page-size", type=int, default=10, metavar="N", help="articles per search (max 100)")
    p.add_argument(
        "--ocr-lang",
        default="eng",
        metavar="LANG",
        help="tesseract language(s), e.g. eng or eng+fas (default: eng)",
    )
    args = p.parse_args()
    n = min(max(args.page_size, 1), 100)

    tokens = args.query
    image_paths: list[str] = []
    text_tokens: list[str] = []
    for t in tokens:
        hit = resolve_image_path(t)
        if hit:
            image_paths.append(hit)
        else:
            text_tokens.append(t)

    if image_paths:
        chunks: list[str] = []
        for path in image_paths:
            print(f"\n(OCR: {path})\n", file=sys.stderr)
            chunks.append(run_tesseract(path, args.ocr_lang))
        ocr_all = "\n".join(chunks)
        print("--- extracted text ---\n", ocr_all, "\n", sep="")
        q = ocr_text_to_query(ocr_all).strip()
        if not q:
            print("OCR produced no usable text; try --ocr-lang or type a manual query.", file=sys.stderr)
            sys.exit(1)
        print("--- NewsAPI query (from OCR) ---\n", q, "\n", sep="")
        try:
            print_articles(q, search(key, q, n))
        except urllib.error.HTTPError as e:
            print(e.read().decode("utf-8", errors="replace"), file=sys.stderr)
            sys.exit(1)
        except OSError as e:
            print(e, file=sys.stderr)
            sys.exit(1)
        return

    q = " ".join(text_tokens).strip()
    if q:
        try:
            print_articles(q, search(key, q, n))
        except urllib.error.HTTPError as e:
            print(e.read().decode("utf-8", errors="replace"), file=sys.stderr)
            sys.exit(1)
        except OSError as e:
            print(e, file=sys.stderr)
            sys.exit(1)
        return

    loop(key, n)


if __name__ == "__main__":
    main()
