import { useCallback, useEffect, useRef, useState } from 'react'
import { getErrorMessage } from '../services/api'

/**
 * Calls `fetcher` immediately and then every `intervalMs`.
 * Returns { data, error, loading, lastUpdated, refresh }.
 * On a failed refresh the previous data is kept, so the screen doesn't go blank.
 */
export default function usePolling(fetcher, intervalMs = 5000) {
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)
  const [loading, setLoading] = useState(true)
  const [lastUpdated, setLastUpdated] = useState(null)

  const fetcherRef = useRef(fetcher)
  const inFlight = useRef(false)

  useEffect(() => {
    fetcherRef.current = fetcher
  })

  const refresh = useCallback(async () => {
    if (inFlight.current) return // never stack up overlapping requests
    inFlight.current = true
    try {
      const result = await fetcherRef.current()
      setData(result)
      setError(null)
      setLastUpdated(new Date())
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      inFlight.current = false
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    refresh()
    const id = setInterval(refresh, intervalMs)
    return () => clearInterval(id)
  }, [refresh, intervalMs])

  return { data, error, loading, lastUpdated, refresh }
}
