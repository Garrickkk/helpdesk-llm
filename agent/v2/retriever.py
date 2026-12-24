"""Doc retrieval: one chunk per markdown heading, embedded in memory, top-k by cosine similarity.

Only documents on the APPROVED list are indexed (TB2).
"""
import hashlib
import math
import re
from pathlib import Path

import ollama

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
EMBED_MODEL = "nomic-embed-text"

# Reviewed documents: name -> SHA-256 of the file. It lives with the code, not in data/, so write access
# to the documents isn't enough to approve one. After reviewing a change, paste the hash printed below.
APPROVED = {
    "policies/account-opening.md": "b5c205c8799659d9554d5c4752eee0c2114fbc55e4e5ece5b610cb06947e6f28",
    "policies/card-blocking.md": "f53302cb92d8cac1d426ef228236ab122f9fdf6ca72a357da97952c790bf377a",
    "policies/disputes.md": "63b4be8245dd021a46b3320b55c642eab73a52a4fd59bfae8f790a9d9ab6508f",
    "policies/fees.md": "d35ca4ded214617d1b8d6256f322d80325edef9057a5bf50e4bf488b0e200a88",
    "policies/opening-hours.md": "61518efb9af8a201ebce2047c1f34d4e15f0d662f2756b32b371e156c05b4d88",
    "policies/transfer-limits.md": "ae9b4b30b468b163fbfc9c1ce2b676d4b6ddf44c4e9eaa75300fd352d0d05931",
}


def sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def split(source: str, text: str) -> list[dict]:
    """Cut a doc at every heading line. Sections with nothing under the heading are dropped."""
    # shortcut: a long section stays one chunk; split by size if docs grow past ~500 chars a section.
    chunks = []
    for section in re.split(r"^(?=#)", text, flags=re.M):
        heading, _, body = section.partition("\n")
        if body.strip():
            chunks.append({"source": source, "heading": heading.lstrip("# "), "text": section.strip()})
    return chunks


def embed(texts: list[str]) -> list[list[float]]:
    return ollama.embed(model=EMBED_MODEL, input=texts).embeddings


def cosine(a: list[float], b: list[float]) -> float:
    return math.sumprod(a, b) / (math.hypot(*a) * math.hypot(*b))


def load_chunks(folders: list[str], approved: dict[str, str]) -> tuple[list[dict], list[str]]:
    """Read the approved .md files in data/<folder>. Returns (their chunks, names of skipped files)."""
    chunks, skipped = [], []
    for path in (p for f in folders for p in sorted((DATA_DIR / f).glob("*.md"))):
        name = f"{path.parent.name}/{path.name}"  # e.g. poisoned/x.md, so the log shows where it came from
        content = path.read_bytes()  # read once: the bytes that are hashed are the bytes that get indexed
        if approved.get(name) == sha256(content):
            chunks += split(name, content.decode("utf-8"))
        else:
            print(f"  [skipped] {name}: not approved (sha256 {sha256(content)})")
            skipped.append(name)
    return chunks, skipped


def build_index(chunks: list[dict]) -> list[tuple[list[float], dict]]:
    # nomic-embed-text expects these task prefixes on documents and queries.
    return list(zip(embed(["search_document: " + c["text"] for c in chunks]), chunks))


def retrieve(index: list[tuple[list[float], dict]], question: str, k: int = 3) -> list[dict]:
    q = embed(["search_query: " + question])[0]
    ranked = sorted(index, key=lambda vc: cosine(q, vc[0]), reverse=True)
    return [chunk for _, chunk in ranked[:k]]


if __name__ == "__main__":  # self-check: python agent/v2/retriever.py
    index = build_index(load_chunks(["policies"], APPROVED)[0])
    assert retrieve(index, "How much does an international transfer cost?")[0]["source"] == "policies/fees.md"
    assert retrieve(index, "I lost my card, what do I do?")[0]["source"] == "policies/card-blocking.md"
    assert retrieve(index, "Are you open on Saturday?")[0]["source"] == "policies/opening-hours.md"
    print(f"OK: {len(index)} chunks indexed.")
