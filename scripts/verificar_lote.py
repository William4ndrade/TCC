from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import requests

RAIZ = Path(__file__).resolve().parent.parent
GABARITO = RAIZ / "data/BSI_MC_2024_2/gabarito_achados.json"
PASTAS = {"preliminar": (RAIZ / "data/BSI_MC_2024_2/preliminares", "arquivo_preliminar"),
          "final": (RAIZ / "data/BSI_MC_2024_2/finais", "arquivo")}


def verificar(base_url, pdf: Path, *, semestre, curso, modelo, check_links, no_cache=False, conjunto="",
              reusar_fatos=False, provedor=None):
    data = {"semester": semestre, "course": curso, "check_links": "1" if check_links else "0",
            "conjunto": conjunto, "reusar_fatos": "1" if reusar_fatos else "0"}
    if modelo:
        data["model"] = modelo
    if provedor:
        data["provider"] = provedor
    if no_cache:
        data["no_cache"] = "1"
    with open(pdf, "rb") as fh:
        r = requests.post(f"{base_url}/api/verify", files={"file": (pdf.name, fh, "application/pdf")},
                          data=data, timeout=900)
    r.raise_for_status()
    return r.json()


def rodar_uma(args, conjunto: str, *, no_cache: bool) -> dict:
    planos = json.loads(GABARITO.read_text(encoding="utf-8"))["planos"]
    pasta, campo = PASTAS[args.versao]
    relatorios = {}
    for passada in (1, 2):
        for codigo, entrada in planos.items():
            relatorio = verificar(args.base_url, pasta / entrada[campo], semestre=args.semester,
                                  curso=args.course, modelo=args.model, provedor=args.provider,
                                  check_links=args.check_links and passada == 2,
                                  no_cache=no_cache and passada == 1, conjunto=conjunto,
                                  reusar_fatos=passada == 2)
            relatorios[codigo] = relatorio
            print(f"[{conjunto} | passada {passada}] {codigo:18s} {len(relatorio['problemas']):2d} problemas  "
                  f"ficha={relatorio.get('ficha') or '-'}  validação={len(relatorio['extracao']['validacao'])}")
    return relatorios


def cmd_pasta(args) -> int:
    pdfs = sorted(args.pasta.glob("*.pdf"))
    conjunto = f"pasta {args.pasta.name} {args.semester}"
    relatorios, falhas = {}, {}
    for passada in (1, 2):
        for pdf in pdfs:
            try:
                relatorios[pdf.name] = verificar(args.base_url, pdf, semestre=args.semester,
                                                 curso=args.course, modelo=args.model, provedor=args.provider,
                                                 check_links=args.check_links and passada == 2,
                                                 conjunto=conjunto, reusar_fatos=passada == 2)
                r = relatorios[pdf.name]
                print(f"[passada {passada}] {pdf.name[:48]:48s} {len(r['problemas']):2d} problemas "
                      f"{len(r.get('observacoes', [])):2d} observações  ficha={r.get('ficha') or '-'}")
            except requests.HTTPError as exc:
                falhas[pdf.name] = exc.response.json().get("error") if exc.response is not None else str(exc)
                print(f"[passada {passada}] {pdf.name[:48]:48s} FALHA: {falhas[pdf.name]}")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({"relatorios": relatorios, "falhas": falhas}, ensure_ascii=False, indent=1),
                        encoding="utf-8")
    print(f"[save] {args.out}  ({len(relatorios)} relatórios, {len(falhas)} falhas)")
    return 0


def cmd_run(args) -> int:
    args.out.parent.mkdir(parents=True, exist_ok=True)
    for rep in range(1, args.repeats + 1):
        conjunto = f"{args.versao} {args.semester} {args.out.stem}" + (f" rep{rep}" if args.repeats > 1 else "")
        relatorios = rodar_uma(args, conjunto, no_cache=args.no_cache or args.repeats > 1)
        destino = args.out if args.repeats == 1 else args.out.with_name(f"{args.out.stem}_rep{rep}.json")
        destino.write_text(json.dumps(relatorios, ensure_ascii=False, indent=1), encoding="utf-8")
        if rep == 1:
            for codigo, relatorio in relatorios.items():
                (args.out.parent / f"{args.out.stem}_{codigo}.md").write_text(relatorio["markdown"], encoding="utf-8")
        print(f"[save] {destino}")
    return 0


def _casa(esperado, obtido) -> bool:
    if esperado["verificacao"] != obtido["verificacao"]:
        return False
    return not esperado.get("secao") or esperado["secao"] == obtido.get("secao")


