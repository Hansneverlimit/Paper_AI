import json
import os
import re
import requests
from typing import List, Dict, Tuple

DASHSCOPE_API_KEY = os.getenv("DASHSCOPE_API_KEY", "sk-83047e39de194c88b4ce217498f6fdea")
AI_MODEL = os.getenv("DASHSCOPE_MODEL", os.getenv("AI_MODEL", "qwen-turbo"))


def _call_dashscope(messages: List[Dict[str, str]], max_tokens: int = 500) -> str:
    url = "https://dashscope.aliyuncs.com/api/v1/services/aigc/text-generation/generation"
    headers = {
        "Authorization": f"Bearer {DASHSCOPE_API_KEY}",
        "Content-Type": "application/json",
    }
    data = {
        "model": AI_MODEL,
        "input": {"messages": messages},
        "parameters": {"max_tokens": max_tokens},
    }
    response = requests.post(url, headers=headers, json=data)
    result = response.json()
    return result["output"]["text"].strip()


def ai_summary(text: str) -> str:
    if not text or len(text) < 20:
        return "文本过短，无法总结"
    try:
        return _call_dashscope(
            [
                {"role": "system", "content": "你是学习助手，精简总结文本"},
                {"role": "user", "content": f"总结：{text}"},
            ],
            max_tokens=300,
        )
    except Exception as exc:
        return f"AI总结失败：{exc}"


def ai_keywords(text: str) -> str:
    if not text or len(text) < 20:
        return "文本过短，无法提取"
    try:
        return _call_dashscope(
            [
                {"role": "system", "content": "提取5-8个关键词，逗号分隔"},
                {"role": "user", "content": f"提取关键词：{text}"},
            ],
            max_tokens=120,
        )
    except Exception as exc:
        return f"关键词提取失败：{exc}"


def ai_doc_qa_from_chunks(chunks: List[Dict[str, str]], question: str, system_prompt: str) -> Tuple[str, int]:
    if not chunks:
        return "未找到相关内容", None
    if not question:
        return "请输入问题", None

    numbered_doc = "\n".join([f"[Chunk{i + 1}] {c['text']}" for i, c in enumerate(chunks)])
    prompt = (
        f"{system_prompt}\n"
        f"请仅根据以下内容回答，回答末尾用方括号标注来源，格式为 [来源：ChunkX]。"
        f"\n\n内容：\n{numbered_doc}\n\n问题：{question}"
    )
    try:
        full_answer = _call_dashscope(
            [
                {"role": "system", "content": "专业文档问答助手，严格按格式回答。"},
                {"role": "user", "content": prompt},
            ],
            max_tokens=500,
        )
        source_match = re.search(r"\[来源：Chunk\s*(\d+)\]", full_answer)
        source_num = None
        if source_match:
            source_num = int(source_match.group(1))
            clean_answer = re.sub(r"\s*\[来源：Chunk\s*\d+\]\s*$", "", full_answer).strip()
        else:
            clean_answer = full_answer
        return clean_answer, source_num
    except Exception as exc:
        return f"问答失败：{exc}", None


def ai_extract_structure(text: str) -> Dict[str, str]:
    if not text or len(text) < 20:
        return {}
    prompt = (
        "请从以下论文内容中抽取结构化要素，输出 JSON，包含字段："
        "background, research_question, hypothesis, method, experiment, results, limitations, contributions。"
        "如无明确内容可输出空字符串。仅输出 JSON。\n\n"
        f"论文内容：\n{text}"
    )
    try:
        raw = _call_dashscope(
            [
                {"role": "system", "content": "你是论文结构化信息抽取助手。"},
                {"role": "user", "content": prompt},
            ],
            max_tokens=600,
        )
        match = re.search(r"\{.*\}", raw, re.S)
        if match:
            return json.loads(match.group(0))
    except Exception:
        return {}
    return {}


def ai_generate_report(mode: str, structure: Dict[str, str], chunks: List[Dict[str, str]]) -> Dict[str, str]:
    structure_text = json.dumps(structure, ensure_ascii=False)
    chunk_text = "\n".join([f"[Chunk{i + 1}] {c['text']}" for i, c in enumerate(chunks[:12])])
    if mode == "innovate":
        instruction = (
            "基于结构化信息和证据内容，输出创新挖掘报告，包含："
            "gaps(缺陷/局限)，improvements(改进建议)，future_topics(后续选题)。"
            "要求条理清晰，必要时引用 Chunk 编号。"
        )
    else:
        instruction = (
            "基于结构化信息和证据内容，输出审稿报告，包含："
            "issues(问题清单，含严重程度和建议)，summary(总体结论)。"
            "必要时引用 Chunk 编号。"
        )

    prompt = f"{instruction}\n\n结构化信息：{structure_text}\n\n证据内容：\n{chunk_text}"
    try:
        report = _call_dashscope(
            [
                {"role": "system", "content": "你是学术审稿/创新分析助手。"},
                {"role": "user", "content": prompt},
            ],
            max_tokens=800,
        )
        return {"report": report}
    except Exception as exc:
        return {"report": f"报告生成失败：{exc}"}
