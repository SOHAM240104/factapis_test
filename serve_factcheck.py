#!/usr/bin/env python3
"""Serve fact-check-demo.html: proxy APIs, OCR (Tesseract), and public image upload for SerpApi Lens."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PORT = 8765
ENV_PATH = ROOT / ".env"
MAX_UPLOAD_BYTES = 8 * 1024 * 1024

OCR_NOISE = (
    "original audio",
    "watch on",
    "reply",
    "likes",
    "follow",
    "share",
)


def load_dotenv(path: Path) -> None:
    if not path.is_file():
        return
    with path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            key, val = key.strip(), val.strip().strip("\"'")
            if key and key not in os.environ:
                os.environ[key] = val


def google_key() -> str:
    return os.environ.get("GOOGLE_FACT_CHECK_API_KEY", "").strip()


def serp_key() -> str:
    return (
        os.environ.get("SERPAPI_KEY", "").strip()
        or os.environ.get("SERP_API_KEY", "").strip()
    )


def news_key() -> str:
    return os.environ.get("NEWSAPI_KEY", "").strip()


def http_get_json(url: str, timeout: float = 60.0) -> tuple[int, dict | list | str | None]:
    req = urllib.request.Request(url, headers={"User-Agent": "fact-check-demo-proxy/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status = resp.getcode() or 200
            raw = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        status = e.code
        raw = e.read().decode("utf-8", errors="replace")
    try:
        body: dict | list | str | None = json.loads(raw) if raw else None
    except json.JSONDecodeError:
        body = raw
    return status, body


def parse_multipart_first_file(content_type: str, body: bytes) -> tuple[str, bytes] | tuple[None, None]:
    if "multipart/form-data" not in content_type or "boundary=" not in content_type:
        return None, None
    raw_b = content_type.split("boundary=", 1)[1].strip().strip('"').lstrip("-")
    delim = b"--" + raw_b.encode("ascii", errors="ignore")
    end_delim = delim + b"--"
    idx = body.find(delim)
    if idx < 0:
        return None, None
    rest = body[idx + len(delim) :]
    if rest.startswith(b"\r\n"):
        rest = rest[2:]
    stop = rest.find(delim)
    if stop < 0:
        chunk = rest.split(end_delim, 1)[0]
    else:
        chunk = rest[:stop]
    chunk = chunk.rstrip(b"\r\n")
    headers_blob, sep, payload = chunk.partition(b"\r\n\r\n")
    if not sep or not payload:
        return None, None
    payload = payload.rstrip(b"\r\n")
    try:
        htxt = headers_blob.decode("utf-8", errors="replace")
    except Exception:
        return None, None
    fm = re.search(r'filename="([^"]*)"', htxt, re.I)
    fn = fm.group(1) if fm else "upload.bin"
    return fn, payload


def upload_0x0_st(file_path: str, filename: str) -> str:
    host = "https://0x0.st"
    boundary = uuid.uuid4().hex
    with open(file_path, "rb") as f:
        payload = f.read()
    crlf = b"\r\n"
    disp = (
        f'Content-Disposition: form-data; name="file"; filename="{filename}"'
    ).encode()
    body = (
        f"--{boundary}".encode()
        + crlf
        + disp
        + crlf
        + b"Content-Type: application/octet-stream"
        + crlf
        + crlf
        + payload
        + crlf
        + f"--{boundary}--".encode()
        + crlf
    )
    req = urllib.request.Request(
        host,
        data=body,
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "User-Agent": "fact-check-demo-proxy/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        url = resp.read().decode("utf-8", errors="replace").strip()
    if not re.match(r"^https?://", url, re.I):
        raise ValueError(f"0x0.st: {url[:120]}")
    return url


def upload_litterbox(file_path: str, filename: str) -> str:
    boundary = uuid.uuid4().hex
    with open(file_path, "rb") as f:
        filedata = f.read()
    crlf = b"\r\n"
    parts: list[bytes] = []
    for name, val in (("reqtype", "fileupload"), ("time", "24h")):
        parts.append(f"--{boundary}".encode() + crlf)
        parts.append(
            f'Content-Disposition: form-data; name="{name}"'.encode() + crlf + crlf
        )
        parts.append(val.encode() + crlf)
    parts.append(f"--{boundary}".encode() + crlf)
    disp = f'Content-Disposition: form-data; name="fileToUpload"; filename="{filename}"'
    parts.append(disp.encode() + crlf)
    parts.append(b"Content-Type: application/octet-stream" + crlf + crlf)
    parts.append(filedata + crlf)
    parts.append(f"--{boundary}--".encode() + crlf)
    body = b"".join(parts)
    req = urllib.request.Request(
        "https://litterbox.catbox.moe/resources/internals/api.php",
        data=body,
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "User-Agent": "fact-check-demo-proxy/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        url = resp.read().decode("utf-8", errors="replace").strip()
    if not re.match(r"^https?://", url, re.I):
        raise ValueError(f"litterbox: {url[:200]}")
    return url


def upload_transfer_sh(file_path: str, filename: str) -> str:
    safe = re.sub(r"[^a-zA-Z0-9._-]", "_", filename) or "image.bin"
    dest = urllib.parse.quote(safe, safe="")
    with open(file_path, "rb") as f:
        data = f.read()
    put_url = f"https://transfer.sh/{dest}"
    req = urllib.request.Request(
        put_url,
        data=data,
        headers={"User-Agent": "fact-check-demo-proxy/1.0"},
        method="PUT",
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        out = resp.read().decode("utf-8", errors="replace").strip()
    if not re.match(r"^https?://", out, re.I):
        raise ValueError(f"transfer.sh: {out[:200]}")
    return out


def upload_custom_host(file_path: str, filename: str, host_base: str) -> str:
    host_base = host_base.rstrip("/")
    boundary = uuid.uuid4().hex
    with open(file_path, "rb") as f:
        payload = f.read()
    crlf = b"\r\n"
    disp = (
        f'Content-Disposition: form-data; name="file"; filename="{filename}"'
    ).encode()
    body = (
        f"--{boundary}".encode()
        + crlf
        + disp
        + crlf
        + b"Content-Type: application/octet-stream"
        + crlf
        + crlf
        + payload
        + crlf
        + f"--{boundary}--".encode()
        + crlf
    )
    req = urllib.request.Request(
        host_base,
        data=body,
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "User-Agent": "fact-check-demo-proxy/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        url = resp.read().decode("utf-8", errors="replace").strip()
    if not re.match(r"^https?://", url, re.I):
        raise ValueError(f"custom host: {url[:120]}")
    return url


def upload_image_public(file_path: str, filename: str) -> tuple[str, str]:
    """Return (public_https_url, host_label). Tries litterbox, transfer.sh, 0x0.st, or FACTCHECK_IMAGE_HOST_URL."""
    custom = os.environ.get("FACTCHECK_IMAGE_HOST_URL", "").strip()
    if custom:
        u = upload_custom_host(file_path, filename, custom)
        return u, custom

    errs: list[str] = []
    for label, fn in (
        ("litterbox", upload_litterbox),
        ("transfer.sh", upload_transfer_sh),
        ("0x0.st", upload_0x0_st),
    ):
        try:
            return fn(file_path, filename), label
        except Exception as e:
            errs.append(f"{label}: {e}")
    raise RuntimeError(" | ".join(errs))


def tesseract_available() -> bool:
    return shutil.which("tesseract") is not None


def run_ocr_file(path: str, lang: str = "eng") -> str:
    if not tesseract_available():
        raise RuntimeError(
            "tesseract not found. Install: brew install tesseract  (then retry)"
        )
    r = subprocess.run(
        ["tesseract", path, "stdout", "-l", lang],
        capture_output=True,
        text=True,
        timeout=120,
    )
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout or "tesseract failed").strip()[:500])
    return r.stdout or ""


def ocr_to_search_query(text: str, max_len: int = 400) -> str:
    """Turn noisy OCR into a single line for News / Google Fact Check / Serp web."""
    lines: list[str] = []
    for raw in (text or "").splitlines():
        s = " ".join(raw.split())
        if len(s) < 14:
            continue
        low = s.lower()
        if any(n in low for n in OCR_NOISE):
            continue
        lines.append(s)
    out = " ".join(lines)
    if not out.strip():
        out = " ".join(" ".join((text or "").split()).split()[:40])
    out = out.strip()
    if len(out) > max_len:
        out = out[: max_len - 1].rsplit(" ", 1)[0] + "…"
    return out


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def send_json(self, status: int, payload: object) -> None:
        data = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(data)

    def send_html(self, status: int, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def _read_multipart_file(self) -> tuple[str | None, bytes | None, str]:
        cl = int(self.headers.get("Content-Length", "0") or 0)
        if cl <= 0 or cl > MAX_UPLOAD_BYTES:
            return None, None, "invalid Content-Length"
        content_type = self.headers.get("Content-Type", "")
        body = self.rfile.read(cl)
        fname, fbytes = parse_multipart_first_file(content_type, body)
        if not fbytes:
            return None, None, "no file in multipart form"
        return fname, fbytes, ""

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path == "/api/ocr":
            fname, fbytes, err = self._read_multipart_file()
            if err:
                return self.send_json(400, {"error": err})
            suffix = Path(fname or "image").suffix or ".png"
            tmp_path: str | None = None
            try:
                with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                    tmp.write(fbytes)
                    tmp_path = tmp.name
                raw_text = run_ocr_file(tmp_path)
                query = ocr_to_search_query(raw_text)
                return self.send_json(
                    200,
                    {
                        "text": raw_text,
                        "query": query,
                        "tesseract": True,
                    },
                )
            except RuntimeError as e:
                return self.send_json(501, {"error": str(e), "text": "", "query": ""})
            except Exception as e:
                return self.send_json(500, {"error": str(e), "text": "", "query": ""})
            finally:
                if tmp_path:
                    try:
                        os.unlink(tmp_path)
                    except OSError:
                        pass

        if path != "/api/host-image":
            return self.send_json(404, {"error": "not found"})

        fname, fbytes, err = self._read_multipart_file()
        if err:
            return self.send_json(400, {"error": err})

        suffix = Path(fname or "image").suffix or ".jpg"
        tmp_path: str | None = None
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                tmp.write(fbytes)
                tmp_path = tmp.name
            public_url, host_label = upload_image_public(
                tmp_path,
                Path(fname or "image").name or f"upload{suffix}",
            )
        except urllib.error.HTTPError as e:
            msg = e.read().decode("utf-8", errors="replace")[:500]
            return self.send_json(502, {"error": f"image host HTTP {e.code}: {msg}"})
        except Exception as e:
            return self.send_json(502, {"error": str(e)})
        finally:
            if tmp_path:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass

        return self.send_json(200, {"url": public_url, "host": host_label})

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)
        q = (qs.get("q") or [""])[0].strip()
        image_url = (qs.get("url") or [""])[0].strip()

        if path == "/api/health":
            return self.send_json(
                200,
                {
                    "ok": True,
                    "google_configured": bool(google_key()),
                    "serp_configured": bool(serp_key()),
                    "news_configured": bool(news_key()),
                    "tesseract": tesseract_available(),
                    "image_upload": "litterbox → transfer.sh → 0x0.st (or FACTCHECK_IMAGE_HOST_URL)",
                },
            )

        if path == "/api/google":
            if not q:
                return self.send_json(400, {"error": "missing q"})
            key = google_key()
            if not key:
                return self.send_json(
                    500, {"error": "GOOGLE_FACT_CHECK_API_KEY not set in .env"}
                )
            url = (
                "https://factchecktools.googleapis.com/v1alpha1/claims:search"
                f"?key={urllib.parse.quote(key)}"
                f"&query={urllib.parse.quote(q)}"
                "&languageCode=en"
            )
            status, body = http_get_json(url)
            if isinstance(body, (dict, list)):
                return self.send_json(status if 200 <= status < 600 else 502, body)
            return self.send_json(status, {"_raw": body})

        if path == "/api/serp":
            if not q:
                return self.send_json(400, {"error": "missing q"})
            key = serp_key()
            if not key:
                return self.send_json(
                    500, {"error": "SERP_API_KEY or SERPAPI_KEY not set in .env"}
                )
            u = urllib.parse.urlencode(
                {
                    "api_key": key,
                    "engine": "google",
                    "q": q + " fact check ",
                    "num": "10",
                }
            )
            url = f"https://serpapi.com/search.json?{u}"
            status, body = http_get_json(url)
            if isinstance(body, (dict, list)):
                return self.send_json(status if 200 <= status < 600 else 502, body)
            return self.send_json(status, {"_raw": body})

        if path == "/api/serp-lens":
            if not image_url:
                return self.send_json(400, {"error": "missing url"})
            key = serp_key()
            if not key:
                return self.send_json(
                    500, {"error": "SERP_API_KEY or SERPAPI_KEY not set in .env"}
                )
            u = urllib.parse.urlencode(
                {"api_key": key, "engine": "google_lens", "url": image_url}
            )
            url = f"https://serpapi.com/search.json?{u}"
            status, body = http_get_json(url)
            if isinstance(body, (dict, list)):
                return self.send_json(status if 200 <= status < 600 else 502, body)
            return self.send_json(status, {"_raw": body})

        if path == "/api/serp-google-news":
            if not q:
                return self.send_json(400, {"error": "missing q"})
            key = serp_key()
            if not key:
                return self.send_json(
                    500, {"error": "SERP_API_KEY or SERPAPI_KEY not set in .env"}
                )
            u = urllib.parse.urlencode(
                {
                    "api_key": key,
                    "engine": "google_news",
                    "q": q + " fact check ",
                    "hl": "en",
                    "gl": "us",
                }
            )
            url = f"https://serpapi.com/search.json?{u}"
            status, body = http_get_json(url)
            if isinstance(body, (dict, list)):
                return self.send_json(status if 200 <= status < 600 else 502, body)
            return self.send_json(status, {"_raw": body})

        if path == "/api/serp-reverse-image":
            if not image_url:
                return self.send_json(400, {"error": "missing url"})
            key = serp_key()
            if not key:
                return self.send_json(
                    500, {"error": "SERP_API_KEY or SERPAPI_KEY not set in .env"}
                )
            u = urllib.parse.urlencode(
                {
                    "api_key": key,
                    "engine": "google_reverse_image",
                    "image_url": image_url,
                }
            )
            url = f"https://serpapi.com/search.json?{u}"
            status, body = http_get_json(url)
            if isinstance(body, (dict, list)):
                return self.send_json(status if 200 <= status < 600 else 502, body)
            return self.send_json(status, {"_raw": body})

        if path == "/api/news":
            if not q:
                return self.send_json(400, {"error": "missing q"})
            key = news_key()
            if not key:
                return self.send_json(500, {"error": "NEWSAPI_KEY not set in .env"})
            u = urllib.parse.urlencode(
                {
                    "apiKey": key,
                    "q": q,
                    "sortBy": "publishedAt",
                    "pageSize": "5",
                    "language": "en",
                }
            )
            url = f"https://newsapi.org/v2/everything?{u}"
            status, body = http_get_json(url)
            if isinstance(body, (dict, list)):
                return self.send_json(status if 200 <= status < 600 else 502, body)
            return self.send_json(status, {"_raw": body})

        if path in ("/", "/index.html"):
            html_path = ROOT / "fact-check-demo.html"
            if not html_path.is_file():
                return self.send_html(404, b"missing fact-check-demo.html")
            return self.send_html(200, html_path.read_bytes())

        self.send_json(404, {"error": "not found"})


def main() -> None:
    load_dotenv(ENV_PATH)
    if not ENV_PATH.is_file():
        print(f"Warning: no {ENV_PATH} (using existing environment only)", file=sys.stderr)

    httpd = HTTPServer(("127.0.0.1", PORT), Handler)
    print(f"Open http://127.0.0.1:{PORT}/", file=sys.stderr)
    httpd.serve_forever()


if __name__ == "__main__":
    main()
