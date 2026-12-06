import React from 'react';

const weekdays = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const zone = 'America/New_York';
const weekday = new Intl.DateTimeFormat('en-US', { timeZone: zone, weekday: 'short' });
const time = new Intl.DateTimeFormat('en-US', { timeZone: zone, hour: 'numeric', minute: '2-digit' });
const clock = new Intl.DateTimeFormat('en-GB', { timeZone: zone, hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });

export default function WeeklyMeetings({ sections }) {
  const days = new Map(weekdays.map(day => [day, new Map()]));
  const courseCodes = [...new Set(sections.map(section => section.course_id))];
  for (const section of sections) {
    const color = courseCodes.indexOf(section.course_id) % 4;
    for (const meeting of section.meetings || []) {
      const start = new Date(meeting.start);
      const end = new Date(meeting.end);
      const sortTime = clock.format(start);
      const range = `${time.format(start)}–${time.format(end)}`;
      const key = `${section.id}-${range}`;
      days.get(weekday.format(start))?.set(key, { key, sortTime, range, code: section.course_id, color });
    }
  }
  if (![...days.values()].some(day => day.size)) return null;
  return <section className="weekly-meetings" aria-labelledby="week-heading">
    <div className="result-heading"><h2 id="week-heading">Weekly meetings</h2><span className="muted">Eastern time</span></div>
    <div className="week-days">
      {[...days].filter(([day, meetings]) => meetings.size || (day !== 'Sat' && day !== 'Sun')).map(([day, meetings]) => (
        <div key={day} className={`week-day${meetings.size ? '' : ' week-day-empty'}`}>
          <h3>{day}</h3>
          {meetings.size ? <ul>{[...meetings.values()].sort((a, b) => a.sortTime.localeCompare(b.sortTime)).map(meeting => (
            <li key={meeting.key} className={`week-class week-class-${meeting.color}`}>
              <strong>{meeting.code}</strong><span>{meeting.range}</span>
            </li>
          ))}</ul> : <p>No classes</p>}
        </div>
      ))}
    </div>
  </section>;
}
