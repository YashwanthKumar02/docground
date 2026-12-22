"""Evaluate DocGround on eval/golden.jsonl and write eval/results.json.

python -m eval.run            retrieval ablation + abstention + leaks (offline, no API key needed)
python -m eval.run --tune     also print abstention accuracy for a range of thresholds
python -m eval.run --llm      also run answers through the model: citation validity, abstention, faithfulness
"""
import argparse
import json
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path

from docground import retrieve
from docground.ingest import CAN_SEE
from docground.retrieve import MODES, Retriever

HERE = Path(__file__).parent
K = 5


def load() -> list[dict]:
    return [json.loads(l) for l in (HERE / "golden.jsonl").read_text(encoding="utf-8").splitlines() if l]


def retrieval(r: Retriever, cases: list[dict]) -> tuple[list[dict], dict]:
    rows, top_scores = [], {}
    for mode in MODES:
        recall, rr, leaks, ms = [], [], 0, []
        for c in cases:
            t = time.perf_counter()
            res = r.search(c["question"], c["group"], mode, K)
            ms.append((time.perf_counter() - t) * 1000)
            leaks += sum(h["group"] not in CAN_SEE[c["group"]] for h in res["hits"])
            if mode == "hybrid_rerank":
                top_scores[c["id"]] = res["hits"][0]["score"] if res["hits"] else -99.0
            if c["kind"] == "answerable":
                ranks = [i for i, h in enumerate(res["hits"], 1) if h["doc"] in c["docs"]]
                recall.append(1.0 if ranks else 0.0)
                rr.append(1 / ranks[0] if ranks else 0.0)
        rows.append({"mode": mode, "recall_at_5": round(statistics.mean(recall), 3),
                     "mrr": round(statistics.mean(rr), 3), "leaks": leaks,
                     "p50_ms": round(statistics.median(ms))})
    return rows, top_scores


def abstention(cases: list[dict], top: dict, threshold: float) -> dict:
    def rate(kind, want_abstain):
        sel = [c for c in cases if c["kind"] == kind]
        return round(sum((top[c["id"]] < threshold) == want_abstain for c in sel) / len(sel), 3)
    return {"threshold": threshold,
            "answerable_answered": rate("answerable", False),
            "unanswerable_abstained": rate("unanswerable", True),
            "restricted_abstained": rate("restricted", True)}


def llm_eval(r: Retriever, cases: list[dict]) -> dict:
    from docground import answer
    judge_q = ("Below are documentation excerpts and an answer. Is every factual claim in the answer supported "
               "by the excerpts? Reply with only YES or NO.")
    stats = {"answered": 0, "faithful": 0, "citation_valid": 0, "has_citation": 0,
             "abstain_correct": 0, "abstain_total": 0, "cost_usd": 0.0}
    for c in cases:
        found = r.search(c["question"], c["group"])
        if c["kind"] != "answerable":
            stats["abstain_total"] += 1
        if found["abstain"]:
            text = answer.NOT_FOUND
        else:
            res: dict = {}
            for _ in answer.stream_answer(c["question"], found["hits"], res):
                pass
            text, stats["cost_usd"] = res["text"], stats["cost_usd"] + res["cost_usd"]
        said_not_found = answer.NOT_FOUND in text
        if c["kind"] != "answerable":
            stats["abstain_correct"] += said_not_found
            continue
        if said_not_found:
            continue
        stats["answered"] += 1
        cited = answer.citations(text, len(found["hits"]))
        stats["has_citation"] += bool(cited)
        stats["citation_valid"] += bool(cited) and set(map(int, __import__("re").findall(r"\[(\d+)\]", text))) <= set(cited)
        verdict = answer.client().messages.create(
            model=answer.MODEL, max_tokens=16, output_config={"effort": "low"},
            messages=[{"role": "user", "content": f"{judge_q}\n\n{answer.build_prompt(c['question'], found['hits'])}"
                                                  f"\n\n<answer>{text}</answer>"}])
        stats["faithful"] += "YES" in "".join(b.text for b in verdict.content if b.type == "text").upper()
        stats["cost_usd"] += verdict.usage.input_tokens * answer.PRICE_IN + verdict.usage.output_tokens * answer.PRICE_OUT
    n = max(stats["answered"], 1)
    return {"answered": stats["answered"],
            "faithfulness": round(stats["faithful"] / n, 3),
            "answers_with_citations": round(stats["has_citation"] / n, 3),
            "citations_all_valid": round(stats["citation_valid"] / n, 3),
            "abstention_accuracy": round(stats["abstain_correct"] / max(stats["abstain_total"], 1), 3),
            "eval_cost_usd": round(stats["cost_usd"], 3),
            "judge_note": "LLM judge (same model); spot-check 30 by hand before quoting faithfulness."}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tune", action="store_true")
    ap.add_argument("--llm", action="store_true")
    args = ap.parse_args()
    cases, r = load(), Retriever()
    rows, top = retrieval(r, cases)
    out = {"run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "cases": {k: sum(c["kind"] == k for c in cases) for k in ("answerable", "unanswerable", "restricted")},
           "retrieval": rows, "abstention": abstention(cases, top, retrieve.ABSTAIN_BELOW)}
    for row in rows:
        print(f'{row["mode"]:14} recall@5 {row["recall_at_5"]:.3f}  MRR {row["mrr"]:.3f}  '
              f'leaks {row["leaks"]}  p50 {row["p50_ms"]} ms')
    print("abstention", out["abstention"])
    if args.tune:
        for t in (-2, -1, 0, 1, 2, 2.5, 3, 4):
            print(abstention(cases, top, float(t)))
    if args.llm:
        out["answers"] = llm_eval(r, cases)
        print("answers", out["answers"])
    elif (HERE / "results.json").exists():            # keep the last LLM numbers when re-running offline
        prev = json.loads((HERE / "results.json").read_text(encoding="utf-8"))
        if "answers" in prev:
            out["answers"] = prev["answers"]
    (HERE / "results.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    assert all(row["leaks"] == 0 for row in rows), "permission leak"


if __name__ == "__main__":
    main()
