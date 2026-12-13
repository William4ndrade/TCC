from __future__ import annotations

import secrets
from typing import Any, List, Optional

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from embeddings import EmbeddingService
from utils.chunker import structural_chunk

from .connection import Database


def _as_vector(embedding: List[float]) -> list:
    return embedding


def _short_id() -> str:
    return secrets.token_hex(6)


def _strip_nulls(text: str) -> str:
    return text.replace("\x00", "") if text else text


class FichasRepository:

    def __init__(self, db: Database, embeddings: EmbeddingService):
        self.db = db
        self.embeddings = embeddings


    def upsert(
        self,
        subject: str,
        filename: str,
        full_text: str,
        chunk_size: int = 1000,
        overlap: int = 150,
    ) -> dict:
        full_text = _strip_nulls(full_text)
        chunks = structural_chunk(
            full_text,
            doc_type="ficha",
            chunk_size=chunk_size,
            overlap=overlap,
        )
        if not chunks:
            raise ValueError(f"Nenhum chunk gerado para ficha '{subject}'")

        chunks = self.embeddings.prepare_chunks(chunks)
        texts = [c["text"] for c in chunks]
        vectors = self.embeddings.embed_batch(texts)

        with self.db.cursor() as cur:

            cur.execute(
                """
                INSERT INTO fichas (subject, filename, full_text, chunks_count)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (subject) DO UPDATE SET
                    filename     = EXCLUDED.filename,
                    full_text    = EXCLUDED.full_text,
                    chunks_count = EXCLUDED.chunks_count,
                    updated_at   = NOW()
                RETURNING id
                """,
                (subject, filename, full_text, len(chunks)),
            )
            ficha_id = cur.fetchone()[0]


            cur.execute(
                "DELETE FROM ficha_chunks WHERE ficha_id = %s",
                (ficha_id,),
            )

            rows = [
                (
                    ficha_id,
                    c["section_canonical"],
                    c["section_label"],
                    c["section_order"],
                    c["chunk_index"],
                    c["text"],
                    _as_vector(vec),
                    Jsonb({"doc_type": c["doc_type"]}),
                )
                for c, vec in zip(chunks, vectors)
            ]
            cur.executemany(
                """
                INSERT INTO ficha_chunks (
                    ficha_id, section_canonical, section_label,
                    section_order, chunk_index, content, embedding, metadata
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                rows,
            )

        return {
            "id": ficha_id,
            "subject": subject,
            "filename": filename,
            "chunks_count": len(chunks),
        }


    def list(self) -> List[dict]:
        with self.db.cursor() as cur:
            cur.row_factory = dict_row
            cur.execute(
                """
                SELECT id, subject, filename, chunks_count, created_at, updated_at
                FROM fichas
                ORDER BY subject
                """
            )
            return [dict(r) for r in cur.fetchall()]

    def get_by_subject(self, subject: str) -> Optional[dict]:
        with self.db.cursor() as cur:
            cur.row_factory = dict_row
            cur.execute(
                """
                SELECT id, subject, filename, full_text, chunks_count,
                       created_at, updated_at
                FROM fichas
                WHERE subject = %s
                """,
                (subject,),
            )
            row = cur.fetchone()
            return dict(row) if row else None

    def get_full_text(self, subject: str) -> Optional[str]:
        with self.db.cursor() as cur:
            cur.execute(
                "SELECT full_text FROM fichas WHERE subject = %s",
                (subject,),
            )
            row = cur.fetchone()
            return row[0] if row else None


    def delete(self, subject: str) -> bool:
        with self.db.cursor() as cur:
            cur.execute(
                "DELETE FROM fichas WHERE subject = %s",
                (subject,),
            )
            return cur.rowcount > 0

    def list_chunks(self, subject: str) -> List[dict]:
        with self.db.cursor() as cur:
            cur.row_factory = dict_row
            cur.execute(
                """
                SELECT
                    fc.id,
                    fc.section_canonical,
                    fc.section_label,
                    fc.section_order,
                    fc.chunk_index,
                    fc.content,
                    LENGTH(fc.content) AS content_length,
                    fc.metadata
                FROM ficha_chunks fc
                JOIN fichas f ON f.id = fc.ficha_id
                WHERE f.subject = %s
                ORDER BY fc.section_order, fc.chunk_index
                """,
                (subject,),
            )
            return [dict(r) for r in cur.fetchall()]

    def chunks_by_section(self) -> List[dict]:
        with self.db.cursor() as cur:
            cur.row_factory = dict_row
            cur.execute(
                """
                SELECT section_canonical AS section,
                       COUNT(*) AS total
                FROM ficha_chunks
                GROUP BY section_canonical
                ORDER BY total DESC
                """
            )
            return [dict(r) for r in cur.fetchall()]


    def search(
        self,
        query: str,
        subject: Optional[str] = None,
        section: Optional[str] = None,
        n_results: int = 5,
    ) -> List[dict]:
        qvec = _as_vector(self.embeddings.embed_one(query))

        filters: list[str] = []
        filter_params: list[Any] = []
        if subject:
            filters.append("f.subject = %s")
            filter_params.append(subject)
        if section:
            filters.append("fc.section_canonical = %s")
            filter_params.append(section)

        where = f"WHERE {' AND '.join(filters)}" if filters else ""

        sql = f"""
            SELECT
                fc.id,
                f.subject,
                fc.section_canonical,
                fc.section_label,
                fc.section_order,
                fc.chunk_index,
                fc.content,
                fc.embedding <=> %s::vector AS distance
            FROM ficha_chunks fc
            JOIN fichas f ON f.id = fc.ficha_id
            {where}
            ORDER BY fc.embedding <=> %s::vector
            LIMIT %s
        """


        params = [qvec, *filter_params, qvec, n_results]

        with self.db.cursor() as cur:
            cur.row_factory = dict_row
            cur.execute(sql, params)
            return [dict(r) for r in cur.fetchall()]


class OrientacoesRepository:

    VALID_TIPOS = ("faculdade", "curso")

    def __init__(self, db: Database, embeddings: EmbeddingService):
        self.db = db
        self.embeddings = embeddings


    def add(
        self,
        title: str,
        tipo: str,
        filename: str,
        full_text: str,
        curso: Optional[str] = None,
        description: Optional[str] = None,
        chunk_size: int = 1000,
        overlap: int = 150,
    ) -> dict:
        if tipo not in self.VALID_TIPOS:
            raise ValueError(f"tipo inválido: {tipo!r} (use 'faculdade' ou 'curso')")
        if tipo == "curso" and not curso:
            raise ValueError("curso é obrigatório quando tipo='curso'")

        full_text = _strip_nulls(full_text)
        chunks = structural_chunk(
            full_text,
            doc_type="orientacao",
            chunk_size=chunk_size,
            overlap=overlap,
        )
        if not chunks:
            raise ValueError(f"Nenhum chunk gerado para orientação '{title}'")

        chunks = self.embeddings.prepare_chunks(chunks)
        texts = [c["text"] for c in chunks]
        vectors = self.embeddings.embed_batch(texts)

        public_id = _short_id()

        with self.db.cursor() as cur:
            cur.execute(
                """
                INSERT INTO orientacoes (
                    public_id, title, tipo, curso, filename,
                    description, full_text, chunks_count
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (
                    public_id,
                    title,
                    tipo,
                    curso,
                    filename,
                    description,
                    full_text,
                    len(chunks),
                ),
            )
            orientacao_id = cur.fetchone()[0]

            rows = [
                (
                    orientacao_id,
                    c["section_canonical"],
                    c["section_label"],
                    c["section_order"],
                    c["chunk_index"],
                    c["text"],
                    _as_vector(vec),
                    Jsonb(
                        {
                            "doc_type": c["doc_type"],
                            "tipo": tipo,
                            "curso": curso,
                        }
                    ),
                )
                for c, vec in zip(chunks, vectors)
            ]
            cur.executemany(
                """
                INSERT INTO orientacao_chunks (
                    orientacao_id, section_canonical, section_label,
                    section_order, chunk_index, content, embedding, metadata
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                rows,
            )

        return {
            "id": orientacao_id,
            "public_id": public_id,
            "title": title,
            "tipo": tipo,
            "curso": curso,
            "filename": filename,
            "description": description,
            "chunks_count": len(chunks),
        }


    def list(
        self,
        tipo: Optional[str] = None,
        curso: Optional[str] = None,
    ) -> List[dict]:
        sql = """
            SELECT id, public_id, title, tipo, curso, filename,
                   description, chunks_count, created_at
            FROM orientacoes
        """
        clauses = []
        params: list[Any] = []
        if tipo:
            clauses.append("tipo = %s")
            params.append(tipo)
        if curso:
            clauses.append("(tipo = 'faculdade' OR curso = %s)")
            params.append(curso)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY tipo, title"

        with self.db.cursor() as cur:
            cur.row_factory = dict_row
            cur.execute(sql, params)
            return [dict(r) for r in cur.fetchall()]

    def get(self, public_id: str) -> Optional[dict]:
        with self.db.cursor() as cur:
            cur.row_factory = dict_row
            cur.execute(
                """
                SELECT id, public_id, title, tipo, curso, filename,
                       description, full_text, chunks_count, created_at
                FROM orientacoes
                WHERE public_id = %s
                """,
                (public_id,),
            )
            row = cur.fetchone()
            return dict(row) if row else None


    def delete(self, public_id: str) -> bool:
        with self.db.cursor() as cur:
            cur.execute(
                "DELETE FROM orientacoes WHERE public_id = %s",
                (public_id,),
            )
            return cur.rowcount > 0

    def list_chunks(self, public_id: str) -> List[dict]:
        with self.db.cursor() as cur:
            cur.row_factory = dict_row
            cur.execute(
                """
                SELECT
                    oc.id,
                    oc.section_canonical,
                    oc.section_label,
                    oc.section_order,
                    oc.chunk_index,
                    oc.content,
                    LENGTH(oc.content) AS content_length,
                    oc.metadata
                FROM orientacao_chunks oc
                JOIN orientacoes o ON o.id = oc.orientacao_id
                WHERE o.public_id = %s
                ORDER BY oc.section_order, oc.chunk_index
                """,
                (public_id,),
            )
            return [dict(r) for r in cur.fetchall()]

    def chunks_by_section(self) -> List[dict]:
        with self.db.cursor() as cur:
            cur.row_factory = dict_row
            cur.execute(
                """
                SELECT section_canonical AS section,
                       COUNT(*) AS total
                FROM orientacao_chunks
                GROUP BY section_canonical
                ORDER BY total DESC
                """
            )
            return [dict(r) for r in cur.fetchall()]


    def retrieve(
        self,
        query: str,
        curso: Optional[str] = None,
        n_results: int = 8,
    ) -> List[dict]:
        qvec = self.embeddings.embed_one(query)


        where = "(o.tipo='faculdade' OR (o.tipo='curso' AND o.curso=%s))"
        sql = f"""
            WITH candidates AS (
                SELECT oc.id, o.public_id, o.title, o.tipo, o.curso, o.filename,
                       oc.section_canonical, oc.section_label, oc.content,
                       oc.embedding <=> %s::vector AS distance,
                       to_tsvector('portuguese', oc.content) AS terms
                FROM orientacao_chunks oc JOIN orientacoes o ON o.id=oc.orientacao_id
                WHERE {where}
            ), dense AS (
                SELECT id, row_number() OVER (ORDER BY distance, id) AS rank
                FROM candidates ORDER BY distance, id LIMIT 40
            ), lexical AS (
                SELECT id, row_number() OVER (ORDER BY ts_rank_cd(terms, query) DESC, id) AS rank
                FROM candidates, plainto_tsquery('portuguese', %s) query
                WHERE terms @@ query ORDER BY ts_rank_cd(terms, query) DESC, id LIMIT 40
            ), fused AS (
                SELECT id, sum(score) AS score FROM (
                    SELECT id, 1.0/(60+rank) AS score FROM dense
                    UNION ALL SELECT id, 1.0/(60+rank) AS score FROM lexical
                ) ranks GROUP BY id
            )
            SELECT candidates.*, fused.score FROM candidates JOIN fused USING(id)
            ORDER BY fused.score DESC, candidates.id LIMIT %s
        """
        params = [_as_vector(qvec), curso, query, n_results]

        with self.db.cursor() as cur:
            cur.row_factory = dict_row
            cur.execute(sql, params)
            return [dict(r) for r in cur.fetchall()]


__all__ = [
    "FichasRepository",
    "OrientacoesRepository",
]
