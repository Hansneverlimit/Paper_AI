# Agent 设计（落地到本项目）

本文把 [agent_explain.md](agent_explain.md) 中的能力拆成可落地的多个 Agent/模块，并标注与当前代码/接口/数据库的对接点。

> 约定：这里的 “Agent” 不是多进程/多模型魔法，而是后端里职责明确的 **可组合服务类（或函数模块）**，由一个 Orchestrator 统一调度。

---

## 0. 当前项目现状（对照）

现有后端 [main.py](main.py) 已具备：

- 文档解析：PDF 文本抽取（`extract_pdf_text`）并按“行/段落 + 页码”存入 `files.paragraphs`
- AI 能力：摘要（`ai_summary`）、关键词（`ai_keywords`）、问答（`ai_doc_qa`，要求返回 `[来源：段落X]`）
- 工作台三模式：`mode=basic|innovate|review` **仅做了权限控制**，问答本体仍是同一条逻辑
- 数据库：SQLite `uploads.db`，表 `files / qa_history / tags / file_tags / users`

与 [agent_explain.md](agent_explain.md) 的差距主要在：

- 缺少“文本分块（按章节语义）”和“结构化抽取（背景/问题/假设/方法/实验/结论/局限）”
- 缺少“向量 RAG 入库 + 检索”
- 缺少“创新挖掘 / 智能审稿”专用分析模块（目前只是权限门禁）

---

## 1. 总体架构：Orchestrator + 6 个 Agent

### 1.1 核心组件

1) **IntentRouterAgent（意图识别）**
- 输入：`mode`（前端 tab 选择）+ 可选的用户自然语言目标（例如“帮我找创新点”）
- 输出：标准化意图 `Intent`：`BASIC_READING | INNOVATION_MINING | PEER_REVIEW`
- 说明：本项目里 `mode` 已是强信号，IntentRouter 可以先做“映射 + 校验”，后续再扩展为“根据用户文本二次确认”。

2) **TaskPlannerAgent（任务规划）**
- 输入：`Intent` + 文档元信息（长度、是否已预处理、用户会员等级）
- 输出：`Plan`（步骤 DAG/线性步骤列表），例如：
  - 公共：`Parse -> Clean -> Chunk -> ExtractStructure -> BuildIndex`
  - 再按意图追加：`BasicSummary/Glossary/QA` 或 `InnovationReport` 或 `ReviewReport`
- 说明：第一版可用“规则模板”实现（无需大模型），确保稳定可控。

3) **PreprocessAgent（公共预处理工具链调度）**
- 职责：对上传论文做标准化预处理，并将结果写入数据库/索引。
- 子步骤建议：
  - `DocumentParser`：PDF/Word/OCR（OCR 可选）
  - `TextCleaner`：去页眉页脚、引用噪声、过长空行等
  - `Chunker`：章节语义分块（第一版可用“基于标题/长度阈值”的 chunk；第二版再做语义切分）
  - `StructureExtractor`：抽取论文骨架字段（背景/问题/假设/方法/实验/结论/局限）
  - `Indexer`：向量化 + 入库（RAG）

4) **BasicReadingAgent（基础阅读）**
- 输出内容：摘要、要点、术语解释、全文问答。
- 与现有对接：摘要/关键词可复用 `ai_summary/ai_keywords`；问答可从“段落编号”升级为“RAG 检索到的 chunk + 引用”。

5) **InnovationMiningAgent（科研创新挖掘）**
- 输出内容：研究缺陷/局限、可改进点、后续选题方向、可验证实验建议。
- 输入依赖：强依赖 `StructureExtractor` 的结构化骨架 +（可选）RAG 检索。

6) **PeerReviewAgent（智能审稿）**
- 输出内容：按审稿维度的 checklist、问题清单、严重程度、修改建议、（可选）评分与置信度。
- 输入依赖：结构化骨架 + chunk 证据引用。

7) **ResultComposerAgent（结果整合与可视化输出）**
- 职责：把多个子模块输出统一成前端易用的 JSON（并支持 Markdown/Word 导出）。
- 与现有对接：目前项目已有 `/export/markdown`；可扩展为“按 mode 导出不同报告”。

> 实现建议：Agent 以 Python 类表示，每个 Agent 暴露 `run(context) -> result`，Orchestrator 按 Plan 顺序调度。

---

## 2. 在现有接口中的落点（最小侵入）

### 2.1 建议保留并增强的接口

- `/upload`：继续负责“文件落盘 + 初步解析”，但建议把“摘要/关键词/入库”挪到 PreprocessAgent，避免路由里堆逻辑。
- `/qa`：升级为“根据 mode 选择不同 QA 策略”：
  - basic：RAG QA / 证据引用
  - innovate：允许问“创新点/改进”类问题（由 InnovationMiningAgent 提供上下文）
  - review：允许问“审稿意见/漏洞”类问题（由 PeerReviewAgent 提供上下文）

