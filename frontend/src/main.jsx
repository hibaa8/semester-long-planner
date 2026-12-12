import React, { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { ArrowUp, CalendarDays, Clock3, Sparkles, UserRound, GitCompareArrows } from 'lucide-react';
import '@fontsource-variable/instrument-sans';
import Login from './components/Login.jsx';
import { createAuthClient } from './supabaseClient.js';
import ConnectionsPanel from './components/ConnectionsPanel.jsx';
import AssistantMarkdown from './components/AssistantMarkdown.jsx';
import EmailPanel, { emailSendStatus } from './components/EmailPanel.jsx';
import { ChatPrompts, WorkspaceNav } from './components/Workspace.jsx';
import WeeklyMeetings from './components/WeeklyMeetings.jsx';
import './styles.css';

let accessToken = null;

async function api(path, body, { method = "POST", raw = false, signal } = {}) {
  const headers = {};
  if (accessToken) headers.Authorization = `Bearer ${accessToken}`;
  if (body !== undefined) headers['Content-Type'] = raw ? 'application/octet-stream' : 'application/json';
  const response = await fetch(path, {
    method: body === undefined ? 'GET' : method,
    signal,
    headers,
    body: body === undefined ? undefined : raw ? body : JSON.stringify(body),
  });
  const content = await response.text();
  let data;
  try { data = JSON.parse(content); }
  catch { data = { detail: content || 'The server returned an empty response.' }; }
  const runId = response.headers.get('X-Planner-Run-ID');
  if (!response.ok) {
    const detail = Array.isArray(data.detail)
      ? data.detail.map(item => `${item.loc?.slice(1).join('.')}: ${item.msg}`).join('; ')
      : data.detail;
    throw Object.assign(new Error(detail || 'The request failed.'), { runId, status: response.status });
  }
  return { data, runId };
}

function Metrics({ entries }) {
  return <dl className="metrics">{entries.map(([label, value]) =>
    <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>;
}

function TraceSteps({ steps, parent = null }) {
  return <ol className="trace-steps">{steps.filter(step => step.parent_id === parent).map(step =>
    <li key={step.id}>
      <details className="trace-step">
        <summary><span className={`kind ${step.kind}`}>{step.kind}</span>
          <span>{step.name}</span><span className="step-time">{step.status === 'error' ? 'Error · ' : ''}{step.duration_ms} ms</span>
        </summary>
        <div className="step-body">
          {step.context && <><h4>Context passed</h4><pre>{JSON.stringify(step.context, null, 2)}</pre></>}
          <h4>Recorded details</h4>
          {Object.keys(step.metadata || {}).length || step.error_type
            ? <pre>{JSON.stringify({ ...step.metadata, ...(step.error_type ? { error_type: step.error_type } : {}) }, null, 2)}</pre>
            : <p className="muted">No additional detail recorded.</p>}
        </div>
      </details>
      <TraceSteps steps={steps} parent={step.id} />
    </li>)}</ol>;
}

function Trace({ runId, label = 'View trace' }) {
  const [report, setReport] = useState(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  async function load(event) {
    if (!event.currentTarget.open || report || loading) return;
    setLoading(true);
    setError('');
    try { setReport((await api(`/v1/traces/${runId}`)).data); }
    catch (err) { setError(err.message); }
    finally { setLoading(false); }
  }
  function download() {
    const file = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], { type: 'application/json' }));
    const link = document.createElement('a');
    link.href = file;
    link.download = `${runId}.json`;
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(file), 1000);
  }
  return <details className="trace" onToggle={load}>
    <summary>{label}<span className="trace-id">{runId.slice(0, 8)}</span></summary>
    {loading && <p role="status">Loading trace…</p>}
    {error && <p role="alert" className="error">{error}</p>}
    {report && <>
      <Metrics entries={[[ 'Total', `${report.duration_ms} ms` ], [ 'Status', report.http_status ], [ 'Steps', report.steps.length ]]} />
      {!!report.agent_summaries?.length && <div className="trace-summaries">
        {report.agent_summaries.map(({ name, summary }, index) => <div key={index}><h4>{name}</h4><p>{summary}</p></div>)}
      </div>}
      <details className="notes"><summary>Recorded steps and context</summary>
        {report.steps.length ? <TraceSteps steps={report.steps} /> : <p className="muted">No agent steps recorded.</p>}
      </details>
      <button type="button" className="text-button download" onClick={download}>Download JSON</button>
    </>}
  </details>;
}

const plannerCriteria = {
  graduation_progress: ['Degree progress', 'Credits that apply to outstanding published requirements.'],
  course_load: ['Course load', 'How closely this schedule reaches the school’s credit and course-count targets.'],
  preference_match: ['Student preferences', 'Match to requested courses and interests.'],
  instructor_fit: ['Professor fit', 'Match to requested professors and teaching styles, with exact course and instructor reviews when available.'],
  workload_balance: ['Workload fit', 'Uses matched reviews when they establish fit. Course levels provide a rough estimate when reviews are sparse.'],
  coursework_fit: ['Coursework format', 'Share of courses with catalog or matched review evidence for your preferred work.'],
};
const rejectionText = {
  ALREADY_COMPLETED: 'Includes a course you already completed',
  COURSE_NOT_OFFERED: 'Includes a course outside the eligible catalog options',
  COURSE_COUNT_MISMATCH: 'Different course count than requested',
  CREDITS_OUT_OF_RANGE: 'Credits fall outside the requested range',
  NO_SECTIONS_PROPOSED: 'No eligible sections matched the proposal',
  SECTION_TIME_CONFLICT: 'Class meetings overlap',
  CALENDAR_CONFLICT: 'Conflicts with student availability',
  PREREQ_UNKNOWN: 'Prerequisites could not be verified',
  PREREQ_UNMET: 'Prerequisites are unmet',
  SCHOOL_CREDIT_LIMIT: 'Above the school’s standard credit limit',
  HARD_CONSTRAINT_VIOLATION: 'Outside the requested days or times',
  EXCLUDED_COURSE_OR_INSTRUCTOR: 'Includes a course or professor you asked to avoid',
};

function PlannerRubric({ result, selected, onChoose, saving }) {
  const [alternative, setAlternative] = useState(0);
  const valid = result.alternatives || [];
  const rejected = result.rejected || [];
  const other = valid[alternative];
  const marks = [result.recommended, ...(other ? [other] : [])];
  const mainLabel = selected ? 'Selected' : 'Recommended';
  if (!other && !Object.keys(result.rubric || {}).length && !rejected.length) return null;
  return <details className="notes rubric-details">
    <summary>{selected && onChoose ? 'Change schedule or compare alternatives' : 'Score and alternatives'}</summary>
    <p className="muted">The planner averages the weighted scores from available evidence.</p>
    {other && <label className="alternative-picker">Compare with
      <select value={alternative} onChange={event => setAlternative(Number(event.target.value))}>
        {valid.map((item, index) => <option key={item.candidate.id} value={index}>
          Alternative {index + 1} · {item.candidate.credits} credits · {(item.score * 10).toFixed(2)} / 10
        </option>)}
      </select>
    </label>}
    {other && <div className="comparison-grid">
      <CandidateColumn title={mainLabel} candidate={marks[0].candidate} />
      <CandidateColumn title={`Alternative ${alternative + 1}`} candidate={other.candidate} />
    </div>}
    {other?.ranking_reason && <p><strong>Why this alternative ranked lower</strong> {other.ranking_reason}</p>}
    {other && onChoose && <button className="secondary select" type="button" disabled={saving}
      onClick={() => onChoose(other.candidate.id)}>Use this alternative</button>}
    <table className="rubric-table">
      <thead><tr><th scope="col">Rubric criterion</th><th scope="col">{mainLabel}</th>{other && <th scope="col">Alternative</th>}</tr></thead>
      <tbody>{Object.entries(result.rubric).map(([key, weight]) => <tr key={key}>
        <th scope="row"><strong>{plannerCriteria[key]?.[0] || key} · {Math.round(weight * 100)}%</strong><small>{plannerCriteria[key]?.[1]}</small></th>
        {marks.map(item => <td key={item.candidate.id}>{item.components[key] == null ? 'Unavailable' : `${(item.components[key] * 10).toFixed(2)} / 10`}</td>)}
      </tr>)}</tbody>
    </table>
    {!!rejected.length && <details className="notes"><summary>Schedules that failed validation ({rejected.length})</summary>
      <ul>{rejected.map(item => <li key={item.candidate_id}>
        <strong>{item.candidate?.credits} credits</strong>{' · '}{item.candidate?.sections.map(s => `${s.course_id} (${s.instructor || 'instructor pending'})`).join(', ')}
        <p>{item.codes.map(code => rejectionText[code] || code.toLowerCase().replaceAll('_', ' ')).join(' · ')}</p>
      </li>)}</ul>
    </details>}
  </details>;
}

