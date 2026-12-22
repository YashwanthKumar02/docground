"""Hybrid retrieval: permission filter -> BM25 + embeddings -> RRF -> cross-encoder rerank."""
import json
import re
from pathlib import Path

import numpy as np
from rank_bm25 import BM25Okapi

from .ingest import CAN_SEE, chunks

DATA = Path(__file__).resolve().parent.parent / "data"
EMBED_MODEL = "BAAI/bge-small-en-v1.5"
RERANK_MODEL = "Xenova/ms-marco-MiniLM-L-6-v2"
MODES = ("vector", "bm25", "hybrid", "hybrid_rerank")
CANDIDATES = 50          # per retriever, before fusion
RERANK_POOL = 20         # fused candidates the cross-encoder re-scores (CPU cost grows linearly)
ABSTAIN_BELOW = 2.5      # rerank logit: midpoint of the gap between unanswerable (max 1.9) and answerable (min 3.2) on the golden set; re-tune with eval/run.py --tune

_STOP = set("a an the of to in on for and or is are be by with how what do does i my can you it this that "
            "which when where why should from as at use using".split())


def tokenize(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9][a-z0-9._/-]*", text.lower()) if t not in _STOP]


def rrf(*rankings: list[int], k: int = 60) -> list[int]:
    score: dict[int, float] = {}
    for ranking in rankings:
        for rank, cid in enumerate(ranking, start=1):
            score[cid] = score.get(cid, 0.0) + 1 / (k + rank)
    return sorted(score, key=score.get, reverse=True)


def build(out: Path = DATA) -> None:
    """Embed every chunk once (run at Docker build time) and save chunks + vectors."""
    from fastembed import TextEmbedding
    cs = chunks()
    model = TextEmbedding(EMBED_MODEL)
    emb = np.array(list(model.passage_embed([c["text"] for c in cs], batch_size=64)), dtype=np.float32)
    emb /= np.linalg.norm(emb, axis=1, keepdims=True)
    out.mkdir(exist_ok=True)
    (out / "chunks.json").write_text(json.dumps(cs), encoding="utf-8")
    np.save(out / "emb.npy", emb)
    print(f"indexed {len(cs)} chunks -> {out}")


class Retriever:
    def __init__(self, data: Path = DATA):
        from fastembed import TextEmbedding
        from fastembed.rerank.cross_encoder import TextCrossEncoder
        self.chunks = json.loads((data / "chunks.json").read_text(encoding="utf-8"))
        self.emb = np.load(data / "emb.npy")
        self.bm25 = BM25Okapi([tokenize(c["text"]) for c in self.chunks])
        self.groups = np.array([c["group"] for c in self.chunks])
        self.embedder = TextEmbedding(EMBED_MODEL)
        self.reranker = TextCrossEncoder(RERANK_MODEL)

    def _top(self, scores: np.ndarray, n: int) -> list[int]:
        idx = np.argsort(-scores)[:n]
        return [int(i) for i in idx if np.isfinite(scores[i]) and scores[i] > 0]

    def search(self, query: str, group: str, mode: str = "hybrid_rerank", k: int = 5) -> dict:
        """Return {"hits": [...], "abstain": bool}. Chunks the group may not see never become candidates."""
        if group not in CAN_SEE or mode not in MODES:
            raise ValueError(f"bad group or mode: {group!r} {mode!r}")
        hidden = ~np.isin(self.groups, list(CAN_SEE[group]))

        vec_ids = bm_ids = []
        if mode != "bm25":
            q = next(iter(self.embedder.query_embed(query)))
            vec = self.emb @ (q / np.linalg.norm(q))
            vec[hidden] = -np.inf
            vec_ids = self._top(vec, CANDIDATES)
        if mode != "vector":
            bm = self.bm25.get_scores(tokenize(query))
            bm[hidden] = -np.inf
            bm_ids = self._top(bm, CANDIDATES)

        if mode == "vector":
            ranked = [(i, float(vec[i])) for i in vec_ids[:k]]
        elif mode == "bm25":
            ranked = [(i, float(bm[i])) for i in bm_ids[:k]]
        else:
            fused = rrf(bm_ids, vec_ids)
            if mode == "hybrid":
                ranked = [(i, 0.0) for i in fused[:k]]
            else:
                pool = fused[:RERANK_POOL]
                scores = list(self.reranker.rerank(query, [self.chunks[i]["text"] for i in pool]))
                ranked = sorted(zip(pool, map(float, scores)), key=lambda x: -x[1])[:k]

        hits = [{**self.chunks[i], "score": round(s, 3)} for i, s in ranked]
        abstain = not hits or (mode == "hybrid_rerank" and hits[0]["score"] < ABSTAIN_BELOW)
        return {"hits": hits, "abstain": abstain}


if __name__ == "__main__":
    build()
