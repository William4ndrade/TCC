from __future__ import annotations

import json
import logging
import os
import re
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from db import FichasRepository, get_database
from embeddings import EmbeddingService
from fichas_manager import FichasError, FichasManager


FICHAS_DIR = (os.path.abspath(sys.argv[1]) if len(sys.argv) > 1
              else os.path.join(ROOT, "data", "fichas_ufu_2022_2"))

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-5s %(message)s")
log = logging.getLogger("ingest")


_FNAME_RE = re.compile(r"^([a-z]+\d+)[\-_]+(.+?)(?:_0)?\.pdf$", re.IGNORECASE)
_TRAILING_UNDERSCORE_RE = re.compile(r"_+$")


def derive_subject(filename: str) -> str:
    base = os.path.basename(filename).lower()
    m = _FNAME_RE.match(base)
    if not m:
        slug = base.rsplit(".", 1)[0]
    else:
        code = m.group(1).upper()
        slug = m.group(2)

        slug = _TRAILING_UNDERSCORE_RE.sub("", slug).lstrip("_")
        title = slug.replace("_", " ").replace("-", " ").strip()
        title = " ".join(w.capitalize() if len(w) > 2 else w for w in title.split())

        small = {"E", "Da", "De", "Do", "Em", "Para", "A", "O", "As", "Os"}
        parts = title.split()
        for i, w in enumerate(parts):
            if i > 0 and w in small:
                parts[i] = w.lower()
        title = " ".join(parts)
        return f"{code} - {title}"
    return slug


def main() -> None:
    config = json.load(open(os.path.join(ROOT, "config.json")))
    emb_cfg = config.get("embeddings", {})

    db = get_database(config)
    db.ensure_schema()

    emb = EmbeddingService(
        model_name=emb_cfg.get(
            "model", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
        ),
        dimension=int(emb_cfg.get("dimension", 384)),
        device=emb_cfg.get("device"),
    )
    emb.warmup()

    repo = FichasRepository(db, emb)
    manager = FichasManager(repo)

    pdfs = sorted(
        os.path.join(FICHAS_DIR, f)
        for f in os.listdir(FICHAS_DIR)
        if f.lower().endswith(".pdf")
    )
    log.info("encontradas %d fichas em %s", len(pdfs), FICHAS_DIR)

    ok = 0
    fail: list[tuple[str, str]] = []
    t0 = time.perf_counter()

    for i, pdf in enumerate(pdfs, 1):
        subject = derive_subject(pdf)
        try:
            res = manager.add_ficha(subject, pdf)
            ok += 1
            log.info(
                "[%2d/%d] %-70s -> %d chunks", i, len(pdfs), subject, res.get("chunks_count", 0)
            )
        except FichasError as e:
            fail.append((subject, str(e)))
            log.error("[%2d/%d] FAIL %s: %s", i, len(pdfs), subject, e)
        except Exception as e:
            fail.append((subject, str(e)))
            log.error("[%2d/%d] FAIL %s: %s", i, len(pdfs), subject, e)

    dt = time.perf_counter() - t0
    log.info("concluido: %d ok, %d falhas em %.1fs", ok, len(fail), dt)
    if fail:
        for s, e in fail:
            log.error(" - %s: %s", s, e)


if __name__ == "__main__":
    main()
