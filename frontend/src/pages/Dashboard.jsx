import { useState } from 'react'
import AqiCard from '../components/AqiCard'
import ErrorBanner from '../components/ErrorBanner'
import HistoryChart from '../components/HistoryChart'
import Loader from '../components/Loader'
import ReadingsTable from '../components/ReadingsTable'
import SensorStatusCard from '../components/SensorStatusCard'
import StatCard from '../components/StatCard'
import usePolling from '../hooks/usePolling'
import { getCurrentReading, getHistory, getSensors } from '../services/airQualityService'
import { formatTime, formatValue, isSimulated } from '../utils/format'

const REFRESH_MS = 5000
const HISTORY_POINTS = 60

/** Everything shown for one sensor. Remounted when the sensor changes, so state resets cleanly. */
function SensorDashboard({ sensor }) {
  const { data, error, loading, lastUpdated, refresh } = usePolling(async () => {
    const [current, history] = await Promise.all([
      getCurrentReading(sensor.sensor_id),
      getHistory({ sensorId: sensor.sensor_id, limit: HISTORY_POINTS }),
    ])
    return { current, history }
  }, REFRESH_MS)

  if (loading && !data) return <Loader label="Loading readings..." />

  const current = data?.current ?? null
  const history = data?.history ?? []
  const recent = history.slice(-10).reverse() // newest first

  return (
    <div className="space-y-4">
      {error && <ErrorBanner message={error} onRetry={refresh} />}

      {isSimulated(sensor.sensor_id) && (
        <div className="rounded-lg border border-violet-200 bg-violet-50 px-4 py-2 text-sm text-violet-800">
          <b>Simulated data.</b> These readings come from the development simulator, not from
          physical sensors.
        </div>
      )}

      {!current ? (
        <>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <AqiCard />
            <SensorStatusCard sensor={sensor} lastReadingIso={null} />
          </div>
          <div className="rounded-xl border border-dashed border-slate-300 bg-white p-8 text-center text-sm text-slate-500">
            No readings have been received from this sensor yet.
          </div>
        </>
      ) : (
        <>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <AqiCard />
            <StatCard title="PM2.5" value={formatValue(current.pm25)} unit="µg/m³" tone="emerald" />
            <StatCard title="PM10" value={formatValue(current.pm10)} unit="µg/m³" tone="indigo" />
            <SensorStatusCard sensor={sensor} lastReadingIso={current.timestamp} />
            <StatCard title="Temperature" value={formatValue(current.temperature)} unit="°C" tone="amber" />
            <StatCard title="Humidity" value={formatValue(current.humidity)} unit="%" tone="sky" />
            <StatCard title="Carbon monoxide (CO)" value={formatValue(current.co, 2)} unit="mg/m³" tone="rose" />
            <StatCard title="Nitrogen dioxide (NO2)" value={formatValue(current.no2)} unit="µg/m³" tone="slate" />
          </div>

          <HistoryChart readings={history} />
          <ReadingsTable readings={recent} />
        </>
      )}

      <p className="text-xs text-slate-400">
        {lastUpdated ? `Updated ${formatTime(lastUpdated.toISOString())}. ` : ''}
        Refreshes every {REFRESH_MS / 1000} seconds.
      </p>
    </div>
  )
}

export default function Dashboard() {
  const { data: sensors, error, loading, refresh } = usePolling(getSensors, 10000)
  const [selectedId, setSelectedId] = useState(null)

  if (loading && !sensors) return <Loader label="Connecting to backend..." />
  if (error && !sensors) return <ErrorBanner message={error} onRetry={refresh} />

  if (!sensors || sensors.length === 0) {
    return (
      <div className="rounded-xl border border-dashed border-slate-300 bg-white p-10 text-center">
        <h2 className="text-lg font-semibold text-slate-800">No sensors registered</h2>
        <p className="mt-2 text-sm text-slate-500">
          Start the simulator (or register a sensor through the API) to see data here.
        </p>
      </div>
    )
  }

  const sensor = sensors.find((s) => s.sensor_id === selectedId) ?? sensors[0]

  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h2 className="text-xl font-semibold text-slate-800">Dashboard</h2>
          <p className="text-sm text-slate-500">{sensor.location}</p>
        </div>
        {sensors.length > 1 && (
          <select
            value={sensor.sensor_id}
            onChange={(e) => setSelectedId(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
          >
            {sensors.map((s) => (
              <option key={s.id} value={s.sensor_id}>
                {s.sensor_id}
              </option>
            ))}
          </select>
        )}
      </div>

      {error && <ErrorBanner message={error} onRetry={refresh} />}
      <SensorDashboard key={sensor.sensor_id} sensor={sensor} />
    </div>
  )
}