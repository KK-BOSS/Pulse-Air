export const CONNECTIVITY = {
  online: {
    label: 'Online',
    dot: 'bg-emerald-500',
    pill: 'bg-emerald-50 text-emerald-700',
    text: 'text-emerald-700',
  },
  delayed: {
    label: 'Delayed',
    dot: 'bg-amber-500',
    pill: 'bg-amber-50 text-amber-700',
    text: 'text-amber-700',
  },
  offline: {
    label: 'Offline',
    dot: 'bg-red-500',
    pill: 'bg-red-50 text-red-700',
    text: 'text-red-700',
  },
  'no-data': {
    label: 'No data yet',
    dot: 'bg-slate-400',
    pill: 'bg-slate-100 text-slate-600',
    text: 'text-slate-600',
  },
}

/** Style information for a status coming from the API (unknown values fall back to no-data). */
export function getConnectivity(status) {
  return CONNECTIVITY[status] ?? CONNECTIVITY['no-data']
}