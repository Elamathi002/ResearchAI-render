import { useCallback, useEffect, useState } from 'react'
import {
  Check,
  Copy,
  Download,
  ExternalLink,
  MessageSquarePlus,
  Pencil,
  Send,
  Trash2,
} from 'lucide-react'
import { apiRequest } from '../api/client'
import MarkdownText from './MarkdownText'

const SUGGESTED_QUESTIONS = [
  'Explain this research topic',
  'Find recent research papers on retrieval augmented generation',
  'Explain the methodology',
  'Identify the research problem',
  'Compare two research approaches',
  'Identify possible research gaps',
  'Explain this technical concept simply',
  'Suggest research objectives',
]

export default function AssistantChatView({ documents, initialPrompt = '' }) {
  const [conversations, setConversations] = useState([])
  const [activeConvId, setActiveConvId] = useState(null)
  const [messages, setMessages] = useState([])
  const [selectedDocIds, setSelectedDocIds] = useState([])
  const [input, setInput] = useState(initialPrompt)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [copiedId, setCopiedId] = useState(null)
  const [renamingId, setRenamingId] = useState(null)
  const [renameText, setRenameText] = useState('')

  const loadConversations = useCallback(async () => {
    try {
      const data = await apiRequest('/assistant/conversations')
      setConversations(data.conversations || [])
    } catch {
      // ignore initial failure
    }
  }, [])

  useEffect(() => {
    let cancelled = false
    async function loadInitialConversations() {
      try {
        const data = await apiRequest('/assistant/conversations')
        if (!cancelled) setConversations(data.conversations || [])
      } catch {
        // Ignore initial conversation-list failures.
      }
    }
    void loadInitialConversations()
    return () => {
      cancelled = true
    }
  }, [])

  async function openConversation(convId) {
    setError('')
    try {
      const data = await apiRequest(`/assistant/conversations/${convId}`)
      setActiveConvId(convId)
      setMessages(data.conversation?.messages || [])
    } catch (err) {
      setError(err.message)
    }
  }

  function startNewConversation() {
    setActiveConvId(null)
    setMessages([])
    setError('')
  }

  async function handleRename(convId) {
    if (!renameText.trim()) return
    try {
      await apiRequest(`/assistant/conversations/${convId}`, {
        method: 'PATCH',
        body: JSON.stringify({ title: renameText.trim() }),
      })
      setRenamingId(null)
      await loadConversations()
    } catch (err) {
      setError(err.message)
    }
  }

  async function handleDeleteConversation(convId) {
    try {
      await apiRequest(`/assistant/conversations/${convId}`, { method: 'DELETE' })
      if (activeConvId === convId) startNewConversation()
      await loadConversations()
    } catch (err) {
      setError(err.message)
    }
  }

  function toggleDoc(docId) {
    setSelectedDocIds((prev) =>
      prev.includes(docId) ? prev.filter((id) => id !== docId) : [...prev, docId],
    )
  }

  async function sendQuestion(questionText) {
    const cleaned = questionText.trim()
    if (!cleaned || loading) return

    setLoading(true)
    setError('')
    const optimisticUser = { id: `tmp-${Date.now()}`, role: 'user', content: cleaned }
    setMessages((prev) => [...prev, optimisticUser])
    setInput('')

    try {
      const historyPayload = messages
        .filter((m) => m.role === 'user' || m.role === 'assistant')
        .slice(-8)
        .map((m) => ({ role: m.role, content: m.content }))

      const res = await apiRequest('/assistant/chat', {
        method: 'POST',
        body: JSON.stringify({
          question: cleaned,
          conversation_id: activeConvId,
          history: historyPayload,
          document_ids: selectedDocIds,
          mode: 'chat',
        }),
      })

      setActiveConvId(res.conversation_id)
      const assistantMessage = {
        id: `asst-${Date.now()}`,
        role: 'assistant',
        content: res.answer,
        scholarly_evidence: res.scholarly_evidence || [],
        sources: res.sources || [],
        suggestions: res.suggestions || [],
        follow_up_question: res.follow_up_question,
        agent_status: res.agent_status,
        request_type: res.request_type,
      }
      setMessages((prev) => [...prev, assistantMessage])
      await loadConversations()
    } catch (err) {
      setError(err.message || 'AI Assistant could not respond.')
    } finally {
      setLoading(false)
    }
  }

  function handleCopy(id, text) {
    navigator.clipboard?.writeText(text)
    setCopiedId(id)
    setTimeout(() => setCopiedId(null), 1600)
  }

  function handleExportConversation() {
    if (!messages.length) return
    const md = messages
      .map((m) => {
        const header = m.role === 'user' ? '### Researcher' : '### ResearchAI'
        const sources = (m.sources || [])
          .map((s) => `- ${s.title}${s.page ? ` (Page ${s.page})` : ''}${s.url ? ` — ${s.url}` : ''}`)
          .join('\n')
        return `${header}\n\n${m.content}${sources ? `\n\n**Sources:**\n${sources}` : ''}`
      })
      .join('\n\n---\n\n')
    const blob = new Blob([md], { type: 'text/markdown;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `researchai-conversation-${activeConvId || 'draft'}.md`
    a.click()
    URL.revokeObjectURL(url)
  }

  return (
    <div className="chat-workspace">
      <aside className="panel chat-sidebar">
        <div className="panel-heading">
          <div>
            <p className="eyebrow">Sessions</p>
            <h3>Conversations</h3>
          </div>
          <button className="btn-primary-sm" type="button" onClick={startNewConversation}>
            <MessageSquarePlus size={14} /> New
          </button>
        </div>

        <div className="conv-list">
          {conversations.length === 0 ? (
            <p className="muted-copy">No saved conversations yet.</p>
          ) : (
            conversations.map((conv) => (
              <div
                key={conv.id}
                className={`conv-item ${activeConvId === conv.id ? 'active' : ''}`}
              >
                {renamingId === conv.id ? (
                  <div className="rename-inline">
                    <input
                      value={renameText}
                      onChange={(e) => setRenameText(e.target.value)}
                      onKeyDown={(e) => e.key === 'Enter' && handleRename(conv.id)}
                    />
                    <button type="button" onClick={() => handleRename(conv.id)}>Save</button>
                  </div>
                ) : (
                  <>
                    <button
                      type="button"
                      className="conv-select"
                      onClick={() => openConversation(conv.id)}
                    >
                      <strong>{conv.title}</strong>
                      <small>{conv.mode} · {conv.message_count} msgs</small>
                    </button>
                    <div className="conv-actions">
                      <button
                        type="button"
                        aria-label="Rename"
                        onClick={() => {
                          setRenamingId(conv.id)
                          setRenameText(conv.title)
                        }}
                      >
                        <Pencil size={13} />
                      </button>
                      <button
                        type="button"
                        aria-label="Delete"
                        onClick={() => handleDeleteConversation(conv.id)}
                      >
                        <Trash2 size={13} />
                      </button>
                    </div>
                  </>
                )}
              </div>
            ))
          )}
        </div>

        {documents.length > 0 && (
          <div className="rag-doc-selector">
            <p className="eyebrow">Ground in Uploaded PDFs</p>
            <div className="rag-doc-list">
              {documents.map((doc) => (
                <label className="checkbox-row compact" key={doc.id}>
                  <input
                    type="checkbox"
                    checked={selectedDocIds.includes(doc.id)}
                    onChange={() => toggleDoc(doc.id)}
                  />
                  <span>{doc.title}</span>
                </label>
              ))}
            </div>
          </div>
        )}
      </aside>

      <section className="panel chat-main">
        <div className="panel-heading">
          <div>
            <p className="eyebrow">Llama + OpenAlex + ChromaDB RAG</p>
            <h3>AI Research Assistant</h3>
          </div>
          <div className="row-actions">
            {messages.length > 0 && (
              <button className="btn-ghost-sm" type="button" onClick={handleExportConversation}>
                <Download size={14} /> Export MD
              </button>
            )}
          </div>
        </div>

        <div className="chat-scroll">
          {messages.length === 0 ? (
            <div className="chat-empty">
              <h4>Ask a scholarly question or select a prompt</h4>
              <p>
                ResearchAI classifies your intent, queries OpenAlex or your uploaded PDF chunks, and
                returns Llama explanations separated from verified sources.
              </p>
              <div className="prompt-chips">
                {SUGGESTED_QUESTIONS.map((q) => (
                  <button key={q} type="button" className="chip-btn" onClick={() => sendQuestion(q)}>
                    {q}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            messages.map((msg) => (
              <article key={msg.id} className={`chat-bubble-row ${msg.role}`}>
                <div className="chat-avatar">{msg.role === 'assistant' ? 'R' : 'You'}</div>
                <div className="chat-card">
                  {msg.role === 'user' ? (
                    <p>{msg.content}</p>
                  ) : (
                    <>
                      <div className="section-label-row">
                        <span className="eyebrow">1. AI-Generated Explanation</span>
                        <button
                          type="button"
                          className="btn-ghost-xs"
                          onClick={() => handleCopy(msg.id, msg.content)}
                        >
                          {copiedId === msg.id ? <Check size={12} /> : <Copy size={12} />} Copy
                        </button>
                      </div>
                      <MarkdownText text={msg.content} />

                      {(msg.scholarly_evidence || []).length > 0 && (
                        <div className="chat-subblock">
                          <span className="eyebrow">2. Retrieved Scholarly Evidence</span>
                          <ul>
                            {msg.scholarly_evidence.map((ev, i) => (
                              <li key={i}>{ev}</li>
                            ))}
                          </ul>
                        </div>
                      )}

                      {(msg.sources || []).length > 0 && (
                        <div className="chat-subblock">
                          <span className="eyebrow">3. Source References</span>
                          <div className="source-cards">
                            {msg.sources.map((src, i) => (
                              <div className="source-pill" key={`${src.title}-${i}`}>
                                <div>
                                  <strong>{src.title}</strong>
                                  <small>
                                    {src.source_type}
                                    {src.year ? ` · ${src.year}` : ''}
                                    {src.page ? ` · Page ${src.page}` : ''}
                                    {src.doi ? ` · DOI: ${src.doi}` : ''}
                                  </small>
                                </div>
                                {src.url && (
                                  <a href={src.url} target="_blank" rel="noreferrer" aria-label="Open source">
                                    <ExternalLink size={14} />
                                  </a>
                                )}
                              </div>
                            ))}
                          </div>
                        </div>
                      )}

                      {((msg.suggestions || []).length > 0 || msg.follow_up_question) && (
                        <div className="chat-subblock">
                          <span className="eyebrow">4. AI-Generated Suggestions</span>
                          {(msg.suggestions || []).length > 0 && (
                            <ul>
                              {msg.suggestions.map((sug, i) => (
                                <li key={i}>{sug}</li>
                              ))}
                            </ul>
                          )}
                          {msg.follow_up_question && (
                            <button
                              type="button"
                              className="chip-btn follow-up"
                              onClick={() => sendQuestion(msg.follow_up_question)}
                            >
                              Follow-up: {msg.follow_up_question}
                            </button>
                          )}
                        </div>
                      )}
                    </>
                  )}
                </div>
              </article>
            ))
          )}
          {loading && <div className="loading-banner">Searching scholarly evidence &amp; generating grounded answer...</div>}
          {error && <p className="inline-error">{error}</p>}
        </div>

        <form
          className="chat-composer"
          onSubmit={(e) => {
            e.preventDefault()
            sendQuestion(input)
          }}
        >
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask about papers, methodologies, uploaded PDFs, or research gaps..."
            disabled={loading}
          />
          <button className="btn-primary" type="submit" disabled={!input.trim() || loading}>
            <Send size={15} /> Send
          </button>
        </form>
      </section>
    </div>
  )
}
