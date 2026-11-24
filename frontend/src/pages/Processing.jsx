import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import {
  getProcessingStats,
  getRecentProcessed,
  getSensors,
  runProcessing,
} from '../services/airQualityService'

const PARAMETERS = [
  { key: 'pm25', label: 'PM2.5', unit: 'µg/m³' },
  { key: 'pm10', label: 'PM10', unit: 'µg/m³' },
  { key: 'co', label: 'CO', unit: 'mg/m³' },
  { key: 'no2', label: 'NO₂', unit: 'µg/m³' },
  { key: 'temperature', label: 'Temperature', unit: '°C' },
  { key: 'humidity', label: 'Humidity', unit: '%' },
]
const WINDOWS = [60, 120, 300, 600]
const REFRESH_MS = 10000

const STATUS_STYLE = {
  good: 'bg-emerald-100 text-emerald-700',
  suspect: 'bg-amber-100 text-amber-700',
  degraded: 'bg-orange-100 text-orange-700',
  poor: 'bg-red-100 text-red-700',
}

// ---- tolerate either nested ({raw:{pm25}}) or flat ({raw_pm25}) API rows ----
const pick = (row, group, key) => row?.[group]?.[key] ?? row?.[`${group}_${key}`] ?? null

function parseFlags(row) {
  let flags = row.quality_flags ?? row.flags ?? {}
  if (typeof flags === 'string') {
    try {
      flags = JSON.parse(flags)
    } catch {
      flags = {}
    }
  }
  return flags || {}
}

function StatusBadge({ status }) {
  return (
    <span
      className={`rounded-full px-2 py-0.5 text-xs font-medium capitalize ${
        STATUS_STYLE[status] || 'bg-slate-100 text-slate-600'
      }`}
    >
      {status || 'unknown'}
    </span>
  )
}

function StatCard({ label, value, hint }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="text-xs font-medium uppercase tracking-wide text-slate-500">{label}</div>
      <div className="mt-1 text-2xl font-semibold text-slate-900">{value ?? '–'}</div>
      {hint && <div className="mt-0.5 text-xs text-slate-400">{hint}</div>}
    </div>
  )
}

