from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import List, Optional


_SECTION_CANONICAL = {
    "identificacao": [
        "identificacao", "identificação", "ficha de componente curricular",
        "componente curricular", "plano de ensino",
    ],
    "objetivos": ["objetivo", "objetivos"],
    "ementa": ["ementa"],
    "justificativa": ["justificativa"],
    "programa": [
        "programa", "conteudo programatico", "conteúdo programático",
        "conteudo", "conteúdo",
    ],
    "metodologia": [
        "metodologia", "estrategias de ensino", "estratégias de ensino",
        "metodologia de ensino",
    ],
    "avaliacao": [
        "avaliacao", "avaliação", "criterios de avaliacao",
        "critérios de avaliação", "processo de avaliacao",
    ],
    "bibliografia_basica": [
        "bibliografia basica", "bibliografia básica",
    ],
    "bibliografia_complementar": [
        "bibliografia complementar",
    ],
    "bibliografia": [
        "bibliografia",
    ],
    "aprovacao": ["aprovacao", "aprovação", "aprovacao_assinaturas"],
    "pre_requisitos": [
        "pre-requisitos", "pré-requisitos", "requisitos",
    ],
    "carga_horaria": [
        "carga horaria", "carga horária",
    ],
}

def _normalize_label(label: str) -> str:
    s = label.strip().lower()
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"\s+", " ", s)
    return s


_LABEL_TO_CANONICAL: dict[str, str] = {
    _normalize_label(label): canonical
    for canonical, labels in _SECTION_CANONICAL.items()
    for label in labels
}


def canonicalize_section_label(label: str) -> Optional[str]:
    norm = _normalize_label(label)
    if norm in _LABEL_TO_CANONICAL:
        return _LABEL_TO_CANONICAL[norm]

    for known, canonical in _LABEL_TO_CANONICAL.items():
        if norm.startswith(known + " ") or norm == known:
            return canonical
    return None


_NOISE_PATTERNS = [
    re.compile(r"^\s*\[Página\s+\d+\]\s*$", re.IGNORECASE),


    re.compile(r"https?://\S*sei\.ufu\.br/\S*", re.IGNORECASE),
    re.compile(r"^\s*\d+\s*(de|of|/)\s*\d+\s*$", re.IGNORECASE),
    re.compile(r"^\s*\d{1,2}/\d{1,2}/\d{2,4},?\s+\d{1,2}:\d{2}.*$"),
    re.compile(r"^\s*SEI/UFU\b.*$"),
    re.compile(r"^\s*Telefone:.*$"),
    re.compile(r"^\s*Av\.?\s+João Naves.*$"),
    re.compile(r"^\s*38400-902.*$"),
    re.compile(r"^\s*Documento assinado eletronicamente.*$"),
    re.compile(r"^\s*A auten.*deste documento.*$"),
    re.compile(r"^\s*acao=documento_conferir.*$"),
    re.compile(r"^\s*informando o c[óo]digo verificador.*$"),
]


def clean_pdf_noise(text: str) -> str:


    text = "".join(c for c in text if c == "\n" or c == "\t" or c.isprintable())

    out_lines = []
    for line in text.splitlines():
        if any(p.search(line) for p in _NOISE_PATTERNS):
            continue
        out_lines.append(line)
    cleaned = "\n".join(out_lines)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


_HEADING_RE = re.compile(
    r"^\s*(?P<num>\d{1,2})[\.\)\-\s]+(?P<title>[A-ZÁÉÍÓÚÂÊÔÃÕÇÀÜ][A-ZÁÉÍÓÚÂÊÔÃÕÇÀÜ \-/]{2,80})\s*$",
    re.MULTILINE,
)


@dataclass
class _Section:
    order: int
    label: str
    canonical: Optional[str]
    start: int
    end: int


