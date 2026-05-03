import re
from typing import List


class TextCleaner:
    def clean_paragraphs(self, paragraphs: List[str]) -> List[str]:
        cleaned = []
        for para in paragraphs:
            text = re.sub(r"\s+", " ", para).strip()
            if text:
                cleaned.append(text)
        return cleaned