function CalendarExport({ planId, enabled, removeCourse }) {
  const [preview, setPreview] = useState(null);
  const [status, setStatus] = useState('');
  const [working, setWorking] = useState(false);
  const [authorization, setAuthorization] = useState('');
  const route = `/v1/plans/${planId}/calendar-export${removeCourse ? `?remove_course=${encodeURIComponent(removeCourse)}` : ''}`;
  async function request(action) {
    setWorking(true);
    setStatus('');
    try {
      if (action === 'preview') {
        const separator = route.includes('?') ? '&' : '?';
        setPreview((await api(`${route}${separator}inspect=true`)).data);
      } else if (action === 'connect') {
        const { data } = await api('/v1/calendar/write/connect');
        setAuthorization(data.authorization_url);
      } else {
        const pending = [...(preview.missing_event_ids || [])];
        let added = 0;
        while (pending.length) {
          const batch = pending.slice(0, 12);
          setStatus(`Adding missing class meetings… ${pending.length} remaining.`);
          const { data } = await api(route, { approval_digest: preview.approval_digest, event_ids: batch });
          const failed = new Set(data.failed_event_ids || []);
          const finished = new Set(batch.filter(id => !failed.has(id)));
          added += data.added;
          setPreview(current => ({
            ...current,
            missing_event_ids: current.missing_event_ids.filter(id => !finished.has(id)),
            already_added: (current.already_added || 0) + data.added + data.already_added,
            kept_removed: (current.kept_removed || 0) + (data.kept_removed || 0),
          }));
          if (data.failed) {
            const left = pending.length - finished.size;
            setStatus(data.rate_limited
              ? `Google Calendar paused the export. Added ${added}. Retry the ${left} remaining meetings after a short wait.`
              : `Added ${added}. ${left} meetings are still missing. Review and retry.`);
            return;
          }
          pending.splice(0, batch.length);
        }
        if (preview.removals?.length) {
          const { data } = await api(route, {
            approval_digest: preview.approval_digest, event_ids: [], apply_removals: true,
          });
          if (!data.removal_pending) setPreview(current => ({ ...current, removals: [] }));
          setStatus(`Added ${added} · removed ${data.removed} · kept ${data.removal_skipped} edited meetings · ${data.removal_pending} removals pending.`);
        } else {
          setStatus(added ? `Added ${added} class meetings to Google Calendar.` : 'Google Calendar already has the meetings in this preview.');
        }
      }
    } catch (err) { setStatus(err.message); }
    finally { setWorking(false); }
  }
  return <details className="notes">
    <summary>{removeCourse ? `Remove ${removeCourse} from Google Calendar` : 'Update Google Calendar'}</summary>
    <button className="secondary" type="button" disabled={working} onClick={() => request('preview')}>{preview ? 'Refresh preview' : 'Preview class meetings'}</button>
    {preview && <>
      {!removeCourse && <><p>{preview.missing_event_ids
        ? `${preview.missing_event_ids.length} missing meetings · ${preview.already_added} already in Google Calendar${preview.kept_removed ? ` · ${preview.kept_removed} previously removed` : ''}`
        : `${preview.events.length} meetings in this schedule.`}</p>
      <details className="notes"><summary>{preview.missing_event_ids ? 'View missing meetings' : 'View schedule meetings'}</summary>
        <ul className="calendar-list">{preview.events.filter(event =>
          !preview.missing_event_ids || preview.missing_event_ids.includes(event.id)
        ).map(event => <li key={event.id}>{event.summary} · {new Date(event.start.dateTime).toLocaleString('en-US', { timeZone: 'America/New_York' })} ET{event.description && ` · ${event.description}`}{event.location && ` · ${event.location}`}</li>)}</ul>
      </details></>}
      {!!preview.removals?.length && <details className="notes"><summary>Meetings from dropped courses ({preview.removals.length})</summary>
        <ul className="calendar-list">{preview.removals.map(event => <li key={event.id}>{event.summary} · {new Date(event.start.dateTime).toLocaleString('en-US', { timeZone: 'America/New_York' })} ET</li>)}</ul>
      </details>}
      {enabled && (preview.connected
        ? <button className="primary" type="button" onClick={() => request('approve')}
            disabled={working || (!preview.missing_event_ids?.length && !preview.removals?.length)}>
          {preview.removals?.length ? 'Approve calendar update' : 'Approve and add missing meetings'}
        </button>
        : <button className="secondary" type="button" onClick={() => request('connect')} disabled={working}>Connect Google Calendar</button>)}
      {!enabled && <p className="muted">Calendar writes require Google consent in the signed-in app.</p>}
      {authorization && !preview.connected && <p><a href={authorization} target="_blank" rel="noreferrer">Continue to Google</a>, then refresh the preview.</p>}
    </>}
    {status && <p role="status">{status}</p>}
  </details>;
}

function CalendarCleanup({ plan, onUpdate }) {
  const [working, setWorking] = useState(false);
  const [error, setError] = useState('');
  const { removed = 0, skipped = 0, pending = 0 } = plan.calendar_cleanup;

  async function retry() {
    setWorking(true);
    setError('');
    try {
      const { data } = await api(`/v1/plans/${plan.plan.plan_id}/calendar-cleanup`, {});
      onUpdate(data);
    } catch (err) { setError(err.message); }
    finally { setWorking(false); }
  }

  return <div role="status" className="notes">
    <p>{removed > 0 ? `Removed ${removed} dropped-class meetings from Google Calendar.` :
      !pending && !skipped ? 'No exported meetings needed removal.' : ''}
      {skipped > 0 && ` Kept ${skipped} meetings that were edited in Google Calendar.`}
      {pending > 0 && ` Calendar cleanup is pending for ${pending} meetings. Check your Google Calendar connection and retry.`}
    </p>
    {pending > 0 && <button type="button" className="secondary" disabled={working} onClick={retry}>
      {working ? 'Updating calendar…' : 'Retry calendar cleanup'}
    </button>}
    {error && <p className="error">{error}</p>}
  </div>;
}

function Schedule({ result, calendarEnabled, onSelect, onSkip, comparable, selected = false, revision = 0,
  allowReplacement = false, repair = false, onRefresh, selectionLabel = 'Select schedule' }) {
  const [notice, setNotice] = useState('');
  const [saving, setSaving] = useState(false);
  const { candidate, citations, rationale, score } = result.recommended;
  const courseCount = new Set(candidate.sections.filter(s => s.credits > 0).map(s => s.course_id)).size;
  async function select(candidateId) {
    setSaving(true);
    try {
      const response = await api(`/v1/plans/${result.plan_id}/selection`, {
        candidate_id: candidateId, expected_revision: revision, idempotency_key: crypto.randomUUID(),
      });
      setNotice('Schedule selected. You can now ask about your saved courses.');
      onSelect(response.data);
    } catch (err) {
      setNotice(err.message);
      if (err.status === 409) onRefresh?.();
    }
    finally { setSaving(false); }
  }
  const displayTime = new Intl.DateTimeFormat('en-US', { weekday: 'short', hour: 'numeric', minute: '2-digit', timeZone: 'America/New_York' });
  return <section className="schedule-card" aria-label={repair ? 'Proposed schedule change' : selected ? 'Saved schedule' : 'Recommended schedule'}>
    <div className="result-heading"><h3><CalendarDays size={18} aria-hidden="true" />
      {repair ? 'Proposed schedule change' : selected ? 'Saved schedule' : 'Recommended schedule'}</h3>
      {result.demo && <span className="mode">Demo data</span>}</div>
    {result.revision_note && <p>{result.revision_note}</p>}
    {result.major_fit_note && <p className="major-fit"><Sparkles size={15} aria-hidden="true" />{result.major_fit_note}</p>}
    {result.interest_fit_notes?.map(note => <p key={note} className="muted">{note}</p>)}
    <Metrics entries={[[ 'Courses', courseCount ], [ 'Credits', candidate.credits ], [ 'Valid schedules', `${result.validated_count} / ${result.generated_count}` ], [ 'Score', `${(score * 10).toFixed(2)} / 10` ]]} />
    <ul className="courses">{candidate.sections.map(section => {
      const meetings = [...new Set((section.meetings || []).map(m => displayTime.format(new Date(m.start))))];
      return <li key={section.id}><div><span className="course-code">{section.course_id}</span><strong>{section.title}</strong>
        <p>{section.instructor || 'Instructor pending'}</p><p className="course-meetings"><Clock3 size={13} aria-hidden="true" />
          {meetings.join(' · ') || 'Meeting time unavailable'}</p></div><span className="course-credits">{section.credits} cr</span></li>;
    })}</ul>
    {result.load_guidance && <p className="muted">{result.load_guidance}</p>}
    <PlannerRubric key={candidate.id} result={result} selected={selected} saving={saving}
      onChoose={(!selected || allowReplacement) ? select : null} />
    {rationale?.length > 0 && <details className="notes"><summary>Course and professor evidence</summary><ul>{rationale.map((line, i) => <li key={i}>{line}</li>)}</ul></details>}
    {citations?.length > 0 && <details className="notes"><summary>Sources ({citations.length})</summary>
      <ul>{citations.map(s => <li key={s.id}>{s.url && /^https?:\/\//i.test(s.url)
        ? <a href={s.url} target="_blank" rel="noreferrer">{s.title}</a> : s.title}</li>)}</ul></details>}
    {result.warnings?.length > 0 && <details className="notes"><summary>Data notes</summary><ul>{result.warnings.map(w => <li key={w}>{w}</li>)}</ul></details>}
    {!selected && <button className="primary select" type="button" disabled={saving}
      onClick={() => select(candidate.id)}>{saving ? 'Selecting…' : selectionLabel}</button>}
    {onSkip && <button className="text-button schedule-skip" type="button" disabled={saving} onClick={onSkip}>Skip schedule</button>}
    {comparable && <a className="comparison-link" href="#one-shot">Compare with One Shot</a>}
    {selected && !result.demo && <CalendarExport planId={result.plan_id} enabled={calendarEnabled} />}
    {notice && <p role="status">{notice}</p>}
  </section>;
}

function ChatScheduleSummary({ candidate, previous, selected, isCurrent, onViewCurrent, onReview }) {
  const courses = candidate.sections.filter(section => section.credits > 0);
  const earlier = previous?.sections.filter(section => section.credits > 0) || [];
  const earlierCodes = new Set(earlier.map(section => section.course_id));
  const currentCodes = new Set(courses.map(section => section.course_id));
  const removed = earlier.filter(section => !currentCodes.has(section.course_id));
  const sectionIds = (schedule, code) => schedule.sections.filter(section => section.course_id === code)
    .map(section => section.id).sort().join(',');

  return <section className="chat-schedule-summary" aria-label={selected ? 'Selected schedule summary' : 'Skipped schedule summary'}>
    <h3>{selected ? 'Schedule selected' : 'Schedule skipped'} <span className="muted">· {candidate.credits} credits</span></h3>
    {!selected && previous && <p>Your saved schedule stayed the same.</p>}
    {removed.length > 0 && <p><strong>{selected ? 'Removed' : 'Proposed removals'}</strong>{' '}
      {removed.map(section => `${section.course_id} · ${section.title}`).join(', ')}
    </p>}
    <ul>{courses.map(section => {
      const code = section.course_id;
      const change = previous && (!earlierCodes.has(code)
        ? (selected ? 'Added' : 'New in proposal')
        : sectionIds(previous, code) !== sectionIds(candidate, code) ? 'Section change' : null);
      return <li key={code}><strong>{code}</strong> · {section.title}
        {change && <span className="muted"> ({change})</span>}
      </li>;
    })}</ul>
    {isCurrent && <button type="button" className="text-button" onClick={onViewCurrent}>View current schedule</button>}
    {onReview && <button type="button" className="text-button" onClick={onReview}>Review proposal</button>}
  </section>;
}

