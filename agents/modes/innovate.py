from typing import Dict, List, Tuple

from services.ai import ai_doc_qa_from_chunks, ai_generate_report


class InnovationMiningAgent:
    def answer(self, question: str, chunks: List[Dict[str, object]]) -> Tuple[str, int]:
        system_prompt = "你是科研创新挖掘助手，突出创新点、改进点。"
        return ai_doc_qa_from_chunks(chunks, question, system_prompt)

    def report(self, structure: Dict[str, str], chunks: List[Dict[str, object]]) -> Dict[str, str]:
        return ai_generate_report("innovate", structure, chunks)