### 2.2 建议新增（但不强制）的接口

- `POST /analyze`：一次性生成某种 mode 的完整报告（适合“创新挖掘/审稿”这种非对话输出）
- `GET /jobs/{job_id}`：预处理/报告生成是长任务时，返回进度与结果

### 2.3 与前端对齐

前端 [workplace.html](workplace.html) 已有 `mode` 切换；建议：

- 仍复用现有 tab；在用户切换到 innovate/review 时，工作台可展示“生成报告”按钮（对应 `/analyze`）
- Chat 仍用 `/qa`，但回答更强调“引用证据 chunk / 页码”

---

## 3. 数据结构与存储设计（SQLite 版）

为了支持 chunk/结构化/RAG，建议在 `uploads.db` 新增 3 张表：

1) `doc_chunks`
- `id` PK
- `file_id` FK -> files.id
- `chunk_index` int
- `text` text
- `page_start` int nullable
- `page_end` int nullable

2) `doc_structure`
- `file_id` PK
- `structure_json` text（存结构化骨架 JSON）
- `updated_at`

3) `doc_embeddings`（可选）
- `chunk_id` PK
- `embedding` blob/text（视你使用的向量方案）

> 第一版可以不做 embeddings：直接用 BM25/关键字检索在 `doc_chunks.text` 里召回，先把 “Chunker + StructureExtractor + 引用证据” 跑通。

---

## 4. 每个 Agent 的输入输出（建议 schema）

### 4.1 通用上下文 Context

- `user`: `{ user_id, username, plan, role }`
- `doc`: `{ file_id, filename, raw_text, paragraphs[], chunks[], structure{} }`
- `intent`: `BASIC_READING | INNOVATION_MINING | PEER_REVIEW`
- `constraints`: `{ max_tokens, citation_required=true, language='zh-CN' }`

### 4.2 结构化抽取结构（structure_json）示例

- `background`
- `research_question`
- `hypothesis`
- `method`
- `experiment`
- `results`
- `limitations`
- `contributions`

### 4.3 InnovationMining 输出示例

- `gaps[]`: `{ claim, evidence_chunk_ids[], severity }`
- `improvements[]`: `{ idea, rationale, expected_benefit, risks }`
- `future_topics[]`: `{ topic, novelty, feasibility, first_experiment }`

### 4.4 PeerReview 输出示例

- `issues[]`: `{ category, description, evidence_chunk_ids[], severity, suggestion }`
- `summary`: 总体结论
- `score`（可选）

---

## 5. 分阶段落地路线（推荐）

### Phase A（1~2 天，可快速出效果）

- 引入 `Chunker`（基于长度阈值 + 标题正则）
- 引入 `StructureExtractor`（用大模型把 chunk 汇总成结构化骨架）
- `/qa` 从“全段落拼接”改为：
  - 先召回 Top-K chunks（先用关键字/TF-IDF）
  - 再让模型只基于 chunks 回答，并输出证据引用

### Phase B（2~4 天，性能/准确提升）

- 加 embeddings + 向量检索（本地：FAISS；或轻量：Chroma）
- 对 chunk 绑定页码范围，前端点击证据直接跳页

### Phase C（功能完整）

- 上线 `/analyze` 生成“创新报告/审稿报告”并可导出
- 结果 Composer 统一输出 schema，前端展示结构化卡片

---

## 6. 与会员/权限的关系（保持现有逻辑）

- IntentRouter/Orchestrator 里统一做权限检查：
  - `innovate` 需要 `plan in ('researcher','reviewer')`
  - `review` 需要 `plan == 'reviewer'`
- 建议：预处理（Parse/Chunk/Structure）对所有人开放，但高阶报告生成与高阶问答在权限控制后放开。

---

## 7. 代码组织建议（目录结构）

建议新增一个 `agents/` 包（不影响前端）：

- `agents/orchestrator.py`（调度、权限、plan 执行）
- `agents/intent.py`（IntentRouterAgent）
- `agents/planner.py`（TaskPlannerAgent）
- `agents/preprocess/`（parser/cleaner/chunker/structure/indexer）
- `agents/modes/basic.py`（BasicReadingAgent）
- `agents/modes/innovate.py`（InnovationMiningAgent）
- `agents/modes/review.py`（PeerReviewAgent）
- `agents/composer.py`（ResultComposerAgent）
- `agents/store.py`（SQLite 读写封装，避免散落在路由里）

路由层 [main.py](main.py) 保持“薄”：只做参数校验、鉴权、调用 Orchestrator。

---

如果你希望我进一步“把这个设计落成代码骨架”，我可以在不大改现有功能的前提下：

1) 新建 `agents/` 目录与 Orchestrator 框架
2) 把 `/upload`、`/qa` 的核心逻辑搬到 Agent
3) 先用关键字召回的轻量 RAG 跑通 basic/innovate/review 的差异化输出