const defaults = { term: '2027-spring', school: 'SEAS', major: 'Computer Science', degree_level: 'undergraduate',
  minor: '', graduate_credits_remaining: '', year: '2',
  graduation_term: '2029-spring', max_credits: '18', interests: '', preferred_workload: '',
  preferred_courses: '', preferred_instructors: '', earliest_start: '', latest_end: '' };
const workloadOptions = { light: 'Light', balanced: 'Balanced', challenging: 'Challenging' };
const split = value => value.split(',').map(item => item.trim()).filter(Boolean);
const seasonNames = { spring: 'Spring', summer: 'Summer', fall: 'Fall' };
function termLabel(value) {
  const [year, season] = value.split('-');
  return `${seasonNames[season] || season} ${year}`;
}

const IMAGE_LIMIT = 12 * 1024 * 1024;
const IMAGE_ACCEPT = 'image/png,image/jpeg,image/webp,.png,.jpeg,.jpg,.webp';

function Profile({ pending, mode, planningTerms, uploadConfig }) {
  const [form, setForm] = useState(defaults);
  const [savedPreferences, setSavedPreferences] = useState({ interests: '', minor: '' });
  const [courses, setCourses] = useState([]);
  const [manualCodes, setManualCodes] = useState('');
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(null);
  const [filename, setFilename] = useState('');
  const [readingFile, setReadingFile] = useState('');
  const activeUpload = useRef(null);
  useEffect(() => () => activeUpload.current?.abort(), []);
  const [loadError, setLoadError] = useState('');
  const [loaded, setLoaded] = useState(false);
  const targetTerms = [...new Set([...planningTerms, form.term])];
  const firstYear = Number(form.term.slice(0, 4)) || 2027;
  const graduationTerms = [...new Set([
    ...Array.from({ length: 9 }, (_, i) => Object.keys(seasonNames).map(season => `${firstYear + i}-${season}`)).flat(),
    form.graduation_term,
  ])];

  function applySaved(profile) {
    if (!profile) return;
    const { completed_course_codes, interests, preferred_courses, preferred_instructors, ...fields } = profile;
    const degreeLevel = fields.degree_level ?? (/(?:\bMS|\bM\.S\.|-MS)\)?$/i.test(fields.major)
      ? 'masters' : 'undergraduate');
    setForm({ ...defaults, ...fields, degree_level: degreeLevel, interests: interests.join(', '),
      preferred_courses: preferred_courses?.join(', ') || '', preferred_instructors: preferred_instructors?.join(', ') || '' });
    setSavedPreferences({ interests: interests.join(', '), minor: fields.minor || '' });
    setCourses(completed_course_codes.map(code => ({ code, selected: true })));
  }

  useEffect(() => {
    let active = true;
    api('/v1/profile').then(({ data }) => { if (active) applySaved(data); })
      .catch(err => { if (active) setLoadError(err.message); })
      .finally(() => { if (active) setLoaded(true); });
    return () => { active = false; };
  }, []);
  const update = (name, value) => {
    setForm(previous => ({ ...previous, [name]: value }));
    setNotice('');
  };
  const field = (name, label, attrs = {}) => <label>{label}<input name={name} value={form[name]}
    onChange={event => update(name, event.target.value)} {...attrs} /></label>;
  const select = (name, label, options) => <label>{label}<select name={name} value={form[name]}
    onChange={event => update(name, event.target.value)}>
      {options.map(([value, text]) => <option key={value} value={value}>{text}</option>)}
    </select></label>;

  function example() {
    setForm({ ...defaults, term: planningTerms[0] || defaults.term, interests: mode === 'live' ? 'AI, machine learning' : 'systems' });
    setCourses(mode === 'live' ? ['COMS W1004', 'COMS W3134', 'ENGI E1006', 'MATH UN1101', 'MATH UN1102']
      .map(code => ({ code, selected: true })) : []);
    setFilename('');
    setManualCodes('');
    setNotice('');
    setError('');
  }

  async function upload(event) {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (!file) return;
    setError('');
    setNotice('');
    const browserImage = /^(image\/png|image\/jpeg|image\/webp)$/.test(file.type) || /\.(png|jpe?g|webp)$/i.test(file.name);
    const isPdf = file.type === 'application/pdf' || /\.pdf$/i.test(file.name);
    const limit = browserImage ? IMAGE_LIMIT : uploadConfig.transcript_limit;
    if (file.size > limit) {
      setError(`Upload one ${browserImage ? 'image' : 'transcript'} up to ${browserImage || uploadConfig.transcript_ocr ? 12 : 4} MB.`);
      return;
    }
    if (!isPdf && !browserImage && !uploadConfig.transcript_ocr) {
      setError('Choose a PDF, PNG, JPEG, or WebP file.');
      return;
    }
    const controller = new AbortController();
    activeUpload.current = controller;
    let timedOut = false;
    const timeout = window.setTimeout(() => {
      timedOut = true;
      controller.abort();
    }, isPdf || browserImage ? 55000 : 40000);
    setBusy('uploading');
    setReadingFile(file.name);
    try {
      let text;
      if (browserImage) {
        const { readTranscriptImage } = await import('./transcriptImage.js');
        text = (await readTranscriptImage(file, controller.signal)).trim();
      }
      if (browserImage && !text) {
        setError('No course codes detected. Try a sharper screenshot of the course rows.');
        return;
      }
      const { data } = await api(browserImage ? '/v1/transcripts/extract-image-text' : '/v1/transcripts/extract',
        browserImage ? new TextEncoder().encode(text) : file, { raw: true, signal: controller.signal });
      if (!data.courses.length) {
        setError('No course codes found. Try a clearer image or a PDF with selectable text.');
        return;
      }
      const detected = data.courses.map(course => ({ ...course, selected: course.status === 'completed' }));
      setCourses(previous => {
        if (!browserImage) return detected;
        const key = course => course.code.toUpperCase().replace(/\s+/g, '');
        const existing = new Set(previous.map(key));
        return [...previous, ...detected.filter(course => !existing.has(key(course)))];
      });
      setFilename(file.name);
      setNotice(data.warning || 'Review the detected courses, then save your profile.');
    } catch (err) {
      if (timedOut) setError('Reading the transcript took too long. Try a smaller, cropped image or a PDF with selectable text.');
      else if (controller.signal.aborted) setNotice('Upload canceled.');
      else setError(err instanceof TypeError ? 'Could not reach the transcript reader. Check the connection and retry.' : err.message);
    } finally {
      window.clearTimeout(timeout);
      activeUpload.current = null;
      setBusy(null);
      setReadingFile('');
    }
  }

  async function submit(event) {
    event.preventDefault();
    setNotice('');
    setError('');
    const entries = manualCodes.toUpperCase().split(/[,;\n]/).map(code => code.trim()).filter(Boolean);
    if (entries.some(code => !/^[A-Z]{4}\s*[A-Z]{1,2}\s*\d{4}$/.test(code))) {
      setError('Enter completed course codes such as COMS W1004, COMS W3134.');
      return;
    }
    const courseKey = code => code.toUpperCase().replace(/\s+/g, '');
    const entered = new Map(entries.map(code => {
      const key = courseKey(code);
      return [key, `${key.slice(0, 4)} ${key.slice(4)}`];
    }));
    const updatedCourses = courses.map(course => entered.delete(courseKey(course.code))
      ? { ...course, selected: true } : course);
    updatedCourses.push(...Array.from(entered.values(), code => ({ code, selected: true })));
    setBusy('saving');
    try {
      await api('/v1/profile', {
        ...form,
        school: form.school.trim(),
        major: form.major.trim(),
        minor: form.minor.trim() || null,
        graduate_credits_remaining: form.degree_level === 'masters' && form.graduate_credits_remaining
          ? Number(form.graduate_credits_remaining) : null,
        year: Number(form.year),
        max_credits: Number(form.max_credits),
        interests: split(form.interests),
        preferred_courses: split(form.preferred_courses).map(code => code.toUpperCase()),
        preferred_instructors: split(form.preferred_instructors),
        earliest_start: form.earliest_start || null,
        latest_end: form.latest_end || null,
        preferred_workload: form.preferred_workload || null,
        completed_course_codes: updatedCourses.filter(course => course.selected).map(course => course.code.trim()).filter(Boolean),
      }, { method: 'PUT' });
      setSavedPreferences({ interests: form.interests, minor: form.minor });
      setCourses(updatedCourses);
      setManualCodes('');
      setLoadError('');
      setNotice('Profile saved. Say “Plan my schedule” in chat.');
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(null);
    }
  }

  return <section className="panel profile" aria-labelledby="profile-heading">
    <div className="panel-heading"><h2 id="profile-heading"><UserRound size={17} aria-hidden="true" />Planning profile</h2>
      <button type="button" className="text-button" onClick={example} disabled={!loaded || !!busy}>Load example</button></div>
    <form className="profile-fields" onSubmit={submit}>
      {select('term', 'Target term', targetTerms.map(term => [term, termLabel(term)]))}
      {select('graduation_term', 'Graduation term', graduationTerms.map(term => [term, termLabel(term)]))}
      {field('school', 'School', { placeholder: 'SEAS, Columbia College, or General Studies', required: true, maxLength: 160 })}
      {select('degree_level', 'Degree level', [['undergraduate', 'Undergraduate'], ['masters', 'Master’s']])}
      {field('major', form.degree_level === 'masters' ? 'Program' : 'Major', {
        placeholder: form.degree_level === 'masters' ? 'Applied Mathematics' : 'e.g. Computer Science', required: true, maxLength: 160,
      })}
      {field('minor', 'Minor (optional)', { placeholder: 'e.g. Statistics', maxLength: 160 })}
      {field('year', 'Year in program', { type: 'number', min: 1, max: 8, required: true })}
      {field('max_credits', 'Max credits', { type: 'number', min: 12, max: 21, step: 0.5, required: true })}
      {form.degree_level === 'masters' && field('graduate_credits_remaining', 'MS credits remaining (optional)', {
        type: 'number', min: 1, max: 30, step: 0.5,
      })}
      <div className="wide">{field('interests', 'Interests', { placeholder: 'AI, machine learning' })}
        {(form.interests !== savedPreferences.interests || form.minor !== savedPreferences.minor) &&
          <p className="muted" role="status">Save your profile to use these changes in new schedules.</p>}
      </div>
      {select('preferred_workload', 'Preferred workload', [['', 'No preference'], ...Object.entries(workloadOptions)])}
      <details className="notes wide">
        <summary>Course and time preferences</summary>
        {field('preferred_courses', 'Preferred courses', { placeholder: 'MECE E3301, HUMA UN1123' })}
        {field('preferred_instructors', 'Preferred instructors', { placeholder: 'Names separated by commas' })}
        {field('earliest_start', 'Earliest start (ET)', { type: 'time' })}
        {field('latest_end', 'Latest end (ET)', { type: 'time' })}
      </details>
      <div className="wide transcript-upload">
        <label>Upload transcript
          <input type="file" accept={`application/pdf,${IMAGE_ACCEPT}${uploadConfig.transcript_ocr ? ',.heic,.tif,.tiff' : ''}`} onChange={upload}
            disabled={!loaded || !!busy} aria-describedby="transcript-help" />
        </label>
        <p className="muted" id="transcript-help">{uploadConfig.transcript_ocr ? 'PDF up to 12 MB.' : 'PDF with selectable text up to 4 MB.'}{' '}
          PNG, JPEG, or WebP up to 12 MB. Images are read in your browser.</p>
        <details className="notes">
          <summary>Enter completed course codes manually</summary>
          <label>Course codes, separated by commas
            <input value={manualCodes} onChange={event => { setManualCodes(event.target.value); setNotice(''); }}
              placeholder="COMS W1004, COMS W3134" maxLength={3500} disabled={!loaded || !!busy} />
          </label>
        </details>
        {busy === 'uploading' && <div className="transcript-progress">
          <p role="status" className="muted">Reading {readingFile}. Images and scans can take a little longer.</p>
          <button className="text-button" type="button" onClick={() => activeUpload.current?.abort()}>Cancel upload</button>
        </div>}
        {courses.length > 0 && <details className="notes transcript-review" open={!!filename}>
          <summary>Review courses ({courses.filter(course => course.selected).length} selected)</summary>
          {filename && <p className="muted transcript-name">{filename}</p>}
          <ul>{courses.map((course, index) => <li key={index}>
            <label className="course-choice"><input type="checkbox" checked={course.selected}
              onChange={event => {
                const selected = event.target.checked;
                setCourses(previous => previous.map((item, i) => i === index ? { ...item, selected } : item));
                setNotice('');
              }} />{course.title || course.code}</label>
            <input aria-label={`Course code for ${course.title || course.code}`} value={course.code} maxLength={50}
              onChange={event => {
                const code = event.target.value;
                setCourses(previous => previous.map((item, i) => i === index ? { ...item, code } : item));
                setNotice('');
              }} />
            {course.status === 'not_completed' && <p className="muted">Marked in progress or not passed</p>}
            {course.status === 'review' && <p className="muted">Verify that this course was completed</p>}
          </li>)}</ul>
        </details>}
      </div>
      <button className="primary wide" disabled={!loaded || !!busy || pending}>{busy === 'saving' ? 'Saving…' : 'Save profile'}</button>
      {notice && <p className="wide muted" role="status">{notice}</p>}
      {(error || loadError) && <p className="wide error" role="alert">{error || loadError}</p>}
    </form>
  </section>;
}

