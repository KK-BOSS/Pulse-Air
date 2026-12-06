import { useEffect, useState } from 'react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { getForecast, getForecastModels } from '../services/forecastService'

const REFRESH_MS = 60000
const CATEGORY_CLS = {
  Good: 'bg-emerald-100 text-emerald-800',
  Satisfactory: 'bg-lime-100 text-lime-800',
  Moderate: 'bg-amber-100 text-amber-800',
  Poor: 'bg-orange-100 text-orange-800',
  'Very Poor': 'bg-red-100 text-red-800',
  Severe: 'bg-red-700 text-white',
}
const MODELS = ['Persistence', 'Ridge', 'Random Forest', 'XGBoost', 'CNN-GRU']
const errorText = (e, fallback) => e?.response?.data?.error?.message || e?.message || fallback

function ForecastCard({ item }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="flex items-center justify-between gap-2">
        <span className="font-medium text-slate-900">{item.sensor_id}</span>
        <span className="text-xs text-slate-500">{item.data_origin}</span>
      </div>
      {item.status !== 'OK' ? (
        <p className="mt-3 text-sm text-slate-500">
          <span className="font-medium">Insufficient data.</span> {item.reason}
        </p>
      ) : (
        <>
          <p className="mt-2 text-xs text-slate-500">Now: AQI proxy {item.current_aqi_proxy}</p>
          <div className="mt-3 grid grid-cols-3 gap-2">
            {item.forecasts.map((f) => (
              <div key={f.horizon_hours} className="rounded-lg bg-slate-50 p-2 text-center">
                <div className="text-xs text-slate-500">+{f.horizon_hours} h</div>
                <div className="text-xl font-semibold text-slate-900">{Math.round(f.aqi_proxy)}</div>
                <span className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${CATEGORY_CLS[f.category] || ''}`}>
                  {f.category}
                </span>
              </div>
            ))}
          </div>
          <p className="mt-2 text-xs text-slate-400">Based on the 24 hours ending {item.window_end}</p>
        </>
      )}
    </div>
  )
}

export default function Forecast() {
  const [items, setItems] = useState([])
  const [report, setReport] = useState(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    getForecastModels().then(setReport).catch((e) => setError(errorText(e, 'Could not load the model comparison')))
  }, [])
  useEffect(() => {
    const load = () =>
      getForecast()
        .then((d) => { setItems(d); setError('') })
        .catch((e) => setError(errorText(e, 'Could not load forecasts')))
        .finally(() => setLoading(false))
    load()
    const t = setInterval(load, REFRESH_MS)
    return () => clearInterval(t)
  }, [])

  const test = report?.results
  const horizons = report?.horizons_h || []
  const bars = horizons.map((h) => {
    const row = { horizon: `+${h} h` }
    MODELS.forEach((m) => { row[m] = test?.[m]?.test?.[`+${h}h`]?.mae })
    return row
  })
  const series = report?.test_series
  const line = series ? series.time.map((t, i) => ({ t: t.slice(5, 13).replace('T', ' '), actual: series.actual_1h[i], cnn: series.cnn_gru_1h[i] })) : []

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold text-slate-900">AQI Forecast</h1>
        <p className="text-sm text-slate-500">
          CNN-GRU forecast of the hourly AQI proxy (highest CPCB sub-index of PM2.5, PM10, NO₂, CO) for the next 1, 3 and 6
          hours. It is a proxy for the official 24 h AQI. Simulated sensors are labelled SIMULATED.
        </p>
      </div>
      {error && <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>}
      {loading ? (
        <div className="py-16 text-center text-sm text-slate-400">Loading…</div>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {items.map((i) => <ForecastCard key={i.sensor_id} item={i} />)}
        </div>
      )}

      {report && (
        <>
          <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <h2 className="mb-3 text-xs font-semibold uppercase tracking-wide text-slate-500">
              Model comparison – average over +1, +3, +6 h (CPCB Anand Vihar, chronological split)
            </h2>
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="text-left text-xs text-slate-500">
                  <tr>
                    <th className="py-1">Model</th>
                    {['train', 'val', 'test'].map((s) => <th key={s} colSpan={2} className="capitalize">{s} MAE / R²</th>)}
                  </tr>
                </thead>
                <tbody>
                  {MODELS.map((m) => (
                    <tr key={m} className={`border-t border-slate-100 ${m === 'CNN-GRU' ? 'font-medium' : ''}`}>
                      <td className="py-1">{m}</td>
                      {['train', 'val', 'test'].map((s) => (
                        <td key={s} colSpan={2}>
                          {test[m][s].average.mae.toFixed(1)} / {test[m][s].average.r2.toFixed(2)}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="mt-2 text-xs text-slate-500">
              Samples: train {report.samples.train}, validation {report.samples.val}, test {report.samples.test}. Best on validation:{' '}
              {report.best_on_validation}. MAE in AQI points.
            </p>
          </section>
          <div className="grid gap-4 lg:grid-cols-2">
            <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <h2 className="mb-3 text-xs font-semibold uppercase tracking-wide text-slate-500">Test MAE by horizon (lower is better)</h2>
              <div className="h-64">
                <ResponsiveContainer>
                  <BarChart data={bars}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="horizon" tick={{ fontSize: 11 }} />
                    <YAxis tick={{ fontSize: 11 }} />
                    <Tooltip />
                    <Legend wrapperStyle={{ fontSize: 11 }} />
                    {MODELS.map((m, i) => <Bar key={m} dataKey={m} fill={['#94a3b8', '#7dd3fc', '#86efac', '#fbbf24', '#0f172a'][i]} />)}
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </section>
            <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <h2 className="mb-3 text-xs font-semibold uppercase tracking-wide text-slate-500">Test set, +1 h: actual vs CNN-GRU (last 3 weeks)</h2>
              <div className="h-64">
                <ResponsiveContainer>
                  <LineChart data={line}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="t" tick={{ fontSize: 10 }} minTickGap={40} />
                    <YAxis tick={{ fontSize: 11 }} />
                    <Tooltip />
                    <Legend wrapperStyle={{ fontSize: 11 }} />
                    <Line dataKey="actual" stroke="#64748b" dot={false} strokeWidth={1.3} name="Actual" />
                    <Line dataKey="cnn" stroke="#0f172a" dot={false} strokeWidth={1.3} name="CNN-GRU" />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </section>
          </div>
        </>
      )}
    </div>
  )
}
