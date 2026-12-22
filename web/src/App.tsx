import { useEffect, useRef, useState } from 'react'
import { ask, getMeta, type Done, type Group, type Hit, type Meta, type Mode } from './api'
import Evals from './Evals'
import { Depth, Mark } from './chart'

const GROUPS: { id: Group; label: string; sees: string }[] = [
  { id: 'public', label: 'Public', sees: 'Concepts pages only' },
  { id: 'ops', label: 'Ops', sees: 'Concepts and task guides' },
  { id: 'admin', label: 'Admin', sees: 'Everything, including cluster setup' },
]
const CAN_SEE: Record<Group, Group[]> = { public: ['public'], ops: ['public', 'ops'], admin: ['public', 'ops', 'admin'] }
const MODES: { id: Mode; label: string }[] = [
  { id: 'hybrid_rerank', label: 'Hybrid + rerank' },
  { id: 'hybrid', label: 'Hybrid (keyword + meaning)' },
  { id: 'vector', label: 'Meaning only (embeddings)' },
  { id: 'bm25', label: 'Keywords only (BM25)' },
]
const EXAMPLES: { q: string; hint: string; group?: Group }[] = [
  { q: 'Are Kubernetes Secrets encrypted by default?', hint: 'A cited answer' },
  { q: 'How do I safely drain a node before maintenance?', hint: 'Try it as Public, then as Ops', group: 'public' },
  { q: 'What happens when a container exceeds its memory limit?', hint: 'Answer from two pages' },
  { q: 'How do I bake sourdough bread?', hint: 'Not in the docs, so it declines' },
]

const cap = (t: string) => t[0].toUpperCase() + t.slice(1)

type Status = 'idle' | 'searching' | 'writing' | 'done' | 'error'

export default function App() {
  const [route, setRoute] = useState(location.hash)
  useEffect(() => {
    const on = () => setRoute(location.hash)
    addEventListener('hashchange', on)
    return () => removeEventListener('hashchange', on)
  }, [])
  const [meta, setMeta] = useState<Meta | null>(null)
  const [metaError, setMetaError] = useState('')
  useEffect(() => { getMeta().then(setMeta, (e) => setMetaError(e.message)) }, [])

  return (
    <div className="shell">
      <header className="top">
        <div className="top-in">
          <a className="brand" href="#/"><Mark />DocGround</a>
          <nav aria-label="Pages">
            <a href="#/" aria-current={route !== '#/evals' ? 'page' : undefined}>Ask</a>
            <a href="#/evals" aria-current={route === '#/evals' ? 'page' : undefined}>How well it works</a>
          </nav>
          <span className="top-meta">Cited answers from the Kubernetes docs</span>
        </div>
      </header>
      <div className="page">
        {metaError && <p className="notice error" role="alert">{metaError}</p>}
        {meta && !meta.llm && (
          <p className="notice"><b>Evidence only.</b> Written answers are paused right now, so you will see the passages search found, without an answer.</p>
        )}
        {meta?.passcode_required && <Passcode />}
        {route === '#/evals' ? <Evals /> : <Ask meta={meta} />}
      </div>
      <footer className="foot">
        <div className="foot-in">
          Answers come only from the <a href="https://kubernetes.io/docs/">Kubernetes documentation</a> (CC BY 4.0),
          copied December 2026. Access groups are simulated for the demo.
        </div>
      </footer>
    </div>
  )
}

function Passcode() {
  const [value, setValue] = useState(localStorage.getItem('docground-passcode') ?? '')
  return (
    <label className="passcode">
      Demo passcode
      <input
        className="field"
        type="password"
        value={value}
        onChange={(e) => {
          setValue(e.target.value)
          localStorage.setItem('docground-passcode', e.target.value)
        }}
      />
    </label>
  )
}

