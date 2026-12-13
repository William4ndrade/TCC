CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS fichas (
    id              SERIAL PRIMARY KEY,
    subject         TEXT UNIQUE NOT NULL,
    filename        TEXT NOT NULL,
    full_text       TEXT NOT NULL,
    chunks_count    INTEGER NOT NULL DEFAULT 0,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS ficha_chunks (
    id                  SERIAL PRIMARY KEY,
    ficha_id            INTEGER NOT NULL REFERENCES fichas(id) ON DELETE CASCADE,
    section_canonical   TEXT NOT NULL,
    section_label       TEXT,
    section_order       INTEGER NOT NULL DEFAULT 0,
    chunk_index         INTEGER NOT NULL DEFAULT 0,
    content             TEXT NOT NULL,
    embedding           vector(384),
    metadata            JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ficha_chunks_ficha_id_idx
    ON ficha_chunks(ficha_id);

CREATE INDEX IF NOT EXISTS ficha_chunks_section_idx
    ON ficha_chunks(section_canonical);

CREATE INDEX IF NOT EXISTS ficha_chunks_ficha_section_idx
    ON ficha_chunks(ficha_id, section_canonical);

CREATE INDEX IF NOT EXISTS ficha_chunks_embedding_idx
    ON ficha_chunks USING hnsw (embedding vector_cosine_ops);

CREATE TABLE IF NOT EXISTS orientacoes (
    id              SERIAL PRIMARY KEY,
    public_id       TEXT UNIQUE NOT NULL,
    title           TEXT NOT NULL,
    tipo            TEXT NOT NULL CHECK (tipo IN ('faculdade', 'curso')),
    curso           TEXT,
    filename        TEXT NOT NULL,
    description     TEXT,
    full_text       TEXT NOT NULL,
    chunks_count    INTEGER NOT NULL DEFAULT 0,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT orientacoes_curso_required CHECK (
        tipo = 'faculdade' OR (tipo = 'curso' AND curso IS NOT NULL)
    )
);

CREATE TABLE IF NOT EXISTS orientacao_chunks (
    id                  SERIAL PRIMARY KEY,
    orientacao_id       INTEGER NOT NULL REFERENCES orientacoes(id) ON DELETE CASCADE,
    section_canonical   TEXT NOT NULL,
    section_label       TEXT,
    section_order       INTEGER NOT NULL DEFAULT 0,
    chunk_index         INTEGER NOT NULL DEFAULT 0,
    content             TEXT NOT NULL,
    embedding           vector(384),
    metadata            JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS orientacao_chunks_orientacao_id_idx
    ON orientacao_chunks(orientacao_id);

CREATE INDEX IF NOT EXISTS orientacao_chunks_embedding_idx
    ON orientacao_chunks USING hnsw (embedding vector_cosine_ops);

CREATE INDEX IF NOT EXISTS orientacoes_tipo_curso_idx
    ON orientacoes(tipo, curso);

CREATE TABLE IF NOT EXISTS activity_log (
    id              BIGSERIAL PRIMARY KEY,
    ts              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    event_type      TEXT NOT NULL,
    actor           TEXT,
    status          TEXT NOT NULL DEFAULT 'ok',
    duration_ms     INTEGER,
    payload         JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE INDEX IF NOT EXISTS activity_log_ts_idx
    ON activity_log (ts DESC);

CREATE INDEX IF NOT EXISTS activity_log_event_type_idx
    ON activity_log (event_type);

CREATE INDEX IF NOT EXISTS activity_log_status_idx
    ON activity_log (status);

CREATE TABLE IF NOT EXISTS app_state (
    key         TEXT PRIMARY KEY,
    value       JSONB NOT NULL,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS analyses (
    id TEXT PRIMARY KEY,
    session_key TEXT NOT NULL,
    filename TEXT NOT NULL,
    document BYTEA NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('running', 'complete', 'failed')),
    manifest JSONB NOT NULL DEFAULT '{}'::jsonb,
    result JSONB,
    error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS analyses_session_idx ON analyses(session_key, created_at DESC);

CREATE TABLE IF NOT EXISTS analysis_reviews (
    id BIGSERIAL PRIMARY KEY,
    analysis_id TEXT NOT NULL REFERENCES analyses(id) ON DELETE CASCADE,
    section TEXT NOT NULL,
    label TEXT NOT NULL,
    comment TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS requirements (
    id TEXT PRIMARY KEY,
    spec JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS chat_sessions (
    session_key TEXT PRIMARY KEY,
    history JSONB NOT NULL DEFAULT '[]'::jsonb,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
ALTER TABLE chat_sessions ADD COLUMN IF NOT EXISTS cleared_at TIMESTAMPTZ;

CREATE TABLE IF NOT EXISTS llm_cache (
    cache_key   TEXT PRIMARY KEY,
    provider    TEXT NOT NULL,
    model       TEXT NOT NULL,
    response    TEXT NOT NULL,
    usage       JSONB NOT NULL DEFAULT '{}'::jsonb,
    finish_reason TEXT,
    sent_parameters JSONB NOT NULL DEFAULT '{}'::jsonb,
    hits        INTEGER NOT NULL DEFAULT 0,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_hit_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS verificacoes (
    id TEXT PRIMARY KEY,
    codigo TEXT NOT NULL,
    spec JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS verificacoes_codigo_idx ON verificacoes(codigo, created_at DESC);

CREATE TABLE IF NOT EXISTS fatos_planos (
    plano_sha256 TEXT NOT NULL,
    semestre TEXT NOT NULL,

    conjunto TEXT NOT NULL DEFAULT '',
    curso TEXT,
    codigo_disciplina TEXT,
    docente TEXT,
    arquivo TEXT,
    fatos JSONB NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (plano_sha256, semestre, conjunto)
);
CREATE INDEX IF NOT EXISTS fatos_planos_docente_idx ON fatos_planos(semestre, conjunto, docente);
