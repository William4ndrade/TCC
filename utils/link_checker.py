from __future__ import annotations

import re
from typing import Optional
from urllib.parse import urlparse

try:
    import requests
except ImportError:
    requests = None


_URL_RE = re.compile(
    r"https?://[^\s\)\]\>\"'<]+",
    re.IGNORECASE,
)


def extract_urls(text: str, *, max_urls: int = 20) -> list[str]:
    if not text:
        return []
    seen: set[str] = set()
    out: list[str] = []
    for m in _URL_RE.finditer(text):
        url = m.group(0).rstrip(".,;:")
        if url in seen:
            continue
        parsed = urlparse(url)
        if not parsed.netloc:
            continue
        seen.add(url)
        out.append(url)
        if len(out) >= max_urls:
            break
    return out


def _resolve_public(url: str) -> tuple[str, str, int]:
    import ipaddress
    import socket
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("URL inválida")
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    if port not in (80, 443):
        raise ValueError("Porta não permitida")
    addresses = {info[4][0] for info in socket.getaddrinfo(parsed.hostname, port, type=socket.SOCK_STREAM)}
    if not addresses or any(not ipaddress.ip_address(ip).is_global for ip in addresses):
        raise ValueError("Destino interno/reservado bloqueado")
    return parsed.hostname, sorted(addresses)[0], port


def _public_request(url: str, method: str, timeout: float) -> tuple[int, str | None]:
    import urllib3
    import ssl
    host, ip, port = _resolve_public(url)
    parsed = urlparse(url)
    kwargs = {"timeout": urllib3.Timeout(total=timeout, connect=timeout, read=timeout),
              "retries": False}
    if parsed.scheme == "https":
        pool = urllib3.HTTPSConnectionPool(ip, port, server_hostname=host,
                  assert_hostname=host, ssl_context=ssl.create_default_context(), **kwargs)
    else:
        pool = urllib3.HTTPConnectionPool(ip, port, **kwargs)
    try:
        target = parsed.path or "/"
        if parsed.query:
            target += "?" + parsed.query
        response = pool.urlopen(method, target, headers={"Host": parsed.netloc,
                    "User-Agent": "TCC-analyzer/2.0"}, redirect=False, preload_content=False)
        try:
            return response.status, response.headers.get("Location")
        finally:
            response.close()
    finally:
        pool.close()


def _probe(url: str, *, timeout: float = 5.0) -> dict:
    from time import monotonic
    from urllib.parse import urljoin
    deadline = monotonic() + timeout
    current = url
    method = "HEAD"
    try:
        for _ in range(5):
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise TimeoutError()
            status, location = _public_request(current, method, remaining)
            if status in (301, 302, 303, 307, 308) and location:
                current = urljoin(current, location)
                continue
            if status in (403, 405, 501) and method == "HEAD":
                method = "GET"
                continue
            category = ("accessible" if 200 <= status < 300 else
                        "missing" if status in (404, 410) else
                        "restricted" if status in (401, 403) else "unverified")
            return {"url": url, "status": status, "ok": category == "accessible", "category": category}
        return {"url": url, "status": None, "ok": False, "category": "unverified", "error": "redirect_limit"}
    except ValueError:
        return {"url": url, "status": None, "ok": False, "category": "blocked", "error": "unsafe_destination"}
    except Exception as exc:
        return {"url": url, "status": None, "ok": False, "category": "unverified", "error": type(exc).__name__}


def check_urls(urls: list[str], *, timeout: float = 5.0, max_urls: int = 20,
               total_timeout: float = 20.0) -> list[dict]:
    from time import monotonic
    deadline = monotonic() + total_timeout
    results = []
    for url in urls[:max_urls]:
        remaining = deadline - monotonic()
        if remaining <= 0:
            results.append({"url": url, "status": None, "ok": False,
                            "category": "unverified", "error": "time_budget"})
        else:
            results.append(_probe(url, timeout=min(timeout, remaining)))
    return results


def build_link_signal(
    text: str,
    *,
    timeout: float = 5.0,
    max_urls: int = 20,
) -> Optional[str]:
    urls = extract_urls(text, max_urls=max_urls)
    if not urls:
        return None
    results = check_urls(urls, timeout=timeout, max_urls=max_urls)
    broken = [r for r in results if not r["ok"]]

    lines = ["## Sinal determinístico — Validação de Links"]
    lines.append(
        f"Verificados {len(results)} link(s) extraído(s) do plano "
        f"(timeout {int(timeout)}s por URL)."
    )

    if not broken:
        lines.append("Todos os links responderam com sucesso.")
    else:
        lines.append(
            f"{len(broken)} link(s) não confirmados pelo verificador:"
        )
        for r in broken:
            tag = r["error"] if r.get("error") else f"HTTP {r['status']}"
            lines.append(f"- [{tag}] {r['url']}")
        lines.append(
            "Se a Bibliografia do plano cita algum desses links, "
            "distinga recurso inexistente (404/410) de bloqueio/autenticação ou "
            "falha temporária. Timeout e 403 não provam link quebrado. "
            "Isto é observação técnica, não reprovação automática."
        )

    return "\n".join(lines)


__all__ = ["extract_urls", "check_urls", "build_link_signal"]
