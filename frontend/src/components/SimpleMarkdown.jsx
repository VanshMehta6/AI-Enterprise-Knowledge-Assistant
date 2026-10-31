// Tiny renderer for the subset the agents emit: "## heading", "- bullet",
// **bold**, blank-line paragraphs. No dependency, no raw HTML (safe by default).
function inline(text) {
  return text.split(/(\*\*[^*]+\*\*)/g).map((part, i) =>
    part.startsWith('**') && part.endsWith('**') ? (
      <strong key={i}>{part.slice(2, -2)}</strong>
    ) : (
      part
    )
  )
}

export default function SimpleMarkdown({ text, className = '' }) {
  const lines = (text || '').split('\n')
  const blocks = []
  let bullets = []

  const flush = () => {
    if (bullets.length) {
      blocks.push({ type: 'ul', items: bullets })
      bullets = []
    }
  }

  lines.forEach((raw) => {
    const line = raw.trimEnd()
    if (/^#{1,3}\s+/.test(line)) {
      flush()
      blocks.push({ type: 'h', text: line.replace(/^#{1,3}\s+/, '') })
    } else if (/^\s*[-*]\s+/.test(line)) {
      bullets.push(line.replace(/^\s*[-*]\s+/, ''))
    } else if (line.trim() === '') {
      flush()
    } else {
      flush()
      blocks.push({ type: 'p', text: line })
    }
  })
  flush()

  return (
    <div className={className}>
      {blocks.map((b, i) => {
        if (b.type === 'h')
          return (
            <h3 key={i} className="mt-5 mb-1 font-sans text-sm font-semibold uppercase tracking-wide text-ink/60 first:mt-0">
              {b.text}
            </h3>
          )
        if (b.type === 'ul')
          return (
            <ul key={i} className="my-2 list-disc space-y-1 pl-5">
              {b.items.map((it, j) => (
                <li key={j}>{inline(it)}</li>
              ))}
            </ul>
          )
        return (
          <p key={i} className="my-2 first:mt-0">
            {inline(b.text)}
          </p>
        )
      })}
    </div>
  )
}
