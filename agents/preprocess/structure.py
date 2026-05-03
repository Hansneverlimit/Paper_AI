from typing import Dict

from services.ai import ai_extract_structure


class StructureExtractor:
    def extract(self, text: str) -> Dict[str, str]:
        return ai_extract_structure(text)
