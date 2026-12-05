import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceArea,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'

export const POLLUTANT_NAMES = {
  pm25: 'PM2.5',
  pm10: 'PM10',
  no2: 'NO₂',
  co: 'CO',
  so2: 'SO₂',
  o3: 'O₃',
  nh3: 'NH₃',
  pb: 'Pb',
}
export const nameOf = (key) => POLLUTANT_NAMES[key] || key

/** Black or white text, whichever reads better on this background colour. */
export function readableOn(hex = '#64748b') {
  const n = parseInt(hex.replace('#', ''), 16)
  const lum = 0.299 * ((n >> 16) & 255) + 0.587 * ((n >> 8) & 255) + 0.114 * (n & 255)
  return lum > 150 ? '#0f172a' : '#ffffff'
}

export const colorForAqi = (value, categories = []) =>
  categories.find((c) => value >= c.aqi_low && value <= c.aqi_high)?.color || '#94a3b8'

const formatTime = (iso) => (iso ? new Date(iso).toLocaleString() : '–')

function Card({ title, children, className = '' }) {
  return (
    <section className={`rounded-xl border border-slate-200 bg-white p-4 shadow-sm ${className}`}>
      {title && (
        <h2 className="mb-3 text-xs font-semibold uppercase tracking-wide text-slate-500">{title}</h2>
      )}
      {children}
    </section>
  )
}

/** A. Current AQI card */
export function AqiCard({ record, details }) {
  if (!record) {
    return (
      <Card title="Current AQI">
        <p className="py-6 text-center text-sm text-slate-500">
          No AQI has been calculated for this sensor yet. Click “Calculate AQI”.
        </p>
      </Card>
    )
  }
  const valid = record.calculation_status === 'valid'
  const color = valid ? record.color : '#94a3b8'
  return (
    <Card title="Current AQI">
      <div className="flex flex-wrap items-center gap-5">
        <div
          className="flex h-28 w-28 shrink-0 flex-col items-center justify-center rounded-2xl"
          style={{ backgroundColor: color, color: readableOn(color) }}
        >
          <span className="text-4xl font-bold leading-none">{valid ? record.overall_aqi : '—'}</span>
          <span className="mt-1 text-xs font-medium uppercase tracking-wide">AQI</span>
        </div>
        <div className="min-w-0 space-y-1 text-sm text-slate-600">
          <div className="text-lg font-semibold text-slate-900">
            {valid ? record.aqi_category : 'Insufficient data'}
          </div>
          <div>
            <span className="text-slate-400">Location: </span>
            {record.location || record.sensor_id}
          </div>
          <div>
            <span className="text-slate-400">Dominant pollutant: </span>
            {valid ? nameOf(record.dominant_pollutant) : '–'}
          </div>
          <div>
            <span className="text-slate-400">Last updated: </span>
            {formatTime(record.timestamp)}
          </div>
          {!valid && details?.reasons?.length > 0 && (
            <div className="text-amber-700">{details.reasons.join('. ')}.</div>
          )}
        </div>
      </div>
    </Card>
  )
}

/** B. Pollutant breakdown (sub-indices) */
export function PollutantBreakdown({ details, categories, dominant }) {
  const pollutants = Object.entries(details?.pollutants || {})
  const notMeasured = details?.not_measured || []
  return (
    <Card title="Pollutant breakdown">
      {pollutants.length === 0 ? (
        <p className="text-sm text-slate-500">No calculation details yet.</p>
      ) : (
        <ul className="space-y-3">
          {pollutants.map(([key, p]) => {
            const ok = p.status === 'ok' && p.sub_index != null
            return (
              <li key={key}>
                <div className="flex items-baseline justify-between text-sm">
                  <span className="font-medium text-slate-800">
                    {p.label}
                    {key === dominant && (
                      <span className="ml-2 rounded bg-slate-800 px-1.5 py-0.5 text-[10px] uppercase text-white">
                        dominant
                      </span>
                    )}
                  </span>
                  <span className="text-slate-500">
                    {ok ? (
                      <>
                        <b className="text-slate-900">{p.sub_index}</b>
                        {p.average_concentration != null &&
                          ` · avg ${p.average_concentration.toFixed(1)} ${p.unit}`}
                      </>
                    ) : (
                      <span className="text-amber-700">
                        {p.excluded_reason || 'not available'}
                      </span>
                    )}
                  </span>
                </div>
                <div className="mt-1 h-2 rounded-full bg-slate-100">
                  {ok && (
                    <div
                      className="h-2 rounded-full"
                      style={{
                        width: `${Math.min(100, (p.sub_index / 500) * 100)}%`,
                        backgroundColor: colorForAqi(p.sub_index, categories),
                      }}
                    />
                  )}
                </div>
              </li>
            )
          })}
        </ul>
      )}
      {notMeasured.length > 0 && (
        <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-slate-100 pt-3 text-xs text-slate-500">
          <span>Not measured by these sensors:</span>
          {notMeasured.map((key) => (
            <span key={key} className="rounded bg-slate-100 px-2 py-0.5 text-slate-600">
              {nameOf(key)}
            </span>
          ))}
        </div>
      )}
    </Card>
  )
}

/** D. Category indicator: all six categories, current one highlighted */
export function CategoryScale({ categories, current }) {
  return (
    <Card title="AQI categories">
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
        {categories.map((c) => {
          const active = current && c.name === current
          return (
            <div
              key={c.name}
              className={`rounded-lg px-2 py-2 text-center text-xs transition ${
                active ? 'scale-105 shadow-md ring-2 ring-slate-900' : 'opacity-70'
              }`}
              style={{ backgroundColor: c.color, color: readableOn(c.color) }}
            >
              <div className="font-semibold">{c.name}</div>
              <div>
                {c.aqi_low}–{c.aqi_high}
              </div>
            </div>
          )
        })}
      </div>
    </Card>
  )
}

