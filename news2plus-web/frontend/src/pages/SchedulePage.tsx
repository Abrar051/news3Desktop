import { COLORS } from '../theme';

const MEAL_DEFAULTS = { breakfast: '08:00', lunch: '12:30', dinner: '18:00' };
const MED_DEFAULTS = [
  { name: 'Metformin', dosage: '500mg', times: ['08:00', '20:00'] },
  { name: 'Lisinopril', dosage: '10mg', times: ['08:00'] },
];

export default function SchedulePage() {
  return (
    <div className="page animate-in">
      <h1 className="page-title">Schedule Setup</h1>
      <p className="page-subtitle">Configure meal times and medicine schedules</p>

      <div className="card">
        <div className="card-header">Default Meal Times</div>
        {Object.entries(MEAL_DEFAULTS).map(([meal, time]) => (
          <div key={meal} className="flex-between" style={{ marginBottom: 8 }}>
            <span style={{ fontWeight: 600, textTransform: 'capitalize', fontSize: '0.9rem' }}>{meal}</span>
            <input className="input" type="time" defaultValue={time} style={{ maxWidth: 120 }} />
          </div>
        ))}
      </div>

      <div className="card">
        <div className="card-header">Medicine Schedule</div>
        <p className="text-xs text-muted mb-3">Configure schedules in the Tkinter desktop app (Schedule Setup tab). They are read by the Telegram bot for reminders.</p>
        {MED_DEFAULTS.map((med, i) => (
          <div key={i} style={{
            padding: '10px 0', borderBottom: i < MED_DEFAULTS.length - 1 ? `1px solid ${COLORS.border}` : 'none',
          }}>
            <div style={{ fontWeight: 700, fontSize: '0.9rem' }}>{med.name} ({med.dosage})</div>
            <div style={{ fontSize: '0.75rem', color: COLORS.inkMuted }}>Times: {med.times.join(', ')}</div>
          </div>
        ))}
      </div>

      <p className="text-xs text-muted text-center" style={{ marginTop: 12 }}>
        Full schedule management via the desktop app (Tab 12)
      </p>
    </div>
  );
}
