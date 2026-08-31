import { COLORS } from '../theme';

export default function LoadingSpinner({ text = 'Loading...' }: { text?: string }) {
  return (
    <div style={{
      display: 'flex', flexDirection: 'column', alignItems: 'center',
      justifyContent: 'center', padding: 48, gap: 12,
    }}>
      <div style={{
        width: 32, height: 32, border: `3px solid ${COLORS.border}`,
        borderTopColor: COLORS.primary, borderRadius: '50%',
        animation: 'spin 0.8s linear infinite',
      }} />
      <span style={{ fontSize: '0.85rem', color: COLORS.inkMuted }}>{text}</span>
      <style>{`@keyframes spin { to { transform: rotate(360deg); } }`}</style>
    </div>
  );
}
