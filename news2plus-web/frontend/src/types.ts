/* TypeScript interfaces matching the API responses */

export interface Vitals {
  heart_rate: number | null;
  spo2: number | null;
  temperature_c: number | null;
  respiratory_rate: number | null;
  systolic_bp: number | null;
  acvpu_code: string | null;
  acvpu_label: string | null;
  air_or_oxygen: string | null;
  timestamp: string | null;
}

export interface News2Score {
  total: number | null;
  clinical_risk: string | null;
  sub_scores: {
    rr: number | null;
    spo2: number | null;
    temp: number | null;
    hr: number | null;
    bp: number | null;
    acvpu: number | null;
  };
}

export interface RiskScore {
  score: number | null;
  risk_band: string | null;
  chronic_multiplier: number | null;
  driver_summary: string | null;
  news2_total: number | null;
  spo2_current: number | null;
  rmssd_current: number | null;
  pi_current: number | null;
  ppg_source: string | null;
  disclaimer: string | null;
  timestamp: string | null;
}

export interface PpgData {
  hr_ppg_mean: number | null;
  sdnn_mean: number | null;
  rmssd_mean: number | null;
  pnn50_mean: number | null;
  pi_mean: number | null;
  pi_trend: string | null;
  quality_mean: number | null;
  motion_artifact_pct: number | null;
  ppg_rr_mean: number | null;
  source: string | null;
  timestamp: string | null;
}

export interface PatientProfile {
  id?: number;
  age: number | null;
  sex: string | null;
  height_cm: number | null;
  weight_kg: number | null;
  bmi: number | null;
  waist_cm: number | null;
  total_cholesterol: number | null;
  ldl_cholesterol: number | null;
  hdl_cholesterol: number | null;
  triglycerides: number | null;
  fasting_glucose: number | null;
  hba1c: number | null;
  smoking_status: string | null;
  alcohol_consumption: string | null;
  exercise_days_per_week: number | null;
  medical_conditions: string | null;
  notes: string | null;
  timestamp: string | null;
}

export interface Adherence {
  taken: number;
  late: number;
  missed: number;
  pending: number;
  total: number;
}

export interface DashboardSnapshot {
  vitals: Vitals | null;
  news2: News2Score | null;
  risk: RiskScore | null;
  ppg: PpgData | null;
  profile: PatientProfile | null;
  adherence: Adherence;
  timestamp: string;
}

export interface Reading {
  id: number;
  timestamp: string;
  heart_rate: number | null;
  spo2: number | null;
  temperature_c: number | null;
  respiratory_rate: number | null;
  systolic_bp: number | null;
  news2_total: number | null;
  clinical_risk: string | null;
  [key: string]: unknown;
}

export interface GraphSeries {
  timestamps: string[];
  series: Record<string, (number | null)[]>;
  count: number;
}

export interface ClinicalEvent {
  id: number;
  timestamp: string;
  event_type: string;
  event_label: string | null;
  notes: string | null;
  confidence: number | null;
  recorded_by: string | null;
  risk_score_at_event: number | null;
  risk_band_at_event: string | null;
}

export interface TelegramDevice {
  chat_id: string;
  name: string;
  first_name: string | null;
  username: string | null;
  registered_at: string | null;
  last_seen_at: string | null;
  role: string | null;
}

export type MessageCategory = 'Warnings' | 'Reminders' | 'Status' | 'Announcement';

export interface MessageRoutes {
  routes: Record<MessageCategory, string[]>;
  categories: MessageCategory[];
  roles: string[];
}

export type ReminderType = 'meal' | 'medicine' | 'other';

export interface PatientReminderResponse {
  status: string;
  chat_id: string;
  type: ReminderType;
  message: string;
  source: 'ai' | 'fallback';
}

export interface MedicineScheduleItem {
  name: string;
  dosage: string;
  times: string[];
}
