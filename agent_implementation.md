# Agent 架构：已实现内容说明

> 本文对应 [agent_design.md](agent_design.md) 的落地结果，说明目前项目里「已经实现了哪些 Agent / 模块」、各自实现了什么，以及具体如何实现（代码落点与调用链）。

## 1. 已实现的 Agent 列表

已实现并接入运行的组件如下（按调度层 → 公共链路 → 模式能力排序）：

- **Orchestrator（统一调度器）**：`agents/orchestrator.py::Orchestrator`
- **IntentRouterAgent（意图识别）**：`agents/intent.py::IntentRouterAgent`
- **TaskPlannerAgent（任务规划）**：`agents/planner.py::TaskPlannerAgent`
- **PreprocessAgent（公共预处理）**：`agents/preprocess/__init__.py::PreprocessAgent`
  - `DocumentParser`：`agents/preprocess/parser.py::DocumentParser`
  - `TextCleaner`：`agents/preprocess/cleaner.py::TextCleaner`
  - `Chunker`：`agents/preprocess/chunker.py::Chunker`
  - `StructureExtractor`：`agents/preprocess/structure.py::StructureExtractor`
  - `Indexer`：`agents/preprocess/indexer.py::Indexer`
- **BasicReadingAgent（基础阅读）**：`agents/modes/basic.py::BasicReadingAgent`
- **InnovationMiningAgent（创新挖掘）**：`agents/modes/innovate.py::InnovationMiningAgent`
- **PeerReviewAgent（审稿）**：`agents/modes/review.py::PeerReviewAgent`
- **ResultComposerAgent（结果整合）**：`agents/composer.py::ResultComposerAgent`

此外还实现了一个 **Store（SQLite 读写封装）** 作为基础设施（避免 SQL 散落到路由/Agent 中）：

- `agents/store.py::Store`

以及 2 个服务模块（不算 Agent，但被多个 Agent 复用）：

- AI 调用与结构化/报告生成：`services/ai.py`
- 文档解析（PDF/Word/OCR）：`services/document.py`

---

## 2. 各 Agent 已实现功能

### 2.1 Orchestrator（统一调度器）

**实现功能**
- 统一持有 `Store` 与各 Agent 实例，提供后端路由可直接调用的方法。
- 权限检查：对 `innovate/review` 进行会员 plan 限制。
- 轻量 RAG（无向量）：对 `doc_chunks` 做 Top-K 召回，再交给对应模式 Agent 做回答。
- 报告生成：对 innovate/review 模式调用对应 Agent 生成报告并统一输出结构。

**如何实现**
- `enforce_permissions(mode, plan)`：按 plan 做门禁（researcher/reviewer）。
- `_retrieve_top_chunks(chunks, question, top_k=5)`：
  - 用正则把问题切成 token（英文单词 + 单个中文字符），
  - 对每个 chunk 计算「包含 token 的个数」作为分数，
  - 排序后取 Top-K。
- `answer_question(file_id, question, mode)`：
  - 从 `Store.get_chunks(file_id)` 取 chunks
  - 召回 Top-K
  - 调用 `BasicReadingAgent / InnovationMiningAgent / PeerReviewAgent` 的 `answer()`。
- `generate_report(file_id, file_name, mode)`：
  - 从 `Store.get_structure(file_id)` 获取结构化信息
  - 从 `Store.get_chunks(file_id)` 获取 chunk 证据
  - 调用对应 Agent 的 `report()`，再交给 `ResultComposerAgent` 整合。

代码落点：`agents/orchestrator.py`

---

### 2.2 IntentRouterAgent（意图识别）

**实现功能**
- 将前端传入的 `mode` 映射为标准化 Intent（basic / innovate / review）。

**如何实现**
- 使用 `Enum` 定义 `Intent`，`run(mode)` 进行简单映射：
  - `innovate -> INNOVATION_MINING`
  - `review -> PEER_REVIEW`
  - 其他 -> `BASIC_READING`

代码落点：`agents/intent.py`

---

### 2.3 TaskPlannerAgent（任务规划）

**实现功能**
- 产出一个“规则模板”式 plan（步骤列表），用于对齐设计文档中的流程（Parse/Clean/Chunk/ExtractStructure/BuildIndex + 按意图追加）。

**如何实现**
- `build_plan(intent)` 返回字符串列表。
- 当前版本主要用于“规划可视化/对齐设计”，实际执行链路由 `PreprocessAgent` + 路由层直接调用完成。

代码落点：`agents/planner.py`

---

### 2.4 PreprocessAgent（公共预处理链路）

**实现功能**
- 上传后执行“解析 → 清洗 → 分块 → 结构化抽取 → 入库（chunks）”。

**如何实现**
- `run(file_id, file_path, file_ext)`：
  1) `DocumentParser.parse(...)`：按后缀解析文本与段落
  2) `TextCleaner.clean_paragraphs(...)`：正则压缩空白
  3) `Chunker.chunk(...)`：标题切分 + 长度阈值切分
  4) `StructureExtractor.extract(full_text)`：调用大模型抽取 JSON 骨架
  5) `Indexer.index(file_id, chunks)`：写入 SQLite 的 `doc_chunks`

代码落点：`agents/preprocess/__init__.py`

#### 2.4.1 DocumentParser

**实现功能**
- PDF：提取全文 + 段落（按行）+ 页码
- Word / 图片：提取全文 + 段落（无页码）

**如何实现**
- PDF：复用 `services/document.py::extract_pdf_text`
- Word：`services/document.py::extract_word_text` + `split_paragraphs`
- 图片 OCR：`services/document.py::extract_img_text` + `split_paragraphs`

代码落点：`agents/preprocess/parser.py`、`services/document.py`