def _find_sections(text: str) -> List[_Section]:
    matches = list(_HEADING_RE.finditer(text))
    if not matches:
        return []

    sections: list[_Section] = []
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        label = m.group("title").strip()
        canonical = canonicalize_section_label(label)
        sections.append(
            _Section(
                order=int(m.group("num")),
                label=label,
                canonical=canonical,
                start=m.start(),
                end=end,
            )
        )
    return sections


_SEPARATORS = ["\n\n", "\n", ". ", "; ", ", ", " "]


def recursive_chunk(
    text: str,
    chunk_size: int = 1000,
    overlap: int = 150,
) -> List[str]:
    text = text.strip()
    if not text:
        return []
    if len(text) <= chunk_size:
        return [text]

    return _split_recursive(text, chunk_size, overlap, _SEPARATORS)


def _split_recursive(
    text: str,
    chunk_size: int,
    overlap: int,
    separators: List[str],
) -> List[str]:
    if not separators:

        return _hard_split(text, chunk_size, overlap)

    sep, *rest = separators
    parts = text.split(sep)
    chunks: list[str] = []
    buffer = ""

    for part in parts:
        candidate = buffer + (sep if buffer else "") + part
        if len(candidate) <= chunk_size:
            buffer = candidate
            continue

        if buffer:
            chunks.append(buffer.strip())

            tail = buffer[-overlap:] if overlap else ""
            buffer = tail + (sep if tail else "") + part
        else:
            buffer = part

        if len(buffer) > chunk_size:
            sub = _split_recursive(buffer, chunk_size, overlap, rest)
            chunks.extend(sub[:-1])
            buffer = sub[-1] if sub else ""

    if buffer:
        chunks.append(buffer.strip())

    return [c for c in chunks if c]


def _hard_split(text: str, chunk_size: int, overlap: int) -> List[str]:
    chunks = []
    start = 0
    n = len(text)
    while start < n:
        end = min(start + chunk_size, n)
        chunks.append(text[start:end])
        if end >= n:
            break
        start = max(end - overlap, start + 1)
    return chunks


def structural_chunk(
    text: str,
    doc_type: str = "generic",
    chunk_size: int = 1000,
    overlap: int = 150,
    clean_noise: bool = True,
) -> List[dict]:
    if not text:
        return []

    if clean_noise:
        text = clean_pdf_noise(text)

    sections = _find_sections(text)

    out: list[dict] = []

    if not sections:

        for i, c in enumerate(recursive_chunk(text, chunk_size, overlap)):
            out.append(
                {
                    "text": c,
                    "section_canonical": "generic",
                    "section_label": "",
                    "section_order": 0,
                    "chunk_index": i,
                    "doc_type": doc_type,
                }
            )
        return out


    head = text[: sections[0].start].strip()
    if head:
        for i, c in enumerate(recursive_chunk(head, chunk_size, overlap)):
            out.append(
                {
                    "text": c,
                    "section_canonical": "identificacao",
                    "section_label": "Identificação",
                    "section_order": 0,
                    "chunk_index": i,
                    "doc_type": doc_type,
                }
            )


    for sec in sections:
        body = text[sec.start : sec.end].strip()
        if not body:
            continue

        canonical = sec.canonical or _normalize_label(sec.label).replace(" ", "_")

        if canonical == "aprovacao":
            continue

        if len(body) <= chunk_size:
            out.append(
                {
                    "text": body,
                    "section_canonical": canonical,
                    "section_label": sec.label,
                    "section_order": sec.order,
                    "chunk_index": 0,
                    "doc_type": doc_type,
                }
            )
        else:
            for i, c in enumerate(recursive_chunk(body, chunk_size, overlap)):
                out.append(
                    {
                        "text": c,
                        "section_canonical": canonical,
                        "section_label": sec.label,
                        "section_order": sec.order,
                        "chunk_index": i,
                        "doc_type": doc_type,
                    }
                )

    return out


__all__ = [
    "structural_chunk",
    "recursive_chunk",
    "clean_pdf_noise",
    "canonicalize_section_label",
]
