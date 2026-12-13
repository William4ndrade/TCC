import socket
import pytest

from utils.file_reader import read_document, read_file
from utils import link_checker


def test_scanned_page_is_explicit_and_ingestion_rejects_partial_text(tmp_path):
    import fitz
    path = tmp_path / "partial.pdf"
    with fitz.open() as pdf:
        pdf.new_page().insert_text((72, 72), "Pagina com texto")
        pdf.new_page()
        pdf.save(path)
    doc = read_document(str(path))
    assert len(doc["pages"]) == 2
    assert "Página 2" in doc["warnings"][0]
    with pytest.raises(ValueError, match="Extração incompleta"):
        read_file(str(path))


def test_pdf_hyperlink_annotations_are_preserved(tmp_path):
    import fitz
    path = tmp_path / "links.pdf"
    with fitz.open() as pdf:
        page = pdf.new_page()
        page.insert_text((72, 72), "Biblioteca digital")
        page.insert_link({"kind": fitz.LINK_URI, "from": fitz.Rect(70, 60, 200, 80), "uri": "https://example.com/livro"})
        pdf.save(path)
    doc = read_document(str(path))
    assert "https://example.com/livro" in doc["text"]
    assert doc["pages"][0]["spans"]


@pytest.mark.parametrize("ip", ["127.0.0.1", "10.0.0.1", "169.254.169.254", "::1", "192.168.1.1"])
def test_internal_dns_answers_are_blocked(monkeypatch, ip):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: [(None, None, None, None, (ip, 80))])
    with pytest.raises(ValueError, match="bloqueado"):
        link_checker._resolve_public("http://document.example/test")


def test_redirect_revalidates_destination(monkeypatch):
    calls = []
    def request(url, method, timeout):
        calls.append(url)
        if len(calls) == 1:
            return 302, "http://127.0.0.1/secret"
        raise ValueError("blocked")
    monkeypatch.setattr(link_checker, "_public_request", request)
    result = link_checker._probe("https://public.example")
    assert result["category"] == "blocked"
    assert len(calls) == 2


def test_403_is_restricted_not_broken(monkeypatch):
    monkeypatch.setattr(link_checker, "_public_request", lambda *a: (403, None))
    result = link_checker._probe("https://example.com")
    assert result["category"] == "restricted"
    monkeypatch.setattr(link_checker, "check_urls", lambda *a, **kw: [result])
    text = link_checker.build_link_signal("https://example.com")
    assert "403 não provam link quebrado" in text


def test_link_time_budget_marks_unchecked_urls():
    results = link_checker.check_urls(["https://example.com"], total_timeout=0)
    assert results[0]["error"] == "time_budget"
