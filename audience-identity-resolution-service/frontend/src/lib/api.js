/** Thin fetch wrapper over the identity service API.
 *
 * All calls go through the Vite dev proxy (see vite.config.js) to the
 * Python service on :8080, so no base URL is baked in here. Every
 * helper throws an Error with the server's message on a non-2xx
 * response, so the UI can show the failure instead of rendering
 * nothing.
 */

async function request(path, options = {}) {
  const response = await fetch(path, {
    headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
    ...options,
  })
  const body = await response.json().catch(() => ({}))
  if (!response.ok) {
    throw new Error(body.error || `request to ${path} failed (${response.status})`)
  }
  return body
}

export const api = {
  health: () => request('/health'),
  metrics: () => request('/metrics'),
  clusters: () => request('/clusters').then((body) => body.clusters),
  quarantine: () => request('/quarantine').then((body) => body.quarantined),
  lookup: (idType, value) =>
    request(`/identities/${encodeURIComponent(idType)}/${encodeURIComponent(value)}`),
  ingest: (events, quarantineThreshold = 0.05) =>
    request('/events', {
      method: 'POST',
      body: JSON.stringify({ events, quarantine_threshold: quarantineThreshold }),
    }),
  evaluateSegments: (segments) =>
    request('/segments/evaluate', {
      method: 'POST',
      body: JSON.stringify({ segments }),
    }),
}
