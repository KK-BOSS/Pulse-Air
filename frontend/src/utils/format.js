/** Display helpers shared across the dashboard. */

export function formatValue(value, digits = 1) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return '--'
  return Number(value).toFixed(digits)
}

export function formatTime(iso) {
  if (!iso) return '--'
  return new Date(iso).toLocaleTimeString([], {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  })
}

export function formatDateTime(iso) {
  if (!iso) return '--'
  return new Date(iso).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' })
}

/** "5s ago", "3 min ago", "2 h ago", "4 d ago" */
export function timeAgo(iso, now = Date.now()) {
  if (!iso) return 'never'
  const seconds = Math.max(0, Math.round((now - new Date(iso).getTime()) / 1000))
  if (seconds < 60) return `${seconds}s ago`
  if (seconds < 3600) return `${Math.floor(seconds / 60)} min ago`
  if (seconds < 86400) return `${Math.floor(seconds / 3600)} h ago`
  return `${Math.floor(seconds / 86400)} d ago`
}

/** Simulated sensors use IDs starting with "SIM" so they are never mistaken for real hardware. */
export function isSimulated(sensorId) {
  return typeof sensorId === 'string' && sensorId.toUpperCase().startsWith('SIM')
}

/** Connectivity based on how recently a sensor sent a reading. */
export function getConnectionStatus(lastReadingIso, now = Date.now()) {
  if (!lastReadingIso) return 'no-data'
  const seconds = (now - new Date(lastReadingIso).getTime()) / 1000
  if (seconds <= 60) return 'online'
  if (seconds <= 300) return 'delayed'
  return 'offline'
}
    