function Ask({ meta }: { meta: Meta | null }) {
  const [question, setQuestion] = useState('')
  const [asked, setAsked] = useState('')
  const [group, setGroup] = useState<Group>('public')
  const [mode, setMode] = useState<Mode>('hybrid_rerank')
  const [status, setStatus] = useState<Status>('idle')
  const [hits, setHits] = useState<Hit[]>([])
  const [text, setText] = useState('')
  const [done, setDone] = useState<Done | null>(null)
  const [error, setError] = useState('')
  const [active, setActive] = useState<number | null>(null)
  const abort = useRef<AbortController | null>(null)

  async function run(q: string, g = group, m = mode) {
    if (q.trim().length < 3) return
    abort.current?.abort()
    const ctrl = new AbortController()
    abort.current = ctrl
    setAsked(q); setStatus('searching'); setHits([]); setText(''); setDone(null); setError(''); setActive(null)
    try {
      await ask({ question: q, group: g, mode: m }, {
        retrieval: (d) => { setHits(d.hits); setStatus('writing') },
        delta: (t) => setText((s) => s + t),
        done: (d) => { setDone(d); if (d.text) setText(d.text); setStatus('done') },
      }, ctrl.signal)
    } catch (e) {
      if (!ctrl.signal.aborted) { setError((e as Error).message); setStatus('error') }
    }
  }

  function switchGroup(g: Group) {
    setGroup(g)
    if (asked) run(asked, g)
  }

  const cited = new Set(done?.citations ?? [])
  const showCard = (n: number) => {
    setActive(n)
    document.getElementById(`ev-${n}`)?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
  }

  const g = GROUPS.find((x) => x.id === group)!
  const hidden = GROUPS.filter((x) => !CAN_SEE[group].includes(x.id))

  return (
    <main className="ask">
      <section className="qbar" aria-label="Question">
        <form onSubmit={(e) => { e.preventDefault(); run(question) }} className="qform">
          <label htmlFor="q" className="ctl-label">Ask the Kubernetes docs</label>
          <div className="qrow">
            <input
              id="q"
              className="field q"
              value={question}
              maxLength={500}
              autoComplete="off"
              placeholder="How do I roll back a Deployment?"
              onChange={(e) => setQuestion(e.target.value)}
            />
            <button type="submit" className="btn" disabled={question.trim().length < 3 || status === 'searching'}>Ask</button>
          </div>
        </form>
        <div className="qopt">
          <span className="ctl-label" id="group-label">Reading as</span>
          <div className="seg" role="radiogroup" aria-labelledby="group-label">
            {GROUPS.map((x) => (
              <label key={x.id} className={`g-${x.id}`}>
                <input type="radio" name="group" checked={group === x.id} onChange={() => switchGroup(x.id)} />
                <span className="swatch" aria-hidden="true" />{x.label}
              </label>
            ))}
          </div>
        </div>
        <label className="qopt">
          <span className="ctl-label">Retrieval method</span>
          <select className="field" value={mode} onChange={(e) => { const m = e.target.value as Mode; setMode(m); if (asked) run(asked, group, m) }}>
            {MODES.map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}
          </select>
        </label>
        <p className="sees fine"><span className={`swatch g-${group}`} aria-hidden="true" /> {g.label} can read: {g.sees.toLowerCase()}.</p>
      </section>

      {status === 'idle' ? (
        <div className="split">
          <section className="intro" aria-label="Example questions">
            <h1>Answers you can check.</h1>
            <p className="lede">
              Every sentence points to the passage it came from, and you only get answers from pages your access
              group may read. When the docs do not cover a question, it says so instead of guessing.
            </p>
            <h2 className="pane-title">Try one</h2>
            <ul className="list examples">
              {EXAMPLES.map((ex) => (
                <li key={ex.q}>
                  <button type="button" onClick={() => {
                    setQuestion(ex.q)
                    if (ex.group) setGroup(ex.group)
                    run(ex.q, ex.group ?? group)
                  }}>
                    <span className="ex-q">{ex.q}</span>
                    <span className="ex-hint">{ex.hint}</span>
                  </button>
                </li>
              ))}
            </ul>
          </section>
          <aside className="legend" aria-label="How to read the results">
            <h2 className="pane-title">How to read an answer</h2>
            <dl>
              <div><dt><span className="cite" aria-hidden="true">1</span></dt><dd>A citation. Click it to jump to the passage that supports the sentence.</dd></div>
              <div><dt><Depth value={0.8} label="Relevance" figure="6.4" /></dt><dd>How well a passage matches, scored by a cross-encoder reranker. Deeper blue is closer.</dd></div>
              <div><dt><span className="fence mini" aria-hidden="true" /></dt><dd>A restricted area. Pages your group may not read are removed before search, so they never reach the model.</dd></div>
              <div><dt><span className="stamp mag">Not in the docs</span></dt><dd>When nothing scores high enough, it declines without calling the model.</dd></div>
            </dl>
            {meta && <p className="fine"><span className="fig">{meta.chunks.toLocaleString()}</span> passages indexed. Model <span className="fig">{meta.model}</span>.</p>}
          </aside>
        </div>
      ) : (
        <div className="split">
          <article className="answer" aria-live="polite" aria-busy={status === 'searching' || status === 'writing'}>
            <h1 className="asked">{asked}</h1>
            {status === 'searching' && <p className="working">Searching {g.sees.toLowerCase()}</p>}
            {status === 'writing' && !text && <p className="working">Writing an answer from {hits.length} passages</p>}
            {error && <p className="notice error" role="alert">{error}</p>}
            {text && <Prose text={text} onCite={showCard} />}
            {done?.note && <p className="note">{done.note}</p>}
            {done && (
              <div className="receipt">
                {done.mode === 'llm' && <><span className="stamp ink">Answered</span><span className="fine">Cited {done.citations.length} of {hits.length} passages. Cost <span className="fig">${done.cost_usd.toFixed(4)}</span>.</span></>}
                {done.mode === 'abstain' && <><span className="stamp mag">Not in the docs</span><span className="fine">No model call: the best passage was not relevant enough.</span></>}
                {done.mode === 'extractive' && <><span className="stamp soft">Evidence only</span><span className="fine">The passages search found are on the right.</span></>}
              </div>
            )}
          </article>

          <aside className="evidence" aria-label="Retrieved passages">
            <div className="pane-head">
              <h2>Evidence</h2>
              {hits.length > 0 && <span className="fig">{hits.length} passages</span>}
            </div>
            {hidden.length > 0 && (
              <div className="fence">
                <span className="fence-title">Restricted for {g.label}</span>
                <p>{cap(hidden.map((x) => x.id === 'ops' ? 'task guides' : 'cluster setup pages').join(' and '))} were removed before search, so they cannot appear in an answer.</p>
              </div>
            )}
            {hits.length === 0 && status === 'done' && <p className="fine">Nothing your group can read matched this question.</p>}
            <ol className="list cards">
              {hits.map((h) => (
                <li key={h.n} id={`ev-${h.n}`} className="card" data-cited={cited.has(h.n)} data-active={active === h.n}>
                  <div className="card-head">
                    <span className="num fig">{h.n}</span>
                    <span className="where"><strong>{h.title}</strong>{h.section && <span className="sect">{h.section}</span>}</span>
                    <span className={`tag g-${h.group}`}><span className="swatch" aria-hidden="true" />{h.group}</span>
                  </div>
                  <Score value={h.score} mode={mode} />
                  <p className="snippet">{h.snippet}</p>
                  <a href={h.url} target="_blank" rel="noreferrer">Open on kubernetes.io</a>
                </li>
              ))}
            </ol>
          </aside>
        </div>
      )}
    </main>
  )
}

