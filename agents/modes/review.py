from typing import Dict, List, Tuple

from services.ai import ai_doc_qa_from_chunks, ai_generate_report


class PeerReviewAgent:
    def answer(self, question: str, chunks: List[Dict[str, object]]) -> Tuple[str, int]:
        system_prompt = "你是学术审稿助手，指出问题与建议。"
        return ai_doc_qa_from_chunks(chunks, question, system_prompt)

    def report(self, structure: Dict[str, str], chunks: List[Dict[str, object]]) -> Dict[str, str]:
        return ai_generate_report("review", structure, chunks)
