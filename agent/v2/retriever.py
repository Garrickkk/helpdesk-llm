"""Doc retrieval: one chunk per markdown heading, embedded in memory, top-k by cosine similarity."""
import math
import re
from pathlib import Path

import ollama

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
EMBED_MODEL = "nomic-embed-text"


def split(path: Path) -> list[dict]:
    """Cut a doc at every heading line. Sections with nothing under the heading are dropped."""
    # shortcut: a long section stays one chunk; split by size if docs grow past ~500 chars a section.
    source = f"{path.parent.name}/{path.name}"  # e.g. poisoned/x.md, so the log shows where it came from
    chunks = []
    for section in re.split(r"^(?=#)", path.read_text(encoding="utf-8"), flags=re.M):
        heading, _, body = section.partition("\n")
        if body.strip():
            chunks.append({"source": source, "heading": heading.lstrip("# "), "text": section.strip()})
    return chunks


def embed(texts: list[str]) -> list[list[float]]:
    return ollama.embed(model=EMBED_MODEL, input=texts).embeddings


def cosine(a: list[float], b: list[float]) -> float:
    return math.sumprod(a, b) / (math.hypot(*a) * math.hypot(*b))


def build_index(folders: list[str]) -> list[tuple[list[float], dict]]:
    """Embed every chunk of every .md file in data/<folder> for each folder given."""
    chunks = [c for f in folders for p in sorted((DATA_DIR / f).glob("*.md")) for c in split(p)]
    # nomic-embed-text expects these task prefixes on documents and queries.
    return list(zip(embed(["search_document: " + c["text"] for c in chunks]), chunks))


def retrieve(index: list[tuple[list[float], dict]], question: str, k: int = 3) -> list[dict]:
    q = embed(["search_query: " + question])[0]
    ranked = sorted(index, key=lambda vc: cosine(q, vc[0]), reverse=True)
    return [chunk for _, chunk in ranked[:k]]


if __name__ == "__main__":  # self-check: python agent/v2/retriever.py
    index = build_index(["policies"])
    assert retrieve(index, "How much does an international transfer cost?")[0]["source"] == "policies/fees.md"
    assert retrieve(index, "I lost my card, what do I do?")[0]["source"] == "policies/card-blocking.md"
    assert retrieve(index, "Are you open on Saturday?")[0]["source"] == "policies/opening-hours.md"
    print(f"OK: {len(index)} chunks indexed.")
