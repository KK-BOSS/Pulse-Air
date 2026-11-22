import { useState } from 'react'
import AqiCard from '../components/AqiCard'
import ErrorBanner from '../components/ErrorBanner'
import HistoryChart from '../components/HistoryChart'
import Loader from '../components/Loader'
import PipelineOverview from '../components/PipelineOverview'
import ReadingsTable from '../components/ReadingsTable'
import SensorGrid from '../components/SensorGrid'
import SensorStatusCard from '../components/SensorStatusCard'
import StatCard from '../components/StatCard'
import usePolling from '../hooks/usePolling'
import {
  getCurrentReadings,
  getIngestionStats,
  getLatestReadings,
  getRecentSensorReadings,
  getSensors,
} from '../services/airQualityService'
import { formatTime, formatValue, isSimulated } from '../utils/format'

const REFRESH_MS = 5000
const HISTORY_POINTS = 60
const LIVE_ROWS = 15

/** Everything the overview needs, fetched together so it has one loading and one error state. */
async function loadOverview() {
  const [sensors, stats, latest, live] = await Promise.all([
    getSensors(),
    getIngestionStats(),
    getCurrentReadings(),
    getLatestReadings(LIVE_ROWS),
  ])
  return { sensors, stats, latest, live }
}

/** Detail view of one sensor. Remounted (via key) when another sensor is selected. */
function SensorDetail({ sensor }) {
  const { data, error, loading, refresh } = usePolling(
    () => getRecentSensorReadings(sensor.sensor_id, HISTORY_POINTS),
    REFRESH_MS,
  )

  if (loading && !data) return <Loader label="Loading readings..." />

  const readings = data ?? []
  const current = readings.length > 0 ? readings[readings.length - 1] : null

  return (
    <div className="space-y-4">
      {error && <ErrorBanner message={error} onRetry={refresh} />}

      {!current ? (
        !error && (
          <>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
              <AqiCard />
              <SensorStatusCard sensor={sensor} />
            </div>
            <div className="rounded-xl border border-dashed border-slate-300 bg-white p-8 text-center text-sm text-slate-500">
              No readings have been received from this sensor yet.
            </div>
          </>
        )
      ) : (
        <>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <AqiCard />
            <StatCard title="PM2.5" value={formatValue(current.pm25)} unit="µg/m³" tone="emerald" />
            <StatCard title="PM10" value={formatValue(current.pm10)} unit="µg/m³" tone="indigo" />
            <SensorStatusCard sensor={sensor} />
            <StatCard title="Temperature" value={formatValue(current.temperature)} unit="°C" tone="amber" />
            <StatCard title="Humidity" value={formatValue(current.humidity)} unit="%" tone="sky" />
            <StatCard title="Carbon monoxide (CO)" value={formatValue(current.co, 2)} unit="mg/m³" tone="rose" />
            <StatCard title="Nitrogen dioxide (NO2)" value={formatValue(current.no2)} unit="µg/m³" tone="slate" />
          </div>

          <HistoryChart readings={readings} />
          <ReadingsTable readings={readings.slice(-10).reverse()} />
        </>
      )}
    </div>
  )
}

export default function Dashboard() {
  const { data, error, loading, lastUpdated, refresh } = usePolling(loadOverview, REFRESH_MS)
  const [selectedId, setSelectedId] = useState(null)

  if (loading && !data) return <Loader label="Connecting to backend..." />
  if (!data) return <ErrorBanner message={error || 'No data received.'} onRetry={refresh} />

  const { sensors, stats, latest, live } = data
  const selected = sensors.find((s) => s.sensor_id === selectedId) ?? sensors[0] ?? null
  const anySimulated = sensors.some((s) => isSimulated(s.sensor_id))

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-xl font-semibold text-slate-800">Dashboard</h2>
        <p className="text-sm text-slate-500">Data pipeline and live sensor readings</p>
      </div>

      {error && <ErrorBanner message={error} onRetry={refresh} />}

      {anySimulated && (
        <div className="rounded-lg border border-violet-200 bg-violet-50 px-4 py-2 text-sm text-violet-800">
          <b>Simulated data.</b> Readings from sensors marked Simulated come from the development
          simulator, not from physical sensors.
        </div>
      )}

      <PipelineOverview stats={stats} sensors={sensors} />

      {!selected ? (
        <div className="rounded-xl border border-dashed border-slate-300 bg-white p-10 text-center">
          <h3 className="text-lg font-semibold text-slate-800">No sensors registered</h3>
          <p className="mt-2 text-sm text-slate-500">
            Start the simulator (or register a sensor through the API) to see data here.
          </p>
        </div>
      ) : (
        <>
          <SensorGrid
            sensors={sensors}
            latest={latest}
            selectedId={selected.sensor_id}
            onSelect={setSelectedId}
          />

          <section className="space-y-4">
            <div>
              <h3 className="text-lg font-semibold text-slate-800">{selected.sensor_id}</h3>
              <p className="text-sm text-slate-500">{selected.location}</p>
            </div>
            <SensorDetail key={selected.sensor_id} sensor={selected} />
          </section>

          <ReadingsTable
            readings={live}
            title="Live readings (all sensors)"
            showSensor
            emptyText="No readings have been received yet."
          />
        </>
      )}

      <p className="text-xs text-slate-400">
        {lastUpdated ? `Updated ${formatTime(lastUpdated.toISOString())}. ` : ''}
        Refreshes every {REFRESH_MS / 1000} seconds.
      </p>
    </div>
  )
}