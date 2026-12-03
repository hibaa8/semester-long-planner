import ScheduleCard from './ScheduleCard'

// Renders one backend result. result.type decides the layout.
export default function ResultView({ result }) {
  switch (result.type) {
    case 'message':
      return (
        <div>
          <p className="prewrap">{result.message}</p>
          <Citations citations={result.citations} />
        </div>
      )

    case 'needs_input':
      return (
        <div>
          <p className="prewrap">{result.message}</p>
          {result.fields?.length > 0 && (
            <p className="muted small">Still needed: {result.fields.join(', ')}</p>
          )}
        </div>
      )

    case 'schedule_result':
      return <ScheduleCard result={result} />

    case 'blocked':
      return (
        <div className="blocked">
          <strong>No valid schedule yet</strong>
          <p className="prewrap">{result.message}</p>
          {result.suggested_change && <p>Suggestion: {result.suggested_change}</p>}
        </div>
      )

    default:
      return <pre className="small">{JSON.stringify(result, null, 2)}</pre>
  }
}

export function Citations({ citations }) {
  if (!citations?.length) return null
  return (
    <ul className="citations">
      {citations.map((c) => (
        <li key={c.id}>
          {c.url ? <a href={c.url} target="_blank" rel="noreferrer">{c.title}</a> : c.title}
          <span className="muted small"> ({c.kind})</span>
        </li>
      ))}
    </ul>
  )
}
