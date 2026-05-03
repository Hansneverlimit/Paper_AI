from typing import Dict


class ResultComposerAgent:
    def compose_report(self, file_name: str, mode: str, report: Dict[str, str]) -> Dict[str, object]:
        return {
            "状态": "生成完成",
            "文档名": file_name,
            "模式": mode,
            "报告": report.get("report"),
        }
