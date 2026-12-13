import json
import hashlib
import re
import io
from pathlib import Path
from uuid import uuid4
import logging
import os
import tempfile
import time
from functools import wraps
from typing import Optional

from flasgger import Swagger
from flask import Flask, Response, jsonify, render_template, request, stream_with_context, g, send_file
from flask_cors import CORS

from db import (
    ActivityLog,
    AgentState,
    FichasRepository,
    OrientacoesRepository,
    get_database,
)
from embeddings import EmbeddingService
from fichas_manager import FichasError, FichasManager
from orientacoes_manager import OrientacoesManager
from providers import build_registry_from_config
from providers.base import GenerationResult, ProviderError
from providers.openai_compat import _use_max_completion_tokens
from utils.file_reader import read_file as read_upload_file, read_document
from utils.analysis_result import (ANALYSIS_SCHEMA, ANALYSIS_SYSTEM_PROMPT, STRUCTURED_INSTRUCTIONS,
                                   SECTIONS, LABELS, build_analysis_schema, validate_result,
                                   render_result, overall_status)
from db.llm_cache import ResponseCache, cache_key
from utils.requirements import semester, applicable_requirements, validate_requirement
from utils.run_manifest import catalogo_sha256, code_fingerprint, config_efetiva, source_from_text
from db.analyses import AnalysesRepository, RequirementsRepository
from utils.analyzer import (
    SMALLTALK_SYSTEM_PROMPT,
    _collect_sections,
    build_analyze_prompt,
    detect_curso_from_plan,
    extract_plan_code,
    extract_plan_title,
    extract_report_metrics,
    extract_section_verdicts,
    match_ficha_to_plan,
    render_verdict_summary_table,
    scan_plan_sections,
    should_use_rag,
)
from utils.det_signals import compute_section_signals, render_signals_block, compute_extraction_signals
from utils.heuristics import check_carga_horaria, parse_carga_horaria
from utils.doc_checks import (bibliography_facts, render_facts,
                             section_facts, render_section_facts,
                             identification_facts, render_identification_facts)
from utils.link_checker import build_link_signal, check_urls
from db.verificacoes import FatosPlanosRepository, VerificacoesRepository
from verificacao.catalogo import validar_verificacao
from verificacao.extracao import extrair
from verificacao.fichas import boilerplate, secoes_ficha
from verificacao.medidas import VERIFICADORES, Contexto, ch_ficha_confiavel
from verificacao.motor import chave_docente, executar, render_markdown


def load_config() -> dict:
    try:
        with open("config.json", "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


config = load_config()
server_config = config.get("server", {})
agent_config = config.get("agent", {})
swagger_config = config.get("swagger", {})
embeddings_config = config.get("embeddings", {})
matcher_config = config.get("matcher", {})
analyze_config = config.get("analyze", {})


logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)-5s %(name)s: %(message)s",
)
logger = logging.getLogger("tcc.app")


app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = (
    int(server_config.get("max_upload_mb", 25)) * 1024 * 1024
)

_cors_origins = server_config.get("cors_origins") or [
    "http://localhost:5000",
    "http://127.0.0.1:5000",
]
CORS(app, origins=_cors_origins, supports_credentials=False, expose_headers=["X-Session-ID"])


app.config["SWAGGER"] = {
    "title": swagger_config.get("title", "TCC API"),
    "uiversion": 3,
}

swagger_template = {
    "swagger": "2.0",
    "info": {
        "title": swagger_config.get("title", "TCC API"),
        "description": swagger_config.get(
            "description",
            "API para análise de planos de ensino (pgvector + múltiplos LLMs).",
        ),
        "version": swagger_config.get("version", "1.0.0"),
    },
    "basePath": "/",
    "schemes": ["http"],
    "tags": [
        {"name": "providers", "description": "Provedores de LLM"},
        {"name": "models", "description": "Modelos do provedor ativo"},
        {"name": "chat", "description": "Chat com contexto de orientações"},
        {"name": "fichas", "description": "Fichas de disciplinas"},
        {"name": "orientacoes", "description": "Orientações de faculdade/curso"},
        {"name": "analyze", "description": "Análise de planos de ensino"},
        {"name": "system", "description": "Configuração do agente"},
        {"name": "admin", "description": "Inspeção, auditoria e debug"},
    ],
}

Swagger(app, template=swagger_template)


registry = build_registry_from_config(config)


database = get_database(config)
database.ensure_schema()


embeddings = EmbeddingService(
    model_name=embeddings_config.get(
        "model", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    ),
    dimension=int(embeddings_config.get("dimension", 384)),
    device=embeddings_config.get("device"),
)
embeddings.warmup()


fichas_repo = FichasRepository(database, embeddings)
orientacoes_repo = OrientacoesRepository(database, embeddings)
analyses_repo = AnalysesRepository(database)
requirements_repo = RequirementsRepository(database)
response_cache = ResponseCache(database)
verificacoes_repo = VerificacoesRepository(database)
fatos_repo = FatosPlanosRepository(database)


fichas = FichasManager(fichas_repo)
orientacoes = OrientacoesManager(orientacoes_repo)


activity = ActivityLog(database)


agent_state = AgentState(
    database,
    defaults={
        "system_prompt": agent_config.get(
            "system_prompt", "Você é um assistente em português."
        ),
        "temperature": float(agent_config.get("temperature", 0.3)),
        "top_p": float(agent_config.get("top_p", 0.9)),
        "max_tokens": int(agent_config.get("max_tokens", 4096)),
        "current_provider": registry.current_id,
        "current_model": registry.current.default_model or "default",
    },
)
agent_state.load()


_saved = agent_state.get()
_saved_provider = _saved.get("current_provider")
if _saved_provider and _saved_provider in registry.list_ids():
    try:
        registry.set_current(_saved_provider)
    except Exception:
        logger.warning(
            "Provider salvo '%s' não está configurado, mantendo default '%s'",
            _saved_provider, registry.current_id,
        )


_ADMIN_TOKEN = os.environ.get("ADMIN_TOKEN") or server_config.get("admin_token") or ""


_USE_AGENT_SYSTEM_PROMPT = (
    os.environ.get("USE_AGENT_SYSTEM_PROMPT", "").lower() in ("1", "true", "yes")
    or bool(analyze_config.get("use_agent_system_prompt", False))
)


