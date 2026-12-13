from utils.link_checker import build_link_signal, extract_urls


def test_extract_urls_finds_basic_urls():
    text = "Veja https://example.com e http://foo.bar/baz para mais."
    urls = extract_urls(text)
    assert "https://example.com" in urls
    assert "http://foo.bar/baz" in urls


def test_extract_urls_strips_trailing_punct():
    text = "Acesse https://example.com/artigo."
    urls = extract_urls(text)
    assert "https://example.com/artigo" in urls
    assert "https://example.com/artigo." not in urls


def test_extract_urls_deduplicates_preserving_order():
    text = "https://a.com https://b.com https://a.com"
    urls = extract_urls(text)
    assert urls == ["https://a.com", "https://b.com"]


def test_extract_urls_respects_max():
    text = " ".join(f"https://site{i}.com" for i in range(30))
    urls = extract_urls(text, max_urls=5)
    assert len(urls) == 5


def test_extract_urls_empty_text():
    assert extract_urls("") == []
    assert extract_urls("nenhuma url aqui") == []


def test_extract_urls_ignores_invalid_netloc():
    text = "https://. e http://"
    urls = extract_urls(text)

    assert all(u.startswith("http") and "." in u for u in urls)


def test_build_link_signal_returns_none_without_urls():
    assert build_link_signal("texto sem urls") is None


def test_build_link_signal_stub_check(monkeypatch):

    import utils.link_checker as mod

    def fake_check(urls, **_):
        return [
            {"url": urls[0], "status": 200, "ok": True},
            {"url": urls[1], "status": 404, "ok": False},
        ]

    monkeypatch.setattr(mod, "check_urls", fake_check)
    text = "Link 1: https://ok.com Link 2: https://broken.com"
    signal = mod.build_link_signal(text)
    assert signal is not None
    assert "Verificados 2 link" in signal
    assert "HTTP 404" in signal
    assert "https://broken.com" in signal