const criterionNames = { calendar: 'Calendar fit', workload: 'Workload', degree_fit: 'Degree progression', preferences: 'Student preferences' };
const meetingFormat = new Intl.DateTimeFormat('en-US', { weekday: 'short', hour: 'numeric', minute: '2-digit', timeZone: 'America/New_York' });
const classTime = new Intl.DateTimeFormat('en-US', { hour: 'numeric', minute: '2-digit', timeZone: 'America/New_York' });
const classDate = new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric', timeZone: 'America/New_York' });

function SourceLinks({ sources = [] }) {
  const unique = new Map();
  for (const source of sources) {
    if (/^https?:\/\//i.test(source.url || '') && !unique.has(source.url)) unique.set(source.url, source);
  }
  if (!unique.size) return null;
  return <details className="notes chat-sources">
    <summary>Sources ({unique.size})</summary>
    <ul>{[...unique.values()].map(source => <li key={source.url}>
      <a href={source.url} target="_blank" rel="noreferrer">{source.title}</a>
    </li>)}</ul>
  </details>;
}

function CourseSuggestions({ suggestions, onAdd, addLabel = 'Propose addition', heading = 'Open sections that fit', disabled = false }) {
  if (!suggestions?.length) return null;
  return <section className="course-suggestions" aria-label="Courses that fit">
    <h3>{heading}</h3>
    {suggestions.map(({ sections, review_summary, review_source, fit_reason }) => {
      const [course] = sections;
      const callNumber = course.id.match(/:(\d{5})$/)?.[1];
      const firstMeeting = meetingFormat.format(new Date(course.meetings[0].start));
      return <article className="course-option" key={course.id}>
        <header><h4>{course.title}</h4><span>{course.course_id} · {course.credits} credits
          {callNumber && ` · Call number ${callNumber}`}</span></header>
        {fit_reason && <p>{fit_reason}</p>}
        <dl>
          <dt>What you’ll learn</dt>
          <dd>{course.description || 'The catalog has no published description.'}</dd>
          <dt>Meeting times · New York</dt>
          <dd>
            <ul>{sections.map(section => {
              const meetings = [...section.meetings].sort((a, b) => Date.parse(a.start) - Date.parse(b.start));
              const slots = [...new Set(meetings.map(({ start, end }) =>
                `${meetingFormat.format(new Date(start))}–${classTime.format(new Date(end))}`
              ))];
              const first = classDate.format(new Date(meetings[0].start));
              const last = classDate.format(new Date(meetings.at(-1).start));
              return <li key={section.id}>
                {section !== course && <span>{section.source.title} · </span>}
                {slots.join(' · ')} <span className="muted">({first}{first !== last ? `–${last}` : ''})</span>
              </li>;
            })}</ul>
          </dd>
          <dt>Instructor and student reviews</dt>
          <dd><strong>{course.instructor || 'Instructor pending'}</strong>
            <p>{review_summary || 'No CULPA reviews matched this course and instructor.'}</p>
          </dd>
        </dl>
        <div className="course-option-links">
          {onAdd && <button className="secondary" type="button" disabled={disabled}
            aria-label={`${addLabel} ${course.course_id}, ${callNumber ? `call number ${callNumber}` : firstMeeting}`}
            onClick={() => onAdd(course.course_id, course.id)}>{addLabel}</button>}
          {sections.filter(section => /^https?:\/\//i.test(section.source.url || '')).map(section => (
            <a key={section.id} href={section.source.url} target="_blank" rel="noreferrer">
              {section === course ? 'Course directory' : section.source.title}
            </a>
          ))}
          {/^https?:\/\//i.test(review_source?.url || '') &&
            <a href={review_source.url} target="_blank" rel="noreferrer">CULPA reviews</a>}
        </div>
      </article>;
    })}
  </section>;
}