def require_admin_token(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not _ADMIN_TOKEN:
            return fn(*args, **kwargs)
        provided = (
            request.headers.get("X-Admin-Token")
            or request.args.get("admin_token")
            or ""
        )
        if provided != _ADMIN_TOKEN:
            return jsonify({"error": "admin token inválido ou ausente"}), 401
        return fn(*args, **kwargs)
    return wrapper


_ALLOWED_EXTS = {
    ext.lower() if ext.startswith(".") else f".{ext.lower()}"
    for ext in (server_config.get("allowed_extensions") or [
        ".pdf", ".xlsx", ".csv", ".json", ".md", ".txt"
    ])
}


def _save_upload(file_storage) -> str:
    filename = file_storage.filename or ""
    suffix = os.path.splitext(filename)[1].lower()
    if suffix not in _ALLOWED_EXTS:
        raise ValueError(
            f"extensão '{suffix or '(vazia)'}' não permitida "
            f"(permitidas: {sorted(_ALLOWED_EXTS)})"
        )
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        file_storage.save(tmp.name)
        return tmp.name


def _sse(payload: dict) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


@app.before_request
def identify_session():
    token = request.headers.get("X-Session-ID") or str(uuid4())
    if not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", token):
        return jsonify({"error": "X-Session-ID inválido; use um identificador aleatório de pelo menos 32 caracteres"}), 400
    g.session_token = token
    g.session_key = hashlib.sha256(token.encode()).hexdigest()


@app.after_request
def expose_session(response):
    if hasattr(g, "session_token"):
        response.headers["X-Session-ID"] = g.session_token
    return response


@app.route("/api/analyses/<analysis_id>", methods=["GET"])
def get_analysis(analysis_id):
    record = analyses_repo.get(analysis_id, g.session_key)
    if not record:
        return jsonify({"error": "Análise não encontrada nesta sessão"}), 404
    record["reviews"] = analyses_repo.reviews(analysis_id)
    return jsonify(record)


@app.route("/api/analyses/<analysis_id>/document", methods=["GET"])
def get_analysis_document(analysis_id):
    record = analyses_repo.get(analysis_id, g.session_key, document=True)
    if not record:
        return jsonify({"error": "Análise não encontrada nesta sessão"}), 404

    return send_file(io.BytesIO(bytes(record["document"])), as_attachment=True,
                     download_name=Path(record["filename"]).name, mimetype="application/octet-stream")


@app.route("/api/analyses/<analysis_id>/reviews", methods=["POST"])
def review_analysis(analysis_id):
    data = request.get_json(silent=True) or {}
    if data.get("section") not in SECTIONS or data.get("label") not in LABELS:
        return jsonify({"error": "Seção ou rótulo inválido"}), 400
    comment = data.get("comment", "")
    if not isinstance(comment, str) or not comment.strip() or len(comment) > 10000:
        return jsonify({"error": "Informe um comentário de revisão (até 10.000 caracteres)"}), 400
    try:
        review_id = analyses_repo.review(analysis_id, g.session_key, data["section"], data["label"], comment)
        return jsonify({"id": review_id}), 201
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 404


@app.route("/api/requirements", methods=["GET"])
@require_admin_token
def list_requirements():
    return jsonify(requirements_repo.list())


@app.route("/api/requirements", methods=["POST"])
@require_admin_token
def add_requirement():
    data = request.get_json(silent=True) or {}
    try:
        source = orientacoes_repo.get(data.get("source_id", ""))
        spec = validate_requirement(data, source)
        return jsonify(requirements_repo.add(spec)), 201
    except (ValueError, TypeError) as exc:
        return jsonify({"error": str(exc)}), 400


@app.route("/api/verificacoes", methods=["GET"])
@require_admin_token
def list_verificacoes():
    return jsonify(verificacoes_repo.list())


@app.route("/api/verificacoes", methods=["POST"])
@require_admin_token
def add_verificacao():
    data = request.get_json(silent=True) or {}
    requisitos = {r["id"]: r for r in requirements_repo.list()}
    try:
        spec = validar_verificacao(data, obter_fonte=orientacoes_repo.get,
                                   obter_requisito=requisitos.get, verificadores=VERIFICADORES)
        return jsonify(verificacoes_repo.add(spec)), 201
    except (ValueError, TypeError) as exc:
        return jsonify({"error": str(exc)}), 400


def _ficha_por_codigo(plan_text: str) -> tuple[str | None, str]:
    codigo = extract_plan_code(plan_text)
    inicio = plan_text[:4000].lower()
    candidatos = []
    for item in fichas.list_fichas():


        nome = os.path.basename(item.get("filename") or "").lower()
        m = re.match(r"([a-z]{2,}\d{3,})", nome)
        if not m:
            continue
        codigo_ficha = m.group(1)


        if (codigo and codigo.lower() == codigo_ficha) or \
                (not codigo and re.search(rf"(?<![a-z0-9]){codigo_ficha}(?![0-9])", inicio)):
            candidatos.append((item["subject"], fichas.get_ficha_text(item["subject"]) or ""))
    if not candidatos:
        return None, ""


    def confiabilidade(par):
        campos = identification_facts(par[1], "IDENTIFICAÇÃO", []).get("fields") or {}
        return (ch_ficha_confiavel(campos), len(secoes_ficha(par[1])))
    return max(candidatos, key=confiabilidade)


EXTRACAO_PADRAO = {"provider": "openai", "modelo_extracao": "gpt-5.4-mini-2026-03-17"}

_BOILERPLATE = {"n": -1, "set": set()}


def _boilerplate_fichas() -> set:
    lista = fichas.list_fichas()
    if len(lista) != _BOILERPLATE["n"]:
        _BOILERPLATE["set"] = boilerplate([fichas.get_ficha_text(f["subject"]) or "" for f in lista])
        _BOILERPLATE["n"] = len(lista)
    return _BOILERPLATE["set"]


def _semestre_do_plano(plan_text: str) -> str | None:
    m = re.search(r"Ano\s*/\s*Semestre\s*:?\s*(20\d{2})\s*/\s*([12])", plan_text, re.IGNORECASE)
    return f"{m.group(1)}/{m.group(2)}" if m else None


@app.route("/api/verify", methods=["POST"])
def verify_plan():
    if "file" not in request.files:
        return jsonify({"error": "campo 'file' é obrigatório"}), 400
    file = request.files["file"]
    tmp_path = None
    try:
        tmp_path = _save_upload(file)
        document = read_document(tmp_path, ocr=bool(analyze_config.get("ocr_enabled", False)))
        plan_text = document["text"]
        if len(re.sub(r"\[Página \d+\]|\s+", "", plan_text)) < 200:
            raise ValueError("PDF sem camada de texto (provavelmente escaneado); requer OCR")
        periodo = semester(request.form.get("semester")) or _semestre_do_plano(plan_text)
        curso = (request.form.get("course") or "").strip() or detect_curso_from_plan(database, plan_text)
        subject, ficha_text = _ficha_por_codigo(plan_text)
        sections = _collect_sections(plan_text, "plano")
        conf = config.get("verificacao", {}) or {}
        pedido = (request.form.get("provider") or "").strip()
        if pedido:
            if not registry.has(pedido):
                raise ValueError(f"provedor '{pedido}' não existe")
            if not registry.get(pedido).is_configured():
                raise ValueError(f"provedor '{pedido}' não está configurado (faltam credenciais)")
            provider = registry.get(pedido).fork()
            modelo = request.form.get("model") or provider.default_model
        else:
            provider = registry.get(conf.get("provider") or EXTRACAO_PADRAO["provider"]).fork()
            modelo = request.form.get("model") or conf.get("modelo_extracao") or EXTRACAO_PADRAO["modelo_extracao"]
        usar_cache = request.form.get("no_cache", "").lower() not in ("1", "true", "yes")
        conjunto = (request.form.get("conjunto") or "").strip()


        guardados = fatos_repo.get(document["sha256"], periodo, conjunto) if (
            periodo and request.form.get("reusar_fatos", "").lower() in ("1", "true", "yes")) else None
        fatos = guardados or extrair(provider, plan_text, model=modelo,
                                     cache=response_cache if usar_cache else None, cache_key_fn=cache_key,
                                     document_sha256=document["sha256"],
                                     avaliacao=sections.get("avaliacao", ""))
        docente = chave_docente(fatos.get("docente"))
        if periodo:
            fatos_repo.put(plano_sha256=document["sha256"], semestre=periodo, conjunto=conjunto, curso=curso,
                           codigo_disciplina=extract_plan_code(plan_text), docente=docente,
                           arquivo=file.filename, fatos=fatos)
        orient = [{"title": o["title"], "text": (orientacoes_repo.get(o["public_id"]) or {}).get("full_text", "")}
                  for o in orientacoes_repo.list(curso=curso or None)]
        checar_links = request.form.get("check_links", "").lower() in ("1", "true", "yes")
        ctx = Contexto(plan_text=plan_text, sections=sections, pages=document["pages"], fatos=fatos,
                       semestre=periodo, ficha_text=ficha_text,
                       ficha_sections=secoes_ficha(ficha_text) if ficha_text else {},
                       orientacoes=orient, plano_sha256=document["sha256"],
                       boilerplate=_boilerplate_fichas(),
                       planos_do_docente=fatos_repo.do_docente(periodo, docente, conjunto) if (periodo and docente) else [],
                       check_urls=(lambda urls: check_urls(urls, timeout=8.0, max_urls=40, total_timeout=90.0))
                       if checar_links else None)
        catalogo = verificacoes_repo.list()
        relatorio = executar(catalogo, ctx, curso=curso)
        moderno = provider.id == "openai" and _use_max_completion_tokens(modelo)
        relatorio.update({"arquivo": file.filename, "semestre": periodo, "curso": curso,
                          "ficha": subject, "docente": fatos.get("docente"),
                          "extracao": {"proveniencia": fatos.get("proveniencia"),
                                       "validacao": fatos.get("validacao")},
                          "fatos": fatos,


                          "manifesto": {
                              "provedor": provider.id, "modelo_pedido": modelo,
                              "modelo_resolvido": (fatos.get("proveniencia") or {}).get("modelo"),
                              "versao_extracao": (fatos.get("proveniencia") or {}).get("versao_extracao"),


                              "temperatura": {"pedida": 0, "enviada": None if moderno else 0},
                              "cache": {"permitido": usar_cache, "usado": bool((fatos.get("proveniencia") or {}).get("cache")),
                                        "fatos_reusados": bool(guardados)},
                              "catalogo_sha256": catalogo_sha256(catalogo), "catalogo_n": len(catalogo),
                              "config": config_efetiva(config), "codigo": code_fingerprint()}})
        relatorio["markdown"] = render_markdown(relatorio, titulo=f"Verificação — {file.filename}")
        return jsonify(relatorio)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except ProviderError as exc:
        return jsonify({"error": f"Falha na extração: {exc}"}), 502
    finally:
        if tmp_path:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/verificar")
def verificar_page():
    return render_template("verificar.html")


_RELATORIOS_DIR = Path(__file__).resolve().parent / "out" / "v2"
_NOME_RELATORIO = re.compile(r"[A-Za-z0-9_.\-]{1,120}\.json")


@app.route("/api/relatorios", methods=["GET"])
def listar_relatorios():
    if not _RELATORIOS_DIR.is_dir():
        return jsonify([])
    itens = [{"nome": p.name, "tamanho": p.stat().st_size, "modificado": p.stat().st_mtime}
             for p in _RELATORIOS_DIR.glob("*.json")
             if _NOME_RELATORIO.fullmatch(p.name) and not p.name.startswith("eval")]
    return jsonify(sorted(itens, key=lambda i: -i["modificado"]))


@app.route("/api/relatorios/<nome>", methods=["GET"])
def abrir_relatorio(nome):

    if not _NOME_RELATORIO.fullmatch(nome):
        return jsonify({"error": "nome inválido"}), 400
    caminho = (_RELATORIOS_DIR / nome).resolve()
    if caminho.parent != _RELATORIOS_DIR or not caminho.is_file():
        return jsonify({"error": "relatório não encontrado"}), 404
    return send_file(caminho, mimetype="application/json")


@app.route("/admin")
def admin_page():
    return render_template("admin.html")


@app.route("/api/providers", methods=["GET"])
def list_providers():
    return jsonify(
        {
            "providers": registry.list_info(),
            "current": registry.current_id,
        }
    )


@app.route("/api/provider", methods=["POST"])
def set_provider():
    data = request.get_json(silent=True) or {}
    provider_id = data.get("provider")
    if not provider_id:
        return jsonify({"error": "campo 'provider' é obrigatório"}), 400
    try:
        provider = registry.set_current(provider_id)
    except KeyError:
        activity.log(
            "provider.switch",
            status="error",
            payload={"provider": provider_id, "error": "not_found"},
        )
        return jsonify({"error": f"provedor '{provider_id}' não existe"}), 400
    except ValueError as e:
        activity.log(
            "provider.switch",
            status="error",
            payload={"provider": provider_id, "error": str(e)},
        )
        return jsonify({"error": str(e)}), 400

    new_model = provider.default_model or "default"
    agent_state.update(current_provider=provider_id, current_model=new_model)
    activity.log(
        "provider.switch",
        actor=provider_id,
        payload={"provider": provider_id, "model": new_model},
    )
    return jsonify(
        {
            "success": True,
            "provider": registry.current_id,
            "model": new_model,
        }
    )


@app.route("/api/models", methods=["GET"])
def list_models():
    try:
        models = registry.current.list_models()
        return jsonify(
            {
                "models": models,
                "current": agent_state.get().get("current_model"),
                "provider": registry.current_id,
            }
        )
    except Exception as e:
        logger.exception("Falha em /api/models")
        return jsonify({"error": str(e)}), 500


@app.route("/api/model", methods=["POST"])
def set_model():
    data = request.get_json(silent=True) or {}
    model = data.get("model")
    if not model:
        return jsonify({"error": "campo 'model' é obrigatório"}), 400
    agent_state.update(current_model=model)
    return jsonify({"success": True, "model": model})


@app.route("/api/chat", methods=["POST"])
def chat():
    data = request.get_json(silent=True) or {}
    message = (data.get("message") or "").strip()
    curso = data.get("curso")

    if not message:
        return jsonify({"error": "campo 'message' é obrigatório"}), 400

    session_key = g.session_key
    provider = registry.current.fork(analyses_repo.history(session_key))
    previous = analyses_repo.latest(session_key)


    use_context = bool(previous) or should_use_rag(message)

    orient_sources: list = []

    if use_context:
        orient_hits = orientacoes.retrieve(message, curso=curso, n_results=4)
        orient_context = ""
        for hit in orient_hits:
            meta = hit["metadata"]
            orient_context += (
                f"---\n[{meta['tipo'].upper()}] {meta['title']} ({meta['source']})\n"
                f"{hit['document']}\n"
            )
            if meta["title"] not in orient_sources:
                orient_sources.append(meta["title"])

        blocks = []
        if previous:
            blocks.append(
                "ANÁLISE ANTERIOR DO USUÁRIO (referência para perguntas de "
                "follow-up tipo 'por que X não foi aceito?'):\n"
                f"Arquivo: {previous['filename']}\n"
                f"Disciplina: {previous['manifest']['subject']}\n\n"
                f"RELATÓRIO GERADO:\n{render_result(previous['result'])}\n\n"
                f"TRECHO DO PLANO ANALISADO:\n{previous['manifest']['extraction']['text']}"
            )
        if orient_context:
            blocks.append(f"ORIENTAÇÕES APLICÁVEIS:\n{orient_context}")
        full_message = (
            "\n\n".join(blocks) + f"\n\nPERGUNTA DO USUÁRIO: {message}"
            if blocks
            else message
        )
    else:
        full_message = message

    snapshot = agent_state.get()
    provider_id = registry.current_id
    current_model = snapshot.get("current_model") or provider.default_model or "default"

    effective_system_prompt = (
        SMALLTALK_SYSTEM_PROMPT if not use_context else snapshot["system_prompt"]
    )
    base_temp = float(snapshot.get("temperature", 0.3))
    effective_temperature = max(base_temp, 0.6) if not use_context else base_temp

    def generate():
        start = time.perf_counter()
        token_count = 0
        status = "ok"
        error_msg: Optional[str] = None
        collected = []
        try:
            if not use_context:
                yield _sse({"type": "smalltalk"})
            if orient_sources:
                yield _sse({"type": "orientacoes", "sources": orient_sources})
            for chunk in provider.chat(
                full_message,
                system_prompt=effective_system_prompt,
                model=current_model,
                temperature=effective_temperature,
                top_p=snapshot.get("top_p"),
                max_tokens=snapshot.get("max_tokens"),
            ):
                if chunk:
                    token_count += 1
                    collected.append(chunk)
                    yield _sse({"type": "token", "content": chunk})
            analyses_repo.append_chat(session_key, message, "".join(collected))
            yield _sse({"type": "done"})
        except Exception as e:
            status = "error"
            error_msg = str(e)
            logger.exception("Falha no stream de /api/chat")
            yield _sse({"type": "error", "message": "Resposta não concluída: " + type(e).__name__})
        finally:
            duration_ms = int((time.perf_counter() - start) * 1000)
            activity.log(
                "chat.end",
                actor=provider_id,
                status=status,
                duration_ms=duration_ms,
                payload={
                    "provider": provider_id,
                    "model": current_model,
                    "message_len": len(message),
                    "context_used": use_context,
                    "orientacoes_sources": orient_sources,
                    "stream_chunks": token_count,
                    "usage": provider.usage,
                    "error": error_msg,
                },
            )

    return Response(
        stream_with_context(generate()),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.route("/api/fichas", methods=["GET"])
def list_fichas():
    return jsonify({"fichas": fichas.list_fichas()})


@app.route("/api/fichas", methods=["POST"])
def add_ficha():
    if "file" not in request.files:
        return jsonify({"error": "campo 'file' é obrigatório"}), 400
    subject = (request.form.get("subject") or "").strip()
    if not subject:
        return jsonify({"error": "campo 'subject' é obrigatório"}), 400

    file = request.files["file"]
    try:
        tmp_path = _save_upload(file)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400

    try:
        with activity.track(
            "ficha.add",
            payload={"subject": subject, "filename": file.filename},
        ) as ctx:
            result = fichas.add_ficha(subject, tmp_path, filename=file.filename)
            ctx["payload"]["chunks"] = result.get("chunks_count")
        return jsonify(
            {
                "success": True,
                "subject": subject,
                "filename": result.get("filename"),
                "chunks": result.get("chunks_count"),
                "message": (
                    f"Ficha de '{subject}' cadastrada "
                    f"({result.get('filename')}, {result.get('chunks_count')} chunks)."
                ),
            }
        )
    except (FichasError, ValueError) as e:


        return jsonify({"error": str(e)}), 400
    except Exception as e:
        logger.exception("Falha ao cadastrar ficha '%s'", subject)
        return jsonify({"error": str(e)}), 500
    finally:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)


@app.route("/api/fichas/<subject>", methods=["DELETE"])
@require_admin_token
def delete_ficha(subject):
    with activity.track(
        "ficha.delete", payload={"subject": subject}
    ) as ctx:
        removed = fichas.delete_ficha(subject)
        ctx["payload"]["found"] = removed

    if not removed:
        return jsonify({"error": f"Ficha '{subject}' não encontrada."}), 404
    return jsonify(
        {"success": True, "message": f"Ficha de '{subject}' removida com sucesso."}
    )


@app.route("/api/orientacoes", methods=["GET"])
def list_orientacoes():
    tipo = request.args.get("tipo")
    curso = request.args.get("curso")
    return jsonify({"orientacoes": orientacoes.list(tipo=tipo, curso=curso)})


@app.route("/api/orientacoes", methods=["POST"])
def add_orientacao():
    if "file" not in request.files:
        return jsonify({"error": "campo 'file' é obrigatório"}), 400

    title = (request.form.get("title") or "").strip()
    tipo = (request.form.get("tipo") or "").strip()
    curso = (request.form.get("curso") or "").strip() or None
    description = (request.form.get("description") or "").strip()

    file = request.files["file"]
    try:
        tmp_path = _save_upload(file)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400

    try:
        with activity.track(
            "orientacao.add",
            payload={
                "title": title,
                "tipo": tipo,
                "curso": curso,
                "filename": file.filename,
            },
        ) as ctx:
            record = orientacoes.add(
                title=title,
                filepath=tmp_path,
                tipo=tipo,
                curso=curso,
                description=description,
                allow_partial=(request.form.get("allow_partial", "").lower()
                               in ("1", "true", "yes")),
                filename=file.filename,
            )
            ctx["payload"]["orientacao_id"] = record.get("id")
            ctx["payload"]["chunks"] = record.get("chunks")
        return jsonify({"success": True, "orientacao": record})
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        logger.exception("Falha ao cadastrar orientação '%s'", title)
        return jsonify({"error": str(e)}), 500
    finally:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)


