/** Small fetch wrapper for the care-ops API. Every call returns the
 *  parsed JSON body, and throws an Error with the server's message on
 *  a 4xx/5xx response so the UI can show it. */
export async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
    ...options,
  })
  const body = await response.json().catch(() => ({}))
  if (!response.ok) {
    throw new Error(body.error || `Request failed: ${response.status}`)
  }
  return body
}

export const listMembers = () => api('/v1/members')
export const memberRisk = () => api('/v1/analytics/member-risk')
export const throughput = (days = 7) => api(`/v1/analytics/throughput?days=${days}`)
export const overdue = () => api('/v1/analytics/overdue')
export const listTasks = (memberId, status) =>
  api(`/v1/members/${memberId}/care-tasks${status ? `?status=${status}` : ''}`)
export const createTask = (memberId, task) =>
  api(`/v1/members/${memberId}/care-tasks`, { method: 'POST', body: JSON.stringify(task) })
export const transitionTask = (taskId, action) =>
  api(`/v1/care-tasks/${taskId}/${action}`, { method: 'POST' })
export const listAppointments = (memberId) =>
  api(`/v1/members/${memberId}/appointments`)
