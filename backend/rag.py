import httpx
from neo4j_client import retrieve_relevant_chunks

OLLAMA_BASE = "http://localhost:11434"

AVAILABLE_MODELS = {
    "qwen2.5:3b": "Qwen 2.5 (3B)",
    "gemma2:2b": "Gemma 2 (2B)"
}


def build_prompt(query: str, context_chunks: list[dict]) -> str:
    if not context_chunks:
        context = "No relevant documents found."
    else:
        context_parts = []
        for i, chunk in enumerate(context_chunks):
            context_parts.append(
                f"[Source {i+1}: {chunk['filename']}]\n{chunk['text']}"
            )
        context = "\n\n---\n\n".join(context_parts)

    prompt = f"""You are a helpful assistant. Answer the user's question based ONLY on the provided context below.
If the answer is not in the context, say "I couldn't find relevant information in the uploaded documents."
Always mention which source(s) you used at the end.

CONTEXT:
{context}

QUESTION:
{query}

ANSWER:"""
    return prompt


async def generate_response(query: str, model: str) -> dict:
    if model not in AVAILABLE_MODELS:
        model = "qwen2.5:3b"

    # Step 1: Retrieve chunks from Neo4j
    chunks = retrieve_relevant_chunks(query, top_k=4)

    # Step 2: Build prompt
    prompt = build_prompt(query, chunks)

    # Step 3: Generate with Ollama
    async with httpx.AsyncClient(timeout=120.0) as client:
        response = await client.post(
            f"{OLLAMA_BASE}/api/generate",
            json={
                "model": model,
                "prompt": prompt,
                "stream": False,
                "options": {
                    "temperature": 0.3,
                    "num_predict": 512
                }
            }
        )
        response.raise_for_status()
        data = response.json()

    answer = data.get("response", "").strip()
    sources = list({c["filename"] for c in chunks}) if chunks else []

    return {
        "answer": answer,
        "sources": sources,
        "model": model,
        "model_label": AVAILABLE_MODELS.get(model, model),
        "chunks_used": len(chunks)
    }


async def check_ollama_models() -> list[str]:
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(f"{OLLAMA_BASE}/api/tags")
            data = response.json()
            available = [m["name"] for m in data.get("models", [])]
            return available
    except Exception:
        return []