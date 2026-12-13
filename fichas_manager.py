from __future__ import annotations

import os
from typing import List, Optional

from db import FichasRepository
from utils.file_reader import read_file


class FichasError(Exception):
    pass


class FichasManager:
    def __init__(self, repo: FichasRepository):
        self.repo = repo


    def add_ficha(self, subject: str, filepath: str, filename: Optional[str] = None) -> dict:
        subject_key = (subject or "").strip()
        if not subject_key:
            raise FichasError("Nome da matéria não pode ser vazio.")

        filename = os.path.basename(filename or filepath)
        text = read_file(filepath)

        if not text.strip():
            raise FichasError("Arquivo vazio ou não pôde ser lido.")

        return self.repo.upsert(
            subject=subject_key,
            filename=filename,
            full_text=text,
        )

    def delete_ficha(self, subject: str) -> bool:
        return self.repo.delete((subject or "").strip())


    def get_ficha_text(self, subject: str) -> Optional[str]:
        return self.repo.get_full_text((subject or "").strip())

    def get_filename(self, subject: str) -> Optional[str]:
        row = self.repo.get_by_subject((subject or "").strip())
        return row["filename"] if row else None

    def list_fichas(self) -> List[dict]:
        rows = self.repo.list()
        out = []
        for r in rows:
            updated = r.get("updated_at") or r.get("created_at")
            out.append(
                {
                    "subject": r["subject"],
                    "filename": r["filename"],
                    "chunks": r["chunks_count"],
                    "date": updated.isoformat() if updated else "",
                }
            )
        return out
