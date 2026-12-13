from __future__ import annotations
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scripts.benchmark import FINAIS_DIR, parse_xlsx, merge_analysts, ANALISES_DIR
from utils.analyzer import _collect_sections
from utils.file_reader import read_file

mapping = json.loads(Path("scripts/benchmark_mapping.json").read_text("utf-8"))
per = [parse_xlsx(p) for p in sorted(ANALISES_DIR.glob("*.xlsx"))]
manual = merge_analysts(*per)

for code, pdf in mapping.items():
    pdf_path = FINAIS_DIR / pdf
    if not pdf_path.exists():
        continue
    txt = read_file(str(pdf_path))
    secs = _collect_sections(txt, "plano")
    ident = secs.get("identificacao", "")
    truth = manual.get(code, {}).get("identificacao", "?")
    print(f"\n{'='*70}\n{code}  truth={truth}\n{'-'*70}")
    print(ident[:1200] if ident else "<VAZIO>")
