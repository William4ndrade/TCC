import importlib.util
import io
import json
import os
from pathlib import Path
from uuid import uuid4

import pytest

from tests.test_reliability import result_fixture


@pytest.fixture
def application(monkeypatch):
    if os.environ.get("RUN_DB_TESTS") != "1":
        pytest.skip("Defina RUN_DB_TESTS=1 para PostgreSQL isolado")
    import psycopg
    from psycopg import sql
    from psycopg.conninfo import conninfo_to_dict, make_conninfo
    from db.connection import _build_dsn, Database
    from providers.base import BaseProvider, GenerationResult
    from providers.registry import ProviderRegistry
    import db
    import embeddings
    import providers

    config = json.loads(Path("config.json").read_text())
    base = conninfo_to_dict(_build_dsn(config.get("database", {})))
    name = "tcc_test_" + uuid4().hex
    with psycopg.connect(make_conninfo(**{**base, "dbname": "postgres"}), autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    database = Database(make_conninfo(**{**base, "dbname": name}))

    class FakeEmbeddings:
        model_name = "test-embedding"
        def __init__(self, **kwargs): pass
        def warmup(self): pass
        def prepare_chunks(self, chunks): return chunks
        def embed_one(self, text): return [1.] + [0.] * 383
        def embed_batch(self, texts): return [self.embed_one(t) for t in texts]

    class FakeProvider(BaseProvider):
        id = "mock"
        name = "Mock"
        reply = None
        fail = False
        def is_configured(self): return True
        def connect(self): return True
        def list_models(self): return ["mock"]
        def chat(self, message, **kwargs): yield "Resposta local de teste"
        def analyze(self, prompt, **kwargs):
            from providers.base import ProviderError
            if self.fail:
                raise ProviderError("Falha simulada")
            raw = self.reply or result_fixture()
            for section in raw["sections"].values():
                for ev in section["plan_evidence"]:
                    ev["page"] = None
            return GenerationResult(json.dumps(raw), {"input_tokens": 42, "output_tokens": 10})

    provider = FakeProvider(default_model="mock")
    monkeypatch.setattr(db, "get_database", lambda config: database)
    monkeypatch.setattr(embeddings, "EmbeddingService", FakeEmbeddings)
    monkeypatch.setattr(providers, "build_registry_from_config", lambda config: ProviderRegistry({"mock": provider}, "mock"))
    try:
        spec = importlib.util.spec_from_file_location("tcc_test_app_" + uuid4().hex, Path("app.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.app.config["TESTING"] = True
        module._ADMIN_TOKEN = ""
        module.fichas_repo.upsert("Teste", "ficha.txt", "Deve ter atividade presencial")
        module.orientacoes_repo.add("Norma teste", "faculdade", "norma.txt", "Deve ter atividade presencial")
        yield module, provider
    finally:
        database.close()
        with psycopg.connect(make_conninfo(**{**base, "dbname": "postgres"}), autocommit=True) as admin:
            admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


def events(response):
    return [json.loads(line[5:].strip()) for line in response.get_data(as_text=True).splitlines() if line.startswith("data:")]


def analyze(client, session):
    return client.post("/api/analyze", headers={"X-Session-ID": session},
                       data={"subject": "Teste", "file": (io.BytesIO(b"Atividade presencial"), "plano.txt")}, buffered=True)


def test_analysis_persistence_review_and_session_isolation(application):
    module, provider = application
    client = module.app.test_client()
    session, other = str(uuid4()), str(uuid4())
    response = analyze(client, session)
    assert response.status_code == 200
    stream = events(response)
    assert [e["type"] for e in stream] == ["info", "result", "token", "done"]
    record = stream[1]
    assert record["result"]["status"] == "de_acordo"
    analysis_id = record["analysis_id"]
    path = f"/api/analyses/{analysis_id}"
    assert client.get(path, headers={"X-Session-ID": other}).status_code == 404
    get = client.get(path, headers={"X-Session-ID": session})
    assert get.json["manifest"]["usage"]["input_tokens"] == 42
    assert get.json["manifest"]["extraction"]["text"] == "Atividade presencial"
    assert get.json["status"] == "complete"
    review = {"section": "ementa", "label": "nao_conforme", "comment": "Conferido pelo revisor"}
    assert client.post(path + "/reviews", headers={"X-Session-ID": other}, json=review).status_code == 404
    assert client.post(path + "/reviews", headers={"X-Session-ID": session}, json=review).status_code == 201
    get = client.get(path, headers={"X-Session-ID": session})
    assert get.json["reviews"][0]["label"] == "nao_conforme"
    assert get.json["result"]["sections"]["ementa"]["label"] == "de_acordo"
    document = client.get(path + "/document", headers={"X-Session-ID": session})
    assert document.data == b"Atividade presencial"


def test_stream_failure_is_persisted_and_never_done(application):
    module, provider = application
    provider.fail = True
    client = module.app.test_client()
    session = str(uuid4())
    stream = events(analyze(client, session))
    assert [e["type"] for e in stream] == ["info", "error"]
    record = client.get(f"/api/analyses/{stream[0]['analysis_id']}", headers={"X-Session-ID": session}).json
    assert record["status"] == "failed"
    assert record["result"] is None


def test_chat_history_is_scoped_and_clear_preserves_audit(application):
    module, _ = application
    client = module.app.test_client()
    session, other = str(uuid4()), str(uuid4())
    stream = events(analyze(client, session))
    response = client.post("/api/chat", headers={"X-Session-ID": session}, json={"message": "Explique a análise"}, buffered=True)
    assert events(response)[-1]["type"] == "done"
    import hashlib
    key = hashlib.sha256(session.encode()).hexdigest()
    other_key = hashlib.sha256(other.encode()).hexdigest()
    assert module.analyses_repo.history(key)
    assert not module.analyses_repo.history(other_key)
    client.post("/api/clear", headers={"X-Session-ID": session})
    assert not module.analyses_repo.history(key)
    assert module.analyses_repo.latest(key) is None
    assert client.get(f"/api/analyses/{stream[0]['analysis_id']}", headers={"X-Session-ID": session}).status_code == 200


def test_unknown_requirement_scope_forces_review(application):
    module, _ = application
    module.requirements_repo.add({"title": "Norma específica", "quote": "Deve ter atividade presencial",
        "sections": ["ementa"], "course": "BSI", "valid_from": "2026/1", "version": "1"})
    stream = events(analyze(module.app.test_client(), str(uuid4())))
    assert stream[1]["result"]["sections"]["ementa"]["label"] == "nao_verificavel"


def test_requirement_registration_rejects_fabricated_quote(application):
    module, _ = application
    source = module.orientacoes_repo.list()[0]
    client = module.app.test_client()
    spec = {"source_id": source["public_id"], "title": "Atividade", "version": "v1",
            "sections": ["ementa"], "quote": "Deve ter atividade presencial", "reviewed": True,
            "valid_from": "2026/1", "course": "BSI"}
    response = client.post("/api/requirements", json=spec)
    assert response.status_code == 201
    assert response.json["source_sha256"]
    spec["quote"] = "Uma obrigação inventada pelo usuário"
    assert client.post("/api/requirements", json=spec).status_code == 400
