from typing import Dict, List, Tuple

from services.ai import ai_summary, ai_keywords, ai_doc_qa_from_chunks


class BasicReadingAgent:
    def summarize(self, text: str) -> Dict[str, str]:
        return {
            "summary": ai_summary(text),
            "keywords": ai_keywords(text),
        }

    def answer(self, question: str, chunks: List[Dict[str, object]]) -> Tuple[str, int]:
        system_prompt = "你是基础阅读助手，回答尽量简洁。"
        return ai_doc_qa_from_chunks(chunks, question, system_prompt)
