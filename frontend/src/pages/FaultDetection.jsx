import { useCallback, useEffect, useState } from 'react'
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import {
  getFaultEvaluation,
  getFaultHistory,
  getFaultModel,
  getFaultStatus,
} from '../services/faultService'

const REFRESH_MS = 30000
const STATUS_STYLE = {
  NORMAL: { label: 'Normal', cls: 'bg-emerald-100 text-emerald-800' },
  ANOMALY_DETECTED: { label: 'Anomaly detected', cls: 'bg-amber-100 text-amber-800' },
  POSSIBLE_SENSOR_FAULT: { label: 'Possible sensor fault', cls: 'bg-red-100 text-red-800' },
  INSUFFICIENT_DATA: { label: 'Insufficient data', cls: 'bg-slate-100 text-slate-600' },
}
const SEVERITY_CLS = {
  LOW: 'bg-sky-100 text-sky-800',
  MEDIUM: 'bg-amber-100 text-amber-800',
  HIGH: 'bg-orange-100 text-orange-800',
  CRITICAL: 'bg-red-600 text-white',
}
const NAMES = { pm25: 'PM2.5', pm10: 'PM10', co: 'CO', no2: 'NO₂', temperature: 'Temperature', humidity: 'Humidity' }
const errorText = (e, fallback) => e?.response?.data?.error?.message || e?.message || fallback
const pct = (v) => (v == null ? '–' : `${Number(v).toFixed(1)}%`)

