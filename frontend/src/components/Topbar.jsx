import usePolling from '../hooks/usePolling'
import { getHealth } from '../services/airQualityService'
import { Icon } from './icons'

const STATUS_STYLES = {
  online: 'bg-emerald-50 text-emerald-700',
  offline: 'bg-red-50 text-red-700',
  checking: 'bg-slate-100 text-slate-600',
}

export default function Topbar({ onMenuClick }) {
  const { error, loading } = usePolling(getHealth, 10000)
  const status = loading ? 'checking' : error ? 'offline' : 'online'
  const label = { online: 'Backend online', offline: 'Backend offline', checking: 'Checking...' }[status]

  return (
    <header className="sticky top-0 z-20 flex h-16 items-center justify-between border-b border-slate-200 bg-white/90 px-4 backdrop-blur sm:px-6">
      <div className="flex items-center gap-3">
        <button
          onClick={onMenuClick}
          className="rounded-lg p-2 text-slate-600 hover:bg-slate-100 lg:hidden"
          aria-label="Open menu"
        >
          <Icon name="menu" />
        </button>
        <div>
          <h1 className="text-base font-semibold text-slate-800">Environmental Monitoring</h1>
          <p className="hidden text-xs text-slate-500 sm:block">Live air quality overview</p>
        </div>
      </div>

      <span
        className={`inline-flex items-center gap-2 rounded-full px-3 py-1 text-xs font-medium ${STATUS_STYLES[status]}`}
      >
        <span
          className={`h-2 w-2 rounded-full ${
            status === 'online' ? 'bg-emerald-500' : status === 'offline' ? 'bg-red-500' : 'bg-slate-400'
          }`}
        />
        {label}
      </span>
    </header>
  )
}