function ScheduleBuilder({ onBack, onProfile, onSelect }) {
  const [draft, setDraft] = useState(undefined);
  const [query, setQuery] = useState('');
  const [options, setOptions] = useState(null);
  const [proposal, setProposal] = useState(null);
  const [error, setError] = useState('');
  const [pending, setPending] = useState('');
  const [notice, setNotice] = useState('');

  async function load(signal) {
    try {
      const { data } = await api('/v1/schedule-draft', undefined, { signal });
      setDraft(data);
    } catch (err) {
      if (!signal?.aborted) setError(err.message);
    }
  }

  useEffect(() => {
    const controller = new AbortController();
    load(controller.signal);
    return () => controller.abort();
  }, []);

  async function act(action, sectionId) {
    setPending(action);
    setError('');
    setNotice('');
    const revision = { term: draft.term, expected_revision: draft.revision };
    try {
      if (action === 'search') {
        setOptions(null);
        const { data } = await api(`/v1/schedule-draft/options?${new URLSearchParams({ q: query })}`);
        if (data.term !== draft.term || data.revision !== draft.revision) {
          await load();
          setProposal(null);
          setNotice('Draft refreshed. Search again to check the latest fit.');
          return;
        }
        setOptions(data);
      } else if (action === 'review') {
        const { data } = await api('/v1/schedule-draft/review', revision);
        setProposal(data);
      } else {
        const { data } = await api('/v1/schedule-draft', {
          ...revision, action, section_id: sectionId,
        }, { method: 'PUT' });
        setDraft(data);
        setProposal(null);
        setOptions(null);
        setNotice(action === 'add' ? 'Course added to your draft.' : 'Course removed from your draft.');
      }
    } catch (err) {
      setError(err.message);
      if (err.status === 409) {
        setOptions(null);
        setProposal(null);
        await load();
      }
    } finally {
      setPending('');
    }
  }

  const courses = draft?.sections.filter(section => section.credits > 0) || [];
  const credits = courses.reduce((total, section) => total + section.credits, 0);
  return <section className="schedule-builder" aria-label="Build a schedule one class at a time">
    <div className="schedule-toolbar">
      {draft && <span className="schedule-term">{termLabel(draft.term)}</span>}
      <button className="secondary" type="button" onClick={onBack}>Back to current schedule</button>
    </div>
    {error && <p role="alert" className="error">{error}{draft === undefined &&
      <button type="button" className="text-button" onClick={() => { setError(''); load(); }}>Retry</button>}</p>}
    {draft === undefined && !error && <p role="status">Loading your draft…</p>}
    {draft === null && <div className="schedule-empty">
      <h2>Save your planning profile first</h2>
      <p>Your term, completed courses, and preferences determine which sections fit.</p>
      <button className="secondary" type="button" onClick={onProfile}>Open planning profile</button>
    </div>}
    {draft && <>
      <div className="builder-panels">
        <section className="schedule-card">
          <h2>Your draft</h2>
          <p className="muted">Changes save as you go. Review and select the draft when it’s ready to become your current schedule.</p>
          <Metrics entries={[[ 'Courses', courses.length ], [ 'Credits', credits ]]} />
          {!courses.length && <p>No classes added yet.</p>}
          <ul className="courses">{courses.map(course => <li key={course.id}>
            <div><span className="course-code">{course.course_id}</span><strong>{course.title}</strong>
              {draft.sections.filter(section => section.course_id === course.course_id).map(section => <p key={section.id}>
                {[...new Set(section.meetings.map(m => meetingFormat.format(new Date(m.start))))].join(' · ')}
              </p>)}
            </div>
            <button type="button" className="secondary" disabled={!!pending}
              aria-label={`Remove ${course.course_id}`} onClick={() => act('remove', course.id)}>Remove</button>
          </li>)}</ul>
          <button type="button" className="primary" disabled={!!pending || !courses.length}
            onClick={() => act('review')}>{pending === 'review' ? 'Checking…' : 'Review draft'}</button>
          {(notice || pending === 'add' || pending === 'remove') && <p role="status">{pending ? 'Saving draft…' : notice}</p>}
        </section>
        <section className="schedule-card">
          <h2>Find a class</h2>
          <form className="builder-search" onSubmit={event => { event.preventDefault(); act('search'); }}>
            <label htmlFor="course-search">Course code, title, topic, or instructor</label>
            <input id="course-search" type="search" value={query} maxLength={100} placeholder="e.g. user interface design"
              onChange={event => { setQuery(event.target.value); setOptions(null); }} disabled={!!pending} />
            <button type="submit" className="secondary" disabled={!!pending}>
              {pending === 'search' ? 'Searching…' : 'Find courses'}
            </button>
          </form>
          {options?.calendar_unavailable && <p className="muted">Google Calendar availability could not be checked. Class meeting conflicts were checked.</p>}
          {options && !options.options.length && <p>No matching open sections fit your draft and profile.</p>}
          <CourseSuggestions suggestions={options?.options} onAdd={(_, id) => act('add', id)}
            disabled={!!pending} addLabel="Add to draft" />
        </section>
      </div>
      {proposal && <Schedule key={proposal.plan_id} result={proposal} onSelect={onSelect} selectionLabel="Select this schedule" />}
    </>}
  </section>;
}

function CandidateColumn({ title, candidate }) {
  return <div className="comparison-column">
    <h3>{title}</h3>
    <p>{candidate.credits} credits</p>
    <ul className="courses">{candidate.sections.map(section => <li key={section.id}><div>
      <span className="course-code">{section.course_id}</span>
      <strong>{section.title}</strong>
      <p>{section.instructor || 'Instructor pending'}</p>
      <p>{[...new Set((section.meetings || []).map(m => meetingFormat.format(new Date(m.start))))].join(' · ') || 'Time unavailable'}</p>
    </div></li>)}</ul>
  </div>;
}

function ScheduleTable({ title, candidate, errors, empty }) {
  return <section className="schedule-comparison-column">
    <h3>{title}</h3>
    {!candidate && <p className="muted">{empty}</p>}
    {candidate && <>
      <p className="muted">{candidate.credits} credits</p>
      {candidate.sections.length ? <table className="comparison-table schedule-table">
        <thead><tr><th scope="col">Course</th><th scope="col">Instructor and meetings</th></tr></thead>
        <tbody>{candidate.sections.map(section => <tr key={section.id}>
          <th scope="row"><span className="course-code">{section.course_id}</span>{section.title}</th>
          <td>{section.instructor || 'Instructor pending'}
            <small>{[...new Set((section.meetings || []).map(m => meetingFormat.format(new Date(m.start))))].join(' · ') || 'Time unavailable'}</small>
          </td>
        </tr>)}</tbody>
      </table> : <p className="muted">No sections proposed.</p>}
      {!!errors?.length && <p className="error">Validation: {errors.map(code => rejectionText[code] || code.toLowerCase().replaceAll('_', ' ')).join(', ')}</p>}
    </>}
  </section>;
}

const winnerLabels = { primary: 'Planner wins', one_shot: 'One Shot wins', tie: 'Tie', neither: 'Neither passed validation' };

function JudgeTable({ judgment, compact = false }) {
  const columns = [['primary', judgment.primary], ['one_shot', judgment.one_shot]];
  return <section className="judge-results" aria-label="Evaluation scores">
    <div className="result-heading"><h3>Evaluation scores</h3>
      <strong className="winner" role="status">{winnerLabels[judgment.winner]}</strong>
    </div>
    <table className="comparison-table judge-table">
      <thead><tr><th scope="col">Criterion</th><th scope="col">Planner</th><th scope="col">One Shot</th></tr></thead>
      <tbody>
        <tr className="overall-score"><th scope="row">Overall score</th>
          {columns.map(([side, card]) => <td key={side} className={judgment.winner === side ? 'winning-score' : undefined}>
            <strong>{card.score.toFixed(1)} / 10</strong>
            <small>{card.validation_errors.length ? 'Failed validation' : 'Passed validation'}</small>
          </td>)}
        </tr>
        {Object.entries(judgment.rubric).map(([key, [weight, description]]) => <tr key={key}>
          <th scope="row">{criterionNames[key]} · {weight}%{!compact && <small>{description}</small>}</th>
          {columns.map(([side, card]) => <td key={side}>
            <strong>{card.marks[key].score} / 10</strong>{!compact && <p>{card.marks[key].reason}</p>}
          </td>)}
        </tr>)}
      </tbody>
    </table>
  </section>;
}

function Benchmark({ entries, metadata, error }) {
  const total = entries.length;
  const runDate = metadata?.as_of
    ? new Date(metadata.as_of).toLocaleDateString('en-US', {
      month: 'short', day: 'numeric', year: 'numeric', timeZone: 'America/New_York',
    })
    : null;
  const sides = ['primary', 'one_shot'];
  const mean = (side, select) => {
    const tenths = entries.reduce((sum, { judgment }) => sum + Math.round(select(judgment[side]) * 10), 0);
    return (Math.round(tenths * 10 / total) / 100).toFixed(2);
  };
  const ties = entries.filter(({ judgment }) => judgment.winner === 'tie').length;
  const rows = total ? [
    ['Passed hard validation', ...sides.map(side => `${entries.filter(({ judgment }) => !judgment[side].validation_errors.length).length}/${total}`)],
    ['Mean judge score', ...sides.map(side => `${mean(side, card => card.score)} / 10`)],
    ['Comparisons won', ...sides.map(side => entries.filter(({ judgment }) => judgment.winner === side).length)],
    ...Object.entries(criterionNames).map(([criterion, label]) => [label, ...sides.map(side => mean(side, card => card.marks[criterion].score))]),
  ] : [];
  return <section className="benchmark" aria-labelledby="benchmark-heading">
    <h2 id="benchmark-heading">Shared benchmark</h2>
    {total > 0 ? <>
      <p className="muted">{total} synthetic student profiles{metadata?.term && ` · ${termLabel(metadata.term)}`}
        {runDate && <> · <time dateTime={metadata.as_of}>Run {runDate}</time></>}
      </p>
      {metadata?.baseline_model && <p className="muted">
        One Shot used {metadata.baseline_model}{metadata.baseline_effort && ` with ${metadata.baseline_effort} reasoning`}. The blind judge used {metadata.model}.
      </p>}
      <table className="comparison-table benchmark-table">
        <thead><tr><th scope="col">Outcome</th><th scope="col">Planner</th><th scope="col">One Shot</th></tr></thead>
        <tbody>{rows.map(([label, primary, oneShot]) => <tr key={label}>
          <th scope="row">{label}</th><td>{primary}</td><td>{oneShot}</td>
        </tr>)}</tbody>
      </table>
      {ties > 0 && <p className="muted">{ties} {ties === 1 ? 'tie' : 'ties'}</p>}
      {metadata?.schedule_overlap && <p className="muted">
        Identical course lists in {metadata.schedule_overlap.identical_course_lists}/{total} cases ·{' '}
        Identical sections in {metadata.schedule_overlap.identical_section_lists}/{total} cases
      </p>}
    </> : <p className="muted">{error || (metadata ? 'The benchmark is unavailable.' : 'Loading benchmark…')}</p>}
  </section>;
}

function EvaluationDetails({ entry }) {
  const { judgment } = entry;
  return <div className="evaluation-details">
    <div className="comparison-grid">{[['planner', 'Planner schedule'], ['one_shot', 'One Shot schedule']].map(([key, label]) => (
      <section key={key}><h3>{label}</h3><p className="muted">{new Set(entry[key].map(course => course.course)).size} courses</p><ul className="evaluation-courses">
        {entry[key].map((course, index) => <li key={`${course.course}-${index}`}><span className="course-code">{course.course}</span> {course.title}</li>)}
      </ul></section>
    ))}</div>
    {entry.preference && <p className="muted">One Shot preference: {entry.preference}. The judge used the plan’s saved preferences for both schedules.</p>}
    <JudgeTable judgment={judgment} />
    {[['primary', 'Planner'], ['one_shot', 'One Shot']].map(([key, title]) => judgment[key].validation_errors.length > 0 &&
      <p key={key} className="muted">{title} validation: {judgment[key].validation_errors.map(code =>
        rejectionText[code] || code.toLowerCase().replaceAll('_', ' ')).join(', ')}.</p>)}
    <p className="muted">A hard validation failure caps the score at 4/10 and disqualifies the schedule from winning.</p>
    {judgment.evidence && <JudgeEvidence judgment={judgment} />}
  </div>;
}