@app.route("/api/orientacoes/<orientacao_id>", methods=["GET"])
def get_orientacao(orientacao_id):
    record = orientacoes.get(orientacao_id)
    if not record:
        return jsonify({"error": "não encontrada"}), 404
    return jsonify({"orientacao": record})


@app.route("/api/orientacoes/<orientacao_id>", methods=["DELETE"])
@require_admin_token
def delete_orientacao(orientacao_id):
    with activity.track(
        "orientacao.delete", payload={"orientacao_id": orientacao_id}
    ) as ctx:
        ok = orientacoes.delete(orientacao_id)
        ctx["payload"]["found"] = ok
    if not ok:
        return jsonify({"error": "não encontrada"}), 404
    return jsonify({"success": True})


def consolidar_resultado(texto_bruto: str, manifest: dict) -> dict:
    result = validate_result(texto_bruto, manifest["sources"], manifest["requirements"])
    result["warnings"].extend(w for w in manifest.get("warnings", []) if w)


    extracao = manifest.get("extraction") or {}
    paginas = extracao.get("pages") or []
    sem_texto = sum(1 for p in paginas if not (p.get("text") or "").strip())
    fracao = sem_texto / len(paginas) if paginas else 0.0
    limiar = float(analyze_config.get("extraction_abstain_ratio", 0.34))
    modo_texto = manifest.get("input_mode", "text") == "text"
    por_extracao = (set(SECTIONS)
                    if modo_texto and (fracao > limiar or not (extracao.get("text") or "").strip())
                    else set())
    unresolved = manifest.get("unresolved_requirements") or []
    por_escopo = {s for requirement in unresolved for s in requirement["sections"]}
    for section in por_extracao | por_escopo:
        result["sections"][section]["label"] = "nao_verificavel"


        result["sections"][section]["justification"] = (
            manifest["motivo_extracao"] if section in por_extracao else manifest["motivo_escopo"])
        result["sections"][section]["suggestion"] = (
            "Reenviar o documento com texto extraível ou usar modo multimodal."
            if section in por_extracao else "Preencher o contexto da análise e repetir.")
    result["status"] = overall_status(result["sections"])
    return result


