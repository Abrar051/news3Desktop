import { COLORS } from '../theme';

interface Props {
  connected: boolean;
  lastUpdate?: number;
}

export default function StatusDot({ connected, lastUpdate }: Props) {
  const color = connected ? COLORS.score0 : COLORS.score3;
  const label = connected ? 'Live' : 'Offline';
  const timeStr = lastUpdate ? new Date(lastUpdate).toLocaleTimeString() : '';

  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: '0.7rem', color: COLORS.inkMuted }}>
      <span style={{
        width: 8, height: 8, borderRadius: 4, background: color,
        display: 'inline-block', boxShadow: `0 0 6px ${color}`,
      }} />
      <span style={{ fontWeight: 600, color }}>{label}</span>
      {timeStr && <span>· Updated {timeStr}</span>}
    </div>
  );
}
