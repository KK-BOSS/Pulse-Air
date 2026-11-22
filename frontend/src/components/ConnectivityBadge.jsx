import { getConnectivity } from '../utils/connectivity'

export default function ConnectivityBadge({ status }) {
  const state = getConnectivity(status)
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium ${state.pill}`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${state.dot}`} />
      {state.label}
    </span>
  )
}