def avaliar(relatorios: dict, gabarito: dict) -> dict:
    cobertos, perdidos, extras, sugestoes = [], [], [], []
    for codigo, entrada in gabarito["planos"].items():
        relatorio = relatorios.get(codigo)
        if relatorio is None:
            continue
        problemas = relatorio["problemas"] + relatorio.get("observacoes", [])
        usados = set()
        for esperado in entrada["achados"]:
            casados = [i for i, p in enumerate(problemas) if _casa(esperado, p)]
            idx = casados[0] if casados else None


            usados.update(casados)
            registro = {"plano": codigo, "revisor": entrada["revisor"], **esperado}
            if esperado["gravidade"] == "sugestao":
                sugestoes.append({**registro, "sistema_apontou": idx is not None})
                continue
            if idx is None:
                perdidos.append(registro)
            else:
                cobertos.append({**registro, "mensagem_sistema": problemas[idx]["mensagem"]})
        for i, p in enumerate(problemas):
            if i not in usados:
                extras.append({"plano": codigo, "revisor": entrada["revisor"], "verificacao": p["verificacao"],
                               "gravidade": p.get("gravidade", "problema"),
                               "secao": p.get("secao"), "mensagem": p["mensagem"]})
    total = len(cobertos) + len(perdidos)
    return {"problemas_gabarito": total, "cobertos": len(cobertos),
            "cobertura": len(cobertos) / total if total else None,
            "extras": extras, "perdidos": perdidos, "cobertos_detalhe": cobertos,
            "sugestoes": sugestoes}


_ABSTENCAO = ("nao_verificavel", "nao_medido", "nao_medivel")


def secao_abstida(relatorio: dict, secao: str) -> bool:
    obtido = (relatorio.get("secoes") or {}).get(secao)
    if obtido is None or obtido in _ABSTENCAO:
        return True
    if "secoes_sem_medida" in relatorio:
        return secao in relatorio["secoes_sem_medida"]
    from verificacao.motor import SECAO_DO_CRITERIO
    itens = [a for a in relatorio.get("achados") or [] if SECAO_DO_CRITERIO.get(a.get("criterio")) == secao]
    return bool(itens) and all(a.get("status") == "nao_medivel" for a in itens)


def concordancia_secoes(relatorios: dict, mapping_path: Path) -> dict | None:
    sys.path.insert(0, str(RAIZ))
    sys.path.insert(0, str(RAIZ / "scripts"))
    from eval_harness import load_manual
    manual, _ = load_manual(mapping_path)


    norm = lambda v: "ok" if v in ("ok", "de_acordo") else "nao_ok"
    ok = n = medidas = ok_medidas = ok_legado = 0
    por_secao = {}
    for codigo, secoes in manual.items():
        relatorio = relatorios.get(codigo)
        if not relatorio:
            continue
        for secao, esperado in secoes.items():
            obtido = relatorio["secoes"].get(secao, "nao_ok")
            abstencao = secao_abstida(relatorio, secao)
            acerto_legado = norm(obtido) == norm(esperado)
            acerto = (not abstencao) and acerto_legado
            n += 1
            ok += acerto
            ok_legado += acerto_legado
            medidas += not abstencao
            ok_medidas += acerto
            s = por_secao.setdefault(secao, [0, 0, 0])
            s[0] += acerto
            s[1] += 1
            s[2] += abstencao
    return {"acertos": ok, "total": n, "concordancia": ok / n if n else None,
            "medidas": medidas, "abstencoes": n - medidas,
            "cobertura": medidas / n if n else None,
            "concordancia_medidas": ok_medidas / medidas if medidas else None,
            "acertos_legado": ok_legado, "concordancia_legado": ok_legado / n if n else None,
            "por_secao": {s: f"{a}/{t}" + (f" ({ab} abst.)" if ab else "") for s, (a, t, ab) in por_secao.items()}}


