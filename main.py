from fastapi import FastAPI, UploadFile, File, Body, Depends, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, FileResponse
from fastapi.security import OAuth2PasswordBearer
from passlib.context import CryptContext
from jose import JWTError, jwt
from datetime import datetime, timedelta
import os
import sqlite3
import PyPDF2
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
import pytesseract
from PIL import Image
import requests
import re
import json
import shutil
import io
from urllib.parse import quote
import logging
import hashlib
import secrets
logging.basicConfig(level=logging.INFO)
from pydantic import BaseModel

from agents.orchestrator import Orchestrator

class PlanUpdate(BaseModel):
    plan: str

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ==================== 配置 ====================
_tesseract_cmd = os.getenv("TESSERACT_CMD")
if _tesseract_cmd:
    pytesseract.pytesseract.tesseract_cmd = _tesseract_cmd

DASHSCOPE_API_KEY = "sk-83047e39de194c88b4ce217498f6fdea"
AI_MODEL = "qwen-turbo"

DB_PATH = "./uploads.db"
UPLOAD_DIR = "./uploads"

# JWT 配置
SECRET_KEY = "a3f8b2c1d4e5f6a7b8c9d0e1f2a3b4c5d6e7f8a9b0c1d2e3f4a5b6c7d8e9f0"  # 生产环境请更换
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24  # 1 天

# # 密码哈希
# pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
def get_password_hash(password: str) -> str:
    """使用 sha256 + 随机盐 生成密码哈希"""
    salt = secrets.token_hex(16)
    hash_obj = hashlib.sha256((salt + password).encode('utf-8'))
    return salt + ":" + hash_obj.hexdigest()

def verify_password(plain_password: str, hashed_password: str) -> bool:
    """验证密码"""
    try:
        salt, stored_hash = hashed_password.split(":", 1)
    except ValueError:
        return False
    hash_obj = hashlib.sha256((salt + plain_password).encode('utf-8'))
    return hash_obj.hexdigest() == stored_hash

# OAuth2 方案
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="login")

if not os.path.exists(UPLOAD_DIR):
    os.mkdir(UPLOAD_DIR)