@app.route("/api/analyses/<analysis_id>/complete", methods=["POST"])
@require_admin_token
def complete_analysis(analysis_id):
    data = request.get_json(silent=True) or {}
    texto = data.get("response")
    if not isinstance(texto, str) or not texto.strip():
        return jsonify({"error": "campo 'response' é obrigatório"}), 400
    registro = analyses_repo.get_any(analysis_id)
    if not registro:
        return jsonify({"error": "análise não encontrada"}), 404
    try:
        result = consolidar_resultado(texto, registro["manifest"])
    except Exception as exc:
        analyses_repo.finish(analysis_id, error=type(exc).__name__,
                             manifest={"raw_response": texto})
        return jsonify({"error": f"Resposta inválida: {type(exc).__name__}"}), 400
    runtime = {"raw_response": texto, "usage": data.get("usage") or {},
               "finish_reason": data.get("finish_reason", "stop"),
               "executed_via": data.get("executed_via", "batch")}
    if data.get("model"):


        runtime["prepared_model"] = registro["manifest"].get("model")
        runtime["model"] = data["model"]
    analyses_repo.finish(analysis_id, result=result, manifest=runtime)
    return jsonify({"analysis_id": analysis_id, "result": result})


@app.route("/api/analyze", methods=["POST"])
def analyze():
    if "file" not in request.files:
        return jsonify({"error": "campo 'file' é obrigatório"}), 400
    file = request.files["file"]
    mode = request.form.get("mode", "text")
    if mode not in ("text", "multimodal"):
        return jsonify({"error": "mode deve ser text ou multimodal"}), 400
    provider = registry.current.fork()
    provider_id = registry.current_id
    if mode == "multimodal" and not provider.capabilities()["pdf_input"]:
        return jsonify({"error": "PDF multimodal não suportado pelo adaptador selecionado"}), 400
    tmp_path = None
    analysis_id = None
    session_key = g.session_key
    try:
        period = semester(request.form.get("semester"))
        tmp_path = _save_upload(file)
        document = read_document(tmp_path, ocr=bool(analyze_config.get("ocr_enabled", False)))
        plan_text = document["text"]
        pdf_data = Path(tmp_path).read_bytes()
        if mode == "multimodal" and Path(tmp_path).suffix.lower() != ".pdf":
            raise ValueError("Modo multimodal requer PDF")
        if not plan_text.strip():
            raise ValueError("Documento sem texto; selecione PDF multimodal ou habilite OCR")
        subject_override = (request.form.get("subject") or "").strip() or None
        available_fichas = fichas.list_fichas()
        if not available_fichas:
            raise ValueError("Nenhuma ficha cadastrada")
        if subject_override:
            if not fichas.get_ficha_text(subject_override):
                raise ValueError("Ficha informada não encontrada")
            match = {"subject": subject_override, "override": True}
        else:
            match = match_ficha_to_plan(
                fichas_repo, plan_text,
                max_min_distance=float(matcher_config.get("max_min_distance", 0.35)),
                min_hits=int(matcher_config.get("min_hits", 2)),
                query_max_chars=int(matcher_config.get("query_max_chars", 3000)),
                margin=float(matcher_config.get("margin", 0.02)),
                plan_filename=file.filename, plan_title=extract_plan_title(plan_text),
                title_max_extra=int(matcher_config.get("title_max_extra", 0)),
            )
        if not match:
            codigo = extract_plan_code(plan_text)
            detalhe = (f"O plano declara o código {codigo}, que não consta entre as "
                       f"{len(available_fichas)} fichas cadastradas. Cadastre a ficha dessa "
                       "disciplina ou informe a ficha manualmente."
                       if codigo else
                       "Nenhuma ficha cadastrada corresponde a este plano. Informe a ficha "
                       "manualmente ou cadastre a da disciplina.")
            return jsonify({"error": "Não foi possível identificar uma ficha compatível",
                            "detail": detalhe, "plan_code": codigo,
                            "available_fichas": [f["subject"] for f in available_fichas]}), 400
        subject = match["subject"]
        ficha_text = fichas.get_ficha_text(subject) or ""
        ficha_source = fichas.get_filename(subject) or subject
        curso = (request.form.get("course") or "").strip() or detect_curso_from_plan(database, plan_text)
        context = {"course": curso, "semester": period,
                   "campus": request.form.get("campus") or None,
                   "curriculum": request.form.get("curriculum") or None}
        requirements, unresolved = applicable_requirements(requirements_repo.list(), context)
        sections = _collect_sections(plan_text, "plano")


        ficha_sections = _collect_sections(ficha_text, "ficha")
        biblio_facts = bibliography_facts(
            ficha_sections.get("bibliografia", ""), plan_text, document["pages"])
        secao_facts = section_facts(ficha_sections, sections)


        pedido_ident = request.form.get("identification_facts")
        usar_ident = (pedido_ident.lower() in ("1", "true", "yes") if pedido_ident is not None
                      else bool(analyze_config.get("identification_facts", True)))
        ident_facts = identification_facts(
            ficha_text, sections.get("identificacao", ""),
            [{"title": o["title"], "text": (orientacoes_repo.get(o["public_id"]) or {}).get("full_text", "")}
             for o in orientacoes_repo.list(curso=curso or None)]) if usar_ident else None
        hits =orientacoes.retrieve_for_plan(sections, curso=curso,
                    n_per_section=int(analyze_config.get("orientacoes_per_section", 2)))
        sources = {
            "plano": source_from_text(plan_text, "plan", sha256=document["sha256"],
                visual_pages=[p["number"] for p in document["pages"]] if mode == "multimodal" else []),
            "ficha": source_from_text(ficha_text, "rule", filename=ficha_source),
        }
        orient_blocks, used_orientacoes = [], []
        for hit in hits:
            meta = hit["metadata"]
            source_id = f"orientacao:{meta['orientacao_id']}:{meta['chunk_id']}"
            sources[source_id] = source_from_text(hit["document"], "rule", title=meta["title"])
            orient_blocks.append(f"SOURCE_ID={source_id}; {meta['title']}\n{hit['document']}")
            item = {"tipo": meta["tipo"], "title": meta["title"]}
            if item not in used_orientacoes:
                used_orientacoes.append(item)
        for requirement in requirements:
            source_id = "requisito:" + requirement["id"]
            sources[source_id] = source_from_text(requirement["quote"], "rule", title=requirement["title"])
            orient_blocks.append(f"SOURCE_ID={source_id}; requisito obrigatório revisado\n" +
                                 json.dumps(requirement, ensure_ascii=False))
        warnings = list(document["warnings"]) + compute_extraction_signals(sections)
        if unresolved:
            warnings.append("Há requisitos cuja aplicabilidade depende de curso/campus/currículo/semestre não informado")
        if not requirements:
            warnings.append("Nenhum requisito revisado e versionado aplicável; normas recuperadas exigem conferência de escopo/vigência")
        enabled_raw = os.environ.get("DET_SIGNALS_ENABLED")
        enabled = None if enabled_raw is None else [s.strip() for s in enabled_raw.split(",") if s.strip() != "none"]
        signals = compute_section_signals(sections, enabled_checks=enabled, semester=period)
        extra_signals = [render_signals_block(signals) or ""]
        extra_signals.append(
            "MEDIÇÕES OBJETIVAS SOBRE OS DOCUMENTOS (verificadas em código, não são vereditos;\n"
            "confronte-as com a norma aplicável antes de concluir):\n"
            + "\n".join("- " + line for line in
                        (render_identification_facts(ident_facts) if ident_facts else []) +
                        render_facts(biblio_facts) + render_section_facts(secao_facts)))
        carga_conf = analyze_config.get("carga_horaria", {}) or {}
        if carga_conf.get("enabled", True):
            expected = parse_carga_horaria(ficha_text)
            extra_signals.append(check_carga_horaria(plan_text, expected_total=expected.get("total"),
                expected_weekly=expected.get("weekly"), expected_weeks=int(carga_conf.get("weeks", 15)),
                min_aae=int(carga_conf.get("min_aae", 0)), tolerance=int(carga_conf.get("tolerance", 2))) or "")
        if request.args.get("check_links", "").lower() in ("1", "true", "yes"):
            warnings.append(build_link_signal(plan_text) or "")
        prompt = build_analyze_prompt(plan_text, subject, ficha_text, ficha_source, orient_blocks,
            paired=bool(analyze_config.get("paired_sections", True)), extra_signals=extra_signals,
            plan_scan=scan_plan_sections(plan_text))


        if requirements:
            por_secao: dict[str, list[str]] = {}
            for requirement in requirements:
                for section in requirement["sections"]:
                    por_secao.setdefault(section, []).append(requirement["id"])
            prompt += ("\nREQUISITOS OBRIGATÓRIOS POR SEÇÃO — em requirement_ids cite TODOS os ids\n"
                       "da seção, inclusive os atendidos. Use o id puro (sem prefixo) em\n"
                       "requirement_ids; para citar o texto do requisito como evidência, use\n"
                       "source_id='requisito:<id>' em rule_evidence. São espaços de identificação\n"
                       "diferentes e não devem ser trocados.\n")
            for section, ids in sorted(por_secao.items()):
                prompt += f"- {section}: {', '.join(ids)}\n"
        prompt += "\nIDs: PLANO DE ENSINO=plano; FICHA DA DISCIPLINA=ficha.\n"
        prompt += "Contexto de aplicabilidade: " + json.dumps(context, ensure_ascii=False)
        prompt += "\nAvisos técnicos (não são desconformidades): " + json.dumps(warnings, ensure_ascii=False)
        prompt += "\n" + STRUCTURED_INSTRUCTIONS
        if len(prompt) > int(analyze_config.get("max_prompt_chars", 160000)):
            raise ValueError("Contexto excede o limite configurado; reduza fontes ou amplie max_prompt_chars. Nenhum trecho foi cortado")
        snapshot = agent_state.get()
        model = snapshot.get("current_model") or provider.default_model


        pedido = request.form.get("schema_enums")
        usar_enums = (pedido.lower() in ("1", "true", "yes") if pedido is not None
                      else bool(analyze_config.get("schema_enums", True)))
        schema = build_analysis_schema(sources, requirements) if usar_enums else ANALYSIS_SCHEMA


        system_prompt = ANALYSIS_SYSTEM_PROMPT
        if _USE_AGENT_SYSTEM_PROMPT and (snapshot.get("system_prompt") or "").strip():
            system_prompt = snapshot["system_prompt"].strip() + "\n" + STRUCTURED_INSTRUCTIONS
        manifest = {"subject": subject, "subject_match": match, "context": context,
                    "input_mode": mode, "document_sha256": document["sha256"],
                    "extraction": document, "sources": sources, "requirements": requirements,
                    "objective_checks": {"bibliografia": biblio_facts, "secoes": secao_facts,
                                         "identificacao": ident_facts},
                    "unresolved_requirements": unresolved, "warnings": warnings,
                    "prompt": prompt, "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
                    "system_prompt": system_prompt, "provider": provider_id, "model": model,


                    "requested_parameters": {k: snapshot.get(k) for k in ("temperature", "top_p", "max_tokens")},
                    "adapter_options": provider.options, "code": code_fingerprint(), "config": config_efetiva(config),
                    "embedding_model": embeddings.model_name, "embedding_strategy": "token_windows_v1"}


        RÓTULOS = {"course": "curso", "campus": "campus",
                   "curriculum": "currículo", "semester": "semestre"}
        faltando = set()
        for requirement in unresolved:
            for field in ("course", "campus", "curriculum"):
                if requirement.get(field) and not context.get(field):
                    faltando.add(field)
            if (requirement.get("valid_from") or requirement.get("valid_to")) \
                    and not context.get("semester"):
                faltando.add("semester")
        motivo_escopo = (
            f"Informe {', '.join(sorted(RÓTULOS[f] for f in faltando))} para resolver a "
            f"aplicabilidade de {len(unresolved)} requisito(s) cadastrado(s); sem isso a "
            "seção não pode ser avaliada." if faltando else
            f"{len(unresolved)} requisito(s) com aplicabilidade indefinida nesta seção.")
        _paginas = document["pages"] or []
        _sem_texto = sum(1 for p in _paginas if not p.get("text", "").strip())
        motivo_extracao = (
            f"Extração incompleta: {_sem_texto} de {len(_paginas)} páginas sem texto "
            "extraível, acima do limite tolerado; conferir as fontes."
            if _paginas else
            "Extração incompleta do documento (" + "; ".join(document["warnings"][:2]) + ").")


        usar_cache = (bool(analyze_config.get("response_cache", True))
                      and request.form.get("no_cache", "").lower() not in ("1", "true", "yes"))
        chave_cache = cache_key(provider=provider_id, model=model,
                                system_prompt=system_prompt, prompt=prompt,
                                schema=schema, mode=mode,
                                document_sha256=document["sha256"])
        manifest["motivo_extracao"] = motivo_extracao
        manifest["motivo_escopo"] = motivo_escopo
        manifest["cache_key"] = chave_cache
        manifest["cache_enabled"] = usar_cache
        manifest["schema"] = schema
        analysis_id = analyses_repo.start(session_key, file.filename or "documento", pdf_data, manifest)
        if request.form.get("prepare_only", "").lower() in ("1", "true", "yes"):


            return jsonify({"analysis_id": analysis_id, "subject": subject,
                            "prompt": prompt, "system_prompt": system_prompt,
                            "schema": schema, "model": model, "provider": provider_id,
                            "cache_key": chave_cache})
        info = {"type": "info", "analysis_id": analysis_id, "subject": subject,
                "subject_auto": not bool(subject_override), "subject_match": match,
                "curso": curso, "ficha_used": True, "ficha_source": ficha_source,
                "unresolved_requirements": len(unresolved),
                "missing_context": sorted(faltando),
                "orientacoes_used": used_orientacoes, "provider": provider_id, "model": model}
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception:
        logger.exception("Falha no preparo da análise")
        return jsonify({"error": "Falha ao preparar análise; consulte o log local"}), 500
    finally:
        if tmp_path:
            Path(tmp_path).unlink(missing_ok=True)

    def generate():
        started = time.perf_counter()
        completed = False
        raw = None
        try:
            yield _sse(info)
            raw, do_cache = None, False
            if usar_cache:
                guardado = response_cache.get(chave_cache)
                if guardado:


                    do_cache = True
                    raw = GenerationResult(
                        guardado["text"], guardado["usage"] or {},
                        guardado["finish_reason"] or "stop",
                        sent_parameters=guardado["sent_parameters"] or {})
                    logger.info("Análise %s servida do cache (%d usos)",
                                analysis_id, guardado["hits"])
            if raw is None:
                raw = provider.analyze(prompt, schema=schema,
                    pdf_data=pdf_data if mode == "multimodal" else None,
                    system_prompt=system_prompt, model=model,
                    temperature=float(snapshot.get("temperature", 0)), top_p=snapshot.get("top_p"),
                    max_tokens=max(int(snapshot.get("max_tokens", 4096)), 8192))
                if usar_cache:
                    response_cache.put(chave_cache, provider=provider_id, model=model, result=raw)
            result = consolidar_resultado(raw.text, manifest)
            runtime = {"raw_response": raw.text, "usage": raw.usage,
                       "finish_reason": raw.finish_reason,
                       "sent_parameters": raw.sent_parameters,
                       "cache_hit": do_cache, "cache_key": chave_cache,
                       "duration_ms": int((time.perf_counter() - started) * 1000)}
            analyses_repo.finish(analysis_id, result=result, manifest=runtime)
            completed = True
            yield _sse({"type": "result", "analysis_id": analysis_id, "result": result,
                        "usage": raw.usage, "manifest_sha256": manifest["prompt_sha256"]})
            yield _sse({"type": "token", "content": render_result(result)})
            yield _sse({"type": "done", "analysis_id": analysis_id})
        except Exception as exc:
            logger.exception("Falha na análise %s", analysis_id)
            analyses_repo.finish(analysis_id, error=type(exc).__name__,
                                 manifest={"raw_response": raw.text if raw else None})
            yield _sse({"type": "error", "analysis_id": analysis_id,
                        "message": "Análise não concluída: " + type(exc).__name__})
        finally:
            if not completed:
                analyses_repo.finish(analysis_id, error="Análise interrompida ou inválida")
            activity.log("analyze.end", actor=provider_id, status="ok" if completed else "error",
                         duration_ms=int((time.perf_counter() - started) * 1000),
                         payload={"analysis_id": analysis_id, "subject": subject, "model": model,
                                  "usage": raw.usage if raw else {}})
    return Response(stream_with_context(generate()), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.route("/api/system_prompt", methods=["GET"])
def get_system_prompt():
    snapshot = agent_state.get()
    return jsonify(
        {
            "system_prompt": snapshot["system_prompt"],
            "temperature": snapshot["temperature"],
            "top_p": snapshot.get("top_p"),
            "max_tokens": snapshot.get("max_tokens"),
        }
    )


@app.route("/api/system_prompt", methods=["POST"])
@require_admin_token
def set_system_prompt():
    data = request.get_json(silent=True) or {}
    updates: dict = {}
    if "system_prompt" in data:
        updates["system_prompt"] = data["system_prompt"]
    if "temperature" in data:
        try:
            updates["temperature"] = float(data["temperature"])
        except (TypeError, ValueError):
            return jsonify({"error": "temperature deve ser numérico"}), 400
    if "top_p" in data:
        try:
            tp = float(data["top_p"])
        except (TypeError, ValueError):
            return jsonify({"error": "top_p deve ser numérico"}), 400
        if not 0.0 < tp <= 1.0:
            return jsonify({"error": "top_p deve estar em (0, 1]"}), 400
        updates["top_p"] = tp
    if "max_tokens" in data:
        try:
            mt = int(data["max_tokens"])
        except (TypeError, ValueError):
            return jsonify({"error": "max_tokens deve ser inteiro"}), 400
        if mt < 1:
            return jsonify({"error": "max_tokens deve ser >= 1"}), 400
        updates["max_tokens"] = mt
    snapshot = agent_state.update(**updates)
    return jsonify(
        {
            "success": True,
            "system_prompt": snapshot["system_prompt"],
            "temperature": snapshot["temperature"],
            "top_p": snapshot.get("top_p"),
            "max_tokens": snapshot.get("max_tokens"),
        }
    )


@app.route("/api/clear", methods=["POST"])
def clear_history():
    analyses_repo.clear_chat(g.session_key)
    return jsonify({"success": True})


@app.route("/api/health", methods=["GET"])
def health():
    snapshot = agent_state.get()
    return jsonify(
        {
            "status": "ok",
            "provider": registry.current_id,
            "model": snapshot.get("current_model"),
            "fichas_count": len(fichas.list_fichas()),
            "orientacoes_count": len(orientacoes.list()),
        }
    )


@app.route("/api/admin/overview", methods=["GET"])
@require_admin_token
def admin_overview():
    fichas_list = fichas.list_fichas()
    orientacoes_list = orientacoes.list()

    providers_info = registry.list_info()

    try:
        fichas_sections = fichas_repo.chunks_by_section()
    except Exception:
        logger.exception("Falha ao agregar chunks_by_section de fichas")
        fichas_sections = []
    try:
        orient_sections = orientacoes_repo.chunks_by_section()
    except Exception:
        logger.exception("Falha ao agregar chunks_by_section de orientações")
        orient_sections = []

    try:
        recent = activity.list_events(limit=10)
        summary_60 = activity.summary(since_minutes=60)
        summary_24h = activity.summary(since_minutes=1440)
        histogram = activity.counts_by_type(since_minutes=1440)
    except Exception:
        logger.exception("Falha ao coletar activity_log do overview")
        recent = []
        summary_60 = {}
        summary_24h = {}
        histogram = []

    snapshot = agent_state.get()
    return jsonify(
        {
            "counts": {
                "fichas": len(fichas_list),
                "fichas_chunks": sum(f.get("chunks", 0) for f in fichas_list),
                "orientacoes": len(orientacoes_list),
                "orientacoes_chunks": sum(
                    o.get("chunks", 0) for o in orientacoes_list
                ),
            },
            "provider": {
                "current": registry.current_id,
                "model": snapshot.get("current_model"),
                "temperature": snapshot.get("temperature"),
                "items": providers_info,
            },
            "chunks_by_section": {
                "fichas": fichas_sections,
                "orientacoes": orient_sections,
            },
            "activity": {
                "last_60min": summary_60,
                "last_24h": summary_24h,
                "histogram_24h": histogram,
                "recent": recent,
            },
        }
    )


@app.route("/api/admin/activity", methods=["GET"])
@require_admin_token
def admin_activity():
    limit = int(request.args.get("limit", 100) or 100)
    offset = int(request.args.get("offset", 0) or 0)
    event_type = request.args.get("event_type") or None
    status = request.args.get("status") or None
    since_minutes = request.args.get("since_minutes")
    since_val = int(since_minutes) if since_minutes else None

    events = activity.list_events(
        limit=limit,
        offset=offset,
        event_type=event_type,
        status=status,
        since_minutes=since_val,
    )
    return jsonify({"events": events, "count": len(events)})


@app.route("/api/admin/fichas/<path:subject>/chunks", methods=["GET"])
@require_admin_token
def admin_ficha_chunks(subject):
    row = fichas_repo.get_by_subject(subject)
    if not row:
        return jsonify({"error": "ficha não encontrada"}), 404
    chunks = fichas_repo.list_chunks(subject)
    return jsonify(
        {
            "ficha": {
                "subject": row["subject"],
                "filename": row["filename"],
                "chunks_count": row["chunks_count"],
                "updated_at": row["updated_at"].isoformat()
                if row.get("updated_at")
                else None,
            },
            "chunks": chunks,
        }
    )


@app.route("/api/admin/orientacoes/<orientacao_id>/chunks", methods=["GET"])
@require_admin_token
def admin_orientacao_chunks(orientacao_id):
    row = orientacoes_repo.get(orientacao_id)
    if not row:
        return jsonify({"error": "orientação não encontrada"}), 404
    chunks = orientacoes_repo.list_chunks(orientacao_id)
    return jsonify(
        {
            "orientacao": {
                "public_id": row["public_id"],
                "title": row["title"],
                "tipo": row["tipo"],
                "curso": row.get("curso"),
                "filename": row["filename"],
                "chunks_count": row["chunks_count"],
            },
            "chunks": chunks,
        }
    )


@app.route("/api/admin/search", methods=["POST"])
@require_admin_token
def admin_search():
    data = request.get_json(silent=True) or {}
    query = (data.get("query") or "").strip()
    source = (data.get("source") or "").strip()
    n_results = int(data.get("n_results") or 5)

    if not query:
        return jsonify({"error": "campo 'query' é obrigatório"}), 400
    if source not in ("fichas", "orientacoes"):
        return jsonify({"error": "source inválido"}), 400

    start = time.perf_counter()
    try:
        if source == "fichas":
            hits = fichas_repo.search(
                query=query,
                subject=data.get("subject") or None,
                section=data.get("section") or None,
                n_results=n_results,
            )
        else:
            hits = orientacoes_repo.retrieve(
                query=query,
                curso=data.get("curso") or None,
                n_results=n_results,
            )
    except Exception as e:
        duration_ms = int((time.perf_counter() - start) * 1000)
        logger.exception("Falha em /api/admin/search")
        activity.log(
            "admin.search",
            status="error",
            duration_ms=duration_ms,
            payload={"source": source, "query": query, "error": str(e)},
        )
        return jsonify({"error": str(e)}), 500

    duration_ms = int((time.perf_counter() - start) * 1000)

    def _preview(text: str, length: int = 500) -> str:
        if not text:
            return ""
        return text if len(text) <= length else text[:length] + "…"

    results = []
    for h in hits:
        h_copy = dict(h)
        if "distance" in h_copy and h_copy["distance"] is not None:
            h_copy["distance"] = float(h_copy["distance"])
        if "content" in h_copy:
            h_copy["content_preview"] = _preview(h_copy["content"])
        results.append(h_copy)

    activity.log(
        "admin.search",
        duration_ms=duration_ms,
        payload={
            "source": source,
            "query": query[:200],
            "n_results": n_results,
            "hits": len(results),
        },
    )

    return jsonify(
        {
            "source": source,
            "query": query,
            "duration_ms": duration_ms,
            "results": results,
        }
    )


@app.errorhandler(413)
def too_large(_err):
    mb = int(server_config.get("max_upload_mb", 25))
    return (
        jsonify({"error": f"upload excede o limite de {mb} MB"}),
        413,
    )


if __name__ == "__main__":
    logger.info("Provedores registrados:")
    for info in registry.list_info():
        flag = "✓" if info["configured"] else "·"
        local = " (local)" if info["is_local"] else ""
        logger.info("  [%s] %s%s -> %s", flag, info["id"], local, info["default_model"])
    logger.info("Provedor ativo: %s", registry.current_id)
    logger.info(
        "Fichas: %d | Orientações: %d",
        len(fichas.list_fichas()),
        len(orientacoes.list()),
    )
    debug_flag = (
        os.environ.get("FLASK_DEBUG", "").lower() in ("1", "true", "yes")
        or bool(server_config.get("debug", False))
    )
    host = os.environ.get("FLASK_HOST") or server_config.get("host", "127.0.0.1")
    port = int(os.environ.get("FLASK_PORT") or server_config.get("port", 5000))
    logger.info("Swagger UI: http://%s:%d/apidocs", host, port)
    logger.info(
        "Admin token: %s",
        "configurado" if _ADMIN_TOKEN else "vazio (endpoints admin abertos)",
    )
    logger.info("Iniciando em http://%s:%d (debug=%s)", host, port, debug_flag)
    app.run(host=host, port=port, debug=debug_flag, threaded=True)
