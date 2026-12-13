from uuid import uuid4
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb


class AnalysesRepository:
    def __init__(self, db):
        self.db = db

    def start(self, session_key, filename, document, manifest):
        analysis_id = str(uuid4())
        with self.db.cursor() as cur:
            cur.execute("INSERT INTO analyses(id, session_key, filename, document, status, manifest) "
                        "VALUES (%s, %s, %s, %s, 'running', %s)",
                        (analysis_id, session_key, filename, document, Jsonb(manifest)))
        return analysis_id

    def finish(self, analysis_id, *, result=None, error=None, manifest=None):
        with self.db.cursor() as cur:
            cur.execute("UPDATE analyses SET status=%s, result=%s, error=%s, "
                        "manifest=manifest || %s, completed_at=NOW() WHERE id=%s",
                        ("failed" if error else "complete", Jsonb(result), error,
                         Jsonb(manifest or {}), analysis_id))

    def get(self, analysis_id, session_key, *, document=False):
        with self.db.cursor() as cur:
            cur.row_factory = dict_row
            fields = "*" if document else "id, filename, status, manifest, result, error, created_at, completed_at"
            cur.execute(f"SELECT {fields} FROM analyses WHERE id=%s AND session_key=%s",
                        (analysis_id, session_key))
            row = cur.fetchone()
            return dict(row) if row else None

    def get_any(self, analysis_id):
        with self.db.cursor() as cur:
            cur.execute("SELECT id, manifest, status FROM analyses WHERE id = %s",
                        (analysis_id,))
            row = cur.fetchone()
        return {"id": row[0], "manifest": row[1], "status": row[2]} if row else None

    def latest(self, session_key):
        with self.db.cursor() as cur:
            cur.row_factory = dict_row
            cur.execute("SELECT id, filename, manifest, result FROM analyses WHERE session_key=%s "
                        "AND status='complete' AND created_at > COALESCE((SELECT cleared_at FROM chat_sessions "
                        "WHERE session_key=%s), '-infinity'::timestamptz) ORDER BY created_at DESC LIMIT 1", (session_key, session_key))
            row = cur.fetchone()
            return dict(row) if row else None

    def review(self, analysis_id, session_key, section, label, comment):
        with self.db.cursor() as cur:
            cur.execute("INSERT INTO analysis_reviews(analysis_id, section, label, comment) "
                        "SELECT id, %s, %s, %s FROM analyses WHERE id=%s AND session_key=%s "
                        "AND status='complete' RETURNING id", (section, label, comment, analysis_id, session_key))
            row = cur.fetchone()
            if not row:
                raise ValueError("Análise concluída não encontrada nesta sessão")
            return row[0]

    def reviews(self, analysis_id):
        with self.db.cursor() as cur:
            cur.row_factory = dict_row
            cur.execute("SELECT section, label, comment, created_at FROM analysis_reviews "
                        "WHERE analysis_id=%s ORDER BY id", (analysis_id,))
            return [dict(r) for r in cur.fetchall()]

    def history(self, session_key):
        with self.db.cursor() as cur:
            cur.execute("SELECT history FROM chat_sessions WHERE session_key=%s", (session_key,))
            row = cur.fetchone()
            return row[0][-20:] if row else []

    def append_chat(self, session_key, user, assistant):

        with self.db.cursor() as cur:
            cur.execute("INSERT INTO chat_sessions(session_key, history) VALUES (%s, %s) "
                        "ON CONFLICT(session_key) DO UPDATE SET history=chat_sessions.history || EXCLUDED.history, "
                        "updated_at=NOW()", (session_key, Jsonb([
                            {"role": "user", "content": user}, {"role": "assistant", "content": assistant}])))

    def clear_chat(self, session_key):
        with self.db.cursor() as cur:
            cur.execute("INSERT INTO chat_sessions(session_key, history, cleared_at) VALUES (%s, '[]', NOW()) "
                        "ON CONFLICT(session_key) DO UPDATE SET history='[]', cleared_at=NOW()", (session_key,))


class RequirementsRepository:
    def __init__(self, db):
        self.db = db

    def list(self):
        with self.db.cursor() as cur:
            cur.execute("SELECT id, spec FROM requirements ORDER BY created_at, id")
            return [{"id": row[0], **row[1]} for row in cur.fetchall()]

    def add(self, spec):
        requirement_id = str(uuid4())
        with self.db.cursor() as cur:
            cur.execute("INSERT INTO requirements(id, spec) VALUES (%s, %s)", (requirement_id, Jsonb(spec)))
        return {"id": requirement_id, **spec}