function EvaluationTable({ entries, openId, onOpen }) {
  return <section className="evaluation-section">
    <h2>Results by student profile</h2>
    {entries.length ? <div className="benchmark-scroll"><table className="comparison-table evaluation-table">
      <thead><tr><th scope="col">Student profile</th><th scope="col">Planner</th><th scope="col">One Shot</th><th scope="col">Result</th></tr></thead>
      <tbody>{entries.map(entry => {
        const id = entry.case;
        const active = openId === id;
        return <React.Fragment key={id}>
          <tr><th scope="row">Case {entry.case}
            <small>Year {entry.year} · {entry.major} · {entry.school}</small>
            <small>Preferences: {entry.preferences.join(' · ')}</small>
            <small>Preferred course count: {entry.course_count ?? 'not specified'}</small>
          </th>{[['primary', entry.planner], ['one_shot', entry.one_shot]].map(([side, courses]) => <td key={side}>
            {entry.judgment[side].score.toFixed(1)}<small>{entry.judgment[side].validation_errors.length ? 'Failed' : 'Passed'} · {new Set(courses.map(course => course.course)).size} courses</small>
          </td>)}
            <td><button type="button" className="text-button" aria-expanded={active} onClick={() => onOpen(active ? null : id)}>
              {winnerLabels[entry.judgment.winner]} · {active ? 'Hide details' : 'View details'}</button></td></tr>
          {active && <tr><td colSpan={4}><EvaluationDetails entry={entry} /></td></tr>}
        </React.Fragment>;
      })}</tbody>
    </table></div> : <p className="muted">Published case details are unavailable.</p>}
  </section>;
}

function Comparison({ plan, selected, reference, referenceError, guestMode,
  command, onCommandUsed, compareSaved, onCompareSaved }) {
  const [baseline, setBaseline] = useState(null);
  const [judgment, setJudgment] = useState(null);
  const [error, setError] = useState('');
  const [traces, setTraces] = useState({});
  const [pending, setPending] = useState(null);
  const plannerCourses = new Set(plan?.recommended.candidate.sections.filter(section => section.credits).map(section => section.course_id));
  const baselineCourses = new Set(baseline?.candidate.sections.filter(section => section.credits).map(section => section.course_id));
  const sharedCourses = [...baselineCourses].filter(code => plannerCourses.has(code)).length;

  async function run(action) {
    setPending(action);
    setError('');
    try {
      const { data, runId } = await api(`/v1/plans/${plan.plan_id}/${action}`, {});
      if (action === 'one-shot') {
        setBaseline(data);
        setJudgment(null);
        setTraces(previous => ({ ...previous, evaluate: null }));
      } else {
        setJudgment(data);
      }
      setTraces(previous => ({ ...previous, [action]: runId }));
    } catch (err) {
      setError(err.message);
      if (err.runId) setTraces(previous => ({ ...previous, [action]: err.runId }));
    } finally {
      setPending(null);
    }
  }

  useEffect(() => {
    if (command === null || pending) return;
    onCommandUsed();
    document.getElementById('one-shot')?.scrollIntoView({ block: 'start' });
    if (plan && !guestMode) run('one-shot');
  }, [command, pending]);

  return <section id="one-shot" className="comparison-results" aria-labelledby="comparison-heading">
    <div className="result-heading comparison-heading">
      <h2 id="comparison-heading"><GitCompareArrows size={18} aria-hidden="true" />One Shot comparison</h2>
      {onCompareSaved && <label className="compare-choice"><span className="visually-hidden">Schedule to compare</span>
        <select value={compareSaved ? 'saved' : 'latest'} onChange={event => onCompareSaved(event.target.value === 'saved')}>
          <option value="latest">Latest proposal</option><option value="saved">Current schedule</option>
        </select></label>}
    </div>
    <details className="notes"><summary>One Shot prompt</summary>
      {reference ? <blockquote className="comparison-prompt">{reference.prompt}</blockquote>
        : <p className="muted">{referenceError || 'Loading the One Shot prompt…'}</p>}
    </details>
    <form className="comparison-actions" onSubmit={event => { event.preventDefault(); run('one-shot'); }}>
      <button type="submit" className="secondary" disabled={guestMode || !plan || !!pending}>{pending === 'one-shot' ? 'Running One Shot…' : baseline?.validation_errors?.length ? 'Retry One Shot' : 'One Shot'}</button>
      <button type="button" className="primary" disabled={guestMode || !baseline || !!pending}
        onClick={() => run('evaluate')}>{pending === 'evaluate' ? 'Evaluating…' : 'Evaluate'}</button>
      {!!pending && <span className="muted" role="status">{pending === 'one-shot' ? 'Generating a schedule…' : 'Comparing both schedules…'}</span>}
    </form>
    {guestMode && <p className="muted">One Shot and Evaluate are unavailable in guest mode.</p>}
    {error && <p role="alert" className="error">{error}</p>}
    {!!baseline?.validation_errors?.length && !pending && <p className="muted">
      {baseline.candidate.sections.length ? 'One Shot proposed a schedule that failed validation.' :
        'One Shot didn’t return any courses that matched the selected term’s available sections.'}{' '}
      Retry for a new proposal, or evaluate this attempt as a failed baseline.
    </p>}
    {baseline && plan ? <>
      {baselineCourses.size > 0 && <p className="muted">
        {sharedCourses === plannerCourses.size && sharedCourses === baselineCourses.size
          ? 'Both schedules contain the same courses. Compare section times and instructors below.'
          : `${sharedCourses} shared ${sharedCourses === 1 ? 'course' : 'courses'} between the two schedules.`}
      </p>}
      <div className="comparison-grid schedule-comparison">
        <ScheduleTable title={selected ? 'Selected planner schedule' : 'Recommended planner schedule'}
          candidate={plan.recommended.candidate} errors={judgment?.primary.validation_errors} />
        <ScheduleTable title="One Shot schedule" candidate={baseline.candidate}
          errors={judgment?.one_shot.validation_errors || baseline.validation_errors}
          empty="Run One Shot to generate a schedule." />
      </div>
      {judgment && <JudgeTable judgment={judgment} compact />}
    </>
      : <p className="muted">{plan ? 'Run One Shot to compare it with this planner schedule.' : 'Generate a planner schedule in chat to enable the comparison.'}</p>}
    {baseline?.rationale && <details className="notes"><summary>One Shot rationale</summary><p>{baseline.rationale}</p></details>}
    {judgment && <details className="notes"><summary>View scoring reasons</summary><JudgeTable judgment={judgment} /><JudgeEvidence judgment={judgment} /></details>}
    {traces['one-shot'] && <Trace runId={traces['one-shot']} label="View One Shot trace" />}
    {traces.evaluate && <Trace runId={traces.evaluate} label="View judge trace" />}
  </section>;
}

