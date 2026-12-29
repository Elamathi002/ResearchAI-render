import { useEffect, useRef, useState } from 'react'
import { ExternalLink, Pause, Play, Square } from 'lucide-react'
import { apiRequest } from '../api/client'

export default function VoiceAssistantView() {
  const [voiceSupported, setVoiceSupported] = useState(() =>
    Boolean(typeof window !== 'undefined' && (window.SpeechRecognition || window.webkitSpeechRecognition)),
  )
  const [isListening, setIsListening] = useState(false)
  const [isSpeaking, setIsSpeaking] = useState(false)
  const [isPaused, setIsPaused] = useState(false)
  const [isLoading, setIsLoading] = useState(false)
  const [conversationId, setConversationId] = useState(null)
  const [voiceTranscript, setVoiceTranscript] = useState('')
  const [voiceInput, setVoiceInput] = useState('')
  const [voiceError, setVoiceError] = useState('')
  const [voiceMessages, setVoiceMessages] = useState([
    {
      role: 'assistant',
      text: 'Hello. Ask me to find papers, explain a research topic, or analyze your uploaded studies.',
      sources: [],
    },
  ])

  const recognitionRef = useRef(null)
  const activeRequestRef = useRef(false)

  useEffect(() => {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition
    if (!SpeechRecognition) {
      return
    }

    const recognition = new SpeechRecognition()
    recognition.lang = 'en-US'
    recognition.continuous = false
    recognition.interimResults = true
    recognitionRef.current = recognition

    return () => {
      try {
        recognition.abort()
      } catch {
        // ignore cleanup error
      }
      recognitionRef.current = null
      if ('speechSynthesis' in window) {
        window.speechSynthesis.cancel()
      }
    }
  }, [])

  function speakResponse(text) {
    if (!('speechSynthesis' in window) || !text) return
    window.speechSynthesis.cancel()
    const utterance = new SpeechSynthesisUtterance(text)
    utterance.lang = 'en-US'
    utterance.rate = 0.98
    utterance.onstart = () => {
      setIsSpeaking(true)
      setIsPaused(false)
    }
    utterance.onend = () => {
      setIsSpeaking(false)
      setIsPaused(false)
    }
    utterance.onerror = () => {
      setIsSpeaking(false)
      setIsPaused(false)
    }
    window.speechSynthesis.speak(utterance)
  }

  function togglePlayPause() {
    if (!('speechSynthesis' in window) || !isSpeaking) return
    if (isPaused) {
      window.speechSynthesis.resume()
      setIsPaused(false)
    } else {
      window.speechSynthesis.pause()
      setIsPaused(true)
    }
  }

  function stopSpeaking() {
    if ('speechSynthesis' in window) {
      window.speechSynthesis.cancel()
    }
    setIsSpeaking(false)
    setIsPaused(false)
  }

  async function submitVoiceQuestion(question) {
    const cleaned = question.trim()
    if (!cleaned || activeRequestRef.current) return

    activeRequestRef.current = true
    setIsLoading(true)
    setVoiceError('')
    setVoiceTranscript('')
    setVoiceInput('')

    const historySnapshot = voiceMessages
      .filter((m) => m.role === 'user' || m.role === 'assistant')
      .slice(-8)
      .map((m) => ({ role: m.role, content: m.text }))

    setVoiceMessages((messages) => [...messages, { role: 'user', text: cleaned, sources: [] }])

    try {
      const data = await apiRequest('/assistant/chat', {
        method: 'POST',
        body: JSON.stringify({
          question: cleaned,
          conversation_id: conversationId,
          history: historySnapshot,
          mode: 'voice',
        }),
      })
      setConversationId(data.conversation_id)
      const replyText = data.answer || 'No response generated.'
      setVoiceMessages((messages) => [
        ...messages,
        {
          role: 'assistant',
          text: replyText,
          sources: data.sources || [],
        },
      ])
      speakResponse(replyText)
    } catch (err) {
      setVoiceError(err.message || 'Unable to process voice question.')
    } finally {
      setIsLoading(false)
      activeRequestRef.current = false
    }
  }

  function toggleListening() {
    const recognition = recognitionRef.current
    if (!recognition) {
      setVoiceSupported(false)
      return
    }
    if (isLoading) return

    if (isListening) {
      recognition.stop()
      return
    }

    let finalTranscript = ''
    setVoiceError('')
    setVoiceTranscript('')
    setIsListening(true)

    recognition.onresult = (event) => {
      let interimTranscript = ''
      for (let index = event.resultIndex; index < event.results.length; index += 1) {
        const part = event.results[index][0].transcript
        if (event.results[index].isFinal) finalTranscript += part
        else interimTranscript += part
      }
      setVoiceTranscript(`${finalTranscript}${interimTranscript}`)
    }
    recognition.onerror = (event) => {
      setIsListening(false)
      if (event.error === 'not-allowed' || event.error === 'service-not-allowed') {
        setVoiceError('Microphone access was denied. You can still type your question below.')
      } else if (event.error !== 'aborted') {
        setVoiceError(`Speech recognition error (${event.error}). Use the text box below if needed.`)
      }
    }
    recognition.onend = () => {
      setIsListening(false)
      if (finalTranscript.trim()) {
        submitVoiceQuestion(finalTranscript)
      }
    }

    try {
      recognition.start()
    } catch {
      setIsListening(false)
      setVoiceError('Unable to start microphone capture. Check browser permissions.')
    }
  }

  const statusLabel = isListening
    ? 'Listening'
    : isLoading
      ? 'Thinking'
      : isSpeaking
        ? isPaused
          ? 'Paused'
          : 'Speaking'
        : 'Ready'

  return (
    <section className="voice-page" aria-label="Voice research assistant">
      <div className="voice-panel">
        <div className="panel-heading voice-heading">
          <div>
            <p className="eyebrow">Speech mode</p>
            <h3>Voice Research Assistant</h3>
          </div>
          <span
            className={`voice-status ${
              isListening ? 'listening' : isSpeaking ? 'speaking' : isLoading ? 'loading' : ''
            }`}
          >
            <i />
            {statusLabel}
          </span>
        </div>

        <div className="voice-stage">
          <button
            className={`voice-mic ${isListening ? 'active' : ''}`}
            type="button"
            onClick={toggleListening}
            disabled={!voiceSupported || isLoading}
            aria-label={isListening ? 'Stop listening' : 'Start listening'}
          >
            <span className="mic-pulse" />
            <span className="mic-icon" aria-hidden="true">◉</span>
          </button>
          <h2>
            {isListening
              ? 'Listening...'
              : isLoading
                ? 'Querying ResearchAI...'
                : isSpeaking
                  ? 'ResearchAI is speaking'
                  : 'Tap to speak'}
          </h2>
          <p>
            {voiceTranscript ||
              (voiceSupported
                ? 'Ask about papers, findings, methods or literature reviews.'
                : 'Voice recognition is not supported in this browser. Use the text box below.')}
          </p>

          {voiceError && <p className="inline-error">{voiceError}</p>}

          {isSpeaking && (
            <div className="voice-playback-controls">
              <button className="stop-speaking" type="button" onClick={togglePlayPause}>
                {isPaused ? <Play size={13} /> : <Pause size={13} />} {isPaused ? 'Resume' : 'Pause'}
              </button>
              <button className="stop-speaking" type="button" onClick={stopSpeaking}>
                <Square size={13} /> Stop speaking
              </button>
            </div>
          )}
        </div>

        <form
          className="voice-input"
          onSubmit={(event) => {
            event.preventDefault()
            submitVoiceQuestion(voiceInput)
          }}
        >
          <input
            value={voiceInput}
            onChange={(event) => setVoiceInput(event.target.value)}
            placeholder="Or type a research question..."
            aria-label="Research question"
            disabled={isLoading}
          />
          <button
            type="submit"
            disabled={!voiceInput.trim() || isLoading}
            aria-label="Send question"
          >
            ↑
          </button>
        </form>
      </div>

      <aside className="conversation-panel">
        <div className="panel-heading conversation-heading">
          <div>
            <p className="eyebrow">Session</p>
            <h3>Conversation</h3>
          </div>
          <button
            type="button"
            onClick={() => {
              stopSpeaking()
              setConversationId(null)
              setVoiceMessages([
                {
                  role: 'assistant',
                  text: 'Conversation cleared. What would you like to explore?',
                  sources: [],
                },
              ])
            }}
          >
            Clear
          </button>
        </div>
        <div className="conversation-list">
          {voiceMessages.map((message, index) => (
            <div className={`chat-message ${message.role}`} key={`${message.role}-${index}`}>
              <span>{message.role === 'assistant' ? 'R' : 'You'}</span>
              <div className="voice-msg-body">
                <p>{message.text}</p>
                {(message.sources || []).length > 0 && (
                  <div className="voice-sources">
                    {message.sources.slice(0, 3).map((src, idx) => (
                      <div key={idx} className="voice-source-chip">
                        <div className="voice-source-info">
                          {src.url ? (
                            <a href={src.url} target="_blank" rel="noreferrer">
                              {src.title} <ExternalLink size={12} aria-hidden="true" />
                            </a>
                          ) : (
                            <strong>{src.title}</strong>
                          )}
                          {(src.authors?.length || src.year || src.venue || src.source_type) && (
                            <span className="voice-source-meta">
                              {[
                                src.authors?.slice(0, 3).join(', '),
                                src.year,
                                src.venue,
                                src.source_type?.replace(/_/g, ' '),
                              ]
                                .filter(Boolean)
                                .join(' · ')}
                            </span>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          ))}
        </div>
      </aside>
    </section>
  )
}
