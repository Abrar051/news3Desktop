import { COLORS } from '../theme';

interface Props {
  title: string;
  subtitle?: string;
  children?: React.ReactNode;
}

export default function PageHeader({ title, subtitle, children }: Props) {
  return (
    <div style={{ marginBottom: 16 }}>
      <div style={{
        fontSize: '0.7rem', fontWeight: 700, textTransform: 'uppercase',
        letterSpacing: 0.5, color: COLORS.primary, marginBottom: 4,
      }}>
        NEWS2+
      </div>
      <h1 style={{
        fontSize: '1.25rem', fontWeight: 700, color: COLORS.ink, marginBottom: 4,
      }}>
        {title}
      </h1>
      {subtitle && (
        <p style={{ fontSize: '0.8rem', color: COLORS.inkMuted }}>{subtitle}</p>
      )}
      {children}
    </div>
  );
}
