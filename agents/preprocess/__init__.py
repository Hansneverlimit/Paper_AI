from typing import Dict, List

from agents.preprocess.cleaner import TextCleaner
from agents.preprocess.chunker import Chunker
from agents.preprocess.indexer import Indexer
from agents.preprocess.parser import DocumentParser
from agents.preprocess.structure import StructureExtractor
from agents.store import Store


class PreprocessAgent:
    def __init__(self, store: Store):
        self.parser = DocumentParser()
        self.cleaner = TextCleaner()
        self.chunker = Chunker()
        self.structure_extractor = StructureExtractor()
        self.indexer = Indexer(store)

    def run(self, file_id: int, file_path: str, file_ext: str) -> Dict[str, object]:
        full_text, paragraphs, pages = self.parser.parse(file_path, file_ext)
        paragraphs = self.cleaner.clean_paragraphs(paragraphs)
        chunks = self.chunker.chunk(paragraphs, pages)
        structure = self.structure_extractor.extract(full_text)
        self.indexer.index(file_id, chunks)
        return {
            "full_text": full_text,
            "paragraphs": paragraphs,
            "pages": pages,
            "chunks": chunks,
            "structure": structure,
        }
