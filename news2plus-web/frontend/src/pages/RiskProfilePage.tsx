import { useState } from 'react';
import { useApi } from '../hooks/useApi';
import { getPatientProfile, savePatientProfile } from '../utils/api';
import LoadingSpinner from '../components/LoadingSpinner';
import { COLORS } from '../theme';

export default function RiskProfilePage() {
  const { data: profile, loading, refetch } = useApi(getPatientProfile);
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState('');

  const handleSubmit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setSaving(true);
    setMsg('');
    const fd = new FormData(e.currentTarget);
    const data: Record<string, unknown> = {};
    fd.forEach((v, k) => { if (v !== '') data[k] = v; });
    // Auto-calc BMI
    const h = Number(data.height_cm);
    const w = Number(data.weight_kg);
    if (h && w) data.bmi = Math.round((w / ((h / 100) ** 2)) * 10) / 10;
    try {
      await savePatientProfile(data);
      setMsg('Profile saved.');
      refetch();
    } catch { setMsg('Failed to save.'); }
    setSaving(false);
  };

  if (loading) return <LoadingSpinner />;

  const p = profile as Record<string, unknown> | null;

  return (
    <div className="page animate-in">
      <h1 className="page-title">Risk Profile</h1>
      <p className="page-subtitle">Patient demographics, labs, and lifestyle</p>
      <form onSubmit={handleSubmit}>
        <div className="card">
          <div className="card-header">Demographics</div>
          <div className="grid-2">
            <div><label className="label">Age</label><input className="input" name="age" type="number" defaultValue={p?.age as number ?? ''} /></div>
            <div><label className="label">Sex</label><input className="input" name="sex" defaultValue={p?.sex as string ?? ''} /></div>
          </div>
        </div>
        <div className="card">
          <div className="card-header">Measurements</div>
          <div className="grid-2">
            <div><label className="label">Height (cm)</label><input className="input" name="height_cm" type="number" step="0.1" defaultValue={p?.height_cm as number ?? ''} /></div>
            <div><label className="label">Weight (kg)</label><input className="input" name="weight_kg" type="number" step="0.1" defaultValue={p?.weight_kg as number ?? ''} /></div>
            <div><label className="label">BMI (auto)</label><input className="input" name="bmi" type="number" step="0.1" defaultValue={p?.bmi as number ?? ''} readOnly style={{ background: COLORS.border }} /></div>
            <div><label className="label">Waist (cm)</label><input className="input" name="waist_cm" type="number" step="0.1" defaultValue={p?.waist_cm as number ?? ''} /></div>
          </div>
        </div>
        <div className="card">
          <div className="card-header">Labs (mmol/L)</div>
          <div className="grid-2">
            <div><label className="label">Total Chol</label><input className="input" name="total_cholesterol" type="number" step="0.1" defaultValue={p?.total_cholesterol as number ?? ''} /></div>
            <div><label className="label">HDL</label><input className="input" name="hdl_cholesterol" type="number" step="0.1" defaultValue={p?.hdl_cholesterol as number ?? ''} /></div>
            <div><label className="label">LDL</label><input className="input" name="ldl_cholesterol" type="number" step="0.1" defaultValue={p?.ldl_cholesterol as number ?? ''} /></div>
            <div><label className="label">Triglycerides</label><input className="input" name="triglycerides" type="number" step="0.1" defaultValue={p?.triglycerides as number ?? ''} /></div>
            <div><label className="label">Glucose (fasting)</label><input className="input" name="fasting_glucose" type="number" step="0.1" defaultValue={p?.fasting_glucose as number ?? ''} /></div>
            <div><label className="label">HbA1c (%)</label><input className="input" name="hba1c" type="number" step="0.1" defaultValue={p?.hba1c as number ?? ''} /></div>
          </div>
        </div>
        <div className="card">
          <div className="card-header">Lifestyle</div>
          <div className="grid-2">
            <div><label className="label">Smoking</label><input className="input" name="smoking_status" defaultValue={p?.smoking_status as string ?? ''} /></div>
            <div><label className="label">Alcohol</label><input className="input" name="alcohol_consumption" defaultValue={p?.alcohol_consumption as string ?? ''} /></div>
            <div><label className="label">Exercise (days/wk)</label><input className="input" name="exercise_days_per_week" type="number" defaultValue={p?.exercise_days_per_week as number ?? ''} /></div>
            <div><label className="label">Conditions (JSON)</label><input className="input" name="medical_conditions" defaultValue={p?.medical_conditions as string ?? ''} /></div>
          </div>
        </div>
        <div style={{ display: 'flex', gap: 12, alignItems: 'center' }}>
          <button className="btn btn-primary" type="submit" disabled={saving}>{saving ? 'Saving...' : 'Save Profile'}</button>
          {msg && <span className="text-sm" style={{ color: msg.includes('Failed') ? COLORS.score3 : COLORS.score0 }}>{msg}</span>}
        </div>
      </form>
    </div>
  );
}
