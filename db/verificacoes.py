from uuid import uuid4

from psycopg.types.json import Jsonb


class VerificacoesRepository:
    def __init__(self, db):
        self.db = db

    def add(self, spec: dict) -> dict:
        verificacao_id = str(uuid4())
        with self.db.cursor() as cur:
            cur.execute("INSERT INTO verificacoes(id, codigo, spec) VALUES (%s, %s, %s)",
                        (verificacao_id, spec["codigo"], Jsonb(spec)))
        return {"id": verificacao_id, **spec}

    def list(self) -> list[dict]:
        with self.db.cursor() as cur:
            cur.execute("""
                SELECT DISTINCT ON (codigo, spec->>'course', spec->>'valid_from', spec->>'valid_to')
                       id, spec FROM verificacoes
                ORDER BY codigo, spec->>'course', spec->>'valid_from', spec->>'valid_to',
                         created_at DESC, id
            """)
            return [{"id": row[0], **row[1]} for row in cur.fetchall()]


class FatosPlanosRepository:
    def __init__(self, db):
        self.db = db

    def put(self, *, plano_sha256, semestre, curso, codigo_disciplina, docente, arquivo, fatos,
            conjunto=""):
        with self.db.cursor() as cur:
            cur.execute("""
                INSERT INTO fatos_planos(plano_sha256, semestre, conjunto, curso, codigo_disciplina,
                                         docente, arquivo, fatos)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (plano_sha256, semestre, conjunto) DO UPDATE SET
                    curso = EXCLUDED.curso, codigo_disciplina = EXCLUDED.codigo_disciplina,
                    docente = EXCLUDED.docente, arquivo = EXCLUDED.arquivo,
                    fatos = EXCLUDED.fatos, updated_at = NOW()
            """, (plano_sha256, semestre, conjunto, curso, codigo_disciplina, docente, arquivo, Jsonb(fatos)))

    def get(self, plano_sha256: str, semestre: str, conjunto: str = "") -> dict | None:
        with self.db.cursor() as cur:
            cur.execute("SELECT fatos FROM fatos_planos WHERE plano_sha256 = %s AND semestre = %s "
                        "AND conjunto = %s", (plano_sha256, semestre, conjunto))
            row = cur.fetchone()
            return row[0] if row else None

    def do_docente(self, semestre: str, docente: str, conjunto: str = "") -> list[dict]:
        with self.db.cursor() as cur:
            cur.execute("""
                SELECT plano_sha256, codigo_disciplina, arquivo, fatos FROM fatos_planos
                WHERE semestre = %s AND conjunto = %s AND docente = %s ORDER BY arquivo
            """, (semestre, conjunto, docente))
            return [{"plano_sha256": r[0], "codigo_disciplina": r[1], "arquivo": r[2], "fatos": r[3]}
                    for r in cur.fetchall()]
