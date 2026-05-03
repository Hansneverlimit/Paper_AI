# Agent 流程图 & 架构示意图（Mermaid）

> 说明：以下均为 Mermaid 图，VS Code 安装 Mermaid 预览插件即可直接渲染。

---

## 1) 总体架构示意图（组件关系）

```mermaid
graph LR
  FE[workplace.html 前端] -->|/upload /qa /analyze| API[FastAPI 路由 main.py]

  API --> ORCH[统一调度器（Orchestrator）]

  subgraph AGENTS[Agents]
    ORCH --> INTENT[意图识别 Agent（IntentRouterAgent）]
    ORCH --> PLAN[任务规划 Agent（TaskPlannerAgent）]
    ORCH --> PRE[公共预处理 Agent（PreprocessAgent）]
    ORCH --> BASIC[基础阅读 Agent（BasicReadingAgent）]
    ORCH --> INNO[创新挖掘 Agent（InnovationMiningAgent）]
    ORCH --> REVIEW[智能审稿 Agent（PeerReviewAgent）]
    ORCH --> COMP[结果整合 Agent（ResultComposerAgent）]
  end

  PRE --> PARSER[DocumentParser]
  PRE --> CLEAN[TextCleaner]
  PRE --> CHUNK[Chunker]
  PRE --> STRUCT[StructureExtractor]
  PRE --> INDEX[Indexer]

  ORCH --> STORE[存储层（Store / SQLite）]
  STORE --> DB[(uploads.db)]

  BASIC --> AI[AI 服务（services/ai.py）]
  INNO --> AI
  REVIEW --> AI
  STRUCT --> AI

  PARSER --> DOC[services/document.py]
```

---

## 2) /upload 处理流程图（预处理 + 入库 + 摘要）

```mermaid
graph TD
  U[用户选择 PDF/文件] --> FEU[前端: POST /upload]
  FEU --> APIU[后端: /upload]

  APIU --> DB0[(files 占位写入/取 file_id)]
  APIU --> PRECALL["orchestrator.preprocess(file_id, file_path, ext)"]

  subgraph PREPROC[公共预处理 Agent（PreprocessAgent.run）]
    P1[文档解析器（DocumentParser.parse）] --> P2[文本清洗（TextCleaner.clean_paragraphs）]
    P2 --> P3[分块（Chunker.chunk）]
    P3 --> P4[结构化抽取（StructureExtractor.extract）]
    P3 --> P5[入库索引（Indexer.index -> Store.save_chunks）]
  end

  PRECALL --> PREPROC

  PREPROC --> DB1[(doc_chunks 写入)]
  PREPROC --> DB2[(doc_structure 写入)]

  APIU --> SUM[摘要/关键词（基础阅读 Agent：summarize）]
  SUM --> AI1[DashScope/Qwen: ai_summary + ai_keywords]
  AI1 --> DB3[(files.content/paragraphs/summary/keywords 回写)]

  DB3 --> R[返回: summary/keywords/段落列表]
  R --> FEUPD[前端更新 UI]
```

---

## 3) /qa 问答流程图（轻量 RAG：Top-K chunks 召回）

```mermaid
graph TD
  Q[用户输入问题] --> FEQ[前端: POST /qa {file_name, question, mode}]
  FEQ --> APIQ[后端: /qa]

  APIQ --> PERM[权限检查（Orchestrator.enforce_permissions）]
  PERM -->|通过| LOAD["Store.get_file_by_name -> file_id"]

  LOAD --> CHUNKS["Store.get_chunks(file_id)"]
  CHUNKS --> RET[召回（Orchestrator._retrieve_top_chunks Top-K）]

  RET --> MODE{mode}
  MODE -->|basic| BQA[基础阅读 Agent（answer）]
  MODE -->|innovate| IQA[创新挖掘 Agent（answer）]
  MODE -->|review| RQA[智能审稿 Agent（answer）]

  BQA --> AICALL[基于 chunks 的问答（ai_doc_qa_from_chunks）]
  IQA --> AICALL
  RQA --> AICALL

  AICALL --> AI[DashScope/Qwen]
  AI --> OUT[返回 answer + source（ChunkX）]

  OUT --> HIST[(qa_history 写入: source=chunk_index)]
  OUT --> FEOUT[前端显示回答/来源]
```

