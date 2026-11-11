"""Bounded public PDF retrieval with page-preserving evidence extraction."""

import hashlib
import ipaddress
import socket
import unicodedata
from collections import Counter
from io import BytesIO
from urllib.parse import urljoin, urlsplit, urlunsplit

import certifi
import urllib3


def public_target(url):
    parsed = urlsplit(url)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
    ):
        raise ValueError("report URL must be public HTTPS without credentials")
    if parsed.port not in {None, 443}:
        raise ValueError("report URL uses an unsupported port")
    addresses = socket.getaddrinfo(parsed.hostname, 443, type=socket.SOCK_STREAM)
    if not addresses or any(
        not ipaddress.ip_address(row[4][0]).is_global for row in addresses
    ):
        raise ValueError("report URL resolves to a non-public address")
    return parsed, list(dict.fromkeys(row[4][0] for row in addresses))


def public_url(url):
    public_target(url)
    return url


def reliable_text(text):
    """Reject common broken font mappings; this does not certify OCR accuracy."""
    letters = [char for char in text if char.isalpha()]
    if len(letters) < 80:
        return True
    scripts = Counter(unicodedata.name(char, "UNKNOWN").split()[0] for char in letters)
    significant = [name for name, count in scripts.items() if count >= 5]
    ordinary = {"LATIN", "CJK", "HIRAGANA", "KATAKANA", "HANGUL"}
    unusual = sum(count for name, count in scripts.items() if name not in ordinary)
    if len(significant) >= 5 and unusual / len(letters) > 0.25:
        return False
    broken = sum(
        char == "\ufffd" or unicodedata.category(char) == "Co" for char in text
    )
    return broken / max(1, len(text)) < 0.05


def extract_pdf(data):
    from pypdf import PdfReader

    if not data.startswith(b"%PDF-"):
        raise ValueError("download is not a PDF")
    reader = PdfReader(BytesIO(data))
    if reader.is_encrypted or len(reader.pages) > 1500:
        raise ValueError("encrypted or oversized report")
    pages = []
    total = 0
    for number, page in enumerate(reader.pages, 1):
        text = page.extract_text() or ""
        if not reliable_text(text):
            raise ValueError(
                f"PDF page {number}: unreliable text mapping; obtain a readable report version or verified OCR"
            )
        total += len(text)
        if total > 5_000_000:
            raise ValueError("PDF extracted text exceeds limit")
        pages.append({"page": number, "text": text})
    if sum(len(p["text"].strip()) for p in pages) < 100:
        raise ValueError("scanned or empty PDF: reliable text extraction unavailable")
    return {"raw_sha256": hashlib.sha256(data).hexdigest(), "pages": pages}


def fetch_pdf(url):
    for _ in range(5):
        parsed, addresses = public_target(url)
        host = parsed.hostname.encode("idna").decode("ascii")
        # Connect to the address that was checked, preserving TLS host validation.
        # Re-resolving the name after the check would permit DNS rebinding.
        with urllib3.HTTPSConnectionPool(
            addresses[0],
            port=443,
            assert_hostname=host,
            server_hostname=host,
            cert_reqs="CERT_REQUIRED",
            ca_certs=certifi.where(),
            timeout=urllib3.Timeout(connect=10, read=45),
            retries=False,
        ) as pool:
            target = urlunsplit(("", "", parsed.path or "/", parsed.query, ""))
            response = pool.urlopen(
                "GET",
                target,
                headers={"Host": host, "User-Agent": "XBorder/1.3 report research"},
                preload_content=False,
                redirect=False,
            )
            try:
                if response.status in {301, 302, 303, 307, 308}:
                    url = urljoin(url, response.headers["Location"])
                    continue
                if response.status < 200 or response.status >= 300:
                    raise ValueError(f"report download HTTP {response.status}")
                data = bytearray()
                for block in response.stream(65536, decode_content=True):
                    data.extend(block)
                    if len(data) > 30_000_000:
                        raise ValueError("PDF exceeds 30 MB limit")
                return {"url": url, **extract_pdf(bytes(data))}
            finally:
                response.release_conn()
    raise ValueError("too many report redirects")
