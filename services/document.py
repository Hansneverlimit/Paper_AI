import logging
from typing import List, Tuple

import PyPDF2
from docx import Document
from PIL import Image
import pytesseract


def split_paragraphs(text: str) -> List[str]:
    raw_paras = [p.strip() for p in text.split("\n") if p.strip()]
    return raw_paras[:500]


def extract_pdf_text(file_path: str) -> Tuple[str, List[str], List[int]]:
    paragraphs: List[str] = []
    pages: List[int] = []
    try:
        with open(file_path, "rb") as f:
            reader = PyPDF2.PdfReader(f)
            for page_num, page in enumerate(reader.pages, start=1):
                page_text = page.extract_text()
                if not page_text:
                    continue
                lines = [line.strip() for line in page_text.split("\n") if line.strip()]
                for line in lines:
                    paragraphs.append(line)
                    pages.append(page_num)
    except Exception as exc:
        logging.error(f"PDF解析失败: {exc}")
        return "", [], []
    full_text = "\n".join(paragraphs)
    return full_text, paragraphs, pages


def extract_word_text(file_path: str) -> str:
    text = ""
    try:
        doc = Document(file_path)
        for paragraph in doc.paragraphs:
            text += paragraph.text + "\n"
    except Exception as exc:
        return f"Word解析失败：{exc}"
    return text.strip()


def extract_img_text(file_path: str) -> str:
    try:
        img = Image.open(file_path)
        text = pytesseract.image_to_string(img, lang="chi_sim+eng")
        return text.strip()
    except Exception as exc:
        return f"图片OCR识别失败：{exc}"
