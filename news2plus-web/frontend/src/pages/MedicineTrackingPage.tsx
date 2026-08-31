import { useState } from 'react';
import { useApi } from '../hooks/useApi';
import { getMedicineLog, createMedicineLog, getAdherence } from '../utils/api';
import DataTable from '../components/DataTable';
import LoadingSpinner from '../components/LoadingSpinner';
import { formatTime } from '../utils/formatting';
import { COLORS } from '../theme';

export default function MedicineTrackingPage() {
  const { data: meds, loading, refetch } = useApi(() => getMedicineLog({}));
  const { data: adherence } = useApi(() => getAdherence());
  const [name, setName] = useState('');
  const [dosage, setDosage] = useState('');
  const [time, setTime] = useState('08:00');
  const [saving, setSaving] = useState(false);

  const handleAdd = async () => {
    if (!name.trim()) return;
    setSaving(true);
    const now = new Date();
    try {
      await createMedicineLog({
        medicine_date: now.toISOString().slice(0, 10),
        medicine_name: name.trim(), dosage: dosage.trim() || null,
        scheduled_time: time, status: 'pending',
      });
      setName(''); setDosage(''); setTime('08:00');
      refetch();
    } catch { /* ignore */ }
    setSaving(false);
  };

  const adh = adherence as Record<string, number> | null;
  const total = adh?.total ?? 0;
  const pct = total > 0 ? Math.round((adh?.taken ?? 0) / total * 100) : 0;

  return (
    <div className="page animate-in">
      <h1 className="page-title">Medicine Tracking</h1>
      <p className="page-subtitle">Log doses and monitor adherence</p>

      {/* Adherence summary */}
      {total > 0 && (
        <div className="card" style={{ textAlign: 'center' }}>
          <div className="card-header">Today's Adherence</div>
          <div style={{ fontSize: '2rem', fontWeight: 800, color: pct >= 80 ? COLORS.score0 : pct >= 50 ? COLORS.score2 : COLORS.score3 }}>
            {pct}%
          </div>
          <div style={{ fontSize: '0.8rem', color: COLORS.inkMuted, marginTop: 4 }}>
            Taken: {adh?.taken ?? 0} · Late: {adh?.late ?? 0} · Missed: {adh?.missed ?? 0} · Pending: {adh?.pending ?? 0}
          </div>
        </div>
      )}

      {/* Quick add */}
      <div className="card">
        <div className="card-header">Log Dose</div>
        <div className="flex gap-2" style={{ flexWrap: 'wrap' }}>
          <input className="input" placeholder="Medicine name" value={name}
            onChange={(e) => setName(e.target.value)} style={{ flex: 1, minWidth: 120 }} />
          <input className="input" placeholder="Dosage" value={dosage}
            onChange={(e) => setDosage(e.target.value)} style={{ maxWidth: 120 }} />
          <input className="input" type="time" value={time}
            onChange={(e) => setTime(e.target.value)} style={{ maxWidth: 100 }} />
          <button className="btn btn-primary btn-sm" onClick={handleAdd} disabled={saving}>Log</button>
        </div>
      </div>

      {loading ? <LoadingSpinner /> : (
        <div className="card">
          <div className="card-header">Dose History</div>
          <DataTable
            columns={[
              { key: 'medicine_date', header: 'Date' },
              { key: 'medicine_name', header: 'Medicine' },
              { key: 'dosage', header: 'Dose' },
              { key: 'scheduled_time', header: 'Scheduled' },
              { key: 'actual_time', header: 'Taken', render: (v) => v ?? '--' },
              { key: 'status', header: 'Status', render: (v) => {
                const s = v as string;
                return s.charAt(0).toUpperCase() + s.slice(1);
              }},
            ]}
            rows={(meds ?? []) as Record<string, unknown>[]}
            pageSize={15}
          />
        </div>
      )}
    </div>
  );
}