export default function Processing() {
  const [sensors, setSensors] = useState([])
  const [sensorId, setSensorId] = useState('')
  const [parameter, setParameter] = useState('pm25')
  const [windowSize, setWindowSize] = useState(120)
  const [rows, setRows] = useState([])
  const [stats, setStats] = useState(null)
  const [loading, setLoading] = useState(true)
  const [running, setRunning] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const param = PARAMETERS.find((p) => p.key === parameter)

  // sensor list, once
  useEffect(() => {
    getSensors()
      .then((list) => {
        const ids = (Array.isArray(list) ? list : []).map((s) => s.sensor_id ?? s.id).filter(Boolean)
        setSensors(ids)
        setSensorId((current) => current || ids[0] || '')
      })
      .catch((e) => setError(e.message || 'Could not load sensors'))
  }, [])

  const load = useCallback(async () => {
    if (!sensorId) return
    try {
      const [data, st] = await Promise.all([
        getRecentProcessed(sensorId, windowSize),
        getProcessingStats(),
      ])
      setRows(data)
      setStats(st)
      setError('')
    } catch (e) {
      setError(e.response?.data?.message || e.message || 'Could not load processed data')
    } finally {
      setLoading(false)
    }
  }, [sensorId, windowSize])

  // load now and refresh periodically
  useEffect(() => {
    setLoading(true)
    load()
    const timer = setInterval(load, REFRESH_MS)
    return () => clearInterval(timer)
  }, [load])

  const handleRun = async () => {
    setRunning(true)
    setNotice('')
    try {
      const result = await runProcessing({})
      setNotice(result?.message || 'Processing finished.')
      await load()
    } catch (e) {
      setError(e.response?.data?.message || e.message || 'Processing failed')
    } finally {
      setRunning(false)
    }
  }

  // chart data for the chosen parameter; flagged raw points get their own marker
  const chartData = useMemo(
    () =>
      rows.map((r) => {
        const flags = parseFlags(r)
        const raw = pick(r, 'raw', parameter)
        const flagged = (flags[parameter] || []).some((f) => f === 'outlier' || f === 'level_shift')
        return {
          time: new Date(r.timestamp).toLocaleTimeString(),
          raw,
          filtered: pick(r, 'filtered', parameter),
          flagged: flagged ? raw : null,
        }
      }),
    [rows, parameter],
  )

  const tableRows = useMemo(() => [...rows].reverse().slice(0, 12), [rows])
  const byStatus = stats?.by_quality_status || {}

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">Data Processing</h1>
          <p className="text-sm text-slate-500">
            Raw sensor readings versus Kalman-filtered values. Raw data is never modified.
          </p>
        </div>
        <button
          onClick={handleRun}
          disabled={running}
          className="rounded-lg bg-emerald-600 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-700 disabled:opacity-60"
        >
          {running ? 'Processing…' : 'Run processing'}
        </button>
      </div>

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

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <StatCard label="Raw readings" value={stats?.raw_total} />
        <StatCard label="Processed" value={stats?.processed_total} />
        <StatCard label="Waiting" value={stats?.unprocessed} hint="not yet processed" />
        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="text-xs font-medium uppercase tracking-wide text-slate-500">Quality</div>
          <div className="mt-2 flex flex-wrap gap-1.5">
            {['good', 'suspect', 'degraded', 'poor'].map((s) => (
              <span key={s} className="flex items-center gap-1">
                <StatusBadge status={s} />
                <span className="text-sm font-semibold text-slate-700">{byStatus[s] ?? 0}</span>
              </span>
            ))}
          </div>
        </div>
      </div>

      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
        <div className="mb-4 flex flex-wrap gap-3">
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
          <label className="text-sm text-slate-600">
            Parameter
            <select
              value={parameter}
              onChange={(e) => setParameter(e.target.value)}
              className="ml-2 rounded-md border border-slate-300 px-2 py-1 text-sm"
            >
              {PARAMETERS.map((p) => (
                <option key={p.key} value={p.key}>
                  {p.label}
                </option>
              ))}
            </select>
          </label>
          <label className="text-sm text-slate-600">
            Last
            <select
              value={windowSize}
              onChange={(e) => setWindowSize(Number(e.target.value))}
              className="ml-2 rounded-md border border-slate-300 px-2 py-1 text-sm"
            >
              {WINDOWS.map((w) => (
                <option key={w} value={w}>
                  {w} readings
                </option>
              ))}
            </select>
          </label>
        </div>

        {loading ? (
          <div className="flex h-72 items-center justify-center text-sm text-slate-400">
            Loading…
          </div>
        ) : chartData.length === 0 ? (
          <div className="flex h-72 flex-col items-center justify-center gap-1 text-center text-sm text-slate-500">
            <span>No processed readings for this sensor yet.</span>
            <span className="text-slate-400">Click “Run processing” to filter the raw data.</span>
          </div>
        ) : (
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart data={chartData} margin={{ top: 5, right: 16, bottom: 5, left: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="time" tick={{ fontSize: 11 }} minTickGap={40} />
                <YAxis
                  tick={{ fontSize: 11 }}
                  domain={['auto', 'auto']}
                  unit={` ${param.unit}`}
                  width={80}
                />
                <Tooltip />
                <Legend />
                <Line
                  type="monotone"
                  dataKey="raw"
                  name="Raw"
                  stroke="#94a3b8"
                  strokeWidth={1}
                  dot={false}
                  isAnimationActive={false}
                />
                <Line
                  type="monotone"
                  dataKey="filtered"
                  name="Kalman filtered"
                  stroke="#059669"
                  strokeWidth={2.5}
                  dot={false}
                  isAnimationActive={false}
                />
                <Line
                  dataKey="flagged"
                  name="Flagged raw value"
                  stroke="none"
                  dot={{ r: 4, fill: '#dc2626', stroke: '#dc2626' }}
                  activeDot={false}
                  isAnimationActive={false}
                  legendType="circle"
                />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        )}
      </div>

      {tableRows.length > 0 && (
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-sm">
          <table className="w-full text-left text-sm">
            <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-4 py-2">Time</th>
                <th className="px-4 py-2">Raw {param.label}</th>
                <th className="px-4 py-2">Filtered</th>
                <th className="px-4 py-2">Status</th>
                <th className="px-4 py-2">Flags</th>
              </tr>
            </thead>
            <tbody>
              {tableRows.map((r) => {
                const flags = parseFlags(r)
                const all = Object.entries(flags).flatMap(([k, v]) =>
                  (v || []).map((f) => (k === '_reading' ? f : `${k}: ${f}`)),
                )
                const raw = pick(r, 'raw', parameter)
                const filt = pick(r, 'filtered', parameter)
                return (
                  <tr key={r.id ?? r.reading_id ?? r.timestamp} className="border-t border-slate-100">
                    <td className="px-4 py-2 text-slate-600">
                      {new Date(r.timestamp).toLocaleTimeString()}
                    </td>
                    <td className="px-4 py-2">{raw == null ? '—' : Number(raw).toFixed(2)}</td>
                    <td className="px-4 py-2 font-medium text-emerald-700">
                      {filt == null ? '—' : Number(filt).toFixed(2)}
                    </td>
                    <td className="px-4 py-2">
                      <StatusBadge status={r.quality_status ?? r.status} />
                    </td>
                    <td className="px-4 py-2 text-xs text-slate-500">
                      {all.length ? all.join(', ') : '—'}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}