from typing import List, Tuple

from services.document import extract_pdf_text, extract_word_text, extract_img_text, split_paragraphs


class DocumentParser:
    def parse(self, file_path: str, file_ext: str) -> Tuple[str, List[str], List[int]]:
        file_ext = file_ext.lower()
        if file_ext == "pdf":
            return extract_pdf_text(file_path)
        if file_ext in {"doc", "docx"}:
            text = extract_word_text(file_path)
            paragraphs = split_paragraphs(text)
            return text, paragraphs, []
        if file_ext in {"png", "jpg", "jpeg"}:
            text = extract_img_text(file_path)
            paragraphs = split_paragraphs(text)
            return text, paragraphs, []
        return "", [], []
