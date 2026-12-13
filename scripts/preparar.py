from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

import requests

RAIZ = Path(__file__).resolve().parent.parent
NORMAS = RAIZ / "data" / "BSI_MC_2024_2" / "orientações"
ARQUIVOS = {
    "checklist": ("Checklist_PlanosEnsino_BSIMC_2024_2.xlsx", "Checklist de análise dos planos de ensino — BSI-MC"),
    "instrucoes": ("InstrucoesParaElaboracaoPlanoEnsino_2024_2.pdf", "Instruções para elaboração do plano de ensino 2024/2"),
    "decisao": ("Decisao_Administrativa_COLCOBSIMC_062021_Planos.pdf", "Decisão Administrativa COLCOBSIMC nº 6/2021"),
    "horarios": ("horarios2024_2_v5_10122024.pdf", "Horários 2024/2 — BSI-MC"),
}
CATALOGOS = [RAIZ / "data" / "BSI_MC_2022_2" / "verificacoes_2022_2.json",
             RAIZ / "data" / "BSI_MC_2024_2" / "verificacoes_2024_2.json"]


def aguardar(base: str) -> None:
    for _ in range(60):
        try:
            if requests.get(f"{base}/api/health", timeout=5).ok:
                return
        except requests.RequestException:
            pass
        time.sleep(2)
    sys.exit(f"Servidor não respondeu em {base}. Inicie com: python app.py")


def cadastrar_normas(base: str) -> dict[str, str]:
    existentes = requests.get(f"{base}/api/orientacoes", timeout=30).json()
    lista = existentes.get("orientacoes", existentes) if isinstance(existentes, dict) else existentes
    por_titulo = {o.get("title"): o for o in lista}
    ids = {}
    for nome, (arquivo, titulo) in ARQUIVOS.items():
        registro = por_titulo.get(titulo)
        if registro is None:
            with open(NORMAS / arquivo, "rb") as fh:
                r = requests.post(f"{base}/api/orientacoes", files={"file": (arquivo, fh)},
                                  data={"title": titulo, "tipo": "curso", "curso": "BSI", "allow_partial": "1"},
                                  timeout=600)
            if not r.ok:
                sys.exit(f"Falha ao cadastrar {arquivo}: {r.text[:300]}")
            registro = r.json()["orientacao"]
            print(f"[norma]    {titulo}")
        else:
            print(f"[norma]    {titulo} (já cadastrada)")
        ids[nome] = registro.get("public_id") or registro.get("id")
    return ids


def cadastrar_catalogos(base: str, ids: dict[str, str]) -> None:
    for catalogo in CATALOGOS:
        print(f"[catálogo] {catalogo.relative_to(RAIZ)}")
        aliases = json.loads(catalogo.read_text(encoding="utf-8")).get("fontes_alias", {})
        args = [a for nome in aliases if nome in ids for a in ("--alias", f"{nome}={ids[nome]}")]
        subprocess.run([sys.executable, str(RAIZ / "scripts" / "seed_verificacoes.py"), str(catalogo),
                        "--base-url", base, *args], check=False)


def baixar_fichas() -> None:
    destino = RAIZ / "data" / "BSI_MC_2022_2"
    subprocess.run([sys.executable, str(RAIZ / "scripts" / "baixar_ufu.py"), "--destino", str(destino)], check=True)
    subprocess.run([sys.executable, str(RAIZ / "scripts" / "ingest_fichas_ufu.py"), str(destino / "fichas")], check=True)
    print(f"[planos]   planos públicos de exemplo em {(destino / 'planos').relative_to(RAIZ)}")


def main() -> int:
    ap = argparse.ArgumentParser(description='Prepara um banco novo para testar o sistema: normas, catálogos e (opcional) fichas e planos públicos.')
    ap.add_argument("--base-url", default="http://127.0.0.1:5002")
    ap.add_argument("--fichas", action="store_true", help="baixa e cadastra as fichas e os planos públicos do BSI-MC")
    a = ap.parse_args()
    aguardar(a.base_url)
    ids = cadastrar_normas(a.base_url)
    cadastrar_catalogos(a.base_url, ids)
    if a.fichas:
        baixar_fichas()
    print("\nPronto. Abra http://127.0.0.1:5002/verificar e envie um plano.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
