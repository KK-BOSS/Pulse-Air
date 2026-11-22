import { getConnectivity } from '../utils/connectivity'
import { formatTime, isSimulated, timeAgo } from '../utils/format'

export default function SensorStatusCard({ sensor }) {
  const state = getConnectivity(sensor.connectivity)

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="flex items-center gap-2 text-sm font-medium text-slate-500">
        <span className={`h-2 w-2 rounded-full ${state.dot}`} />
        Sensor connectivity
      </div>
      <div className={`mt-3 text-xl font-semibold ${state.text}`}>{state.label}</div>
      <p className="mt-1 truncate text-xs text-slate-500">
        {sensor.sensor_id}
        {isSimulated(sensor.sensor_id) ? ' (simulated)' : ''}
      </p>
      <p className="text-xs text-slate-400">Data received: {timeAgo(sensor.last_received_at)}</p>
      <p className="text-xs text-slate-400">Last measurement: {formatTime(sensor.last_reading_at)}</p>
    </div>
  )
}