/** E. Health advisory */
export function HealthAdvisory({ record }) {
  const valid = record?.calculation_status === 'valid'
  return (
    <Card title="Health advisory">
      {valid ? (
        <div className="border-l-4 pl-3 text-sm text-slate-700" style={{ borderColor: record.color }}>
          <div className="mb-1 font-semibold text-slate-900">{record.aqi_category}</div>
          {record.advisory}
        </div>
      ) : (
        <p className="text-sm text-slate-500">
          No advisory yet: a health advisory is shown only when a valid AQI is available.
        </p>
      )}
    </Card>
  )
}

/** F. Data availability indicator */
export function DataAvailability({ record, details }) {
  const valid = record?.calculation_status === 'valid'
  const pollutants = Object.entries(details?.pollutants || {})
  return (
    <Card title="Data availability">
      <div
        className={`mb-3 rounded-lg px-3 py-2 text-sm ${
          valid ? 'bg-emerald-50 text-emerald-800' : 'bg-amber-50 text-amber-800'
        }`}
      >
        {valid
          ? 'Enough measurements for a valid CPCB AQI.'
          : 'Not enough measurements yet for a valid AQI.'}
      </div>
      <ul className="space-y-2">
        {pollutants.map(([key, p]) => {
          const pct = Math.min(100, (p.hours_of_data / p.min_hours) * 100)
          const enough = p.hours_of_data >= p.min_hours
          return (
            <li key={key} className="text-xs text-slate-600">
              <div className="flex justify-between">
                <span>
                  {p.label} · {p.window_hours} h window
                </span>
                <span className={enough ? 'text-emerald-700' : 'text-amber-700'}>
                  {p.hours_of_data} / {p.min_hours} h
                </span>
              </div>
              <div className="mt-1 h-1.5 rounded-full bg-slate-100">
                <div
                  className={`h-1.5 rounded-full ${enough ? 'bg-emerald-500' : 'bg-amber-400'}`}
                  style={{ width: `${pct}%` }}
                />
              </div>
            </li>
          )
        })}
      </ul>
      {details?.notes?.length > 0 && (
        <ul className="mt-3 list-disc space-y-1 border-t border-slate-100 pl-4 pt-3 text-xs text-slate-500">
          {details.notes.map((n) => (
            <li key={n}>{n}</li>
          ))}
        </ul>
      )}
    </Card>
  )
}

export function StatsRow({ stats }) {
  const items = [
    ['Highest', stats?.highest_aqi],
    ['Lowest', stats?.lowest_aqi],
    ['Average', stats?.average_aqi],
    ['Dominant', stats?.dominant_pollutant ? nameOf(stats.dominant_pollutant) : null],
    ['Valid records', stats ? `${stats.valid_records} / ${stats.records}` : null],
    ['Last calculated', stats?.latest_calculation_time ? formatTime(stats.latest_calculation_time) : null],
  ]
  return (
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
      {items.map(([label, value]) => (
        <div key={label} className="rounded-xl border border-slate-200 bg-white p-3 shadow-sm">
          <div className="text-[11px] font-medium uppercase tracking-wide text-slate-500">{label}</div>
          <div className="mt-1 truncate text-base font-semibold text-slate-900">{value ?? '–'}</div>
        </div>
      ))}
    </div>
  )
}

/** C. Historical AQI chart (hourly or daily) */
export function AqiHistoryChart({ items, categories, resolution }) {
  const data = [...items]
    .sort((a, b) => a.bucket_start.localeCompare(b.bucket_start))
    .map((i) => {
      const d = new Date(i.bucket_start)
      return {
        label:
          resolution === 'daily'
            ? d.toLocaleDateString([], { month: 'short', day: 'numeric' })
            : d.toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }),
        aqi: i.overall_aqi,
        category: i.aqi_category,
        dominant: i.dominant_pollutant,
      }
    })

  if (data.length === 0) {
    return (
      <div className="flex h-72 flex-col items-center justify-center gap-1 px-4 text-center text-sm text-slate-500">
        <span>No valid AQI values in this period.</span>
        <span className="text-slate-400">
          A valid AQI needs at least 16 hours of PM data inside a 24-hour window.
        </span>
      </div>
    )
  }
  const top = Math.max(...data.map((d) => d.aqi))
  const yMax = Math.min(500, Math.max(100, Math.ceil((top + 10) / 50) * 50))
  return (
    <div className="h-72">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ top: 8, right: 16, bottom: 8, left: 0 }}>
          {categories
            .filter((c) => c.aqi_low < yMax)
            .map((c) => (
              <ReferenceArea
                key={c.name}
                y1={c.aqi_low}
                y2={Math.min(c.aqi_high, yMax)}
                fill={c.color}
                fillOpacity={0.12}
                ifOverflow="hidden"
              />
            ))}
          <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
          <XAxis dataKey="label" tick={{ fontSize: 11 }} minTickGap={32} />
          <YAxis domain={[0, yMax]} tick={{ fontSize: 11 }} width={40} />
          <Tooltip
            formatter={(value, _n, ctx) => [`${value} (${ctx.payload.category})`, 'AQI']}
          />
          <Line
            type="monotone"
            dataKey="aqi"
            stroke="#0f172a"
            strokeWidth={2}
            dot={data.length < 40}
            isAnimationActive={false}
          />
        </LineChart>
      </ResponsiveContainer>
    </div>
  )
}