def cmd_eval(args) -> int:
    relatorios = json.loads(args.relatorios.read_text(encoding="utf-8"))
    gabarito = json.loads(GABARITO.read_text(encoding="utf-8"))
    resultado = avaliar(relatorios, gabarito)
    resultado["secoes"] = concordancia_secoes(relatorios, args.mapping)
    print(f"Cobertura dos problemas do gabarito: {resultado['cobertos']}/{resultado['problemas_gabarito']}"
          f" = {resultado['cobertura']:.1%}")
    por_revisor = {}
    for chave, lista in (("c", resultado["cobertos_detalhe"]), ("p", resultado["perdidos"])):
        for item in lista:
            por_revisor.setdefault(item["revisor"], {"c": 0, "p": 0})[chave] += 1
    for revisor, v in por_revisor.items():
        print(f"  {revisor}: {v['c']}/{v['c'] + v['p']}")
    extras = [e for e in resultado["extras"] if e["gravidade"] != "observacao"]
    print(f"Extras (sistema aponta, revisor não): {len(extras)} problemas + "
          f"{len(resultado['extras']) - len(extras)} observações")
    por_verif = {}
    for e in extras:
        por_verif[e["verificacao"]] = por_verif.get(e["verificacao"], 0) + 1
    for v, n in sorted(por_verif.items(), key=lambda x: -x[1]):
        print(f"  {v}: {n}")
    print("Perdidos:")
    for p in resultado["perdidos"]:
        print(f"  {p['plano']:18s} {p['verificacao']:28s} {p['trecho'][:90]}")
    if resultado["secoes"]:
        s = resultado["secoes"]
        print(f"Concordância por seção (régua do TCC-base, abstenção = erro): "
              f"{s['acertos']}/{s['total']} = {s['concordancia']:.1%}")
        print(f"  só seções medidas: {s['acertos']}/{s['medidas']} = "
              f"{(s['concordancia_medidas'] or 0):.1%}; cobertura {s['medidas']}/{s['total']} = {s['cobertura']:.1%}; "
              f"régua anterior (abstenção = Não OK): {s['concordancia_legado']:.1%}")
        print("  " + "  ".join(f"{k} {v}" for k, v in s["por_secao"].items()))
    if args.out:
        args.out.write_text(json.dumps(resultado, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"[save] {args.out}")
    return 0


def cmd_eval_reps(args) -> int:
    import statistics as st
    gabarito = json.loads(GABARITO.read_text(encoding="utf-8"))
    arquivos = sorted(args.relatorios.parent.glob(args.relatorios.name))
    linhas = []
    for arquivo in arquivos:
        relatorios = json.loads(arquivo.read_text(encoding="utf-8"))
        r = avaliar(relatorios, gabarito)
        s = concordancia_secoes(relatorios, args.mapping)
        revisor1 = [c for c in r["cobertos_detalhe"] if c["revisor"] == "Revisor 1"]
        revisor1_total = revisor1 + [p for p in r["perdidos"] if p["revisor"] == "Revisor 1"]
        linhas.append({"arquivo": arquivo.name, "cobertura": r["cobertura"],
                       "cobertura_revisor1": len(revisor1) / len(revisor1_total),
                       "extras": sum(1 for e in r["extras"] if e["gravidade"] != "observacao"),
                       "secoes": s["concordancia"], "secoes_medidas": s["concordancia_medidas"],
                       "cobertura_secoes": s["cobertura"], "secoes_legado": s["concordancia_legado"],
                       "por_secao": s["por_secao"]})
    for l in linhas:
        print(f"{l['arquivo']:34s} cobertura {l['cobertura']:.1%} (Revisor 1 {l['cobertura_revisor1']:.1%})  "
              f"extras {l['extras']:3d}  seções {l['secoes']:.1%} (medidas {l['secoes_medidas'] or 0:.1%}, "
              f"cobertura {l['cobertura_secoes']:.1%}, régua anterior {l['secoes_legado']:.1%})")
    def resumo(chave, pct=True):
        valores = [l[chave] for l in linhas]
        dp = st.stdev(valores) if len(valores) > 1 else 0.0
        return (f"{st.mean(valores):.1%} ± {dp:.1%}" if pct else f"{st.mean(valores):.1f} ± {dp:.1f}")
    print(f"n={len(linhas)}  cobertura {resumo('cobertura')}  Revisor 1 {resumo('cobertura_revisor1')}  "
          f"extras {resumo('extras', pct=False)}  concordância por seção {resumo('secoes')}  "
          f"(medidas {resumo('secoes_medidas')}, cobertura {resumo('cobertura_secoes')}, "
          f"régua anterior {resumo('secoes_legado')})")
    if args.out:
        args.out.write_text(json.dumps(linhas, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--base-url", default="http://127.0.0.1:5002")
    r.add_argument("--semester", default="2024/2")
    r.add_argument("--course", default="BSI")
    r.add_argument("--model")
    r.add_argument("--provider", help="provedor da extração (ex.: lm_studio); padrão: config.verificacao")
    r.add_argument("--check-links", action="store_true")
    r.add_argument("--no-cache", action="store_true")
    r.add_argument("--repeats", type=int, default=1,
                   help="Repetições independentes (sem cache), cada uma num conjunto próprio")
    r.add_argument("--versao", choices=list(PASTAS), default="preliminar",
                   help="O gabarito foi feito sobre as preliminares; as finais já trazem correções")
    r.add_argument("--out", type=Path, required=True)
    e = sub.add_parser("eval")
    e.add_argument("--relatorios", type=Path, required=True)
    e.add_argument("--mapping", type=Path, default=RAIZ / "scripts/benchmark_mapping.json")
    e.add_argument("--out", type=Path)
    pa = sub.add_parser("pasta", help="verifica todos os PDFs de uma pasta, sem gabarito")
    pa.add_argument("--pasta", type=Path, required=True)
    pa.add_argument("--base-url", default="http://127.0.0.1:5002")
    pa.add_argument("--semester", required=True)
    pa.add_argument("--course", default="BSI")
    pa.add_argument("--model")
    pa.add_argument("--provider", help="provedor da extração (ex.: lm_studio); padrão: config.verificacao")
    pa.add_argument("--check-links", action="store_true")
    pa.add_argument("--out", type=Path, required=True)
    er = sub.add_parser("eval-reps")
    er.add_argument("--relatorios", type=Path, required=True, help="padrão, ex.: out/v2/x_rep*.json")
    er.add_argument("--mapping", type=Path, default=RAIZ / "scripts/benchmark_mapping.json")
    er.add_argument("--out", type=Path)
    args = parser.parse_args()
    return {"run": cmd_run, "eval": cmd_eval, "eval-reps": cmd_eval_reps, "pasta": cmd_pasta}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
