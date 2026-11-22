import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { formatTime } from '../utils/format'

export default function HistoryChart({ readings }) {
  const data = readings.map((r) => ({
    time: formatTime(r.timestamp),
    'PM2.5': r.pm25,
    PM10: r.pm10,
  }))

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <h3 className="font-semibold text-slate-800">Particulate matter history</h3>
      <p className="text-xs text-slate-400">Last {readings.length} readings, in µg/m³</p>

      <div className="mt-4 h-72">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data} margin={{ top: 5, right: 10, left: -10, bottom: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
            <XAxis dataKey="time" tick={{ fontSize: 11 }} minTickGap={40} />
            <YAxis tick={{ fontSize: 11 }} />
            <Tooltip />
            <Legend />
            <Line type="monotone" dataKey="PM2.5" stroke="#059669" strokeWidth={2} dot={false} isAnimationActive={false} />
            <Line type="monotone" dataKey="PM10" stroke="#6366f1" strokeWidth={2} dot={false} isAnimationActive={false} />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </div>
  )
}
