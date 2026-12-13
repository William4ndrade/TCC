from pathlib import Path
import hashlib
import json
import re


def code_fingerprint():
    root = Path(__file__).resolve().parent.parent
    files = [root / "app.py", root / "config.json", root / "requirements.txt"]

    for directory in ("utils", "providers", "embeddings", "db", "verificacao"):
        files.extend((root / directory).glob("*.py"))
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(files) if p.exists()}


_CHAVES_SECRETAS = re.compile(r"(^|_)(key|token|secret|password|senha)$", re.IGNORECASE)


def config_efetiva(config: dict) -> dict:
    def limpo(valor):
        if isinstance(valor, dict):
            return {k: limpo(v) for k, v in valor.items() if not _CHAVES_SECRETAS.search(k)}
        if isinstance(valor, list):
            return [limpo(v) for v in valor]
        return valor
    provedores = config.get("providers") or {}
    return limpo({
        "providers": {"default": provedores.get("default"),
                      "default_models": {k: (v or {}).get("default_model")
                                         for k, v in (provedores.get("items") or {}).items()}},
        "matcher": config.get("matcher"),
        "verificacao": config.get("verificacao"),
        "analyze": config.get("analyze"),
        "agent": {k: (config.get("agent") or {}).get(k) for k in ("temperature", "top_p", "max_tokens")},
        "embeddings": config.get("embeddings"),
    })


def catalogo_sha256(catalogo: list) -> str:
    canonico = json.dumps(catalogo, sort_keys=True, ensure_ascii=False, default=str, separators=(",", ":"))
    return hashlib.sha256(canonico.encode("utf-8")).hexdigest()


def source_from_text(text, kind, **extra):
    pages = {}
    matches = list(re.finditer(r"\[Página (\d+)\]\n", text))
    for i, match in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        pages[match.group(1)] = text[match.end():end]
    return {"text": text, "kind": kind, "pages": pages, **extra}
