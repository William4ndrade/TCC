from __future__ import annotations

import os
from typing import List, Optional

from db import OrientacoesRepository
from utils.file_reader import read_document, read_file


class OrientacoesManager:
    def __init__(self, repo: OrientacoesRepository):
        self.repo = repo


    def add(
        self,
        title: str,
        filepath: str,
        tipo: str,
        curso: Optional[str] = None,
        description: str = "",
        allow_partial: bool = False,
        filename: Optional[str] = None,
    ) -> dict:
        title_clean = (title or "").strip()
        if not title_clean:
            raise ValueError("title não pode ser vazio")

        if allow_partial:
            document = read_document(filepath, ordenar=False)
            text = document["text"]
            if document["warnings"]:
                aviso = (f"{len(document['warnings'])} página(s) sem texto extraível "
                         "aceitas por decisão explícita no cadastro")
                description = f"{description} [{aviso}]" if description else f"[{aviso}]"
        else:
            text = read_file(filepath, ordenar=False)
        if not text.strip():
            raise ValueError("Arquivo vazio ou ilegível")


        filename = os.path.basename(filename or filepath)
        record = self.repo.add(
            title=title_clean,
            tipo=tipo,
            filename=filename,
            full_text=text,
            curso=curso,
            description=description or None,
        )
        return self._public(record)

    def delete(self, orientacao_id: str) -> bool:
        return self.repo.delete(orientacao_id)


    def get(self, orientacao_id: str) -> Optional[dict]:
        record = self.repo.get(orientacao_id)
        return self._public(record) if record else None

    def get_full_text(self, orientacao_id: str) -> Optional[str]:
        record = self.repo.get(orientacao_id)
        return record.get("full_text") if record else None

    def list(
        self,
        tipo: Optional[str] = None,
        curso: Optional[str] = None,
    ) -> List[dict]:
        rows = self.repo.list(tipo=tipo, curso=curso)
        return [self._public(r) for r in rows]


    def retrieve(
        self,
        query: str,
        curso: Optional[str] = None,
        n_results: int = 5,
    ) -> List[dict]:
        hits = self.repo.retrieve(query=query, curso=curso, n_results=n_results)
        return [
            {
                "document": h["content"],
                "metadata": {
                    "chunk_id": h["id"],
                    "orientacao_id": h["public_id"],
                    "title": h["title"],
                    "tipo": h["tipo"],
                    "curso": h.get("curso") or "",
                    "source": h.get("filename") or "",
                    "section_canonical": h.get("section_canonical") or "",
                    "section_label": h.get("section_label") or "",
                    "distance": float(h.get("distance") or 0.0),
                },
            }
            for h in hits
        ]

    def retrieve_for_plan(self, plan_sections, curso=None, n_per_section=2):
        queries = {
            "identificacao": "Plano de ensino identificação código curso semestre carga horária calendário",
            "ementa": "Ementa obrigatória conforme ficha da disciplina",
            "justificativa": "Justificativa disciplina plano de ensino",
            "objetivos": "Objetivos gerais específicos disciplina plano de ensino",
            "programa": "Programa conteúdo programático cronograma disciplina",
            "metodologia": "Metodologia ensino atendimento discente plataformas digitais acesso",
            "avaliacao": "Avaliação critérios pontos recuperação de aprendizagem segunda chamada",
            "bibliografia": "Bibliografia básica complementar referências livros links formatação",
        }
        hits = {}
        for section, query in queries.items():
            for hit in self.retrieve(query, curso=curso, n_results=n_per_section):
                key = (hit["metadata"]["orientacao_id"], hit["metadata"]["chunk_id"])
                hits.setdefault(key, hit)
        return list(hits.values())


    @staticmethod
    def _public(record: dict) -> dict:
        if not record:
            return record
        created = record.get("created_at")
        return {
            "id": record.get("public_id") or record.get("id"),
            "title": record.get("title", ""),
            "tipo": record.get("tipo", ""),
            "curso": record.get("curso") or "",
            "filename": record.get("filename", ""),
            "description": record.get("description") or "",
            "chunks": record.get("chunks_count", 0),
            "date": created.isoformat() if created else "",
            "has_full_text": bool(record.get("full_text")) if "full_text" in record else True,
        }
