import { getConnectionStatus, isSimulated, timeAgo } from '../utils/format'

const STATUS = {
  online: { label: 'Online', dot: 'bg-emerald-500', text: 'text-emerald-700' },
  delayed: { label: 'Delayed', dot: 'bg-amber-500', text: 'text-amber-700' },
  offline: { label: 'Offline', dot: 'bg-red-500', text: 'text-red-700' },
  'no-data': { label: 'No data yet', dot: 'bg-slate-400', text: 'text-slate-600' },
}

export default function SensorStatusCard({ sensor, lastReadingIso }) {
  const state = STATUS[getConnectionStatus(lastReadingIso)]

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
      <p className="text-xs text-slate-400">Last reading: {timeAgo(lastReadingIso)}</p>
    </div>
  )
}