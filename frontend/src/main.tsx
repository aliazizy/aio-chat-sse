import {useEffect, useRef, useState} from 'react'
import {createRoot} from 'react-dom/client'
import {consumeSse, type Event} from './sse'
import './style.css'

type Turn = {id: string; question: string; answer: string; status: string}
type Conversation = {id: string; title: string}
type Source = {id: string; title: string; excerpt: string}

function App() {
  const [csrf, setCsrf] = useState('')
  const [conversations, setConversations] = useState<Conversation[]>([])
  const [selected, setSelected] = useState('')
  const [turns, setTurns] = useState<Turn[]>([])
  const [prompt, setPrompt] = useState('How should a hotel assistant handle a guest request to change the room temperature?')
  const [scenario, setScenario] = useState('normal')
  const [sources, setSources] = useState<Source[]>([])
  const [trace, setTrace] = useState<{name: string; ms: number}[]>([])
  const [streaming, setStreaming] = useState(false)
  const [error, setError] = useState('')
  const [ttft, setTtft] = useState<number | null>(null)
  const [chunks, setChunks] = useState(0)
  const controller = useRef<AbortController | null>(null)
  const activeTurn = useRef('')
  const started = useRef(0)
  const gotText = useRef(false)
  const bottom = useRef<HTMLDivElement>(null)

  async function api(path: string, options: RequestInit = {}) {
    const response = await fetch(path, {...options, headers: {'Content-Type': 'application/json', 'X-Demo-CSRF': csrf, ...options.headers}})
    if (!response.ok) {
      const body = await response.json().catch(() => ({}))
      throw new Error(body.detail || `Request failed (${response.status})`)
    }
    return response.json()
  }
  async function load(id: string) {
    const history = await api(`/api/conversations/${id}`)
    setSelected(id); setTurns(history.turns)
  }
  useEffect(() => {
    let alive = true
    void (async () => {
      try {
        const session = await api('/api/session')
        if (!alive) return
        setCsrf(session.csrf); setSources(session.sources)
        const list = await api('/api/conversations')
        if (!alive) return
        setConversations(list)
        if (list[0]) await load(list[0].id)
      } catch (e) {if (alive) setError(String(e))}
    })()
    return () => {alive = false; controller.current?.abort()}
  }, [])
  useEffect(() => {bottom.current?.scrollIntoView({behavior: 'smooth', block: 'end'})}, [turns])

  function onEvent(event: Event) {
    const elapsed = Math.round(performance.now() - started.current)
    setTrace(old => [...old.slice(-11), {name: event.event, ms: elapsed}])
    if (event.event === 'user') {
      if (typeof event.data.id !== 'string' || typeof event.data.question !== 'string') throw new Error('Invalid user event')
      activeTurn.current = event.data.id
      setTurns(old => [...old, {id: activeTurn.current, question: event.data.question as string, answer: '', status: 'running'}])
    } else if (event.event === 'delta') {
      if (typeof event.data.text !== 'string') throw new Error('Invalid delta event')
      if (!gotText.current) {setTtft(elapsed); gotText.current = true}
      setChunks(old => old + 1)
      setTurns(old => old.map(t => t.id === activeTurn.current ? {...t, answer: t.answer + event.data.text} : t))
    } else if (event.event === 'done') {
      setTurns(old => old.map(t => t.id === activeTurn.current ? {...t, status: String(event.data.status)} : t))
    } else if (event.event === 'error') {
      setError(String(event.data.error || 'Stream failed'))
      setTurns(old => old.map(t => t.id === activeTurn.current ? {...t, status: 'failed'} : t))
    }
  }
  async function send() {
    if (!prompt.trim() || streaming || !csrf) return
    setError(''); setTrace([]); setChunks(0); setTtft(null)
    gotText.current = false; started.current = performance.now(); setStreaming(true)
    let id = selected
    const abort = new AbortController(); controller.current = abort
    try {
      if (!id) {
        const conv = await api('/api/conversations', {method: 'POST'})
        id = conv.id; setSelected(id)
      }
      const response = await fetch(`/api/conversations/${id}/stream`, {
        method: 'POST', headers: {'Content-Type': 'application/json', 'Accept': 'text/event-stream', 'X-Demo-CSRF': csrf},
        body: JSON.stringify({content: prompt.trim(), scenario}), signal: abort.signal,
      })
      await consumeSse(response, onEvent)
    } catch (e) {
      if (!(e instanceof DOMException && e.name === 'AbortError')) setError(e instanceof Error ? e.message : String(e))
    } finally {
      controller.current = null
      try {
        // The stop endpoint acknowledges cancellation; the generator finishes on its next tick.
        if (id) await load(id)
        setConversations(await api('/api/conversations'))
      } catch (e) {setError(String(e))}
      setStreaming(false)
    }
  }
  async function stop() {
    const current = controller.current
    try {
      await api(`/api/conversations/${selected}/stop`, {method: 'POST'})
      // Keep reading until the server's stopped terminal event; abort is the fallback.
      window.setTimeout(() => current?.abort(), 1200)
    } catch (e) {current?.abort(); setError(String(e))}
  }
  return <div className="app">
    <aside>
      <div className="brand"><span className="logo">a</span><div>AIO Chat<small>SSE ENGINEERING SHOWCASE</small></div></div>
      <button className="new" disabled={streaming} onClick={() => {setSelected('');setTurns([]);setTrace([]);setError('')}}>＋ New conversation</button>
      <p className="eyebrow">SAVED LOCALLY</p>
      <nav>{conversations.map(c => <button disabled={streaming} className={selected===c.id?'selected':''} key={c.id} onClick={() => {void load(c.id).catch(e=>setError(String(e)))}}>{c.title}</button>)}</nav>
      <div className="side-note"><strong>Real HTTP streaming</strong><p>React + TypeScript<br/>FastAPI + SQLite</p><p>Scripted responses.<br/>No API key required.</p></div>
    </aside>
    <main>
      <header><div><p className="eyebrow">INTERACTIVE PORTFOLIO</p><h1>A conversation, as it happens.</h1></div><span className={'badge '+(streaming?'live':'')}>{streaming?'● Streaming':'● Ready'} · SSE</span></header>
      <div className="workspace">
        <section className="chat">
          <div className="intro"><span className="tag">SCRIPTED LOCAL PROVIDER</span><h2>Stream. Stop. Pick up the thread.</h2><p>Watch named events turn into a reply, inspect example sources, and reopen a saved conversation.</p></div>
          <div className="messages" aria-live="polite" aria-label="Conversation">
            {turns.map(t => <article key={t.id}><div className="question"><span>YOU</span><p>{t.question}</p></div><div className="answer"><span>AIO DEMO <i>{t.status}</i></span><p>{t.answer || 'Waiting for the first text chunk…'}</p></div></article>)}
            <div ref={bottom}/>
          </div>
          {error && <p className="error" role="alert">{error}</p>}
          <form className="composer" onSubmit={e => {e.preventDefault();void send()}}>
            <label htmlFor="prompt">Your request</label><textarea id="prompt" value={prompt} maxLength={2000} disabled={streaming} onChange={e=>setPrompt(e.target.value)} rows={3}/>
            <div className="composer-actions"><label>Scenario <select aria-label="Scenario" value={scenario} disabled={streaming} onChange={e=>setScenario(e.target.value)}><option value="normal">Normal stream</option><option value="slow">Slow stream</option><option value="failure">Simulated failure</option></select></label>{streaming?<button type="button" className="stop" onClick={()=>{void stop()}}>Stop generation</button>:<button type="submit" disabled={!csrf || !prompt.trim()}>Send request ↗</button>}</div>
          </form>
        </section>
        <section className="inspector" aria-label="Stream inspector">
          <h2>Under the surface</h2><div className="stats"><div><strong>{ttft===null?'—':`${ttft} ms`}</strong><span>FIRST TEXT CHUNK</span></div><div><strong>{chunks}</strong><span>CHUNKS RECEIVED</span></div></div>
          <h3>Event timeline</h3><p className="hint">Elapsed time in this local browser run.</p><ol className="events">{trace.length?trace.map((e,i)=><li key={i}><code>{e.name}</code><span>+{e.ms} ms</span></li>):<li className="empty">Send a request to see the stream.</li>}</ol>
          <h3>Example source</h3>{sources.map(s=><div className="source" key={s.id}><span>FICTIONAL FIXTURE · {s.id}</span><strong>{s.title}</strong><p>{s.excerpt}</p></div>)}
          <p className="hint">The reference event is a fixed fixture. This demo does not perform retrieval or generate financial advice.</p>
        </section>
      </div>
      <footer>Built by Ali Azizi · Extracted SSE showcase from AIO Chat · Synthetic data only</footer>
    </main>
  </div>
}
createRoot(document.getElementById('root')!).render(<App/> )
