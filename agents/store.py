import json
import sqlite3
from typing import Dict, List, Optional


class Store:
    def __init__(self, db_path: str):
        self.db_path = db_path

    def _get_db(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def save_chunks(self, file_id: int, chunks: List[Dict[str, object]]):
        conn = self._get_db()
        c = conn.cursor()
        c.execute("DELETE FROM doc_chunks WHERE file_id = ?", (file_id,))
        for chunk in chunks:
            c.execute(
                """
                INSERT INTO doc_chunks (file_id, chunk_index, text, page_start, page_end)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    file_id,
                    chunk.get("chunk_index"),
                    chunk.get("text"),
                    chunk.get("page_start"),
                    chunk.get("page_end"),
                ),
            )
        conn.commit()
        conn.close()

    def save_structure(self, file_id: int, structure: Dict[str, str]):
        conn = self._get_db()
        c = conn.cursor()
        c.execute(
            """
            INSERT INTO doc_structure (file_id, structure_json, updated_at)
            VALUES (?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(file_id) DO UPDATE SET
                structure_json = excluded.structure_json,
                updated_at = CURRENT_TIMESTAMP
            """,
            (file_id, json.dumps(structure, ensure_ascii=False)),
        )
        conn.commit()
        conn.close()

    def get_chunks(self, file_id: int) -> List[Dict[str, object]]:
        conn = self._get_db()
        c = conn.cursor()
        c.execute(
            """
            SELECT id, chunk_index, text, page_start, page_end
            FROM doc_chunks
            WHERE file_id = ?
            ORDER BY chunk_index ASC
            """,
            (file_id,),
        )
        rows = c.fetchall()
        conn.close()
        return [dict(row) for row in rows]

    def get_structure(self, file_id: int) -> Dict[str, str]:
        conn = self._get_db()
        c = conn.cursor()
        c.execute(
            "SELECT structure_json FROM doc_structure WHERE file_id = ?",
            (file_id,),
        )
        row = c.fetchone()
        conn.close()
        if not row:
            return {}
        try:
            return json.loads(row["structure_json"])
        except Exception:
            return {}

    def get_file_by_name(self, filename: str) -> Optional[Dict[str, object]]:
        conn = self._get_db()
        c = conn.cursor()
        c.execute(
            "SELECT id, filename, content, paragraphs FROM files WHERE filename = ?",
            (filename,),
        )
        row = c.fetchone()
        conn.close()
        return dict(row) if row else None
