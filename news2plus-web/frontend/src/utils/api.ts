import type { DashboardSnapshot, TelegramDevice, MessageRoutes, MedicineScheduleItem, PatientReminderResponse, ReminderType } from '../types';

const API_BASE = '/api/v1';

async function fetchJSON<T>(url: string, options?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  });
  if (!res.ok) {
    throw new Error(`API error: ${res.status} ${res.statusText}`);
  }
  return res.json();
}

export async function getDashboard(): Promise<DashboardSnapshot> {
  return fetchJSON<DashboardSnapshot>(`${API_BASE}/dashboard`);
}

export async function getReadings(params?: {
  limit?: number; offset?: number; since?: string; until?: string;
}) {
  const qs = new URLSearchParams();
  if (params?.limit) qs.set('limit', String(params.limit));
  if (params?.offset) qs.set('offset', String(params.offset));
  if (params?.since) qs.set('since', params.since);
  if (params?.until) qs.set('until', params.until);
  const q = qs.toString();
  return fetchJSON(`${API_BASE}/readings${q ? '?' + q : ''}`);
}

export async function getGraphData(minutes = 60, fields?: string) {
  const qs = new URLSearchParams({ minutes: String(minutes) });
  if (fields) qs.set('fields', fields);
  return fetchJSON(`${API_BASE}/graph-data?${qs}`);
}

export async function getPPGFeatures(limit = 50) {
  return fetchJSON(`${API_BASE}/ppg-features?limit=${limit}`);
}

export async function getRiskScores(limit = 30) {
  return fetchJSON(`${API_BASE}/risk-scores?limit=${limit}`);
}

export async function getClinicalEvents(limit = 50) {
  return fetchJSON(`${API_BASE}/clinical-events?limit=${limit}`);
}

export async function createClinicalEvent(data: Record<string, unknown>) {
  return fetchJSON(`${API_BASE}/clinical-events`, {
    method: 'POST',
    body: JSON.stringify(data),
  });
}

export async function deleteClinicalEvent(id: number) {
  return fetchJSON(`${API_BASE}/clinical-events/${id}`, { method: 'DELETE' });
}

export async function getPatientProfile() {
  return fetchJSON(`${API_BASE}/patient-profile`);
}

export async function savePatientProfile(data: Record<string, unknown>) {
  return fetchJSON(`${API_BASE}/patient-profile`, {
    method: 'POST',
    body: JSON.stringify(data),
  });
}

export async function getPatientProfiles(limit = 50) {
  return fetchJSON(`${API_BASE}/patient-profiles?limit=${limit}`);
}

export async function getFoodLog(params?: { since?: string; until?: string }) {
  const qs = new URLSearchParams();
  if (params?.since) qs.set('since', params.since);
  if (params?.until) qs.set('until', params.until);
  const q = qs.toString();
  return fetchJSON(`${API_BASE}/food-log?limit=100${q ? '&' + q : ''}`);
}

export async function createFoodLog(data: Record<string, unknown>) {
  return fetchJSON(`${API_BASE}/food-log`, {
    method: 'POST',
    body: JSON.stringify(data),
  });
}

export async function getMedicineLog(params?: { since?: string; until?: string }) {
  const qs = new URLSearchParams();
  if (params?.since) qs.set('since', params.since);
  if (params?.until) qs.set('until', params.until);
  const q = qs.toString();
  return fetchJSON(`${API_BASE}/medicine-log?limit=100${q ? '&' + q : ''}`);
}

export async function createMedicineLog(data: Record<string, unknown>) {
  return fetchJSON(`${API_BASE}/medicine-log`, {
    method: 'POST',
    body: JSON.stringify(data),
  });
}

export async function getAdherence() {
  return fetchJSON(`${API_BASE}/adherence`);
}

export async function getAssessments(limit = 20) {
  return fetchJSON(`${API_BASE}/assessments?limit=${limit}`);
}

export async function getTelegramDevices(): Promise<TelegramDevice[]> {
  return fetchJSON<TelegramDevice[]>(`${API_BASE}/telegram/devices`);
}

export async function sendTelegramMessage(chatId: string, text: string) {
  return fetchJSON(`${API_BASE}/telegram/devices/${chatId}/send`, {
    method: 'POST',
    body: JSON.stringify({ text }),
  });
}

export async function setTelegramDeviceRole(chatId: string, role: string) {
  return fetchJSON(`${API_BASE}/telegram/devices/${chatId}/role`, {
    method: 'POST',
    body: JSON.stringify({ role }),
  });
}

export async function getMessageRoutes(): Promise<MessageRoutes> {
  return fetchJSON<MessageRoutes>(`${API_BASE}/telegram/message-routes`);
}

export async function saveMessageRoutes(routes: Record<string, string[]>): Promise<MessageRoutes> {
  return fetchJSON(`${API_BASE}/telegram/message-routes`, {
    method: 'POST',
    body: JSON.stringify({ routes }),
  });
}

export async function sendTelegramBroadcast(type: string, text: string) {
  return fetchJSON<{ status: string; sent: number; failed: number; recipients: string[] }>(
    `${API_BASE}/telegram/broadcast`,
    { method: 'POST', body: JSON.stringify({ type, text }) },
  );
}

export async function sendPatientReminder(chatId: string, type: ReminderType, text: string) {
  return fetchJSON<PatientReminderResponse>(
    `${API_BASE}/telegram/patient-reminder`,
    { method: 'POST', body: JSON.stringify({ chat_id: chatId, type, text }) },
  );
}

export async function getMedicineSchedule(): Promise<{ schedule: MedicineScheduleItem[] }> {
  return fetchJSON<{ schedule: MedicineScheduleItem[] }>(
    `${API_BASE}/telegram/medicine-schedule`,
  );
}
