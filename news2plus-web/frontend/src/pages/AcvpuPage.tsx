import { useSocket } from '../hooks/useSocket';
import { COLORS } from '../theme';

const ACVPU_OPTIONS = [
  { code: 'A', label: 'Alert', desc: 'Fully awake and at expected baseline.', score: 0 },
  { code: 'C', label: 'New Confusion', desc: 'Acute change from baseline mental state.', score: 3 },
  { code: 'V', label: 'Responds to Voice', desc: 'Responds to voice only.', score: 3 },
  { code: 'P', label: 'Responds to Pain', desc: 'Responds to pain only.', score: 3 },
  { code: 'U', label: 'Unresponsive', desc: 'Unresponsive to voice and pain.', score: 3 },
];

export default function AcvpuPage() {
  const { snapshot } = useSocket();
  const current = snapshot?.vitals?.acvpu_code ?? '?';

  return (
    <div className="page animate-in">
      <h1 className="page-title">ACVPU Assessment</h1>
      <p className="page-subtitle">Current: {current} — Ladder assessment</p>

      <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
        {ACVPU_OPTIONS.map((opt) => {
          const isCurrent = opt.code === current;
          return (
            <div key={opt.code} style={{
              padding: 16, borderRadius: 12,
              background: isCurrent ? COLORS.primaryTint : COLORS.surface,
              border: `2px solid ${isCurrent ? COLORS.primary : COLORS.border}`,
              cursor: 'default',
            }}>
              <div className="flex-between">
                <span style={{ fontWeight: 700, fontSize: '1rem' }}>{opt.code} — {opt.label}</span>
                <span className="badge" style={{
                  background: opt.score === 0 ? COLORS.score0Bg : COLORS.score3Bg,
                  color: opt.score === 0 ? COLORS.score0 : COLORS.score3,
                }}>Score {opt.score}</span>
              </div>
              <p style={{ fontSize: '0.8rem', color: COLORS.inkMuted, marginTop: 4 }}>{opt.desc}</p>
            </div>
          );
        })}
      </div>
      <p className="text-xs text-muted text-center" style={{ marginTop: 16 }}>
        Full assessment via the Tkinter desktop app (Tab 2)
      </p>
    </div>
  );
}