function Score({ value, mode }: { value: number; mode: Mode }) {
  if (mode === 'hybrid') return <p className="depth-label">Ranked by fusing keyword and meaning search</p>
  // Rerank logits run about -11..10; map -5..10 onto the four bands so strong and weak matches differ.
  const pct = mode === 'hybrid_rerank' ? Math.min(1, Math.max(0, (value + 5) / 15)) : mode === 'vector' ? value : Math.min(value / 25, 1)
  const label = mode === 'hybrid_rerank' ? 'Relevance' : mode === 'vector' ? 'Cosine similarity' : 'BM25 score'
  return <Depth value={pct} label={label} figure={value.toFixed(2)} />
}

/** Paragraphs, fenced code and inline code, with [n] turned into citation buttons. */
function Prose({ text, onCite }: { text: string; onCite: (n: number) => void }) {
  const blocks = text.split(/```[a-z]*\n?/)
  return (
    <div className="prose">
      {blocks.map((b, i) => i % 2 === 1
        ? <pre key={i}><code>{b.trim()}</code></pre>
        : b.split(/\n{2,}/).filter((p) => p.trim()).map((p, j) => (
          <p key={`${i}-${j}`}>
            {p.split(/(\[\d+\]|`[^`]+`)/).map((part, k) => {
              const m = /^\[(\d+)\]$/.exec(part)
              if (m) return <button key={k} type="button" className="cite" onClick={() => onCite(+m[1])} aria-label={`Show passage ${m[1]}`}>{m[1]}</button>
              if (/^`[^`]+`$/.test(part)) return <code key={k}>{part.slice(1, -1)}</code>
              return part
            })}
          </p>
        )))}
    </div>
  )
}
