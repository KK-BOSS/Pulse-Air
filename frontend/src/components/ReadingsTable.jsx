import { formatTime, formatValue } from '../utils/format'

export default function ReadingsTable({
  readings,
  title = 'Recent readings',
  showSensor = false,
  emptyText = 'No readings yet.',
}) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white shadow-sm">
      <div className="border-b border-slate-100 px-4 py-3">
        <h3 className="font-semibold text-slate-800">{title}</h3>
      </div>
      <div className="overflow-x-auto">
        <table className="min-w-full text-left text-sm">
          <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500">
            <tr>
              <th className="px-4 py-2">Time</th>
              {showSensor && <th className="px-4 py-2">Sensor</th>}
              <th className="px-4 py-2">PM2.5</th>
              <th className="px-4 py-2">PM10</th>
              <th className="px-4 py-2">CO</th>
              <th className="px-4 py-2">NO2</th>
              <th className="px-4 py-2">Temp</th>
              <th className="px-4 py-2">Humidity</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 text-slate-700">
            {readings.length === 0 && (
              <tr>
                <td colSpan={showSensor ? 8 : 7} className="px-4 py-6 text-center text-slate-400">
                  {emptyText}
                </td>
              </tr>
            )}
            {readings.map((r) => (
              <tr key={r.id}>
                <td className="whitespace-nowrap px-4 py-2 text-slate-500">{formatTime(r.timestamp)}</td>
                {showSensor && (
                  <td className="whitespace-nowrap px-4 py-2 font-medium">{r.sensor_id}</td>
                )}
                <td className="px-4 py-2">{formatValue(r.pm25)}</td>
                <td className="px-4 py-2">{formatValue(r.pm10)}</td>
                <td className="px-4 py-2">{formatValue(r.co, 2)}</td>
                <td className="px-4 py-2">{formatValue(r.no2)}</td>
                <td className="px-4 py-2">{formatValue(r.temperature)} °C</td>
                <td className="px-4 py-2">{formatValue(r.humidity)} %</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="border-t border-slate-100 px-4 py-2 text-xs text-slate-400">
        Units: PM2.5, PM10 and NO2 in µg/m³, CO in mg/m³.
      </p>
    </div>
  )
}