---

## 4) /analyze 报告生成流程图（创新/审稿）

```mermaid
graph TD
  BTN[前端点击 生成报告] --> FEA[POST /analyze {file_name, mode}]
  FEA --> APIA[后端: /analyze]

  APIA --> PERM[权限检查（Orchestrator.enforce_permissions）]
  PERM --> LOAD["Store.get_file_by_name -> file_id"]

  LOAD --> S["Store.get_structure(file_id)"]
  LOAD --> C["Store.get_chunks(file_id)"]

  APIA --> MODE{mode}
  MODE -->|innovate| IR[创新挖掘 Agent（report）]
  MODE -->|review| RR[智能审稿 Agent（report）]

  IR --> AIGEN[ai_generate_report]
  RR --> AIGEN
  AIGEN --> AI[DashScope/Qwen]

  AI --> COMP[结果整合 Agent（compose_report）]
  COMP --> FE[前端渲染 报告卡片]
```

---

## 5) 序列图（端到端：上传→问答→生成报告）

```mermaid
sequenceDiagram
  participant User as 用户
  participant FE as 前端（workplace）
  participant API as 后端（main.py）
  participant ORCH as 统一调度器（Orchestrator）
  participant PRE as 公共预处理 Agent（PreprocessAgent）
  participant STORE as 存储层（Store）
  participant AI as DashScope/Qwen
  participant DB as SQLite（upload.db）

  User->>FE: 选择文件
  FE->>API: POST /upload
  API->>DB: upsert files（占位）
  API->>ORCH: preprocess（file_id, path, ext）
  ORCH->>PRE: run(...)
  PRE->>STORE: save_chunks（file_id, chunks）
  STORE->>DB: 写 doc_chunks
  PRE->>AI: ai_extract_structure（full_text）
  AI-->>PRE: structure_json
  ORCH->>STORE: save_structure（file_id, structure）
  STORE->>DB: 写 doc_structure
  ORCH->>AI: ai_summary/ai_keywords
  AI-->>ORCH: summary/keywords
  API->>DB: 回写 files.content/summary/keywords
  API-->>FE: 返回摘要/关键词

  User->>FE: 提问
  FE->>API: POST /qa
  API->>ORCH: answer_question（file_id, q, mode）
  ORCH->>STORE: get_chunks（file_id）
  STORE->>DB: 读 doc_chunks
  ORCH->>AI: ai_doc_qa_from_chunks（topK）
  AI-->>ORCH: answer + [来源:ChunkX]
  API->>DB: 写 qa_history
  API-->>FE: 返回问答结果

  User->>FE: 点击生成报告
  FE->>API: POST /analyze
  API->>ORCH: generate_report（file_id, mode）
  ORCH->>STORE: get_structure/get_chunks
  STORE->>DB: 读 doc_structure/doc_chunks
  ORCH->>AI: ai_generate_report（mode）
  AI-->>ORCH: report
  API-->>FE: 返回报告
```

---

## 6) 数据表关系示意图（当前已创建）

```mermaid
erDiagram
  files {
    int id PK
    string filename
    string file_type
    text content
    text paragraphs
    text summary
    text keywords
    datetime upload_time
  }

  doc_chunks {
    int id PK
    int file_id FK
    int chunk_index
    text text
    int page_start
    int page_end
  }

  doc_structure {
    int file_id PK,FK
    text structure_json
    datetime updated_at
  }

  doc_embeddings {
    int chunk_id PK,FK
    text embedding
  }

  qa_history {
    int id PK
    int file_id FK
    text question
    text answer
    text source
    datetime created_at
  }

  files ||--o{ doc_chunks : has
  files ||--o| doc_structure : has
  doc_chunks ||--o| doc_embeddings : has
  files ||--o{ qa_history : has
```

---

## 7) 备注（如何使用这些图）

- 建议直接在 VS Code 打开本文件，并使用 Mermaid 预览。
- 如果你希望我再补一张“异常/权限分支流程图”（403、未上传文档、结构化抽取失败回退等），我也可以继续补齐。
