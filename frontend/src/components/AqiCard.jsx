export default function AqiCard() {
  return (
    <div className="rounded-xl border border-dashed border-slate-300 bg-white p-4 shadow-sm">
      <div className="flex items-center gap-2 text-sm font-medium text-slate-500">
        <span className="h-2 w-2 rounded-full bg-slate-400" />
        Air Quality Index
      </div>
      <div className="mt-3 text-xl font-semibold text-slate-700">Pending Calculation</div>
      <p className="mt-1 text-xs text-slate-400">The AQI engine arrives in a later phase.</p>
    </div>
  )
}
