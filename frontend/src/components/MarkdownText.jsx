export default function MarkdownText({ text = '' }) {
  if (!text) return null
  const lines = String(text).split('\n')

  return (
    <div className="md-body">
      {lines.map((line, idx) => {
        const trimmed = line.trim()
        if (!trimmed) return <div key={idx} className="md-spacer" />
        if (trimmed.startsWith('### ')) {
          return <h4 key={idx}>{trimmed.slice(4)}</h4>
        }
        if (trimmed.startsWith('## ')) {
          return <h3 key={idx}>{trimmed.slice(3)}</h3>
        }
        if (trimmed.startsWith('# ')) {
          return <h2 key={idx}>{trimmed.slice(2)}</h2>
        }
        if (trimmed.startsWith('- ') || trimmed.startsWith('* ')) {
          return (
            <div key={idx} className="md-bullet">
              <span>•</span>
              <span>{renderInline(trimmed.slice(2))}</span>
            </div>
          )
        }
        return <p key={idx}>{renderInline(line)}</p>
      })}
    </div>
  )
}

function renderInline(text) {
  const parts = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g)
  return parts.map((part, i) => {
    if (part.startsWith('**') && part.endsWith('**')) {
      return <strong key={i}>{part.slice(2, -2)}</strong>
    }
    if (part.startsWith('`') && part.endsWith('`')) {
      return <code key={i}>{part.slice(1, -1)}</code>
    }
    return part
  })
}
