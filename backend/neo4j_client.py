from neo4j import GraphDatabase
from langchain_ollama import OllamaEmbeddings
import hashlib
import os
from dotenv import load_dotenv

load_dotenv()

NEO4J_URI = os.getenv("NEO4J_URI", "neo4j://127.0.0.1:7687")
NEO4J_USER = os.getenv("NEO4J_USER", "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD", "neo4j1234")
EMBED_MODEL = "nomic-embed-text"

embeddings = OllamaEmbeddings(model=EMBED_MODEL)
driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))


def init_db():
    with driver.session() as session:
        session.run("""
            CREATE VECTOR INDEX chunk_embeddings IF NOT EXISTS
            FOR (c:Chunk) ON (c.embedding)
            OPTIONS {indexConfig: {
                `vector.dimensions`: 768,
                `vector.similarity_function`: 'cosine'
            }}
        """)
        session.run("""
            CREATE CONSTRAINT doc_id IF NOT EXISTS
            FOR (d:Document) REQUIRE d.id IS UNIQUE
        """)
        session.run("""
            CREATE CONSTRAINT chunk_id IF NOT EXISTS
            FOR (c:Chunk) REQUIRE c.id IS UNIQUE
        """)


def store_document_graph(filename: str, chunks: list[dict]):
    doc_id = hashlib.md5(filename.encode()).hexdigest()
    texts = [c["text"] for c in chunks]
    vectors = embeddings.embed_documents(texts)

    with driver.session() as session:
        session.run("""
            MERGE (d:Document {id: $id})
            SET d.filename = $filename, d.chunk_count = $count
        """, id=doc_id, filename=filename, count=len(chunks))

        prev_chunk_id = None
        for i, (chunk, vector) in enumerate(zip(chunks, vectors)):
            chunk_id = f"{doc_id}_chunk_{i}"

            session.run("""
                MERGE (c:Chunk {id: $id})
                SET c.text = $text,
                    c.index = $index,
                    c.doc_id = $doc_id,
                    c.filename = $filename,
                    c.embedding = $embedding
            """, id=chunk_id, text=chunk["text"], index=i,
                doc_id=doc_id, filename=filename, embedding=vector)

            session.run("""
                MATCH (d:Document {id: $doc_id})
                MATCH (c:Chunk {id: $chunk_id})
                MERGE (d)-[:HAS_CHUNK]->(c)
            """, doc_id=doc_id, chunk_id=chunk_id)

            if prev_chunk_id:
                session.run("""
                    MATCH (prev:Chunk {id: $prev_id})
                    MATCH (curr:Chunk {id: $curr_id})
                    MERGE (prev)-[:NEXT_CHUNK]->(curr)
                """, prev_id=prev_chunk_id, curr_id=chunk_id)

            prev_chunk_id = chunk_id

    return doc_id


def retrieve_relevant_chunks(query: str, top_k: int = 5) -> list[dict]:
    query_vector = embeddings.embed_query(query)

    with driver.session() as session:
        result = session.run("""
            CALL db.index.vector.queryNodes('chunk_embeddings', $top_k, $embedding)
            YIELD node AS chunk, score
            RETURN chunk.id AS id,
                   chunk.text AS text,
                   chunk.filename AS filename,
                   chunk.index AS idx,
                   score
            ORDER BY score DESC
        """, top_k=top_k, embedding=query_vector)

        seed_chunks = result.data()
        if not seed_chunks:
            return []

        enriched = []
        seen_ids = set()

        for chunk in seed_chunks:
            chunk_id = chunk["id"]
            if chunk_id in seen_ids:
                continue
            seen_ids.add(chunk_id)

            neighbors = session.run("""
                MATCH (c:Chunk {id: $id})
                OPTIONAL MATCH (prev:Chunk)-[:NEXT_CHUNK]->(c)
                OPTIONAL MATCH (c)-[:NEXT_CHUNK]->(nxt:Chunk)
                RETURN prev.text AS prev_text,
                       c.text AS text,
                       nxt.text AS next_text,
                       c.filename AS filename,
                       c.index AS idx
            """, id=chunk_id).single()

            if neighbors:
                context_parts = []
                if neighbors["prev_text"]:
                    context_parts.append(f"[prev] {neighbors['prev_text']}")
                context_parts.append(neighbors["text"])
                if neighbors["next_text"]:
                    context_parts.append(f"[next] {neighbors['next_text']}")

                enriched.append({
                    "text": "\n".join(context_parts),
                    "filename": neighbors["filename"],
                    "score": chunk["score"],
                    "index": neighbors["idx"]
                })

        return enriched


def list_documents() -> list[dict]:
    with driver.session() as session:
        result = session.run("""
            MATCH (d:Document)
            RETURN d.id AS id, d.filename AS filename, d.chunk_count AS chunks
            ORDER BY d.filename
        """)
        return result.data()


def delete_document(doc_id: str) -> bool:
    with driver.session() as session:
        result = session.run("""
            MATCH (d:Document {id: $id})
            OPTIONAL MATCH (d)-[:HAS_CHUNK]->(c:Chunk)
            DETACH DELETE d, c
            RETURN count(c) AS deleted_chunks
        """, id=doc_id)
        data = result.single()
        return data is not None


def close():
    driver.close()