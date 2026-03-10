from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
import os
import shutil
import hashlib
from dotenv import load_dotenv

load_dotenv()

import neo4j_client as db
from parser import parse_file
from rag import generate_response, check_ollama_models, AVAILABLE_MODELS

app = FastAPI(title="Multi-Model Graph RAG System")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

UPLOAD_DIR = os.path.join(os.path.dirname(__file__), "../uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

FRONTEND_DIR = os.path.join(os.path.dirname(__file__), "../frontend")


# ── Startup ──────────────────────────────────────────────────────────────────

@app.on_event("startup")
async def startup():
    db.init_db()
    print("✅ Neo4j initialized")


@app.on_event("shutdown")
async def shutdown():
    db.close()


# ── Static frontend ───────────────────────────────────────────────────────────

app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")


@app.get("/")
async def root():
    return FileResponse(os.path.join(FRONTEND_DIR, "index.html"))


# ── Models ────────────────────────────────────────────────────────────────────

@app.get("/api/models")
async def get_models():
    available_in_ollama = await check_ollama_models()
    models = []
    for model_id, label in AVAILABLE_MODELS.items():
        is_ready = any(model_id in m for m in available_in_ollama)
        models.append({
            "id": model_id,
            "label": label,
            "ready": is_ready
        })
    return {"models": models}


# ── Documents ─────────────────────────────────────────────────────────────────

@app.get("/api/documents")
async def list_documents():
    docs = db.list_documents()
    return {"documents": docs}


@app.post("/api/upload")
async def upload_document(file: UploadFile = File(...)):
    allowed = {".pdf", ".docx", ".txt"}
    ext = os.path.splitext(file.filename)[1].lower()

    if ext not in allowed:
        raise HTTPException(400, f"File type '{ext}' not supported. Use: PDF, DOCX, TXT")

    safe_name = file.filename.replace(" ", "_")
    filepath = os.path.join(UPLOAD_DIR, safe_name)

    with open(filepath, "wb") as f:
        shutil.copyfileobj(file.file, f)

    try:
        chunks = parse_file(filepath, safe_name)

        if not chunks:
            raise HTTPException(400, "No text content found in file")

        doc_id = db.store_document_graph(safe_name, chunks)

        return {
            "success": True,
            "filename": safe_name,
            "doc_id": doc_id,
            "chunks": len(chunks),
            "message": f"Indexed {len(chunks)} chunks from '{safe_name}'"
        }

    except Exception as e:
        if os.path.exists(filepath):
            os.remove(filepath)
        raise HTTPException(500, f"Failed to process file: {str(e)}")


@app.delete("/api/documents/{doc_id}")
async def delete_document(doc_id: str):
    docs = db.list_documents()
    filename = next((d["filename"] for d in docs if d["id"] == doc_id), None)

    success = db.delete_document(doc_id)

    if not success:
        raise HTTPException(404, "Document not found")

    if filename:
        filepath = os.path.join(UPLOAD_DIR, filename)
        if os.path.exists(filepath):
            os.remove(filepath)

    return {"success": True, "message": "Document deleted successfully"}


# ── Chat ──────────────────────────────────────────────────────────────────────

class ChatRequest(BaseModel):
    query: str
    model: str = "qwen2.5:3b"


@app.post("/api/chat")
async def chat(request: ChatRequest):
    if not request.query.strip():
        raise HTTPException(400, "Query cannot be empty")

    docs = db.list_documents()
    if not docs:
        return {
            "answer": "⚠️ No documents uploaded yet. Please upload some documents first before asking questions.",
            "sources": [],
            "model": request.model,
            "model_label": request.model,
            "chunks_used": 0
        }

    result = await generate_response(request.query, request.model)
    return result


# ── Health ────────────────────────────────────────────────────────────────────

@app.get("/api/health")
async def health():
    try:
        docs = db.list_documents()
        neo4j_ok = True
    except Exception:
        neo4j_ok = False

    ollama_models = await check_ollama_models()

    return {
        "status": "ok",
        "neo4j": neo4j_ok,
        "ollama_models": ollama_models,
        "indexed_documents": len(docs) if neo4j_ok else 0
    }