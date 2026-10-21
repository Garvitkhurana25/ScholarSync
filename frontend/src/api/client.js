// Minimal fetch wrapper around the Django API. Requests go through the Vite
// proxy as same-origin /api/... calls, send the session cookie, and include
// the CSRF token on any state-changing method. JSON bodies and multipart
// (FormData) uploads are both supported.
const BASE = '/api'

function getCookie(name) {
  const value = `; ${document.cookie}`
  const parts = value.split(`; ${name}=`)
  if (parts.length === 2) return parts.pop().split(';').shift()
  return null
}

async function request(path, { method = 'GET', body } = {}) {
  const isForm = typeof FormData !== 'undefined' && body instanceof FormData
  const headers = {}
  // FormData sets its own multipart Content-Type with the boundary; JSON is
  // set explicitly.
  if (!isForm && body !== undefined) headers['Content-Type'] = 'application/json'

  const csrf = getCookie('csrftoken')
  if (csrf && !['GET', 'HEAD', 'OPTIONS'].includes(method)) {
    headers['X-CSRFToken'] = csrf
  }

  const response = await fetch(`${BASE}${path}`, {
    credentials: 'include',
    method,
    headers,
    body,
  })

  let data
  try {
    data = await response.json()
  } catch {
    data = null // response body was not JSON
  }

  if (!response.ok) {
    const message = data?.error || data?.detail || `Request failed (${response.status})`
    const error = new Error(message)
    error.status = response.status
    throw error
  }
  return data
}

export const api = {
  get: (path) => request(path),
  post: (path, body = {}) => request(path, { method: 'POST', body: JSON.stringify(body) }),
  put: (path, body = {}) => request(path, { method: 'PUT', body: JSON.stringify(body) }),
  patch: (path, body = {}) => request(path, { method: 'PATCH', body: JSON.stringify(body) }),
  upload: (path, formData) => request(path, { method: 'POST', body: formData }),
}
