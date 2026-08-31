import { COLORS, FONT } from '../theme';
import type { ReactNode } from 'react';

interface Props {
  label: string;
  value: string;
  unit?: string;
  score?: number;
  status?: string;
  color?: string;
  children?: ReactNode;
}

export default function VitalCard({ label, value, unit = '', score, status, color, children }: Props) {
  const ink = color ?? COLORS.ink;
  const scoreStyle = score !== undefined ? {
    ink: score === 3 ? COLORS.score3 : score === 2 ? COLORS.score2 : score === 1 ? COLORS.score1 : COLORS.score0,
    bg: score === 3 ? COLORS.score3Bg : score === 2 ? COLORS.score2Bg : score === 1 ? COLORS.score1Bg : COLORS.score0Bg,
  } : null;

  return (
    <div className="card" style={{ textAlign: 'center', minWidth: 0 }}>
      <div className="card-header">{label}</div>
      <div style={{
        fontSize: '1.75rem',
        fontWeight: 700,
        fontFamily: FONT.display,
        color: ink,
        lineHeight: 1.2,
        overflow: 'hidden',
        textOverflow: 'ellipsis',
        whiteSpace: 'nowrap',
      }}>
        {value}
        {unit && <span style={{ fontSize: '0.8rem', fontWeight: 400, color: COLORS.inkMuted, marginLeft: 2 }}>{unit}</span>}
      </div>
      {status && (
        <div style={{ fontSize: '0.7rem', color: COLORS.inkMuted, marginTop: 4, minHeight: 18 }}>
          {status}
        </div>
      )}
      {scoreStyle && (
        <div style={{
          display: 'inline-block',
          padding: '2px 10px',
          borderRadius: 100,
          fontSize: '0.75rem',
          fontWeight: 700,
          color: scoreStyle.ink,
          background: scoreStyle.bg,
          marginTop: 4,
        }}>
          Score {score}
        </div>
      )}
      {children}
    </div>
  );
}
