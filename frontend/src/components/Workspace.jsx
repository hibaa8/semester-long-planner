import React from 'react';
import { ArrowUpRight, BarChart3, CalendarDays, CalendarRange, Clock3, GraduationCap,
  ListPlus, LogOut, Mail, MessageSquare, Plus, Sparkles } from 'lucide-react';

const views = [
  { id: 'chat', label: 'Planner chat', icon: MessageSquare },
  { id: 'schedule', label: 'Current schedule', icon: CalendarDays },
  { id: 'evaluations', label: 'Evaluations', icon: BarChart3 },
];

export function Brand() {
  return <span className="brand"><span className="brand-mark"><GraduationCap size={22} aria-hidden="true" /></span>
    <span>Semester Planner</span></span>;
}

export function WorkspaceNav({ page, onPage, onNewChat, newChatDisabled, email, onSignOut,
  recentChats, onOpenChat, conversation, historyPending, historyError }) {
  return <header className="workspace-rail">
    <Brand />
    <button className="new-chat" type="button" disabled={newChatDisabled} onClick={onNewChat}>
      <Plus size={17} aria-hidden="true" /><span>New chat</span>
    </button>
    <nav className="workspace-nav" aria-label="Planner views">
      {views.map(({ id, label, icon: Icon }) => <button key={id} type="button"
        aria-current={page === id ? 'page' : undefined} onClick={() => onPage(id)}>
        <Icon size={17} aria-hidden="true" /><span>{label}</span>
      </button>)}
    </nav>
    {recentChats.length > 0 && <details className="recent-chats">
      <summary>Recent chats</summary>
      <ul>{recentChats.map(chat => <li key={chat.conversation_id}>
        <button type="button" title={chat.title} aria-current={page === 'chat' && conversation === chat.conversation_id ? 'true' : undefined}
          disabled={historyPending} onClick={() => onOpenChat(chat.conversation_id)}>{chat.title}</button>
      </li>)}</ul>
      {historyError && <p role="alert">{historyError}</p>}
    </details>}
    {onSignOut && <div className="account">
      {email && <><span className="account-avatar" aria-hidden="true">{email[0].toUpperCase()}</span>
        <span className="account-email" title={email}>{email}</span></>}
      <button type="button" className="account-sign-out" aria-label="Sign out" title="Sign out" onClick={onSignOut}>
        <LogOut size={17} aria-hidden="true" />
      </button>
    </div>}
  </header>;
}

const prompts = [
  { label: 'Plan my schedule', message: 'Plan my schedule', icon: Sparkles },
  { label: 'Find a course to add', message: 'What courses can I add?', icon: ListPlus },
  { label: 'Registration deadlines', message: 'When does registration end?', icon: CalendarRange },
  { label: 'Check my availability', message: 'When am I busy on Google Calendar this week?', icon: Clock3 },
  { label: 'Ask about my schedule', message: 'What’s my current schedule?', icon: CalendarDays },
  { label: 'Draft an email', message: 'Draft an email', icon: Mail, signedIn: true },
];

export function ChatPrompts({ send, pending, signedIn, compact }) {
  return <div role="group" aria-label="Example questions" className={compact ? 'chat-shortcuts' : 'chat-starters'}>
    {prompts.filter(prompt => !prompt.signedIn || signedIn).map(({ label, message, icon: Icon }) => (
      <button type="button" key={message} disabled={pending} onClick={() => send(message)}>
        <Icon size={compact ? 14 : 17} aria-hidden="true" /><span>{label}</span>
        {!compact && <ArrowUpRight className="prompt-arrow" size={14} aria-hidden="true" />}
      </button>
    ))}
  </div>;
}
