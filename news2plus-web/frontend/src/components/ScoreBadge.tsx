import { COLORS } from '../theme';
import { scoreColors } from '../utils/formatting';

interface Props {
  score: number | null;
  label?: string;
}

export default function ScoreBadge({ score, label }: Props) {
  if (score === null || score === undefined) {
    return <span className="badge" style={{ background: COLORS.border, color: COLORS.inkMuted }}>--</span>;
  }
  const c = scoreColors(score);
  return (
    <span className="badge" style={{ color: c.ink, background: c.bg }}>
      {label ?? score}
    </span>
  );
}