function JudgeEvidence({ judgment }) {
  const profile = judgment.evidence.profile;
  return <details className="comparison-evidence"><summary>Preferences and evidence used</summary>
        <p>{profile.major} · year {profile.year} · {profile.min_credits}–{profile.max_credits} credits · graduation {termLabel(profile.graduation_term)}</p>
        <p>Interests: {profile.interests.join(', ') || 'None supplied'}</p>
        {profile.goals.length > 0 && <p>Goals: {profile.goals.join(', ')}</p>}
        {profile.preferred_courses.length > 0 && <p>Preferred courses: {profile.preferred_courses.join(', ')}</p>}
        {!!profile.preferred_instructors?.length && <p>Preferred professors: {profile.preferred_instructors.join(', ')}</p>}
        {!!profile.preferred_teaching_styles?.length && <p>Teaching styles: {profile.preferred_teaching_styles.join(', ')}</p>}
        {profile.preferred_workload && <p>Preferred workload: {workloadOptions[profile.preferred_workload]}</p>}
        {!!profile.excluded_courses?.length && <p>Courses to avoid: {profile.excluded_courses.join(', ')}</p>}
        {!!profile.excluded_instructors?.length && <p>Professors to avoid: {profile.excluded_instructors.join(', ')}</p>}
        {profile.earliest_start && <p>Earliest start: {profile.earliest_start}</p>}
        {profile.latest_end && <p>Latest end: {profile.latest_end}</p>}
        {!!profile.avoid_weekdays?.length && <p>Days kept free: {profile.avoid_weekdays.map(day =>
          ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'][day]).join(', ')}</p>}
        {profile.course_count && <p>Requested course count: {profile.course_count}</p>}
        <p>Completed: {profile.completed_courses.join(', ') || 'None supplied'}</p>
        <p>Calendar: {judgment.evidence.calendar_coverage} · {judgment.evidence.busy_block_count} busy blocks</p>
        {judgment.evidence.sources.columbia_sequence && <p><a href={judgment.evidence.sources.columbia_sequence} target="_blank" rel="noreferrer">Columbia Bulletin</a></p>}
        {judgment.evidence.culpa_sources.map((url, i) => <p key={url}><a href={url} target="_blank" rel="noreferrer">CULPA review {i + 1}</a></p>)}
        {judgment.evidence.sources.community.map(note => <p key={note.url}>{note.course} · {note.summary} <a href={note.url} target="_blank" rel="noreferrer">Reddit anecdote</a></p>)}
        {judgment.evidence.one_shot_section_pool_truncated && <p>The One Shot section pool was capped.</p>}
        {judgment.evidence.warnings?.map(warning => <p key={warning}>{warning}</p>)}
      </details>;
}

function App({ uploadConfig, onSignOut, accountEmail }) {
  const [input, setInput] = useState('');
  const [conversation, setConversation] = useState(null);
  const [recentChats, setRecentChats] = useState([]);
  const [historyPending, setHistoryPending] = useState(false);
  const [historyError, setHistoryError] = useState('');
  const openingHistory = useRef(false);
  const [turns, setTurns] = useState([]);
  const [openEvaluation, setOpenEvaluation] = useState(null);
  const [comparisonCommand, setComparisonCommand] = useState(null);
  const [compareSaved, setCompareSaved] = useState(false);
  const [pending, setPending] = useState(false);
  const [mode, setMode] = useState(null);
  const [planningTerms, setPlanningTerms] = useState([defaults.term]);
  const [backendError, setBackendError] = useState('');
  const [selectedPlan, setSelectedPlan] = useState(null);
  const [savedPlanError, setSavedPlanError] = useState('');
  const [comparisonReference, setComparisonReference] = useState(null);
  const [referenceError, setReferenceError] = useState('');
  const [calendarEnabled, setCalendarEnabled] = useState(false);
  const [googleServices, setGoogleServices] = useState({});
  const [page, setPage] = useState('chat');
  const [building, setBuilding] = useState(false);
  const [reviewedDraft, setReviewedDraft] = useState(null);
  const [sentDraft, setSentDraft] = useState(null);
  const notebookTouched = useRef(false);
  const sendingDraft = useRef(false);
  const composerInput = useRef(null);
  const chatThread = useRef(null);
  const latestTurn = useRef(null);
  const lastTurn = turns.at(-1);

  useEffect(() => {
    if (page === 'chat' && chatThread.current && latestTurn.current) {
      chatThread.current.scrollTop = latestTurn.current.offsetTop - 18;
    }
  }, [page, lastTurn?.id, pending]);
  useEffect(() => { window.scrollTo(0, 0); }, [page]);

  async function refreshSavedPlan(signal) {
    try {
      const { data } = await api('/v1/plans/selected', undefined, { signal });
      if (!signal?.aborted) {
        setSelectedPlan(data);
        setSavedPlanError('');
      }
    } catch (err) {
      if (!signal?.aborted) setSavedPlanError('Could not load your saved schedule.');
    }
  }
  function applyNotebook(data) {
    setConversation(data.conversation_id);
    setTurns(data.turns.map(({ message, reply }) => ({
      id: reply.message_id, message, result: reply.result, followUp: reply.follow_up,
    })));
  }

  async function reopenChat(id) {
    if (pending || openingHistory.current || id === conversation && page === 'chat') return;
    notebookTouched.current = true;
    openingHistory.current = true;
    setHistoryPending(true);
    setHistoryError('');
    try {
      const { data } = await api(`/v1/chat/notebook?conversation_id=${encodeURIComponent(id)}`);
      applyNotebook(data);
      setReviewedDraft(null);
      setSentDraft(null);
      setCompareSaved(false);
      openChat();
    } catch {
      setHistoryError('Could not open this chat. Try again.');
    } finally {
      openingHistory.current = false;
      setHistoryPending(false);
    }
  }

  useEffect(() => {
    const controller = new AbortController();
    api('/health').then(({ data }) => {
      setMode(data.live_catalog ? 'live' : data.demo_snapshot ? 'demo' : 'snapshot');
      setCalendarEnabled(data.calendar_write);
      setGoogleServices(data.google_services || {});
      if (data.planning_terms?.length) setPlanningTerms(data.planning_terms);
    })
      .catch(() => setBackendError('Could not reach the planner backend.'));
    api('/v1/comparison/reference')
      .then(({ data }) => setComparisonReference(data))
      .catch(() => setReferenceError('The One Shot prompt and benchmark could not be loaded.'));
    refreshSavedPlan(controller.signal);
    api('/v1/chat/notebook', undefined, { signal: controller.signal }).then(({ data }) => {
      if (controller.signal.aborted || notebookTouched.current) return;
      applyNotebook(data);
    }).catch(() => {});
    api('/v1/chat/history', undefined, { signal: controller.signal }).then(({ data }) => {
      if (controller.signal.aborted) return;
      setRecentChats(current => [...current, ...data.filter(chat =>
        !current.some(item => item.conversation_id === chat.conversation_id))].slice(0, 3));
    }).catch(() => {});

    return () => controller.abort();
  }, []);

  async function approveDraft(draft) {
    if (sendingDraft.current) throw new Error('Gmail is already sending a draft.');
    sendingDraft.current = true;
    try {
      const { data } = await api(`/v1/email-drafts/${draft.id}/approve`, { approval_digest: draft.approval_digest });
      setSentDraft(data);
      if (data.status !== 'draft') setReviewedDraft(current => current?.id === draft.id ? null : current);
      return data;
    } finally {
      sendingDraft.current = false;
    }
  }

  async function send(message, { fresh = false } = {}) {
    if (pending || openingHistory.current || !message.trim()) return;
    notebookTouched.current = true;
    const oneShot = /^one[ -]shot$/i.test(message.trim());
    if (oneShot) {
      setInput('');
      setComparisonCommand('run');
      return;
    }
    const id = crypto.randomUUID();
    setTurns(previous => [...previous, { id, message, previousSchedule: selectedPlan?.plan.recommended.candidate }]);
    setPending(true);
    setInput('');
    composerInput.current?.focus({ preventScroll: true });
    try {
      if (/^\s*(?:please )?send (?:it|this (?:draft|email)|the (?:draft|email))[. !]*$/i.test(message)) {
        const data = reviewedDraft ? await approveDraft(reviewedDraft) : null;
        const status = !data ? 'Open an email draft and review the exact recipient and text first.'
          : data.status === 'sent' ? `Gmail accepted the message to ${data.to.join(', ')}.`
          : emailSendStatus(data) || 'Review the draft before sending.';
        setTurns(previous => previous.map(t => t.id === id ? { ...t, result: { type: 'message', message: status } } : t));
        return;
      }
      const { data, runId } = await api('/v1/chat/messages', {
        message, client_message_id: id,
        ...(conversation && !fresh ? { conversation_id: conversation } : {}),
      });
      setConversation(data.conversation_id);
      setRecentChats(previous => [{ conversation_id: data.conversation_id, title: message.trim().replace(/\s+/g, ' ').slice(0, 100) },
        ...previous.filter(chat => chat.conversation_id !== data.conversation_id)].slice(0, 3));
      if (data.result.type === 'schedule_result') setCompareSaved(false);
      setTurns(previous => previous.map(t => t.id === id ? { ...t, result: data.result, followUp: data.follow_up, runId } : t));
    } catch (err) {
      setTurns(previous => previous.map(t => t.id === id ? { ...t, error: err.message, runId: err.runId } : t));
    } finally {
      setPending(false);
    }
  }

  const latestPlan = turns.findLast(turn => turn.result?.type === 'schedule_result')?.result;
  const saved = selectedPlan?.plan;
  const hasTwoPlans = !!(latestPlan && saved && latestPlan.plan_id !== saved.plan_id);
  const comparisonPlan = hasTwoPlans ? (compareSaved ? saved : latestPlan) : saved || latestPlan;

  function openChat(message = '') {
    setPage('chat');
    setInput(message);
    requestAnimationFrame(() => composerInput.current?.focus());
  }

  function applySelection(selection) {
    setSelectedPlan(selection);
    setTurns(previous => previous.map(turn => turn.result?.plan_id === selection.plan.plan_id
      ? { ...turn, chosenSchedule: selection.plan.recommended.candidate, skipped: false }
      : turn));
  }

  function showSelection(selection) {
    applySelection(selection);
    setBuilding(false);
    setPage('schedule');
  }

  function openBuilder() {
    setBuilding(true);
    setPage('schedule');
  }

  function skipSchedule(id, skipped) {
    setTurns(previous => previous.map(turn => turn.id === id ? { ...turn, skipped } : turn));
  }

  return <div className="workspace">
    <a className="skip-link" href="#workspace-main">Skip to content</a>
    <WorkspaceNav page={page} onPage={next => { setBuilding(false); setPage(next); }} email={accountEmail} onSignOut={onSignOut} newChatDisabled={pending || historyPending || !turns.length}
      recentChats={recentChats} onOpenChat={reopenChat} conversation={conversation} historyPending={historyPending || pending}
      historyError={historyError}
      onNewChat={() => { notebookTouched.current = true; setConversation(null); setTurns([]); setReviewedDraft(null); setSentDraft(null); openChat(); }} />
    <main id="workspace-main" className="workspace-main" tabIndex={-1}>
    <header className="workspace-heading">
      <h1>{page === 'chat' ? 'Planner chat' : page === 'schedule'
        ? (building ? 'Build your schedule' : 'Current schedule') : 'Evaluations'}</h1>
      <div className="workspace-heading-actions">
        {page === 'chat' && <>
          <button className="secondary" type="button" onClick={openBuilder}>Build one class at a time</button>
          <a className="profile-jump" href="#profile-heading"><UserRound size={16} aria-hidden="true" />Profile</a>
        </>}
        {mode && <span className={`catalog-mode catalog-mode-${mode}`}>
          {mode === 'live' ? 'Columbia catalog' : mode === 'demo' ? 'Demo data' : 'Local snapshot'}
        </span>}
      </div>
    </header>
    {backendError && <p role="alert" className="error">{backendError}</p>}
    <div className={`layout${page === 'chat' ? '' : ' single-view'}`}>
      <div className="chat-workspace">
        <div className="chat-view" hidden={page !== 'chat'}><section className="chat" aria-label="Planner chat">
          {!!turns.length && <ChatPrompts compact send={send} pending={pending} signedIn={Boolean(onSignOut)} />}
          <div className="thread" ref={chatThread} aria-live="polite">
            {!turns.length && <div className="empty">
              <span className="empty-icon"><Sparkles size={29} strokeWidth={1.6} aria-hidden="true" /></span>
              <h2>Plan your semester</h2>
              <p>Save your planning profile for course recommendations based on your major and completed classes.</p>
              <ChatPrompts send={send} pending={pending} signedIn={Boolean(onSignOut)} />
            </div>}
            {turns.map(turn => {
              const isCurrent = Boolean(turn.result?.plan_id && selectedPlan?.plan.plan_id === turn.result.plan_id);
              const chosen = isCurrent ? selectedPlan.plan.recommended.candidate : turn.chosenSchedule;
              return <article className="turn" key={turn.id} ref={turn.id === lastTurn?.id ? latestTurn : null}>
              <div className="user-message">{turn.message}</div>
              <div className="answer">
                {turn.error && <p role="alert" className="error">{turn.error}</p>}
                {turn.result?.type === 'schedule_result'
                  ? (chosen || turn.skipped
                    ? <ChatScheduleSummary candidate={chosen || turn.result.recommended.candidate}
                        previous={turn.previousSchedule} selected={Boolean(chosen)} isCurrent={isCurrent}
                        onViewCurrent={() => setPage('schedule')}
                        onReview={turn.skipped ? () => skipSchedule(turn.id, false) : null} />
                    : <Schedule result={turn.result} onSelect={turn.followUp?.email_context?.action === 'drop' ? applySelection : showSelection}
                        selectionLabel={turn.followUp?.email_context?.action === 'drop'
                          ? (uploadConfig.guest_mode || turn.result.demo ? 'Confirm drop' : 'Confirm drop and update Calendar')
                          : undefined}
                        onRefresh={refreshSavedPlan} onSkip={() => skipSchedule(turn.id, true)}
                        comparable={!uploadConfig.guest_mode && comparisonPlan?.plan_id === turn.result.plan_id} />)
                  : turn.result && <>
                    <AssistantMarkdown>{turn.result.message}</AssistantMarkdown>
                    {turn.result.show_saved_schedule && <button type="button" className="text-button" onClick={() => setPage('schedule')}>View current schedule</button>}
                    {turn.result.calendar_plan_id && <CalendarExport planId={turn.result.calendar_plan_id}
                      enabled={calendarEnabled} removeCourse={turn.result.calendar_remove_course} />}
                    {(turn.result.email_draft_id || turn.result.show_email_composer) && <EmailPanel api={api}
                      enabled={Boolean(onSignOut)} draftId={turn.result.email_draft_id}
                      context={turn.result.email_context} example={turn.result.email_example} suggestedTo={turn.result.email_to || ''}
                      onReview={setReviewedDraft} onSend={approveDraft} sentDraft={sentDraft}
                      initialPurpose={turn.result.email_purpose || ''} />}
                    {turn.result.type === 'needs_input' && <>
                      <p className="muted">Reply here or fill in and save your <a href="#profile-heading">planning profile</a>.</p>
                      {turn.result.fields?.includes('completed_courses') && <p className="muted">
                        For example, “I completed COMS W1004 and COMS W3134,” or “I haven’t completed any courses.”
                      </p>}
                    </>}
                    <AssistantMarkdown>{turn.result.suggested_change}</AssistantMarkdown>
                    <CourseSuggestions suggestions={turn.result.course_suggestions}
                      heading={turn.result.replacement_course ? 'Replacement options' : undefined}
                      addLabel={turn.result.replacement_course ? 'Propose replacement' : undefined}
                      onAdd={pending || turn.result.can_propose_addition === false ? null : code => send(turn.result.replacement_course
                        ? `Replace ${turn.result.replacement_course} with ${code}`
                        : `Add ${code}`)} />
                    <SourceLinks sources={turn.result.citations} />
                  </>}
                {!turn.result && !turn.error && <p role="status" className="muted">Running…</p>}
                {isCurrent && turn.followUp?.email_context?.action === 'drop' && selectedPlan.calendar_cleanup &&
                  <CalendarCleanup plan={selectedPlan} onUpdate={setSelectedPlan} />}
                {turn.followUp && <section className="chat-follow-up" aria-label={turn.followUp.show_email_composer ? 'Email draft' : 'Professor follow-up'}>
                  <AssistantMarkdown>{turn.followUp.message}</AssistantMarkdown>
                  {(turn.followUp.email_draft_id || turn.followUp.show_email_composer) && <EmailPanel api={api}
                    enabled={Boolean(onSignOut)} draftId={turn.followUp.email_draft_id}
                    context={turn.followUp.email_context} example={turn.followUp.email_example} suggestedTo={turn.followUp.email_to || ''}
                    onReview={setReviewedDraft} onSend={approveDraft} sentDraft={sentDraft}
                    initialPurpose={turn.followUp.email_purpose || ''} />}
                  <SourceLinks sources={turn.followUp.citations} />
                </section>}
                {turn.runId && <Trace runId={turn.runId} />}
              </div>
            </article>;
            })}
          </div>
          <form className="composer" onSubmit={event => { event.preventDefault(); send(input); }}>
            <input ref={composerInput} aria-label="Message" placeholder="Ask about your semester…" value={input} onChange={event => setInput(event.target.value)} maxLength={4000}/>
            <button className="primary" disabled={pending || !input.trim()}>Send <ArrowUp size={17} aria-hidden="true" /></button>
          </form>
        </section>
        <Comparison key={comparisonPlan ? `${comparisonPlan.plan_id}:${comparisonPlan.recommended.candidate.id}` : 'empty'}
          plan={comparisonPlan} selected={!!saved && comparisonPlan?.plan_id === saved.plan_id}
          compareSaved={compareSaved} onCompareSaved={hasTwoPlans ? setCompareSaved : undefined}
          command={comparisonCommand} onCommandUsed={() => setComparisonCommand(null)}
          reference={comparisonReference} referenceError={referenceError} guestMode={uploadConfig.guest_mode} /></div>
        {page === 'schedule' && building && <ScheduleBuilder onBack={() => setBuilding(false)} onSelect={showSelection}
          onProfile={() => { openChat(); requestAnimationFrame(() => document.getElementById('profile-heading')?.scrollIntoView()); }} />}
        {page === 'schedule' && !building && <section id="saved-schedule" className="current-schedule" aria-label="Saved course schedule">
          <div className="schedule-toolbar">
            {selectedPlan?.term && <span className="schedule-term">{termLabel(selectedPlan.term)}</span>}
            <button type="button" className="primary" onClick={openBuilder}>Build one class at a time</button>
            {selectedPlan && <button type="button" className="secondary" onClick={() => { openChat('What requirements does my saved schedule cover?'); }}>Ask about this schedule</button>}
            <button type="button" className="secondary" disabled={pending} onClick={() => { openChat(); send('Generate a new schedule', { fresh: true }); }}>Generate a new schedule</button>
          </div>
        {savedPlanError && <p role="alert" className="error">{savedPlanError}{' '}
          <button type="button" className="text-button" onClick={() => refreshSavedPlan()}>Retry</button>
        </p>}
        {!selectedPlan && !savedPlanError && <div className="schedule-empty">
          <CalendarDays size={28} aria-hidden="true" /><h2>No schedule selected</h2><p>Select a proposal in chat to see it here.</p>
        </div>}
        {selectedPlan && <WeeklyMeetings sections={selectedPlan.plan.recommended.candidate.sections} />}
        {selectedPlan?.calendar_cleanup && <CalendarCleanup key={selectedPlan.plan.plan_id} plan={selectedPlan} onUpdate={setSelectedPlan} />}
        {selectedPlan && <div className="saved-schedules">
          <Schedule key={selectedPlan.plan.plan_id} result={selectedPlan.plan}
            selected revision={selectedPlan.revision} allowReplacement={!selectedPlan.pending_repair}
            calendarEnabled={calendarEnabled} onSelect={applySelection} onRefresh={refreshSavedPlan} />
          {selectedPlan.pending_repair && <Schedule key={selectedPlan.pending_repair.recommended.candidate.id}
            result={selectedPlan.pending_repair} revision={selectedPlan.revision}
            repair onSelect={applySelection} onRefresh={refreshSavedPlan} />}
        </div>}
        </section>}
        {page === 'evaluations' && <div className="evaluation-view">
          <Benchmark entries={comparisonReference?.cases || []} metadata={comparisonReference?.benchmark_metadata} error={referenceError} />
          <EvaluationTable entries={comparisonReference?.cases || []} openId={openEvaluation} onOpen={setOpenEvaluation} />
        </div>}
      </div>
      <aside className="sidebar" aria-label="Planning controls" hidden={page !== 'chat'}>
        <Profile pending={pending} mode={mode} planningTerms={planningTerms} uploadConfig={uploadConfig} />
        <ConnectionsPanel api={api} enabled={Boolean(onSignOut)} services={googleServices} />
      </aside>
    </div>
    </main>
  </div>;
}

function SessionGate() {
  const [config, setConfig] = useState(null);
  const [client, setClient] = useState(null);
  const [session, setSession] = useState(undefined);
  const [error, setError] = useState('');
  useEffect(() => {
    let subscription;
    let active = true;
    api('/v1/session/config').then(async ({ data }) => {
      if (!active) return;
      setConfig(data);
      if (data.sign_in_required) {
        const authClient = await createAuthClient(data);
        if (!active) return;
        setClient(authClient);
        const result = authClient.auth.onAuthStateChange((_, nextSession) => {
          accessToken = nextSession?.user?.email?.toLowerCase().endsWith('@columbia.edu')
            ? nextSession.access_token : null;
          setSession(nextSession);
        });
        subscription = result.data.subscription;
      }
    }).catch(err => { if (active) setError(err.message); });
    return () => { active = false; subscription?.unsubscribe(); accessToken = null; };
  }, []);

  async function signOut() {
    setError('');
    const { error: issue } = await client.auth.signOut({ scope: 'local' });
    if (issue) setError(issue.message);
  }

  if (config && !config.sign_in_required) return <App uploadConfig={config} />;
  if (session && !session.user.email?.toLowerCase().endsWith('@columbia.edu')) {
    return <Login client={client} ready={Boolean(client)}
      startupError="Sign in with a columbia.edu email address." />;
  }
  if (session) return <>
    {error && <p className="shell error" role="alert">{error}</p>}
    <App key={session.user.id} uploadConfig={config} onSignOut={signOut} accountEmail={session.user.email} />
  </>;
  return <Login client={client} ready={Boolean(client) && session === null} startupError={error} />;
}

createRoot(document.getElementById('root')).render(<SessionGate />);