function Badge({ className, children }) {
  return <span className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${className}`}>{children}</span>
}

function SensorCard({ item, active, onSelect }) {
  const st = STATUS_STYLE[item.status] || STATUS_STYLE.INSUFFICIENT_DATA
  return (
    <button
      onClick={() => onSelect(item.sensor_id)}
      className={`rounded-xl border bg-white p-4 text-left shadow-sm transition hover:shadow ${
        active ? 'border-slate-800' : 'border-slate-200'
      }`}
    >
      <div className="flex items-center justify-between gap-2">
        <span className="font-medium text-slate-900">{item.sensor_id}</span>
        <Badge className={st.cls}>{st.label}</Badge>
      </div>
      <div className="mt-1 text-xs text-slate-500">{item.data_origin}</div>
      <div className="mt-3 flex items-center gap-2 text-sm text-slate-600">
        {item.severity && <Badge className={SEVERITY_CLS[item.severity]}>{item.severity}</Badge>}
        <span>
          {item.score == null ? 'No score' : `Score ${item.score} / limit ${item.threshold}`}
        </span>
      </div>
    </button>
  )
}

function Detail({ item }) {
  if (!item) return null
  const st = STATUS_STYLE[item.status] || STATUS_STYLE.INSUFFICIENT_DATA
  return (
    <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
          {item.sensor_id} – current assessment
        </h2>
        <Badge className={st.cls}>{st.label}</Badge>
        {item.severity && <Badge className={SEVERITY_CLS[item.severity]}>{item.severity}</Badge>}
      </div>
      <p className="mt-3 text-sm text-slate-700">{item.reason}</p>
      {item.window_end && (
        <p className="mt-1 text-xs text-slate-500">
          Based on the 24 hours ending {item.window_end}. Parameters used:{' '}
          {(item.features || []).map((f) => NAMES[f] || f).join(', ')}.
        </p>
      )}
      {item.findings?.length > 0 && (
        <ul className="mt-3 list-disc space-y-1 pl-5 text-sm text-slate-700">
          {item.findings.map((f, i) => (
            <li key={i}>{f.detail}</li>
          ))}
        </ul>
      )}
    </section>
  )
}

function HistoryChart({ history }) {
  const data = (history?.points || [])
    .filter((p) => p.score != null)
    .map((p) => ({ ...p, label: p.time.slice(5, 16).replace('T', ' ') }))
  if (!data.length)
    return <p className="py-10 text-center text-sm text-slate-400">No hourly scores yet for this sensor.</p>
  return (
    <div className="h-64">
      <ResponsiveContainer>
        <LineChart data={data} margin={{ left: 0, right: 12, top: 8, bottom: 0 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
          <XAxis dataKey="label" tick={{ fontSize: 11 }} minTickGap={32} />
          <YAxis tick={{ fontSize: 11 }} />
          <Tooltip
            formatter={(v) => [v, 'Anomaly score']}
            labelFormatter={(l, p) => `${l} – ${p?.[0]?.payload?.status?.replaceAll('_', ' ') ?? ''}`}
          />
          <ReferenceLine y={data[0].threshold} stroke="#dc2626" strokeDasharray="5 4" label={{ value: 'limit', fontSize: 11, fill: '#dc2626' }} />
          <Line type="monotone" dataKey="score" stroke="#0f172a" dot={false} strokeWidth={1.6} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  )
}

function Evaluation({ evaluation, model }) {
  if (!evaluation) return null
  const faults = evaluation.synthetic_faults || {}
  const corr = Object.entries(evaluation.correlation?.parameters || {}).sort(
    (a, b) => Math.abs(b[1].spearman) - Math.abs(a[1].spearman),
  )
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
        <h2 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
          Why these parameters (correlation with AQI)
        </h2>
        <table className="mt-3 w-full text-sm">
          <thead className="text-left text-xs text-slate-500">
            <tr><th>Parameter</th><th>Spearman</th><th>Dominant</th><th>Used</th></tr>
          </thead>
          <tbody>
            {corr.map(([k, v]) => (
              <tr key={k} className="border-t border-slate-100">
                <td className="py-1">{NAMES[k] || k.toUpperCase()}</td>
                <td>{v.spearman.toFixed(2)}</td>
                <td>{pct(v.dominant_share * 100)}</td>
                <td>{evaluation.features.includes(k) ? 'Yes' : v.measured_by_pulse_air_sensor ? 'No' : 'Not measured'}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="mt-2 text-xs text-slate-500">{evaluation.correlation?.rule}</p>
      </section>
      <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
        <h2 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
          Test results – synthetic faults
        </h2>
        <table className="mt-3 w-full text-sm">
          <thead className="text-left text-xs text-slate-500">
            <tr><th>Fault</th><th>Detected</th><th>As sensor fault</th><th>VAE alone</th></tr>
          </thead>
          <tbody>
            {Object.entries(faults).map(([k, v]) => (
              <tr key={k} className="border-t border-slate-100">
                <td className="py-1 capitalize">{k}</td>
                <td>{pct(v.detected_any_pct)}</td>
                <td>{pct(v.possible_fault_pct)}</td>
                <td>{pct(v.vae_only_pct)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="mt-2 text-xs text-slate-500">
          {evaluation.synthetic_note} On clean real test data: {pct(evaluation.clean_test?.normal_pct)} normal.
          Trained on {model?.trained_on}.
        </p>
      </section>
    </div>
  )
}

export default function FaultDetection() {
  const [items, setItems] = useState([])
  const [sensorId, setSensorId] = useState('')
  const [history, setHistory] = useState(null)
  const [model, setModel] = useState(null)
  const [evaluation, setEvaluation] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    getFaultModel().then(setModel).catch((e) => setError(errorText(e, 'Could not load the model info')))
    getFaultEvaluation().then(setEvaluation).catch(() => setEvaluation(null))
  }, [])

  const load = useCallback(async () => {
    try {
      const list = await getFaultStatus()
      setItems(list)
      setSensorId((cur) => cur || list[0]?.sensor_id || '')
      setError('')
    } catch (e) {
      setError(errorText(e, 'Could not load fault status'))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    load()
    const timer = setInterval(load, REFRESH_MS)
    return () => clearInterval(timer)
  }, [load])

  useEffect(() => {
    if (!sensorId) return
    getFaultHistory(sensorId, 72).then(setHistory).catch(() => setHistory(null))
  }, [sensorId])

  const current = items.find((i) => i.sensor_id === sensorId)

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold text-slate-900">Anomaly &amp; Fault Detection</h1>
        <p className="text-sm text-slate-500">
          A variational auto-encoder (VAE) plus simple rules check the last 24 hours of raw readings. A high
          score means an unusual pattern; it is not proof of hardware damage.
        </p>
      </div>
      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>
      )}
      {loading ? (
        <div className="py-20 text-center text-sm text-slate-400">Loading…</div>
      ) : (
        <>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {items.map((item) => (
              <SensorCard key={item.sensor_id} item={item} active={item.sensor_id === sensorId} onSelect={setSensorId} />
            ))}
          </div>
          <Detail item={current} />
          <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <h2 className="mb-3 text-xs font-semibold uppercase tracking-wide text-slate-500">
              Anomaly score, last 72 hours{history?.counts ? ` – ${Object.entries(history.counts).map(([k, v]) => `${v} ${k.toLowerCase().replaceAll('_', ' ')}`).join(', ')}` : ''}
            </h2>
            <HistoryChart history={history} />
          </section>
          <Evaluation evaluation={evaluation} model={model} />
        </>
      )}
    </div>
  )
}
