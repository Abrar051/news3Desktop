import { COLORS } from '../theme';

interface Props {
  message: string;
  onDismiss?: () => void;
}

export default function ErrorBanner({ message, onDismiss }: Props) {
  if (!message) return null;
  return (
    <div style={{
      background: COLORS.score3Bg, color: COLORS.score3,
      padding: '10px 14px', borderRadius: 10, fontSize: '0.8rem',
      display: 'flex', justifyContent: 'space-between', alignItems: 'center',
      marginBottom: 12,
    }}>
      <span>⚠ {message}</span>
      {onDismiss && (
        <button onClick={onDismiss} style={{
          background: 'none', border: 'none', color: COLORS.score3,
          fontSize: '1.1rem', cursor: 'pointer', padding: '0 0 0 12px',
        }}>
          ✕
        </button>
      )}
    </div>
  );
}
