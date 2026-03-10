import fitz  # PyMuPDF
from docx import Document
import os
import re


def parse_file(filepath: str, filename: str) -> list[dict]:
    ext = os.path.splitext(filename)[1].lower()

    if ext == ".pdf":
        text = _parse_pdf(filepath)
    elif ext == ".docx":
        text = _parse_docx(filepath)
    elif ext == ".txt":
        text = _parse_txt(filepath)
    else:
        raise ValueError(f"Unsupported file type: {ext}")

    chunks = _chunk_text(text)
    return chunks


def _parse_pdf(filepath: str) -> str:
    doc = fitz.open(filepath)
    text = ""
    for page in doc:
        text += page.get_text() + "\n"
    doc.close()
    return text.strip()


def _parse_docx(filepath: str) -> str:
    doc = Document(filepath)
    paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
    return "\n".join(paragraphs)


def _parse_txt(filepath: str) -> str:
    with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
        return f.read()


def _chunk_text(text: str, chunk_size: int = 500, overlap: int = 50) -> list[dict]:
    text = re.sub(r'\n{3,}', '\n\n', text)
    words = text.split()

    if not words:
        return []

    chunks = []
    start = 0

    while start < len(words):
        end = min(start + chunk_size, len(words))
        chunk_text = " ".join(words[start:end])

        if chunk_text.strip():
            chunks.append({"text": chunk_text})

        if end >= len(words):
            break

        start += chunk_size - overlap

    return chunks