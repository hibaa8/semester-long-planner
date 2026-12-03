import { useState } from 'react'
import { getPlan, selectCandidate } from '../api'
import { Citations } from './ResultView'

function formatMeeting(interval) {
  const start = new Date(interval.start)
  const end = new Date(interval.end)
  const day = start.toLocaleDateString([], { weekday: 'short' })
  const time = (d) => d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })
  return `${day} ${time(start)}–${time(end)}`
}

function meetingsText(meetings) {
  if (!meetings || meetings.length === 0) return 'Time TBA'
  // Meetings repeat weekly, so show each distinct day/time once.
  return [...new Set(meetings.map(formatMeeting))].join(', ')
}

export default function ScheduleCard({ result }) {
  const { recommended } = result
  const { candidate } = recommended
  const [status, setStatus] = useState('idle') // idle | saving | saved | error
  const [error, setError] = useState(null)

  async function handleSelect() {
    setStatus('saving')
    setError(null)
    try {
      const plan = await getPlan(result.plan_id)
      await selectCandidate(result.plan_id, candidate.id, plan.revision)
      setStatus('saved')
    } catch (err) {
      setError(err.message)
      setStatus('error')
    }
  }

  return (
    <div className="schedule">
      <div className="schedule-header">
        <strong>Recommended schedule</strong>
        <span className="pill">{candidate.credits} credits</span>
        <span className="pill">Score {recommended.score.toFixed(2)}</span>
        {result.demo && <span className="pill warn">Demo data</span>}
      </div>

      <table>
        <thead>
          <tr><th>Course</th><th>Title</th><th>Instructor</th><th>Meets</th><th>Credits</th></tr>
        </thead>
        <tbody>
          {candidate.sections.map((s) => (
            <tr key={s.id}>
              <td>{s.course_id}</td>
              <td>{s.title}</td>
              <td>{s.instructor || '—'}</td>
              <td>{meetingsText(s.meetings)}</td>
              <td>{s.credits}</td>
            </tr>
          ))}
        </tbody>
      </table>

      <details>
        <summary>Why this schedule</summary>
        <ul>
          {recommended.rationale.map((line, i) => <li key={i}>{line}</li>)}
        </ul>
        <p className="small muted">Score breakdown:</p>
        <ul className="small">
          {Object.entries(recommended.components).map(([name, value]) => (
            <li key={name}>{name}: {value === null ? 'no data' : value.toFixed(2)}</li>
          ))}
        </ul>
        <p className="small muted">
          Checked {result.validated_count} of {result.generated_count} generated schedules.
          {result.search_limited && ' Search was limited, so other valid schedules may exist.'}
        </p>
        <Citations citations={recommended.citations} />
      </details>

      {result.warnings?.length > 0 && (
        <ul className="warnings small">
          {result.warnings.map((w, i) => <li key={i}>{w}</li>)}
        </ul>
      )}

      <div className="actions">
        {status === 'saved' ? (
          <span className="success">Saved as your plan. (This does not register you for classes.)</span>
        ) : (
          <button onClick={handleSelect} disabled={status === 'saving'}>
            {status === 'saving' ? 'Saving…' : 'Choose this schedule'}
          </button>
        )}
        {error && <p className="error">{error}</p>}
      </div>
    </div>
  )
}
