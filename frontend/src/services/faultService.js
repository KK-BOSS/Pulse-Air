import api from './api'

const unwrap = (response) => response.data.data

/** Current status of every sensor (or one). Each item: status, severity, score, threshold, findings, reason. */
export const getFaultStatus = async (sensorId) =>
  unwrap(await api.get('/faults/status', { params: { sensor_id: sensorId } }))

/** One status per hour for the last `hours` hours: { points, counts }. */
export const getFaultHistory = async (sensorId, hours = 72) =>
  unwrap(await api.get('/faults/history', { params: { sensor_id: sensorId, hours } }))

/** What the detector is: features, threshold, rules, training data. */
export const getFaultModel = async () => unwrap(await api.get('/faults/model'))

/** Correlation table and test results written by scripts/train_vae.py. */
export const getFaultEvaluation = async () => unwrap(await api.get('/faults/evaluation'))
