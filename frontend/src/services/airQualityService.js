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

// ---------- Task 3: preprocessing / Kalman-filtered data ----------

/** One page of processed readings: { items, meta }. Order 'desc' = newest first. */
export const getProcessedReadings = async ({
  sensorId,
  qualityStatus,
  page = 1,
  perPage = 100,
  order = 'desc',
} = {}) => {
  const response = await api.get('/processing/readings', {
    params: {
      sensor_id: sensorId,
      quality_status: qualityStatus,
      page,
      per_page: perPage,
      order,
    },
  })
  return { items: response.data.data, meta: response.data.meta }
}

/** The newest `count` processed readings of one sensor, oldest first (chart order). */
export const getRecentProcessed = async (sensorId, count = 120) => {
  const { items } = await getProcessedReadings({ sensorId, perPage: count })
  return [...items].reverse()
}

export const getProcessingStats = async () => unwrap(await api.get('/processing/stats'))

/** Process every raw reading that has not been processed yet. */
export const runProcessing = async (body = {}) => unwrap(await api.post('/processing/run', body))

// ---------- Task 4: CPCB AQI ----------

/** Newest AQI record of each sensor (a list). Pass a sensor ID for just that one. */
export const getAqiCurrent = async (sensorId) =>
  unwrap(await api.get('/aqi/current', { params: { sensor_id: sensorId } }))

/** Full calculation behind a sensor's newest AQI, or null if none has been calculated yet. */
export const getAqiDetails = async (sensorId) => {
  try {
    return unwrap(await api.get(`/aqi/details/${encodeURIComponent(sensorId)}`))
  } catch (error) {
    if (error.response?.status === 404) return null
    throw error
  }
}

export const getAqiCategories = async () => unwrap(await api.get('/aqi/categories'))

export const getAqiStats = async (sensorId) =>
  unwrap(await api.get('/aqi/stats', { params: { sensor_id: sensorId } }))

/** AQI history: { items, meta }. resolution is 'raw', 'hourly' or 'daily'. */
export const getAqiHistory = async ({
  sensorId,
  resolution = 'hourly',
  startTime,
  endTime,
  page = 1,
  perPage = 100,
  order = 'desc',
  status,
} = {}) => {
  const response = await api.get('/aqi/history', {
    params: {
      sensor_id: sensorId,
      resolution,
      start_time: startTime,
      end_time: endTime,
      page,
      per_page: perPage,
      order,
      status,
    },
  })
  return { items: response.data.data, meta: response.data.meta }
}

/** Calculate AQI for every processed reading that has none yet. */
export const calculateAqi = async (body = {}) => unwrap(await api.post('/aqi/calculate', body))