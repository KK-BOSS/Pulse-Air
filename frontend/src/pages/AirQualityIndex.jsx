import { useCallback, useEffect, useState } from 'react'
import {
  AqiCard,
  AqiHistoryChart,
  CategoryScale,
  DataAvailability,
  HealthAdvisory,
  PollutantBreakdown,
  StatsRow,
} from '../components/AqiPanels'
import {
  calculateAqi,
  getAqiCategories,
  getAqiCurrent,
  getAqiDetails,
  getAqiHistory,
  getAqiStats,
  getSensors,
} from '../services/airQualityService'
import { getErrorMessage } from '../services/api'

const REFRESH_MS = 30000
const RESOLUTIONS = [
  { key: 'hourly', label: 'Hourly' },
  { key: 'daily', label: 'Daily' },
]

const errorText = (e, fallback) => getErrorMessage(e) || fallback

export default function AirQualityIndex() {
  const [sensors, setSensors] = useState([])
  const [sensorId, setSensorId] = useState('')
  const [categories, setCategories] = useState([])
  const [verified, setVerified] = useState(true)
  const [record, setRecord] = useState(null)
  const [details, setDetails] = useState(null)
  const [stats, setStats] = useState(null)
  const [history, setHistory] = useState([])
  const [resolution, setResolution] = useState('hourly')
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const [loading, setLoading] = useState(true)
  const [running, setRunning] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  // sensors and the six categories, once
  useEffect(() => {
    getSensors()
      .then((list) => {
        const ids = (Array.isArray(list) ? list : []).map((s) => s.sensor_id ?? s.id).filter(Boolean)
        setSensors(ids)
        setSensorId((current) => current || ids[0] || '')
      })
      .catch((e) => setError(errorText(e, 'Could not load sensors')))
    getAqiCategories()
      .then((data) => {
        setCategories(data.categories || [])
        setVerified(Boolean(data.verified))
      })
      .catch((e) => setError(errorText(e, 'Could not load AQI categories')))
  }, [])

  const load = useCallback(async () => {
    if (!sensorId) return
    try {
      const [current, det, st, hist] = await Promise.all([
        getAqiCurrent(sensorId),
        getAqiDetails(sensorId),
        getAqiStats(sensorId),
        getAqiHistory({
          sensorId,
          resolution,
          startTime: from ? `${from}T00:00:00` : undefined,
          endTime: to ? `${to}T23:59:59` : undefined,
          perPage: 100,
          order: 'desc',
        }),
      ])
      setRecord(current[0] || null)
      setDetails(det)
      setStats(st)
      setHistory(hist.items)
      setError('')
    } catch (e) {
      setError(errorText(e, 'Could not load AQI data'))
    } finally {
      setLoading(false)
    }
  }, [sensorId, resolution, from, to])

  useEffect(() => {
    setLoading(true)
    load()
    const timer = setInterval(load, REFRESH_MS)
    return () => clearInterval(timer)
  }, [load])

  const handleCalculate = async () => {
    setRunning(true)
    setNotice('')
    try {
      const result = await calculateAqi({})
      setNotice(`Calculated ${result.calculated} new AQI record(s).`)
      await load()
    } catch (e) {
      setError(errorText(e, 'AQI calculation failed'))
    } finally {
      setRunning(false)
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">Air Quality Index</h1>
          <p className="text-sm text-slate-500">
            CPCB National AQI, calculated from filtered sensor readings.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <label className="text-sm text-slate-600">
            Sensor
            <select
              value={sensorId}
              onChange={(e) => setSensorId(e.target.value)}
              className="ml-2 rounded-md border border-slate-300 px-2 py-1 text-sm"
            >
              {sensors.map((id) => (
                <option key={id} value={id}>
                  {id}
                </option>
              ))}
            </select>
          </label>
          <button
            onClick={handleCalculate}
            disabled={running}
            className="rounded-lg bg-emerald-600 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-700 disabled:opacity-60"
          >
            {running ? 'Calculating…' : 'Calculate AQI'}
          </button>
        </div>
      </div>

      {!verified && (
        <div className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
          The breakpoint table comes from a secondary source and has not yet been verified against the
          official CPCB report.
        </div>
      )}
      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {error}
        </div>
      )}
      {notice && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-700">
          {notice}
        </div>
      )}

      {loading ? (
        <div className="py-20 text-center text-sm text-slate-400">Loading…</div>
      ) : (
        <>
          <div className="grid gap-4 lg:grid-cols-2">
            <AqiCard record={record} details={details} />
            <HealthAdvisory record={record} />
          </div>

          <StatsRow stats={stats} />

          <CategoryScale
            categories={categories}
            current={record?.calculation_status === 'valid' ? record.aqi_category : null}
          />

          <div className="grid gap-4 lg:grid-cols-2">
            <PollutantBreakdown
              details={details}
              categories={categories}
              dominant={record?.calculation_status === 'valid' ? record.dominant_pollutant : null}
            />
            <DataAvailability record={record} details={details} />
          </div>

          <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
              <h2 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                AQI history
              </h2>
              <div className="flex flex-wrap items-center gap-2 text-sm text-slate-600">
                <div className="flex overflow-hidden rounded-md border border-slate-300">
                  {RESOLUTIONS.map((r) => (
                    <button
                      key={r.key}
                      onClick={() => setResolution(r.key)}
                      className={`px-3 py-1 ${
                        resolution === r.key ? 'bg-slate-800 text-white' : 'bg-white hover:bg-slate-50'
                      }`}
                    >
                      {r.label}
                    </button>
                  ))}
                </div>
                <label>
                  From
                  <input
                    type="date"
                    value={from}
                    max={to || undefined}
                    onChange={(e) => setFrom(e.target.value)}
                    className="ml-1 rounded-md border border-slate-300 px-2 py-1"
                  />
                </label>
                <label>
                  To
                  <input
                    type="date"
                    value={to}
                    min={from || undefined}
                    onChange={(e) => setTo(e.target.value)}
                    className="ml-1 rounded-md border border-slate-300 px-2 py-1"
                  />
                </label>
                {(from || to) && (
                  <button
                    onClick={() => {
                      setFrom('')
                      setTo('')
                    }}
                    className="text-emerald-700 hover:underline"
                  >
                    Clear
                  </button>
                )}
              </div>
            </div>
            <AqiHistoryChart items={history} categories={categories} resolution={resolution} />
            <p className="mt-2 text-xs text-slate-400">
              Each point is the last valid AQI of the {resolution === 'daily' ? 'day' : 'hour'}; every
              AQI already uses its own 24-hour (CO: 8-hour) averages.
            </p>
          </section>
        </>
      )}
    </div>
  )
}