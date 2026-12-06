import api from './api'

const unwrap = (response) => response.data.data

/** AQI-proxy forecast (+1, +3, +6 h) for every sensor, or one. */
export const getForecast = async (sensorId) =>
  unwrap(await api.get('/forecast/predict', { params: { sensor_id: sensorId } }))

/** Model comparison (train/validation/test metrics) and a test-set series for the chart. */
export const getForecastModels = async () => unwrap(await api.get('/forecast/models'))
