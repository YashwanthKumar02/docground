export type Group = 'public' | 'ops' | 'admin'
export type Mode = 'vector' | 'bm25' | 'hybrid' | 'hybrid_rerank'

export interface Hit {
  n: number
  title: string
  section: string
  url: string
  group: Group
  score: number
  snippet: string
}

export interface Done {
  mode: 'llm' | 'abstain' | 'extractive' | 'error'
  citations: number[]
  cost_usd: number
  note: string
  text?: string
}

export interface Meta {
  groups: Record<Group, Group[]>
  llm: boolean
  passcode_required: boolean
  model: string
  chunks: number
}

const passcode = () => localStorage.getItem('docground-passcode') ?? ''

export async function getMeta(): Promise<Meta> {
  const r = await fetch('/api/meta')
  if (!r.ok) throw new Error(`The server is not ready (${r.status}). Try again in a moment.`)
  return r.json()
}

export async function getEvals() {
  const r = await fetch('/api/evals')
  if (!r.ok) throw new Error('No eval results have been published yet.')
  return r.json()
}

/** POST a question and call the handlers as server-sent events arrive. */
export async function ask(
  body: { question: string; group: Group; mode: Mode },
  on: { retrieval: (d: { abstain: boolean; hits: Hit[] }) => void; delta: (t: string) => void; done: (d: Done) => void },
  signal: AbortSignal,
) {
  const r = await fetch('/api/ask', {
    method: 'POST',
    headers: { 'content-type': 'application/json', 'x-demo-passcode': passcode() },
    body: JSON.stringify(body),
    signal,
  })
  if (!r.ok) {
    const detail = await r.json().then((j) => j.detail, () => '')
    throw new Error(
      r.status === 429 ? `You have reached the demo limit: ${detail}. Try again later.`
        : r.status === 401 ? 'This demo needs a passcode. Enter it at the top of the page.'
          : `The question could not be sent (${r.status}${detail ? `: ${typeof detail === 'string' ? detail : 'invalid input'}` : ''}).`,
    )
  }
  const reader = r.body!.pipeThrough(new TextDecoderStream()).getReader()
  let buf = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    buf += value
    let i
    while ((i = buf.indexOf('\n\n')) !== -1) {
      const block = buf.slice(0, i)
      buf = buf.slice(i + 2)
      const event = /^event: (.*)$/m.exec(block)?.[1]
      const data = JSON.parse(/^data: (.*)$/m.exec(block)?.[1] ?? '{}')
      if (event === 'retrieval') on.retrieval(data)
      else if (event === 'delta') on.delta(data.text)
      else if (event === 'done') on.done(data)
    }
  }
}