#### 2.4.2 TextCleaner

**实现功能**
- 清洗段落：去掉多余空白，过滤空段。

**如何实现**
- `re.sub(r"\s+", " ", para)` + `strip()`。

代码落点：`agents/preprocess/cleaner.py`

#### 2.4.3 Chunker

**实现功能**
- 章节/标题触发切块 + 最大字符数触发切块（Phase A 的轻量实现）。

**如何实现**
- `heading_pattern`：匹配 `摘要/引言/绪论/结论/参考文献/数字编号` 等开头。
- 遍历段落：
  - 遇到标题且 buffer 非空：提交一个 chunk
  - buffer 累积字符数超过 `max_chars`：提交一个 chunk
- 同步记录 `page_start/page_end`（PDF 才有）。

代码落点：`agents/preprocess/chunker.py`

#### 2.4.4 StructureExtractor

**实现功能**
- 从全文抽取结构化骨架：
  - background, research_question, hypothesis, method, experiment, results, limitations, contributions

**如何实现**
- 调用 `services/ai.py::ai_extract_structure`：
  - 让大模型只输出 JSON
  - 用正则提取 `{...}` 并 `json.loads` 解析

代码落点：`agents/preprocess/structure.py`、`services/ai.py`

#### 2.4.5 Indexer

**实现功能**
- 将 chunk 写入 SQLite（Phase A：仅 chunks 入库；embeddings 表预留但未启用）。

**如何实现**
- 调用 `Store.save_chunks(file_id, chunks)`：先删除旧 chunks，再插入新 chunks。

代码落点：`agents/preprocess/indexer.py`、`agents/store.py`

---

### 2.5 BasicReadingAgent（基础阅读）

**实现功能**
- 生成摘要/关键词（上传后展示）。
- 基于 Top-K chunks 的问答（回答末尾引用 `[来源：ChunkX]`）。

**如何实现**
- `summarize(text)`：调用 `services/ai.py::ai_summary / ai_keywords`。
- `answer(question, chunks)`：调用 `services/ai.py::ai_doc_qa_from_chunks`。

代码落点：`agents/modes/basic.py`、`services/ai.py`

---

### 2.6 InnovationMiningAgent（创新挖掘）

**实现功能**
- 对话问答：风格偏“创新点/改进点”。
- 报告生成：创新挖掘报告（文本形式，引用 chunk 编号）。

**如何实现**
- `answer(...)`：复用 `ai_doc_qa_from_chunks`，仅替换 system_prompt。
- `report(structure, chunks)`：调用 `services/ai.py::ai_generate_report("innovate", ...)`。

代码落点：`agents/modes/innovate.py`、`services/ai.py`

---

### 2.7 PeerReviewAgent（审稿）

**实现功能**
- 对话问答：风格偏“指出漏洞 + 修改建议”。
- 报告生成：审稿报告（文本形式，引用 chunk 编号）。

**如何实现**
- `answer(...)`：复用 `ai_doc_qa_from_chunks`，仅替换 system_prompt。
- `report(structure, chunks)`：调用 `services/ai.py::ai_generate_report("review", ...)`。

代码落点：`agents/modes/review.py`、`services/ai.py`

---

### 2.8 ResultComposerAgent（结果整合）

**实现功能**
- 将模式报告统一包装成前端可直接展示的 JSON。

**如何实现**
- `compose_report(file_name, mode, report)`：返回 `{状态, 文档名, 模式, 报告}`。

代码落点：`agents/composer.py`

---

## 3. 系统是如何跑起来的（路由/数据库/前端接入）

### 3.1 数据库表（已实现）

在 `main.py::init_db()` 中已创建：

- `doc_chunks(file_id, chunk_index, text, page_start, page_end)`：chunk 证据库
- `doc_structure(file_id, structure_json, updated_at)`：结构化骨架
- `doc_embeddings(chunk_id, embedding)`：预留表（当前未写入/未检索）

索引：`idx_chunks_file_id`。

### 3.2 后端接口调用链（已接入）

- `POST /upload`：
  1) 先插入/更新 files 占位记录，拿到 `file_id`
  2) `orchestrator.preprocess(file_id, file_path, file_ext)`：写 `doc_chunks`
  3) `orchestrator.summarize(full_text)`：生成 summary/keywords
  4) `orchestrator.save_structure(file_id, structure)`：写 `doc_structure`
  5) 回写 `files.content/paragraphs/summary/keywords`

- `POST /qa`：
  1) `orchestrator.enforce_permissions(mode, plan)`
  2) `orchestrator.answer_question(file_id, question, mode)`：召回 Top-K chunks + 模式化回答
  3) 写入 `qa_history.source`（存 chunk_index）

- `POST /analyze`（新增）：
  1) `orchestrator.enforce_permissions(mode, plan)`
  2) `orchestrator.generate_report(file_id, file_name, mode)`：生成 innovate/review 报告

代码落点：`main.py`

### 3.3 前端接入（已实现）

在 `workplace.html`：

- 当模式为 `innovate/review` 时显示“生成报告”按钮。
- 点击后调用 `POST /analyze`，将返回的 `报告` 渲染到“分析报告”卡片中。

---

## 4. 当前实现的边界（方便你下一步迭代）

- 召回：当前是 token 命中计数的 Top-K（非 BM25/向量）。
- 引用：问答要求 `[来源：ChunkX]`，后端会把 X 映射到本次 Top-K 列表中的第 X 个 chunk。
- embeddings：`doc_embeddings` 仅建表，未生成向量与检索（Phase B 可继续做）。
- 历史问答：`qa_history.source` 已从“段落号”转为“chunk_index”，历史记录页码跳转目前不再可靠（后续可把 chunk_id/page_start 写进 qa_history 做增强）。
