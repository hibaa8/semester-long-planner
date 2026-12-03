import { useEffect, useRef, useState } from 'react'
import { sendChatMessage } from '../api'
import ResultView from './ResultView'

export default function Chat() {
  const [messages, setMessages] = useState([])
  const [input, setInput] = useState('')
  const [conversationId, setConversationId] = useState(null)
  const [sending, setSending] = useState(false)
  const [error, setError] = useState(null)
  const bottomRef = useRef(null)

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, sending])

  async function handleSend(event) {
    event.preventDefault()
    const text = input.trim()
    if (!text || sending) return

    setMessages((prev) => [...prev, { role: 'user', text }])
    setInput('')
    setSending(true)
    setError(null)

    try {
      const response = await sendChatMessage(text, conversationId)
      setConversationId(response.conversation_id)
      setMessages((prev) => [...prev, { role: 'assistant', result: response.result }])
    } catch (err) {
      setError(err.message)
    } finally {
      setSending(false)
    }
  }

  return (
    <main className="chat">
      <div className="messages">
        {messages.length === 0 && (
          <div className="empty">
            Try: “I want to make a class schedule for Spring 2027.”
          </div>
        )}
        {messages.map((msg, i) =>
          msg.role === 'user' ? (
            <div key={i} className="bubble user">{msg.text}</div>
          ) : (
            <div key={i} className="bubble assistant">
              <ResultView result={msg.result} />
            </div>
          )
        )}
        {sending && <div className="bubble assistant muted">Thinking…</div>}
        {error && <div className="error">{error}</div>}
        <div ref={bottomRef} />
      </div>

      <form className="composer" onSubmit={handleSend}>
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Ask about your schedule…"
          maxLength={4000}
        />
        <button type="submit" disabled={sending || !input.trim()}>Send</button>
      </form>
    </main>
  )
}
