import api from './api'

// The backend wraps every response as { success, message, data }.
// Each function below returns just the `data` part.

export const getHealth = async () => (await api.get('/health')).data.data

export const getSensors = async () => (await api.get('/sensors')).data.data

export const registerSensor = async (payload) =>
  (await api.post('/sensors', payload)).data.data

export const getCurrentReading = async (sensorId) =>
  (await api.get('/air-quality/current', { params: { sensor_id: sensorId } })).data.data

export const getHistory = async ({ sensorId, limit = 100, start, end } = {}) =>
  (
    await api.get('/air-quality/history', {
      params: { sensor_id: sensorId, limit, start, end },
    })
  ).data.data
  