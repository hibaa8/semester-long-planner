// All calls to the FastAPI backend. Each request sends the student's Supabase
// access token, which the backend verifies to know who the student is.
import { supabase } from './supabaseClient'

const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000'

async function request(path, { method = 'GET', body } = {}) {
  const { data: { session } } = await supabase.auth.getSession()
  if (!session) throw new Error('You are not signed in.')

  const response = await fetch(`${API_URL}${path}`, {
    method,
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${session.access_token}`,
    },
    body: body ? JSON.stringify(body) : undefined,
  })

  const data = await response.json().catch(() => null)
  if (!response.ok) {
    const detail = data?.detail
    const message = typeof detail === 'string' ? detail : detail ? JSON.stringify(detail) : null
    throw new Error(message || `Request failed (${response.status})`)
  }
  return data
}

// POST /v1/chat/messages -> { conversation_id, message_id, result }
// result.type is one of: message, needs_input, schedule_result, blocked
export function sendChatMessage(message, conversationId) {
  return request('/v1/chat/messages', {
    method: 'POST',
    body: {
      message,
      client_message_id: crypto.randomUUID(),
      ...(conversationId ? { conversation_id: conversationId } : {}),
    },
  })
}

// GET /v1/plans/{plan_id} -> { plan, revision, selected_candidate_id, pending_repair }
export function getPlan(planId) {
  return request(`/v1/plans/${planId}`)
}

// POST /v1/plans/{plan_id}/selection -> saves the schedule as the student's plan.
// Does NOT register for classes.
export function selectCandidate(planId, candidateId, expectedRevision) {
  return request(`/v1/plans/${planId}/selection`, {
    method: 'POST',
    body: {
      candidate_id: candidateId,
      expected_revision: expectedRevision,
      idempotency_key: crypto.randomUUID(),
    },
  })
}
