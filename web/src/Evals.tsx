import { useEffect, useState } from 'react'
import { getEvals } from './api'

interface Row { mode: string; recall_at_5: number; mrr: number; leaks: number; p50_ms: number }
interface Results {
  run_at: string
  cases: Record<string, number>
  retrieval: Row[]
  abstention: { threshold: number; answerable_answered: number; unanswerable_abstained: number; restricted_abstained: number }
  answers?: Record<string, number | string>
}

const MODE_NAMES: Record<string, string> = {
  vector: 'Meaning only (embeddings)', bm25: 'Keywords only (BM25)',
  hybrid: 'Hybrid (reciprocal rank fusion)', hybrid_rerank: 'Hybrid + cross-encoder rerank',
}
const pct = (x: number) => `${(x * 100).toFixed(1)}%`

export default function Evals() {
  const [r, setR] = useState<Results | null>(null)
  const [error, setError] = useState('')
  useEffect(() => { getEvals().then(setR, (e) => setError(e.message)) }, [])

  if (error) return <main className="doc"><p className="notice error">{error}</p></main>
  if (!r) return <main className="doc"><p className="working">Loading results</p></main>
  const best = Math.max(...r.retrieval.map((x) => x.recall_at_5))

  return (
    <main className="doc">
      <h1>How well it works</h1>
      <p className="lede">
        Measured on {r.cases.answerable + r.cases.unanswerable + r.cases.restricted} fixed questions:{' '}
        {r.cases.answerable} the docs answer, {r.cases.unanswerable} they do not, and {r.cases.restricted} whose
        answers sit in pages a public reader may not see. The same run gates every change in CI.
        Last run {new Date(r.run_at).toLocaleString()}.
      </p>

      <h2>Finding the right page</h2>
      <p>Recall@5: how often a page that answers the question is in the top five passages. MRR: how high the first one ranks (1.0 means always first).</p>
      <div className="table-wrap">
        <table>
          <thead><tr><th scope="col">Retrieval method</th><th scope="col">Recall@5</th><th scope="col">MRR</th><th scope="col">Passages leaked</th><th scope="col">Median time</th></tr></thead>
          <tbody>
            {r.retrieval.map((x) => (
              <tr key={x.mode}>
                <th scope="row">{MODE_NAMES[x.mode] ?? x.mode}</th>
                <td data-best={x.recall_at_5 === best}>{pct(x.recall_at_5)}</td>
                <td>{x.mrr.toFixed(3)}</td>
                <td className={x.leaks ? 'bad' : 'good'}>{x.leaks}</td>
                <td>{x.p50_ms} ms</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <h2>Knowing when to say no</h2>
      <p>If the best passage scores below {r.abstention.threshold} on the reranker, it answers “not found” without calling the model.</p>
      <div className="table-wrap">
        <table>
          <tbody>
            <tr><th scope="row">Answerable questions that still get an answer</th><td>{pct(r.abstention.answerable_answered)}</td></tr>
            <tr><th scope="row">Off-topic questions it declines</th><td>{pct(r.abstention.unanswerable_abstained)}</td></tr>
            <tr><th scope="row">Restricted questions it declines outright</th><td>{pct(r.abstention.restricted_abstained)}</td></tr>
          </tbody>
        </table>
      </div>
      <p className="fine">
        Restricted questions often still get an answer from the public concept pages, which is allowed. What must
        never happen is a restricted passage reaching the model: that is the “passages leaked” column, and it is
        enforced by filtering before search, not by the prompt.
      </p>

      <h2>Answer quality</h2>
      {r.answers ? (
        <div className="table-wrap">
          <table>
            <tbody>
              <tr><th scope="row">Answers fully supported by their passages (LLM judge)</th><td>{pct(Number(r.answers.faithfulness))}</td></tr>
              <tr><th scope="row">Answers with at least one citation</th><td>{pct(Number(r.answers.answers_with_citations))}</td></tr>
              <tr><th scope="row">Answers whose citations all point at real passages</th><td>{pct(Number(r.answers.citations_all_valid))}</td></tr>
              <tr><th scope="row">Unanswerable and restricted questions answered “not found”</th><td>{pct(Number(r.answers.abstention_accuracy))}</td></tr>
              <tr><th scope="row">Cost of this eval run</th><td>${Number(r.answers.eval_cost_usd).toFixed(2)}</td></tr>
            </tbody>
          </table>
        </div>
      ) : (
        <p>The answer-quality run needs model access and has not been published yet. Retrieval numbers above need no model.</p>
      )}
    </main>
  )
}
