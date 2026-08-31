import { COLORS, FONT } from '../theme';
import { riskColors } from '../utils/formatting';

interface Props {
  total: number | null;
  risk: string | null;
  details?: string;
}

export default function News2Badge({ total, risk, details }: Props) {
  const colors = risk ? riskColors(risk) : { ink: COLORS.inkMuted, bg: COLORS.bg };

  return (
    <div className="card" style={{ textAlign: 'center' }}>
      <div className="card-header">NEWS2 Score</div>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 12 }}>
        <span style={{ fontSize: '2.5rem', fontWeight: 800, fontFamily: FONT.display, color: colors.ink }}>
          {total !== null && total !== undefined ? total : '--'}
        </span>
        <span style={{
          padding: '6px 16px',
          borderRadius: 100,
          fontSize: '0.9rem',
          fontWeight: 700,
          color: colors.ink,
          background: colors.bg,
        }}>
          {risk ?? '--'}
        </span>
      </div>
      {details && (
        <div style={{ fontSize: '0.7rem', color: COLORS.inkMuted, marginTop: 8, fontFamily: FONT.mono }}>
          {details}
        </div>
      )}
    </div>
  );
}
