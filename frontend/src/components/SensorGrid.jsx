import { formatValue, isSimulated, timeAgo } from '../utils/format'
import ConnectivityBadge from './ConnectivityBadge'

const METRICS = [
  { key: 'pm25', label: 'PM2.5 (µg/m³)' },
  { key: 'pm10', label: 'PM10 (µg/m³)' },
  { key: 'temperature', label: 'Temperature (°C)' },
  { key: 'humidity', label: 'Humidity (%)' },
]

export default function SensorGrid({ sensors, latest, selectedId, onSelect }) {
  const latestBySensor = Object.fromEntries((latest || []).map((r) => [r.sensor_id, r]))

  return (
    <section>
      <div className="mb-3 flex items-baseline justify-between">
        <h3 className="text-sm font-semibold uppercase tracking-wide text-slate-500">Sensors</h3>
        <span className="text-xs text-slate-400">Select a sensor to see its history</span>
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
        {sensors.map((sensor) => {
          const reading = latestBySensor[sensor.sensor_id]
          const selected = sensor.sensor_id === selectedId

          return (
            <button
              key={sensor.id}
              type="button"
              onClick={() => onSelect(sensor.sensor_id)}
              aria-pressed={selected}
              className={`rounded-xl border bg-white p-4 text-left shadow-sm transition hover:shadow ${
                selected ? 'border-emerald-500 ring-2 ring-emerald-200' : 'border-slate-200'
              }`}
            >
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="truncate font-semibold text-slate-800">{sensor.sensor_id}</span>
                    {isSimulated(sensor.sensor_id) && (
                      <span className="rounded bg-violet-50 px-1.5 py-0.5 text-[10px] font-semibold uppercase text-violet-700">
                        Simulated
                      </span>
                    )}
                  </div>
                  <p className="truncate text-xs text-slate-500">{sensor.location}</p>
                </div>
                <ConnectivityBadge status={sensor.connectivity} />
              </div>

              {reading ? (
                <div className="mt-4 grid grid-cols-2 gap-3">
                  {METRICS.map((metric) => (
                    <div key={metric.key}>
                      <div className="text-[11px] text-slate-400">{metric.label}</div>
                      <div className="text-lg font-semibold text-slate-800">
                        {formatValue(reading[metric.key])}
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="mt-4 text-sm text-slate-400">No readings yet</p>
              )}

              <p className="mt-3 text-xs text-slate-400">
                Data received {timeAgo(sensor.last_received_at)} ·{' '}
                {sensor.readings_count.toLocaleString()} readings
              </p>
            </button>
          )
        })}
      </div>
    </section>
  )
}