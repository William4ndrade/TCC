from __future__ import annotations

import hashlib
import json


def cache_key(*, provider: str, model: str, system_prompt: str, prompt: str,
              schema: dict, document_sha256: str = "", mode: str = "text") -> str:
    material = json.dumps({
        "provider": provider, "model": model, "mode": mode,
        "system_prompt": system_prompt, "prompt": prompt,
        "schema": schema, "document_sha256": document_sha256,
    }, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


class ResponseCache:
    def __init__(self, db):
        self.db = db

    def get(self, key: str) -> dict | None:
        with self.db.cursor() as cur:
            cur.execute(
                """UPDATE llm_cache SET hits = hits + 1, last_hit_at = NOW()
                   WHERE cache_key = %s
                   RETURNING response, usage, finish_reason, sent_parameters, model, hits""",
                (key,))
            row = cur.fetchone()
            cur.connection.commit()
        if not row:
            return None
        return {"text": row[0], "usage": row[1], "finish_reason": row[2],
                "sent_parameters": row[3], "model": row[4], "hits": row[5]}

    def put(self, key: str, *, provider: str, model: str, result) -> None:
        with self.db.cursor() as cur:
            cur.execute(
                """INSERT INTO llm_cache (cache_key, provider, model, response, usage,
                                          finish_reason, sent_parameters)
                   VALUES (%s, %s, %s, %s, %s, %s, %s)
                   ON CONFLICT (cache_key) DO NOTHING""",
                (key, provider, model, result.text, json.dumps(result.usage or {}),
                 result.finish_reason, json.dumps(result.sent_parameters or {})))
            cur.connection.commit()
