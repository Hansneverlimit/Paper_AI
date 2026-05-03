from enum import Enum


class Intent(str, Enum):
    BASIC_READING = "basic"
    INNOVATION_MINING = "innovate"
    PEER_REVIEW = "review"


class IntentRouterAgent:
    def run(self, mode: str) -> Intent:
        mode = (mode or "basic").lower()
        if mode == "innovate":
            return Intent.INNOVATION_MINING
        if mode == "review":
            return Intent.PEER_REVIEW
        return Intent.BASIC_READING
