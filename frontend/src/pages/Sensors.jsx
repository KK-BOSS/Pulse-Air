import ConnectivityBadge from '../components/ConnectivityBadge'
import ErrorBanner from '../components/ErrorBanner'
import Loader from '../components/Loader'
import usePolling from '../hooks/usePolling'
import { getSensors } from '../services/airQualityService'
import { formatCount, formatDateTime, isSimulated, timeAgo } from '../utils/format'

const STATUS_STYLES = {
  active: 'bg-emerald-50 text-emerald-700',
  inactive: 'bg-slate-100 text-slate-600',
  maintenance: 'bg-amber-50 text-amber-700',
}

export default function Sensors() {
  const { data: sensors, error, loading, refresh } = usePolling(getSensors, 5000)

  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-xl font-semibold text-slate-800">Sensors</h2>
        <p className="text-sm text-slate-500">
          All registered sensors. Registration status is set by an administrator; connectivity is
          based on when the server last received data.
        </p>
      </div>

      {error && <ErrorBanner message={error} onRetry={refresh} />}
      {loading && !sensors && <Loader label="Loading sensors..." />}

      {sensors && sensors.length === 0 && (
        <div className="rounded-xl border border-dashed border-slate-300 bg-white p-8 text-center text-sm text-slate-500">
          No sensors registered yet. Run the simulator or register one through the API.
        </div>
      )}

      {sensors && sensors.length > 0 && (
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
          <table className="min-w-full text-left text-sm">
            <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-4 py-3">Sensor ID</th>
                <th className="px-4 py-3">Location</th>
                <th className="px-4 py-3">Registration</th>
                <th className="px-4 py-3">Connectivity</th>
                <th className="px-4 py-3">Readings</th>
                <th className="px-4 py-3">Data received</th>
                <th className="px-4 py-3">Registered</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {sensors.map((s) => (
                <tr key={s.id}>
                  <td className="whitespace-nowrap px-4 py-3 font-medium text-slate-800">
                    {s.sensor_id}
                    {isSimulated(s.sensor_id) && (
                      <span className="ml-2 rounded bg-violet-50 px-1.5 py-0.5 text-[10px] font-semibold uppercase text-violet-700">
                        Simulated
                      </span>
                    )}
                  </td>
                  <td className="px-4 py-3 text-slate-600">{s.location}</td>
                  <td className="px-4 py-3">
                    <span
                      className={`rounded-full px-2.5 py-1 text-xs font-medium ${
                        STATUS_STYLES[s.status] || STATUS_STYLES.inactive
                      }`}
                    >
                      {s.status}
                    </span>
                  </td>
                  <td className="px-4 py-3">
                    <ConnectivityBadge status={s.connectivity} />
                  </td>
                  <td className="px-4 py-3 text-slate-600">{formatCount(s.readings_count)}</td>
                  <td className="whitespace-nowrap px-4 py-3 text-slate-600">
                    {timeAgo(s.last_received_at)}
                  </td>
                  <td className="whitespace-nowrap px-4 py-3 text-slate-600">
                    {formatDateTime(s.created_at)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}