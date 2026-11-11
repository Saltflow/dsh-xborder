from io import BytesIO

import pytest
from xborder.documents import extract_pdf, public_url, reliable_text


def test_public_url_rejects_nonpublic_targets_before_download(monkeypatch):
    import socket

    monkeypatch.setattr(
        socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("127.0.0.1", 443))]
    )
    with pytest.raises(ValueError, match="non-public"):
        public_url("https://example.com/report.pdf")
    with pytest.raises(ValueError, match="HTTPS"):
        public_url("http://example.com/report.pdf")
    with pytest.raises(ValueError, match="credentials"):
        public_url("https://user:password@example.com/report.pdf")


def test_scanned_or_empty_pdf_is_a_gap():
    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    stream = BytesIO()
    writer.write(stream)
    with pytest.raises(ValueError, match="scanned or empty"):
        extract_pdf(stream.getvalue())


def test_non_pdf_is_not_silently_parsed_as_report():
    with pytest.raises(ValueError, match="not a PDF"):
        extract_pdf(b"<html>Access denied</html>")


def test_broken_multiscript_font_mapping_is_not_financial_evidence():
    garbled = "ଢ܄ඳࢺࡥҍༀᅋੇဍՊ൙Ӊᇁཟ֥" * 40
    assert not reliable_text(garbled)
    assert reliable_text("綜合財務狀況表 2025 年度資產、負債、現金流量 " * 30)
    assert reliable_text("Consolidated financial statements 2025 " * 30)


def test_unreliable_pdf_page_fails_explicitly(monkeypatch):
    import pypdf

    class Page:
        def extract_text(self):
            return "ଢ܄ඳࢺࡥҍༀᅋੇဍՊ൙Ӊᇁཟ֥" * 40

    class Reader:
        is_encrypted = False
        pages = [Page()]

    monkeypatch.setattr(pypdf, "PdfReader", lambda stream: Reader())
    with pytest.raises(ValueError, match="unreliable text mapping"):
        extract_pdf(b"%PDF-synthetic")
