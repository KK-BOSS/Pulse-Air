import { NavLink } from 'react-router-dom'
import { Icon } from './icons'

const NAV = [
  { to: '/', label: 'Dashboard', icon: 'dashboard', end: true },
  { to: '/sensors', label: 'Sensors', icon: 'sensor' },
  { to: '/processing', label: 'Processing', icon: 'pulse' },
  { to: '/aqi', label: 'AQI', icon: 'chart' },
  { to: '/faults', label: 'Fault Detection', icon: 'chart' },
  { to: '/forecast', label: 'Forecast', icon: 'chart' },
  { to: '/analytics', label: 'Analytics', icon: 'chart', soon: true },
  { to: '/predictions', label: 'Predictions', icon: 'trend', soon: true },
]

export default function Sidebar({ open, onClose }) {
  return (
    <>
      {/* Dark overlay behind the drawer on mobile */}
      {open && (
        <div className="fixed inset-0 z-30 bg-black/40 lg:hidden" onClick={onClose} />
      )}

      <aside
        className={`fixed inset-y-0 left-0 z-40 flex w-64 transform flex-col bg-slate-900 text-slate-200 transition-transform duration-200 lg:translate-x-0 ${
          open ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="flex h-16 items-center justify-between px-5">
          <div className="flex items-center gap-2">
            <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-emerald-500 text-white">
              <Icon name="pulse" />
            </span>
            <span className="text-lg font-semibold text-white">Pulse Air</span>
          </div>
          <button
            onClick={onClose}
            className="rounded p-1 text-slate-400 hover:text-white lg:hidden"
            aria-label="Close menu"
          >
            <Icon name="close" />
          </button>
        </div>

        <nav className="mt-4 flex-1 space-y-1 px-3">
          {NAV.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              onClick={onClose}
              className={({ isActive }) =>
                `flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-colors ${
                  isActive
                    ? 'bg-emerald-500/15 text-emerald-300'
                    : 'text-slate-300 hover:bg-slate-800 hover:text-white'
                }`
              }
            >
              <Icon name={item.icon} />
              <span className="flex-1">{item.label}</span>
              {item.soon && (
                <span className="rounded bg-slate-700 px-1.5 py-0.5 text-[10px] uppercase tracking-wide text-slate-300">
                  Soon
                </span>
              )}
            </NavLink>
          ))}
        </nav>

        <div className="px-5 py-4 text-xs text-slate-500">
          Fault-aware air quality monitoring
        </div>
      </aside>
    </>
  )
}