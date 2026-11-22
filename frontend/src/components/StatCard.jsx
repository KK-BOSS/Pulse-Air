const DOT = {
  emerald: 'bg-emerald-500',
  indigo: 'bg-indigo-500',
  amber: 'bg-amber-500',
  sky: 'bg-sky-500',
  rose: 'bg-rose-500',
  slate: 'bg-slate-400',
}

export default function StatCard({
  title,
  value,
  unit,
  note,
  tone = 'slate',
  valueClass = 'text-3xl',
}) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="flex items-center gap-2 text-sm font-medium text-slate-500">
        <span className={`h-2 w-2 rounded-full ${DOT[tone]}`} />
        {title}
      </div>
      <div className="mt-3 flex items-baseline gap-1.5">
        <span className={`${valueClass} font-semibold text-slate-800`}>{value}</span>
        {unit && <span className="text-sm text-slate-500">{unit}</span>}
      </div>
      {note && <p className="mt-1 break-words text-xs text-slate-400">{note}</p>}
    </div>
  )
}