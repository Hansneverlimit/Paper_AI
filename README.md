# paperAI-motified（校园论文助手）

这是一个「前端静态页面 + FastAPI 后端」的小项目：上传 PDF 论文后，后端抽取文本并调用大模型生成摘要/关键词/问答；前端工作台展示结果、支持历史与标签管理、导出学习笔记。

## 1. 环境要求

- macOS / Windows / Linux 均可
- Python 3.10+（推荐 3.11）

> 前端页面均为静态 HTML（Tailwind / Nutrient Viewer 等通过 CDN 引入），不需要 Node。

## 2. 安装依赖

建议使用虚拟环境：

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -U pip
pip install -r requirements.txt
```

## 3. 配置（可选但推荐）

后端会调用 DashScope（阿里云）接口进行摘要/关键词/问答：

- 在 [main.py](main.py) 里配置了 `DASHSCOPE_API_KEY` 和模型名 `AI_MODEL`
- 你也可以改造成环境变量方式（更安全）

OCR（图片识别）在本项目里不是主流程（当前上传入口主要用于 PDF）。如你确实需要 OCR：

```bash
brew install tesseract
brew install tesseract-lang
```

并可通过环境变量指定 tesseract 路径：

- `TESSERACT_CMD`：tesseract 可执行文件完整路径（不设置则使用系统默认 PATH）

## 4. 启动后端

在项目根目录执行：

```bash
uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

启动后：

- API 根路径：`http://127.0.0.1:8000/`
- 前端页面：直接用浏览器打开 [index.html](index.html)

## 5. 使用流程

1. 打开 [register.html](register.html) 注册账号
2. 打开 [login.html](login.html) 登录（token 会写入浏览器 localStorage）
3. 进入 [workplace.html](workplace.html)
4. 点击“上传论文”（支持 PDF）
5. 查看 AI 总结、关键词，并在问答框提问
6. 可在左侧历史列表回看、打标签、导出笔记

## 6. 常见问题

### 6.1 上传后解析失败 / AI 返回失败

- 先确认后端是否在运行（8000 端口）
- 如果是 AI 调用失败，请检查 DashScope Key 是否可用（见 [main.py](main.py) 的 `DASHSCOPE_API_KEY`）

### 6.2 数据存在哪里

- SQLite 数据库：`uploads.db`
- 上传的文件：`uploads/`

### 6.3 管理后台怎么进

- 管理后台页面： [admin.html](admin.html)
- 需要用户 `role=admin`（数据库 `users` 表字段）
