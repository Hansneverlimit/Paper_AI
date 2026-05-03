from typing import List

from agents.intent import Intent


class TaskPlannerAgent:
    def build_plan(self, intent: Intent) -> List[str]:
        base = ["Parse", "Clean", "Chunk", "ExtractStructure", "BuildIndex"]
        if intent == Intent.INNOVATION_MINING:
            return base + ["InnovationReport"]
        if intent == Intent.PEER_REVIEW:
            return base + ["ReviewReport"]
        return base + ["BasicSummary", "QA"]
