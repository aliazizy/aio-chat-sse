import {describe, expect, it} from 'vitest'
import {consumeSse, type Event} from './sse'
const encode = new TextEncoder()
function response(parts: Uint8Array[], type = 'text/event-stream') {
  return new Response(new ReadableStream({start(controller) {for (const part of parts) controller.enqueue(part); controller.close()}}), {headers:{'Content-Type':type}})
}
const frame = (event: string, data: unknown) => `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`
describe('SSE reader', () => {
  it('decodes single-byte packet fragments and split multibyte UTF-8', async () => {
    const raw = encode.encode(frame('delta',{text:'Guest’s room — 21°C ✓'})+frame('done',{status:'completed'}))
    const events: Event[]=[]
    await consumeSse(response([...raw].map(x=>new Uint8Array([x]))),e=>events.push(e))
    expect(events[0].data.text).toBe('Guest’s room — 21°C ✓'); expect(events[1].event).toBe('done')
  })
  it('handles CRLF split across packets and ignores comment heartbeats', async () => {
    const raw=(': heartbeat\n\n'+frame('done',{status:'completed'})).replace(/\n/g,'\r\n')
    const events: Event[]=[]
    await consumeSse(response([...encode.encode(raw)].map(x=>new Uint8Array([x]))),e=>events.push(e))
    expect(events).toHaveLength(1)
  })
  it('handles multiline data', async () => {
    const raw='event: done\ndata: {"status":\ndata: "completed"}\n\n'
    const events: Event[]=[]; await consumeSse(response([encode.encode(raw)]),e=>events.push(e)); expect(events[0].data.status).toBe('completed')
  })
  it('rejects malformed JSON', async () => {await expect(consumeSse(response([encode.encode('data: {\n\n')]),()=>{})).rejects.toThrow()})
  it('rejects scalar payloads', async () => {await expect(consumeSse(response([encode.encode(frame('done','bad'))]),()=>{})).rejects.toThrow('Invalid SSE payload')})
  it('reports early EOF rather than pretending completion', async () => {await expect(consumeSse(response([encode.encode(frame('delta',{text:'partial'}))]),()=>{})).rejects.toThrow('terminal')})
  it('rejects oversized frames', async () => {await expect(consumeSse(response([encode.encode('x'.repeat(128_001))]),()=>{})).rejects.toThrow('limit')})
  it('rejects invalid UTF-8', async () => {await expect(consumeSse(response([new Uint8Array([255])]),()=>{})).rejects.toThrow()})
  it('accepts a provider error as the terminal event', async () => {const events:Event[]=[];await consumeSse(response([encode.encode(frame('error',{error:'synthetic failure'}))]),e=>events.push(e));expect(events[0].event).toBe('error')})
  it('rejects events after completion', async () => {
    const raw = frame('done', {}) + frame('delta', {text: 'late'})
    await expect(consumeSse(response([encode.encode(raw)]), () => {})).rejects.toThrow('after terminal')
  })
  it('rejects non-SSE and non-success responses', async () => {
    await expect(consumeSse(response([], 'application/json'),()=>{})).rejects.toThrow('Expected an SSE')
    await expect(consumeSse(new Response('failed',{status:503}),()=>{})).rejects.toThrow('503')
  })
  it('cancels the reader when a handler fails', async () => {
    let cancelled=false
    const stream=new ReadableStream({start(c){c.enqueue(encode.encode(frame('delta',{text:'a'})))},cancel(){cancelled=true}})
    await expect(consumeSse(new Response(stream,{headers:{'Content-Type':'text/event-stream'}}),()=>{throw new Error('handler')})).rejects.toThrow('handler')
    expect(cancelled).toBe(true)
  })
})
