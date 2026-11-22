import axios from 'axios'

const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL,
  timeout: 10000,
})

/** Turn any Axios failure into a short message that is safe to show the user. */
export function getErrorMessage(err) {
  const apiMessage = err?.response?.data?.error?.message
  if (apiMessage) return apiMessage
  if (err?.code === 'ECONNABORTED') return 'The request timed out. Is the backend running?'
  if (err?.request && !err.response) {
    return 'Cannot reach the backend. Make sure Flask is running on port 5000.'
  }
  return err?.message || 'Something went wrong.'
}

export default api