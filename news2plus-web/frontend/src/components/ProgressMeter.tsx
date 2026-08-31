import { COLORS } from '../theme';

interface Props {
  value: number;
  max?: number;
  label?: string;
  color?: string;
}

export default function ProgressMeter({ value, max = 100, label, color }: Props) {
  const pct = Math.min(100, Math.max(0, (value / max) * 100));
  const barColor = color ?? (pct >= 70 ? COLORS.score3 : pct >= 40 ? COLORS.score2 : pct >= 15 ? COLORS.score1 : COLORS.score0);

  return (
    <div style={{ width: '100%' }}>
      {label && (
        <div className="flex-between" style={{ marginBottom: 4 }}>
          <span style={{ fontSize: '0.75rem', fontWeight: 600, color: COLORS.inkMuted }}>{label}</span>
          <span style={{ fontSize: '0.75rem', fontWeight: 700, color: barColor }}>{Math.round(pct)}%</span>
        </div>
      )}
      <div style={{
        width: '100%', height: 14, background: COLORS.border, borderRadius: 7, overflow: 'hidden',
      }}>
        <div style={{
          width: `${pct}%`, height: '100%', background: barColor, borderRadius: 7,
          transition: 'width 0.5s ease',
        }} />
      </div>
    </div>
  );
}
