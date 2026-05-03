from typing import Dict, List

from agents.store import Store


class Indexer:
    def __init__(self, store: Store):
        self.store = store

    def index(self, file_id: int, chunks: List[Dict[str, object]]):
        self.store.save_chunks(file_id, chunks)
