import { Route, Routes } from 'react-router-dom'
import Layout from './components/Layout'
import ComingSoon from './pages/ComingSoon'
import Dashboard from './pages/Dashboard'
import Sensors from './pages/Sensors'
import Processing from './pages/Processing'
import AirQualityIndex from './pages/AirQualityIndex'
export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Dashboard />} />
        <Route path="sensors" element={<Sensors />} />
        <Route path="processing" element={<Processing />} />
        <Route path="aqi" element={<AirQualityIndex />} />
        <Route
          path="analytics"
          element={
            <ComingSoon
              title="Analytics"
              description="Historical analysis and sensor-health insights will appear here once fault detection is added."
            />
          }
        />
        <Route
          path="predictions"
          element={
            <ComingSoon
              title="Predictions"
              description="Future air quality forecasts will appear here once the prediction model is integrated."
            />
          }
        />
        <Route
          path="*"
          element={<ComingSoon title="Page not found" description="That page does not exist." />}
        />
      </Route>
    </Routes>
  )
}