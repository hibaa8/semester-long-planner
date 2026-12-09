import React, { useState } from 'react';
import { ArrowRight, CalendarDays, MessagesSquare, SlidersHorizontal } from 'lucide-react';
import { Brand } from './Workspace.jsx';

const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri'];
// Illustration only: rows are hours from 9 AM, so start 1.5 means 10:30 AM.
const CLASSES = [
  { day: 0, start: 1.5, length: 1.25, code: 'COMS 3157', title: 'Advanced Programming' },
  { day: 2, start: 1.5, length: 1.25, code: 'COMS 3157', title: 'Advanced Programming' },
  { day: 1, start: 0, length: 1.25, code: 'COMS 3203', title: 'Discrete Math' },
  { day: 3, start: 0, length: 1.25, code: 'COMS 3203', title: 'Discrete Math' },
  { day: 0, start: 4.5, length: 1.25, code: 'MATH 2010', title: 'Linear Algebra' },
  { day: 2, start: 4.5, length: 1.25, code: 'MATH 2010', title: 'Linear Algebra' },
  { day: 4, start: 1, length: 2, code: 'PSYC 1001', title: 'Science of Psychology' },
];
const BUSY = [
  { day: 1, start: 3, length: 3, label: 'Busy' },
  { day: 3, start: 3, length: 3, label: 'Busy' },
  { day: 4, start: 4, length: 2, label: 'Busy' },
];
const HOURS = 7;

function WeekPreview() {
  const place = ({ day, start, length }) => ({
    gridColumn: day + 2,
    top: `${(start / HOURS) * 100}%`,
    height: `${(length / HOURS) * 100}%`,
  });
  return <figure className="week-preview" aria-label="Example weekly schedule with classes and busy time">
    <div className="week-preview-heading"><CalendarDays size={19} aria-hidden="true" />
      <strong>Weekly schedule</strong><span>Example</span></div>
    <div className="week-preview-grid" aria-hidden="true">
      <span />
      {DAYS.map(day => <span key={day} className="week-preview-day">{day}</span>)}
      <div className="week-preview-times">
        {['9 AM', '11 AM', '1 PM', '3 PM'].map((time, i) =>
          <span key={time} style={{ top: `${(i * 2 / HOURS) * 100}%` }}>{time}</span>)}
      </div>
      {DAYS.map((day, i) => <div key={day} className="week-preview-column" style={{ gridColumn: i + 2 }}>
        {BUSY.filter(block => block.day === i).map((block, j) =>
          <div key={`busy-${j}`} className="week-preview-busy" style={place(block)}>{block.label}</div>)}
        {CLASSES.filter(block => block.day === i).map((block, j) =>
          <div key={`class-${j}`} className="week-preview-class" style={place(block)}>
            <strong>{block.code}</strong><span>{block.title}</span>
          </div>)}
      </div>)}
    </div>
  </figure>;
}

export default function Login({ client, ready, startupError }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function signIn() {
    setBusy(true);
    setError('');
    try {
      const { error: issue } = await client.auth.signInWithOAuth({
        provider: 'google',
        options: { redirectTo: new URL('/', window.location.origin).toString() },
      });
      if (issue) throw issue;
    } catch (issue) {
      setError(issue.message);
      setBusy(false);
    }
  }

  const message = startupError || error;
  const signInButton = <button className="primary landing-cta" type="button" onClick={signIn} disabled={!ready || busy}>
    {busy ? 'Opening Google…' : ready ? 'Sign in with Google' : 'Loading…'}
    <ArrowRight size={18} aria-hidden="true" />
  </button>;

  return <div className="landing">
    <header className="landing-bar">
      <Brand />
      <span className="landing-term">Spring 2027 planning is open</span>
    </header>

    <main>
      <section className="landing-hero">
        <div className="landing-copy">
          <h1>Plan your Columbia semester.</h1>
          <p className="landing-lede">
            Find courses that advance your major and fit your week. The planner checks the Columbia catalog, prerequisites, and your availability.
          </p>
          {signInButton}
          <p className="landing-note">
            Sign in with a columbia.edu Google account. The planner receives your name and email address.
          </p>
          {message && <p role="alert" className="error">{message}</p>}
        </div>
        <WeekPreview />
      </section>

      <section className="landing-section" aria-labelledby="how-it-works">
        <h2 id="how-it-works">How it works</h2>
        <ul className="landing-steps">
          <li>
            <SlidersHorizontal size={22} aria-hidden="true" />
            <h3>Save your planning profile</h3>
            <p>Add your school, major, year and completed courses, or upload your transcript and let the planner read it.</p>
          </li>
          <li>
            <CalendarDays size={22} aria-hidden="true" />
            <h3>Get a checked schedule</h3>
            <p>Every option is checked for prerequisites, credit limits and time conflicts, with professor reviews from CULPA alongside.</p>
          </li>
          <li>
            <MessagesSquare size={22} aria-hidden="true" />
            <h3>Keep it on track</h3>
            <p>Ask about deadlines, swap a class or try another option in chat. You can open the reasoning behind any answer.</p>
          </li>
        </ul>
      </section>

      <section className="landing-section landing-split">
        <div>
          <h2>What the planner can see</h2>
          <dl className="landing-access">
            <div><dt>Google sign-in</dt><dd>Your name and email address, to keep your profile and schedules private to you.</dd></div>
            <div><dt>Google Calendar, if you connect it</dt><dd>Availability checks use your busy times. Calendar export can add or remove the planner’s class meetings after you approve.</dd></div>
            <div><dt>Your registration</dt><dd>Nothing. The planner never registers you for classes. You still register through Columbia.</dd></div>
          </dl>
        </div>
        <div>
          <h2>Who it covers</h2>
          <p className="landing-coverage">
            Spring 2027 planning currently covers Computer Science, Mechanical Engineering, and Earth and Environmental
            Engineering in Columbia Engineering, Computer Science in Columbia College and General
            Studies, and Psychology and Political Science in Columbia College and General Studies.
          </p>
        </div>
      </section>

      <section className="landing-close">
        <h2>Ready to plan your semester?</h2>
        {signInButton}
      </section>
    </main>

    <footer className="landing-footer">
      A student project. Not affiliated with or endorsed by Columbia University. Always confirm requirements with your advisor.
    </footer>
  </div>;
}
