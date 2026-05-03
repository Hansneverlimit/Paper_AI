import json
import re
from typing import Dict, List, Tuple

from agents.composer import ResultComposerAgent
from agents.intent import IntentRouterAgent, Intent
from agents.modes.basic import BasicReadingAgent
from agents.modes.innovate import InnovationMiningAgent
from agents.modes.review import PeerReviewAgent
from agents.planner import TaskPlannerAgent
from agents.preprocess import PreprocessAgent
from agents.store import Store


class Orchestrator:
    def __init__(self, db_path: str):
        self.store = Store(db_path)
        self.intent_router = IntentRouterAgent()
        self.planner = TaskPlannerAgent()
        self.preprocess_agent = PreprocessAgent(self.store)
        self.basic_agent = BasicReadingAgent()
        self.innovate_agent = InnovationMiningAgent()
        self.review_agent = PeerReviewAgent()
        self.composer = ResultComposerAgent()

    def enforce_permissions(self, mode: str, plan: str):
        if mode == "innovate" and plan not in ("researcher", "reviewer"):
            raise PermissionError("创新挖掘模式需要科研会员或审稿会员")
        if mode == "review" and plan != "reviewer":
            raise PermissionError("审稿模式需要审稿会员")

    def preprocess(self, file_id: int, file_path: str, file_ext: str) -> Dict[str, object]:
        return self.preprocess_agent.run(file_id, file_path, file_ext)

    def save_structure(self, file_id: int, structure: Dict[str, str]):
        self.store.save_structure(file_id, structure)

    def summarize(self, text: str) -> Dict[str, str]:
        return self.basic_agent.summarize(text)

    def _retrieve_top_chunks(self, chunks: List[Dict[str, object]], question: str, top_k: int = 5) -> List[Dict[str, object]]:
        if not chunks:
            return []
        tokens = re.findall(r"\w+|[\u4e00-\u9fff]", question)
        token_set = {t.lower() for t in tokens if t.strip()}
        scored: List[Tuple[int, Dict[str, object]]] = []
        for chunk in chunks:
            text = str(chunk.get("text", ""))
            score = 0
            lowered = text.lower()
            for tok in token_set:
                if tok in lowered:
                    score += 1
            scored.append((score, chunk))
        scored.sort(key=lambda item: item[0], reverse=True)
        top = [c for score, c in scored[:top_k] if score > 0]
        return top if top else [c for _, c in scored[:top_k]]

    def answer_question(self, file_id: int, question: str, mode: str) -> Tuple[str, int, Dict[str, object]]:
        chunks = self.store.get_chunks(file_id)
        top_chunks = self._retrieve_top_chunks(chunks, question)
        if mode == "innovate":
            answer, source = self.innovate_agent.answer(question, top_chunks)
        elif mode == "review":
            answer, source = self.review_agent.answer(question, top_chunks)
        else:
            answer, source = self.basic_agent.answer(question, top_chunks)

        source_info = None
        if source and 0 < source <= len(top_chunks):
            source_info = top_chunks[source - 1]
        return answer, source, source_info

    def generate_report(self, file_id: int, file_name: str, mode: str) -> Dict[str, object]:
        chunks = self.store.get_chunks(file_id)
        structure = self.store.get_structure(file_id)
        if mode == "innovate":
            report = self.innovate_agent.report(structure, chunks)
        else:
            report = self.review_agent.report(structure, chunks)
        return self.composer.compose_report(file_name, mode, report)

    def get_intent_plan(self, mode: str) -> Dict[str, object]:
        intent = self.intent_router.run(mode)
        plan = self.planner.build_plan(intent)
        return {"intent": intent.value, "plan": plan}
