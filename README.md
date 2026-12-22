---
title: DocGround
emoji: 📘
colorFrom: blue
colorTo: yellow
sdk: docker
app_port: 7860
pinned: false
license: mit
short_description: Cited, permission-aware answers from the Kubernetes docs
---

# DocGround

Ask questions about the Kubernetes documentation and get answers that cite the exact passages they came
from. Each user only gets answers from pages their access group may read, and when the docs do not cover
a question, it says so instead of guessing. A CI job runs a 100-question eval on every change.


![DocGround answer with evidence panel](docs/screenshot.png)
<sub>Screenshot taken without an API key (evidence-only mode); replace it with a live cited answer.</sub>

## What it does

- **Hybrid retrieval.** BM25 keyword search and embedding search (`bge-small-en-v1.5`) are merged with
  reciprocal rank fusion, then a cross-encoder (`ms-marco-MiniLM-L-6-v2`) reranks the top 20.
- **Permission filtering before search.** Documents carry an access group (`concepts` = public,
  `tasks` = ops, `setup` = admin). Chunks a user may not read are masked out before ranking, so they can
  never reach the model. The prompt is not the security boundary.
- **Abstention.** If the best reranker score is below a tuned threshold, it answers "not found"
  without calling the model at all.
- **Checked citations.** The model cites passages inline as `[n]`. Any number that does not match a
  retrieved passage is removed before the answer is shown.
- **Streaming UI.** The evidence appears first, then the answer streams in. Clicking a citation
  highlights its passage. Switching access group re-runs the question so you can watch answers change.
- **Demo protection.** Per-IP rate limit, a daily spend cap that falls back to evidence-only mode,
  and an optional passcode.

## Architecture

```
question ─► permission mask ─► BM25 top-50 ┐
                             └► vector top-50 ┴► RRF ─► rerank top-20 ─► top 5
                                                                          │
                     score < threshold? ── yes ─► "not found" (no model call)
                                          no  ─► Claude (streamed, cites [n]) ─► citation check ─► UI
```

| Piece | Code |
|---|---|
| Ingestion: heading-aware chunks with title/section prefix | `docground/ingest.py` |
| Index build and hybrid retrieval | `docground/retrieve.py` |
| Prompt, streaming, citation checks | `docground/answer.py` |
| Rate limit, spend cap, passcode | `docground/guard.py` |
| API (server-sent events) and static UI | `docground/app.py` |
| React UI | `web/src/` |
| Golden set and eval runner | `eval/` |

## Results

Measured on `eval/golden.jsonl`: 60 answerable questions with known source pages, 20 off-topic
questions, and 20 questions whose answers live only in pages a public reader may not see.

| Retrieval method | Recall@5 | MRR | Passages leaked | Median latency (CPU) |
|---|---|---|---|---|
| Embeddings only | 98.3% | 0.901 | 0 | 12 ms |
| BM25 only | 96.7% | 0.838 | 0 | 12 ms |
| Hybrid (RRF) | **100%** | 0.895 | 0 | 24 ms |
| Hybrid + rerank | 98.3% | 0.858 | 0 | 1,158 ms |

| Abstention (threshold 2.5) | |
|---|---|
| Answerable questions still answered | 100% |
| Off-topic questions declined without a model call | 100% |
| Restricted questions declined outright | 35% (the rest get answers from public concept pages, which is allowed) |

**What I learned from this table.** On this golden set, hybrid retrieval beats either retriever
alone, but the reranker does *not* improve recall. The questions are fairly direct, so first-stage
retrieval already finds the page. The reranker earns its 1.1 s mainly as the **abstention signal**. Its
scores separate answerable questions (minimum 3.2) from off-topic ones (maximum 1.9) cleanly, which
cosine similarity did not. A harder, paraphrased question set is the next step to test whether
reranking helps ranking too. The threshold was tuned on these same 40 negative questions, so treat the
100% as optimistic.

Answer quality (faithfulness via an LLM judge, citation validity, abstention wording) is produced by
`python -m eval.run --llm` and shown on the app's *How well it works* page once run.

## Run it

```bash
# Docker (builds the index and downloads both models at build time)
docker build -t docground .
docker run -p 7860:7860 -e ANTHROPIC_API_KEY=sk-ant-... docground
# open http://localhost:7860
```

Without a key, the app still runs in evidence-only mode.

Local development:

```bash
python -m venv .venv && .venv/Scripts/activate      # source .venv/bin/activate on macOS/Linux
pip install -r requirements.txt pytest httpx
python -m docground.retrieve                        # build the index (~5 min on CPU)
uvicorn docground.app:app --port 8000
cd web && npm install && npm run dev                # http://localhost:5173, proxies /api to :8000
pytest -q tests
python -m eval.run --tune                           # retrieval eval + threshold sweep
```

| Environment variable | Default | Purpose |
|---|---|---|
| `ANTHROPIC_API_KEY` | none | Model access. Without it, evidence-only mode |
| `DAILY_BUDGET_USD` | `2.00` | Spend cap per day; above it the app switches to evidence-only mode |
| `RATE_LIMIT_PER_HOUR` | `20` | Questions per IP per hour |
| `DEMO_PASSCODE` | none | If set, the UI asks for it |

## Limitations

- Rate limit and spend cap live in memory: they reset on restart and are per instance.
- The golden set is small (100 questions) and was written by one person; the threshold is tuned on it.
- Access groups are simulated by folder. A real deployment would read ACLs from the source system and
  re-index on change.
- Reranking runs on CPU and dominates latency.

## Credits

Corpus: the [Kubernetes documentation](https://github.com/kubernetes/website), CC BY 4.0,
copyright The Kubernetes Authors (see `corpus/NOTICE.md`). Model: Claude Opus 5.5 via the Anthropic API.
