import api from './api'

// The backend wraps every response as { success, message, data, meta? }.
// Each function below returns just the useful part.
const unwrap = (response) => response.data.data

export const getHealth = async () => unwrap(await api.get('/health'))

export const getSensors = async () => unwrap(await api.get('/sensors'))

export const registerSensor = async (payload) => unwrap(await api.post('/sensors', payload))

/** Latest reading of every sensor (a list). Pass a sensor ID to get just that one. */
export const getCurrentReadings = async (sensorId) =>
  unwrap(await api.get('/air-quality/current', { params: { sensor_id: sensorId } }))

/** One page of history: { items, meta }. Undefined parameters are left out of the URL. */
export const getHistory = async ({
  sensorId,
  startTime,
  endTime,
  page = 1,
  perPage = 50,
  order = 'desc',
} = {}) => {
  const response = await api.get('/air-quality/history', {
    params: {
      sensor_id: sensorId,
      start_time: startTime,
      end_time: endTime,
      page,
      per_page: perPage,
      order,
    },
  })
  return { items: response.data.data, meta: response.data.meta }
}

/** The newest readings across all sensors, newest first. */
export const getLatestReadings = async (count = 15) =>
  (await getHistory({ perPage: count })).items

/** The newest `count` readings of one sensor, oldest first (the order charts need). */
export const getRecentSensorReadings = async (sensorId, count = 60) => {
  const { items } = await getHistory({ sensorId, perPage: count })
  return [...items].reverse()
}

export const getIngestionStats = async () => unwrap(await api.get('/ingestion/stats'))