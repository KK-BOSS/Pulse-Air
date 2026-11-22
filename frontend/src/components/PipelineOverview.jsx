import { formatCount, formatTime, isSimulated, timeAgo } from '../utils/format'
import StatCard from './StatCard'

function rejectionNote(byReason) {
  const entries = Object.entries(byReason || {})
  if (entries.length === 0) return 'No rejected readings'
  return entries.map(([code, count]) => `${code}: ${count}`).join(', ')
}

/** Is the development simulator running? Inferred from whether simulated sensors are sending data. */
function SimulationCard({ sensors }) {
  const simulated = sensors.filter((s) => isSimulated(s.sensor_id))
  const sending = simulated.filter((s) => s.connectivity === 'online').length

  let label = 'No simulated sensors'
  let dot = 'bg-slate-400'
  let text = 'text-slate-600'
  let note = 'No simulated sensors are registered.'

  if (simulated.length > 0 && sending > 0) {
    label = 'Active'
    dot = 'bg-emerald-500'
    text = 'text-emerald-700'
    note = `${sending} of ${simulated.length} simulated sensors sending data`
  } else if (simulated.length > 0) {
    label = 'Idle'
    dot = 'bg-amber-500'
    text = 'text-amber-700'
    note = 'No simulated sensor has sent data recently. Start the simulator.'
  }

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="flex items-center gap-2 text-sm font-medium text-slate-500">
        <span className={`h-2 w-2 rounded-full ${dot}`} />
        Simulation
      </div>
      <div className={`mt-3 text-xl font-semibold ${text}`}>{label}</div>
      <p className="mt-1 text-xs text-slate-400">{note}</p>
    </div>
  )
}

export default function PipelineOverview({ stats, sensors }) {
  const online = sensors.filter((s) => s.connectivity === 'online').length

  return (
    <section aria-label="Pipeline overview">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5">
        <StatCard
          title="Registered sensors"
          value={formatCount(stats.registered_sensors)}
          note={`${online} online`}
          tone="indigo"
        />
        <StatCard
          title="Readings received"
          value={formatCount(stats.total_received)}
          note={`${formatCount(stats.stored)} stored`}
          tone="emerald"
        />
        <StatCard
          title="Rejected"
          value={formatCount(stats.rejected)}
          note={rejectionNote(stats.rejected_by_reason)}
          tone={stats.rejected > 0 ? 'rose' : 'slate'}
        />
        <StatCard
          title="Latest reading"
          value={formatTime(stats.latest_reading_at)}
          valueClass="text-xl"
          note={
            stats.latest_ingestion_at
              ? `Received ${timeAgo(stats.latest_ingestion_at)}`
              : 'No readings yet'
          }
          tone="sky"
        />
        <SimulationCard sensors={sensors} />
      </div>
    </section>
  )
}