# ==================== 数据库初始化 ====================
def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    # 原有表
    c.execute('''
        CREATE TABLE IF NOT EXISTS files (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            filename TEXT UNIQUE NOT NULL,
            upload_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            file_type TEXT,
            content TEXT,
            paragraphs TEXT,
            summary TEXT,
            keywords TEXT
        )
    ''')
    c.execute('''
        CREATE TABLE IF NOT EXISTS qa_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            file_id INTEGER NOT NULL,
            question TEXT NOT NULL,
            answer TEXT NOT NULL,
            source TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (file_id) REFERENCES files (id)
        )
    ''')
    c.execute('''
        CREATE TABLE IF NOT EXISTS tags (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL
        )
    ''')
    c.execute('''
        CREATE TABLE IF NOT EXISTS file_tags (
            file_id INTEGER NOT NULL,
            tag_id INTEGER NOT NULL,
            PRIMARY KEY (file_id, tag_id),
            FOREIGN KEY (file_id) REFERENCES files (id) ON DELETE CASCADE,
            FOREIGN KEY (tag_id) REFERENCES tags (id) ON DELETE CASCADE
        )
    ''')
    c.execute('CREATE INDEX IF NOT EXISTS idx_files_filename ON files (filename)')
    c.execute('CREATE INDEX IF NOT EXISTS idx_qa_file_id ON qa_history (file_id)')

    # 用户表
    c.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            plan TEXT DEFAULT 'free',
            role TEXT DEFAULT 'user'
        )
    ''')
    c.execute('''
        CREATE TABLE IF NOT EXISTS doc_chunks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            file_id INTEGER NOT NULL,
            chunk_index INTEGER NOT NULL,
            text TEXT NOT NULL,
            page_start INTEGER,
            page_end INTEGER,
            FOREIGN KEY (file_id) REFERENCES files (id) ON DELETE CASCADE
        )
    ''')
    c.execute('''
        CREATE TABLE IF NOT EXISTS doc_structure (
            file_id INTEGER PRIMARY KEY,
            structure_json TEXT,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (file_id) REFERENCES files (id) ON DELETE CASCADE
        )
    ''')
    c.execute('''
        CREATE TABLE IF NOT EXISTS doc_embeddings (
            chunk_id INTEGER PRIMARY KEY,
            embedding TEXT,
            FOREIGN KEY (chunk_id) REFERENCES doc_chunks (id) ON DELETE CASCADE
        )
    ''')
    c.execute('CREATE INDEX IF NOT EXISTS idx_chunks_file_id ON doc_chunks (file_id)')
    conn.commit()
    conn.close()

def upgrade_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    try:
        c.execute("ALTER TABLE users ADD COLUMN role TEXT DEFAULT 'user'")
        conn.commit()
    except sqlite3.OperationalError:
        # 列已存在，忽略错误
        pass
    finally:
        conn.close()

init_db()
upgrade_db()

orchestrator = Orchestrator(DB_PATH)
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

# ==================== 认证相关函数 ====================
def create_access_token(data: dict, expires_delta: timedelta = None):
    to_encode = data.copy()
    expire = datetime.utcnow() + (expires_delta or timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES))
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)

# 修改 get_current_user 中的 payload 获取，并增加数据库查询
async def get_current_user(token: str = Depends(oauth2_scheme)):
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="无效的认证凭据",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            raise credentials_exception
    except JWTError:
        raise credentials_exception

    # 从数据库获取最新的用户信息（包括 plan 和 role）
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT id, username, plan, role FROM users WHERE username = ?", (username,))
    row = c.fetchone()
    conn.close()
    if not row:
        raise credentials_exception
    return {"username": row["username"], "plan": row["plan"], "role": row["role"], "user_id": row["id"]}

async def get_admin_user(current_user: dict = Depends(get_current_user)):
    if current_user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="需要管理员权限")
    return current_user

# ==================== 原有工具函数 ====================
def split_paragraphs(text: str):
    raw_paras = [p.strip() for p in text.split('\n') if p.strip()]
    return raw_paras[:500]


def extract_pdf_text(file_path: str):
    paragraphs = []
    pages = []
    try:
        with open(file_path, 'rb') as f:
            reader = PyPDF2.PdfReader(f)
            for page_num, page in enumerate(reader.pages, start=1):
                page_text = page.extract_text()
                if not page_text:
                    continue
                lines = [line.strip() for line in page_text.split('\n') if line.strip()]
                for line in lines:
                    paragraphs.append(line)
                    pages.append(page_num)
    except Exception as e:
        logging.error(f"PDF解析失败: {e}")
        return "", [], []
    full_text = "\n".join(paragraphs)
    return full_text, paragraphs, pages


def extract_word_text(file_path: str) -> str:
    text = ""
    try:
        doc = Document(file_path)
        for paragraph in doc.paragraphs:
            text += paragraph.text + "\n"
    except Exception as e:
        return f"Word解析失败：{str(e)}"
    return text.strip()


def extract_img_text(file_path: str) -> str:
    try:
        img = Image.open(file_path)
        text = pytesseract.image_to_string(img, lang='chi_sim+eng')
        return text.strip()
    except Exception as e:
        return f"图片OCR识别失败：{str(e)}"


# AI 调用函数
def ai_summary(text: str) -> str:
    if not text or len(text) < 20:
        return "文本过短，无法总结"
    try:
        url = "https://dashscope.aliyuncs.com/api/v1/services/aigc/text-generation/generation"
        headers = {"Authorization": f"Bearer {DASHSCOPE_API_KEY}", "Content-Type": "application/json"}
        data = {
            "model": AI_MODEL,
            "input": {
                "messages": [
                    {"role": "system", "content": "你是学习助手，精简总结文本"},
                    {"role": "user", "content": f"总结：{text}"}
                ]
            },
            "parameters": {"max_tokens": 300}
        }
        response = requests.post(url, headers=headers, json=data)
        result = response.json()
        return result["output"]["text"].strip()
    except Exception as e:
        return f"AI总结失败：{str(e)}"


def ai_keywords(text: str) -> str:
    if not text or len(text) < 20:
        return "文本过短，无法提取"
    try:
        url = "https://dashscope.aliyuncs.com/api/v1/services/aigc/text-generation/generation"
        headers = {"Authorization": f"Bearer {DASHSCOPE_API_KEY}", "Content-Type": "application/json"}
        data = {
            "model": AI_MODEL,
            "input": {
                "messages": [
                    {"role": "system", "content": "提取5-8个关键词，逗号分隔"},
                    {"role": "user", "content": f"提取关键词：{text}"}
                ]
            }
        }
        response = requests.post(url, headers=headers, json=data)
        result = response.json()
        return result["output"]["text"].strip()
    except Exception as e:
        return f"关键词提取失败：{str(e)}"


def ai_doc_qa(doc_text: str, question: str, paragraphs: list) -> tuple:
    if not doc_text or len(doc_text) < 20:
        return "文档文本过短", None
    if not question:
        return "请输入问题", None

    numbered_doc = "\n".join([f"[段落{i + 1}] {p}" for i, p in enumerate(paragraphs)])
    try:
        url = "https://dashscope.aliyuncs.com/api/v1/services/aigc/text-generation/generation"
        headers = {"Authorization": f"Bearer {DASHSCOPE_API_KEY}", "Content-Type": "application/json"}
        prompt = (
            f"你是一个学术助手，请仅根据以下文档内容回答问题。回答时请在末尾用方括号明确标注答案主要依据的段落编号，"
            f"格式为 [来源：段落X] （X为段落数字）。如果答案涉及多个段落，请选择最直接相关的段落。"
            f"如果文档中没有相关信息，请回复“未找到相关答案”。"
            f"\n\n文档内容（已标注段落编号）：\n{numbered_doc}\n\n问题：{question}"
        )
        data = {
            "model": AI_MODEL,
            "input": {
                "messages": [
                    {"role": "system", "content": "专业文档问答助手，严格按格式回答。"},
                    {"role": "user", "content": prompt}
                ]
            },
            "parameters": {"max_tokens": 500}
        }
        response = requests.post(url, headers=headers, json=data)
        result = response.json()
        full_answer = result["output"]["text"].strip()

        source_match = re.search(r'\[来源：段落\s*(\d+)\]', full_answer)
        source_num = None
        if source_match:
            source_num = int(source_match.group(1))
            clean_answer = re.sub(r'\s*\[来源：段落\s*\d+\]\s*$', '', full_answer).strip()
        else:
            fallback = re.search(r'段落\s*(\d+)', full_answer)
            if fallback:
                source_num = int(fallback.group(1))
            clean_answer = full_answer

        return clean_answer, source_num
    except Exception as e:
        return f"问答失败：{str(e)}", None


# Word 导出辅助函数
def add_markdown_paragraph(doc, text: str, style: str = 'Normal'):
    if not text:
        doc.add_paragraph("")
        return
    p = doc.add_paragraph()
    p.style = style
    parts = re.split(r'(\*\*.*?\*\*)', text)
    for part in parts:
        if part.startswith('**') and part.endswith('**'):
            run = p.add_run(part[2:-2])
            run.bold = True
        else:
            p.add_run(part)


def generate_word_doc(file_info: dict, summary: str, keywords: str, qa_list: list) -> io.BytesIO:
    try:
        doc = Document()
        style = doc.styles['Normal']
        style.font.name = '宋体'
        style._element.rPr.rFonts.set(qn('w:eastAsia'), '宋体')

        def safe_str(s):
            if s is None:
                return ""
            if isinstance(s, str):
                return s
            return str(s)

        title_text = safe_str(file_info.get('filename', '未知文档'))
        title = doc.add_heading(f"《{title_text}》学习笔记", 0)
        title.alignment = WD_ALIGN_PARAGRAPH.CENTER

        time_para = doc.add_paragraph(f"导出时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        time_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        doc.add_paragraph()

        doc.add_heading('一、基本信息', level=1)
        info_table = doc.add_table(rows=3, cols=2)
        info_table.style = 'Light Grid Accent 1'
        info_data = [
            ('文件名', safe_str(file_info.get('filename'))),
            ('上传时间', safe_str(file_info.get('upload_time'))),
            ('文件类型', safe_str(file_info.get('file_type')))
        ]
        for i, (label, value) in enumerate(info_data):
            info_table.cell(i, 0).text = label
            info_table.cell(i, 1).text = value
        doc.add_paragraph()

        doc.add_heading('二、AI 自动总结', level=1)
        summary_text = safe_str(summary)
        if summary_text:
            add_markdown_paragraph(doc, summary_text)
        else:
            doc.add_paragraph("（无总结内容）")
        doc.add_paragraph()

        doc.add_heading('三、核心关键词', level=1)
        keywords_text = safe_str(keywords)
        if keywords_text:
            add_markdown_paragraph(doc, keywords_text)
        else:
            doc.add_paragraph("（无关键词）")
        doc.add_paragraph()

        doc.add_heading(f'四、问答记录（共 {len(qa_list)} 条）', level=1)
        if qa_list:
            qa_table = doc.add_table(rows=1, cols=2)
            qa_table.style = 'Light List Accent 1'
            hdr_cells = qa_table.rows[0].cells
            hdr_cells[0].text = '问题'
            hdr_cells[1].text = '回答'
            for qa in qa_list:
                row_cells = qa_table.add_row().cells
                question = safe_str(qa.get('question', ''))
                answer = safe_str(qa.get('answer', ''))
                row_cells[0].text = question
                row_cells[1].text = answer
        else:
            doc.add_paragraph("暂无问答记录。")
        doc.add_paragraph()

        buffer = io.BytesIO()
        doc.save(buffer)
        buffer.seek(0)
        return buffer
    except Exception as e:
        logging.error(f"生成Word文档失败: {str(e)}", exc_info=True)
        error_doc = Document()
        error_doc.add_heading("导出失败", 0)
        error_doc.add_paragraph(f"错误详情：{str(e)}")
        buffer = io.BytesIO()
        error_doc.save(buffer)
        buffer.seek(0)
        return buffer


# ==================== 路由 ====================
@app.get("/")
async def root():
    return {"message": "AI文档解析系统（校园论文助手·标签分类）"}


# ---------- 用户认证 ----------
@app.post("/register")
async def register(username: str = Body(...), password: str = Body(...)):
    conn = get_db()
    c = conn.cursor()
    hashed = get_password_hash(password)
    try:
        c.execute("INSERT INTO users (username, password_hash) VALUES (?, ?)", (username, hashed))
        conn.commit()
        return {"status": "ok", "message": "注册成功"}
    except sqlite3.IntegrityError:
        return {"status": "error", "message": "用户名已存在"}
    finally:
        conn.close()


@app.post("/login")
async def login(username: str = Body(...), password: str = Body(...)):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT id, password_hash, plan, role FROM users WHERE username = ?", (username,))
    row = c.fetchone()
    conn.close()
    if not row or not verify_password(password, row["password_hash"]):
        raise HTTPException(status_code=401, detail="用户名或密码错误")

    # 兼容旧数据库可能没有 role 字段
    role = row["role"] if "role" in row.keys() else "user"

    token = create_access_token({
        "sub": username,
        "plan": row["plan"],
        "user_id": row["id"],
        "role": role
    })
    return {
        "access_token": token,
        "plan": row["plan"],
        "username": username,
        "role": role
    }

# ---------- 上传并解析（公开） ----------
@app.post("/upload")
async def upload_and_parse(file: UploadFile = File(...)):
    file_name = file.filename
    file_path = f"{UPLOAD_DIR}/{file_name}"
    with open(file_path, "wb") as f:
        content = await file.read()
        f.write(content)

    file_ext = file_name.split(".")[-1].lower()

    conn = get_db()
    c = conn.cursor()
    c.execute('''
        INSERT OR REPLACE INTO files (filename, file_type, content, paragraphs, summary, keywords, upload_time)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    ''', (file_name, file_ext, "", "[]", "", "", datetime.now()))
    conn.commit()
    c.execute("SELECT id FROM files WHERE filename = ?", (file_name,))
    file_id = c.fetchone()["id"]
    conn.close()

    preprocess_result = orchestrator.preprocess(file_id, file_path, file_ext)
    full_text = preprocess_result.get("full_text", "")
    raw_paragraphs = preprocess_result.get("paragraphs", [])[:500]
    page_map = preprocess_result.get("pages", [])[:500]
    paragraphs_with_page = []
    for idx, para in enumerate(raw_paragraphs):
        page = page_map[idx] if idx < len(page_map) else None
        paragraphs_with_page.append({"text": para, "page": page})
    paragraphs_json = json.dumps(paragraphs_with_page, ensure_ascii=False)

    summary_info = orchestrator.summarize(full_text)
    summary = summary_info.get("summary")
    keywords = summary_info.get("keywords")

    if preprocess_result.get("structure") is not None:
        orchestrator.save_structure(file_id, preprocess_result.get("structure", {}))

    conn = get_db()
    c = conn.cursor()
    c.execute('''
        UPDATE files
        SET content = ?, paragraphs = ?, summary = ?, keywords = ?
        WHERE id = ?
    ''', (full_text, paragraphs_json, summary, keywords, file_id))
    conn.commit()
    conn.close()

    return {
        "状态": "处理完成",
        "文件名": file_name,
        "文件类型": file_ext,
        "提取文本内容": full_text,
        "AI自动总结": summary,
        "核心关键词": keywords,
        "段落列表": paragraphs_with_page
    }


# ---------- 问答（需要登录，并检查模式权限） ----------
@app.post("/qa")
async def doc_qa(
    file_name: str = Body(...),
    question: str = Body(...),
    mode: str = Body("basic"),
    current_user: dict = Depends(get_current_user)
):
    user_plan = current_user["plan"]
    try:
        orchestrator.enforce_permissions(mode, user_plan)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))

    file_row = orchestrator.store.get_file_by_name(file_name)
    if not file_row:
        return {"状态": "失败", "原因": "请先上传文档"}

    file_id = file_row["id"]
    answer, source, source_info = orchestrator.answer_question(file_id, question, mode)

    source_text = None
    source_page = None
    source_chunk = None
    if source_info:
        source_text = source_info.get("text")
        source_page = source_info.get("page_start")
        source_chunk = source_info.get("chunk_index")

    conn = get_db()
    c = conn.cursor()
    c.execute('''
        INSERT INTO qa_history (file_id, question, answer, source, created_at)
        VALUES (?, ?, ?, ?, ?)
    ''', (file_id, question, answer, str(source_chunk) if source_chunk else None, datetime.now()))
    conn.commit()
    conn.close()

    return {
        "状态": "问答成功",
        "文档名": file_name,
        "你的问题": question,
        "AI回答": answer,
        "来源Chunk": source,
        "来源原文": source_text,
        "来源页码": source_page
    }


@app.post("/analyze")
async def analyze_report(
    file_name: str = Body(...),
    mode: str = Body(...),
    current_user: dict = Depends(get_current_user)
):
    user_plan = current_user["plan"]
    try:
        orchestrator.enforce_permissions(mode, user_plan)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))

    if mode not in ("innovate", "review"):
        raise HTTPException(status_code=400, detail="仅支持 innovate / review 报告")

    file_row = orchestrator.store.get_file_by_name(file_name)
    if not file_row:
        return {"状态": "失败", "原因": "请先上传文档"}

    report = orchestrator.generate_report(file_row["id"], file_name, mode)
    return report


# ---------- 历史记录接口（公开） ----------
@app.get("/history/files")
async def get_history_files(limit: int = 50, tag: str = None):
    conn = get_db()
    c = conn.cursor()
    if tag:
        c.execute('''
            SELECT DISTINCT f.id, f.filename, f.upload_time, f.file_type, f.summary, f.keywords
            FROM files f
            JOIN file_tags ft ON f.id = ft.file_id
            JOIN tags t ON ft.tag_id = t.id
            WHERE t.name = ?
            ORDER BY f.upload_time DESC
            LIMIT ?
        ''', (tag, limit))
    else:
        c.execute('''
            SELECT id, filename, upload_time, file_type, summary, keywords
            FROM files
            ORDER BY upload_time DESC
            LIMIT ?
        ''', (limit,))
    rows = c.fetchall()
    files = []
    for row in rows:
        file_dict = dict(row)
        c.execute('''
            SELECT t.name FROM tags t
            JOIN file_tags ft ON t.id = ft.tag_id
            WHERE ft.file_id = ?
        ''', (row["id"],))
        tag_rows = c.fetchall()
        file_dict["tags"] = [t["name"] for t in tag_rows]
        files.append(file_dict)
    conn.close()
    return {"files": files}


@app.get("/history/qa")
async def get_history_qa(limit: int = 200):
    conn = get_db()
    c = conn.cursor()
    c.execute('''
        SELECT q.id, q.question, q.answer, q.source, q.created_at, f.filename
        FROM qa_history q
        JOIN files f ON q.file_id = f.id
        ORDER BY q.created_at DESC
        LIMIT ?
    ''', (limit,))
    rows = c.fetchall()
    conn.close()
    qa_list = [dict(row) for row in rows]
    return {"qa_history": qa_list}


@app.get("/history/qa/byfile")
async def get_qa_by_file(filename: str):
    conn = get_db()
    c = conn.cursor()
    c.execute('''
        SELECT q.question, q.answer, q.source, q.created_at
        FROM qa_history q
        JOIN files f ON q.file_id = f.id
        WHERE f.filename = ?
        ORDER BY q.created_at ASC
    ''', (filename,))
    rows = c.fetchall()
    conn.close()
    qa_list = [dict(row) for row in rows]
    return {"qa_history": qa_list}


@app.delete("/history/file/{filename:path}")
async def delete_single_file(filename: str):
    conn = get_db()
    c = conn.cursor()

    # 获取文件 id
    c.execute("SELECT id FROM files WHERE filename = ?", (filename,))
    row = c.fetchone()
    if not row:
        conn.close()
        return {"error": "文档不存在"}

    file_id = row["id"]

    # 删除关联的标签关系
    c.execute("DELETE FROM file_tags WHERE file_id = ?", (file_id,))
    # 删除问答记录
    c.execute("DELETE FROM qa_history WHERE file_id = ?", (file_id,))
    # 删除文件记录
    c.execute("DELETE FROM files WHERE id = ?", (file_id,))
    conn.commit()
    conn.close()

    # 删除物理文件
    file_path = os.path.join(UPLOAD_DIR, filename)
    if os.path.exists(file_path):
        os.unlink(file_path)

    # 清理无用的标签（没有任何文档关联的标签）
    conn = get_db()
    c = conn.cursor()
    c.execute("DELETE FROM tags WHERE id NOT IN (SELECT DISTINCT tag_id FROM file_tags)")
    conn.commit()
    conn.close()

    return {"status": "ok", "message": "文档已删除"}

@app.get("/history/file/{filename:path}")
async def get_file_detail(filename: str):
    conn = get_db()
    c = conn.cursor()
    c.execute('SELECT id, summary, keywords, content, paragraphs FROM files WHERE filename = ?', (filename,))
    row = c.fetchone()
    if not row:
        conn.close()
        return {"error": "文档不存在"}
    file_id = row["id"]
    c.execute('SELECT t.name FROM tags t JOIN file_tags ft ON t.id = ft.tag_id WHERE ft.file_id = ?', (file_id,))
    tag_rows = c.fetchall()
    tags = [t["name"] for t in tag_rows]
    paragraphs = json.loads(row["paragraphs"]) if row["paragraphs"] else []
    normalized_paragraphs = []
    for p in paragraphs:
        if isinstance(p, dict):
            normalized_paragraphs.append(p)
        else:
            normalized_paragraphs.append({"text": str(p), "page": None})
    conn.close()
    return {
        "summary": row["summary"],
        "keywords": row["keywords"],
        "content": row["content"],
        "paragraphs": normalized_paragraphs,
        "tags": tags
    }


@app.get("/file/{filename:path}")
async def get_file(filename: str):
    file_path = os.path.join(UPLOAD_DIR, filename)
    if not os.path.exists(file_path):
        return {"error": "文件不存在"}
    return FileResponse(file_path, media_type="application/pdf", filename=filename)


# ---------- 标签管理接口 ----------
@app.get("/tags")
async def get_all_tags():
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT id, name FROM tags ORDER BY name")
    rows = c.fetchall()
    conn.close()
    return {"tags": [dict(r) for r in rows]}


@app.post("/files/{filename}/tags")
async def add_tags_to_file(filename: str, tags: list[str] = Body(...)):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT id FROM files WHERE filename = ?", (filename,))
    row = c.fetchone()
    if not row:
        conn.close()
        return {"error": "文档不存在"}
    file_id = row["id"]
    for tag_name in tags:
        tag_name = tag_name.strip()
        if not tag_name:
            continue
        c.execute("INSERT OR IGNORE INTO tags (name) VALUES (?)", (tag_name,))
        c.execute("SELECT id FROM tags WHERE name = ?", (tag_name,))
        tag_id = c.fetchone()["id"]
        c.execute("INSERT OR IGNORE INTO file_tags (file_id, tag_id) VALUES (?, ?)", (file_id, tag_id))
    conn.commit()
    conn.close()
    return {"status": "success"}


@app.delete("/files/{filename}/tags")
async def remove_tag_from_file(filename: str, tag: str = Body(..., embed=True)):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT id FROM files WHERE filename = ?", (filename,))
    row = c.fetchone()
    if not row:
        conn.close()
        return {"error": "文档不存在"}
    file_id = row["id"]
    c.execute("SELECT id FROM tags WHERE name = ?", (tag,))
    tag_row = c.fetchone()
    if tag_row:
        tag_id = tag_row["id"]
        c.execute("DELETE FROM file_tags WHERE file_id = ? AND tag_id = ?", (file_id, tag_id))
        c.execute("SELECT COUNT(*) FROM file_tags WHERE tag_id = ?", (tag_id,))
        count = c.fetchone()[0]
        if count == 0:
            c.execute("DELETE FROM tags WHERE id = ?", (tag_id,))
    conn.commit()
    conn.close()
    return {"status": "success"}


# ---------- 统计信息 ----------
@app.get("/stats")
async def get_stats():
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT COUNT(*) FROM files")
    file_count = c.fetchone()[0]
    c.execute("SELECT COUNT(*) FROM qa_history")
    qa_count = c.fetchone()[0]
    conn.close()
    return {"file_count": file_count, "qa_count": qa_count}


# ---------- 清空所有历史数据 ----------
@app.post("/clear")
async def clear_all_data():
    try:
        conn = get_db()
        c = conn.cursor()
        c.execute("DELETE FROM qa_history")
        c.execute("DELETE FROM file_tags")
        c.execute("DELETE FROM tags")
        c.execute("DELETE FROM files")
        conn.commit()
        conn.close()

        for filename in os.listdir(UPLOAD_DIR):
            file_path = os.path.join(UPLOAD_DIR, filename)
            if os.path.isfile(file_path):
                os.unlink(file_path)
            elif os.path.isdir(file_path):
                shutil.rmtree(file_path)

        return {"状态": "成功", "消息": "所有历史数据已清空"}
    except Exception as e:
        return {"状态": "失败", "原因": str(e)}


# ---------- 导出 md 笔记 ----------
@app.get("/export/markdown")
async def export_markdown(filename: str):
    conn = get_db()
    c = conn.cursor()
    c.execute('''
        SELECT filename, upload_time, file_type, summary, keywords, content, paragraphs
        FROM files WHERE filename = ?
    ''', (filename,))
    row = c.fetchone()
    if not row:
        conn.close()
        return {"error": "文档不存在"}

    # 基本信息
    file_info = {
        "filename": row["filename"],
        "upload_time": row["upload_time"],
        "file_type": row["file_type"]
    }
    summary = row["summary"] or "无总结内容"
    keywords = row["keywords"] or "无关键词"
    full_content = row["content"] or ""
    paragraphs_data = json.loads(row["paragraphs"]) if row["paragraphs"] else []

    # 获取问答记录
    c.execute('''
        SELECT question, answer, source FROM qa_history
        WHERE file_id = (SELECT id FROM files WHERE filename = ?)
        ORDER BY created_at ASC
    ''', (filename,))
    qa_rows = c.fetchall()
    conn.close()

    qa_list = [{"question": r["question"], "answer": r["answer"], "source": r["source"]} for r in qa_rows]

    # 构建 Markdown
    md = []
    md.append(f"# 《{file_info['filename']}》学习笔记")
    md.append(f"**导出时间**：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}  ")
    md.append(f"**文件类型**：{file_info['file_type']}  ")
    md.append(f"**上传时间**：{file_info['upload_time']}  ")
    md.append("")

    md.append("## 一、AI 自动总结")
    md.append(summary)
    md.append("")

    md.append("## 二、核心关键词")
    md.append(keywords)
    md.append("")

    md.append("## 三、问答记录")
    if qa_list:
        # 用表格展示
        md.append("| 问题 | 回答 | 来源段落 |")
        md.append("|------|------|----------|")
        for qa in qa_list:
            question = qa['question'].replace('|', '\\|')
            answer = qa['answer'].replace('|', '\\|')
            source = f"段落 {qa['source']}" if qa['source'] else "无"
            md.append(f"| {question} | {answer} | {source} |")
        md.append("")
    else:
        md.append("暂无问答记录。")
        md.append("")

    markdown_text = "\n".join(md)

    # 返回 Markdown 文件流
    safe_filename = filename.rsplit('.', 1)[0] + '_笔记.md'
    encoded_filename = quote(safe_filename)

    headers = {
        "Content-Disposition": f"attachment; filename=\"{encoded_filename}\"; filename*=UTF-8''{encoded_filename}",
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Methods": "GET, OPTIONS",
        "Access-Control-Allow-Headers": "*",
    }
    return StreamingResponse(
        io.BytesIO(markdown_text.encode('utf-8')),
        media_type="text/markdown; charset=utf-8",
        headers=headers
    )

@app.get("/me")
async def get_me(current_user: dict = Depends(get_current_user)):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT username, plan, role FROM users WHERE username = ?", (current_user["username"],))
    row = c.fetchone()
    conn.close()
    if not row:
        raise HTTPException(status_code=404, detail="用户不存在")
    return {
        "username": row["username"],
        "plan": row["plan"],
        "role": row["role"]
    }

# 获取所有用户（管理员）
@app.get("/admin/users")
async def admin_get_users(admin: dict = Depends(get_admin_user)):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT id, username, plan, role FROM users ORDER BY id")
    users = [dict(row) for row in c.fetchall()]
    conn.close()
    return {"users": users}

# 修改用户 plan（管理员）
@app.put("/admin/users/{username}/plan")
async def admin_update_plan(username: str, data: PlanUpdate, admin: dict = Depends(get_admin_user)):
    plan = data.plan
    if plan not in ("free", "researcher", "reviewer"):
        raise HTTPException(status_code=400, detail="无效的会员等级")
    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE users SET plan = ? WHERE username = ?", (plan, username))
    if c.rowcount == 0:
        conn.close()
        raise HTTPException(status_code=404, detail="用户不存在")
    conn.commit()
    conn.close()
    return {"status": "ok"}

@app.post("/me/change-password")
async def change_password(
    old_password: str = Body(...),
    new_password: str = Body(...),
    current_user: dict = Depends(get_current_user)
):
    if len(new_password) < 6 or not re.search(r'[a-zA-Z]', new_password) or not re.search(r'\d', new_password):
        raise HTTPException(status_code=400, detail="新密码至少6位且包含字母和数字")
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT password_hash FROM users WHERE username = ?", (current_user["username"],))
    row = c.fetchone()
    if not row or not verify_password(old_password, row["password_hash"]):
        conn.close()
        raise HTTPException(status_code=400, detail="原密码错误")
    hashed = get_password_hash(new_password)
    c.execute("UPDATE users SET password_hash = ? WHERE username = ?", (hashed, current_user["username"]))
    conn.commit()
    conn.close()
    return {"status": "ok"}