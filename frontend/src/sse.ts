/** POST/fetch SSE reader adapted from AIO Chat; handles packet and UTF-8 boundaries. */
export type Event = {event: string; data: Record<string, unknown>}
export async function consumeSse(response: Response, emit: (event: Event) => void) {
  if (!response.ok) throw new Error(`Request failed (${response.status})`)
  if (!response.headers.get('content-type')?.startsWith('text/event-stream')) throw new Error('Expected an SSE response')
  if (!response.body) throw new Error('No stream body')
  const reader = response.body.getReader()
  const decoder = new TextDecoder('utf-8', {fatal: true})
  let buffer = ''
  let terminal = false
  let eof = false
  const drain = () => {
    buffer = buffer.replace(/\r\n/g, '\n')
    if (buffer.length > 128_000) throw new Error('SSE frame exceeds demo limit')
    let index: number
    while ((index = buffer.indexOf('\n\n')) >= 0) {
      const block = buffer.slice(0, index); buffer = buffer.slice(index + 2)
      let event = 'message'; const data: string[] = []
      for (const line of block.split('\n')) {
        if (line.startsWith('event:')) event = line.slice(6).trim()
        if (line.startsWith('data:')) data.push(line.slice(5).replace(/^ /, ''))
      }
      if (!data.length) continue
      const parsed: unknown = JSON.parse(data.join('\n'))
      if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) throw new Error('Invalid SSE payload')
      if (terminal) throw new Error('Event received after terminal response')
      terminal = event === 'done' || event === 'error'
      emit({event, data: parsed as Record<string, unknown>})
    }
  }
  try {
    while (true) {
      const next = await reader.read()
      if (next.done) {eof = true; break}
      buffer += decoder.decode(next.value, {stream: true}); drain()
    }
    buffer += decoder.decode(); drain()
    if (!terminal || buffer.trim()) throw new Error('Stream ended before a complete terminal event')
  } finally {
    if (!eof) await reader.cancel().catch(() => undefined)
    reader.releaseLock()
  }
}
