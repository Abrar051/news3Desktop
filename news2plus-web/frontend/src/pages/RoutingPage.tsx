import { useState } from 'react';
import { useApi } from '../hooks/useApi';
import { getMessageRoutes, saveMessageRoutes, sendTelegramBroadcast } from '../utils/api';
import LoadingSpinner from '../components/LoadingSpinner';
import { COLORS } from '../theme';

export default function RoutingPage() {
  const { data, loading, refetch } = useApi(() => getMessageRoutes());
  const [saving, setSaving] = useState(false);
  const [status, setStatus] = useState<{ ok: boolean; text: string } | null>(null);
  const [mtype, setMtype] = useState('Announcement');
  const [msg, setMsg] = useState('');
  const [sending, setSending] = useState(false);

  const toggle = async (cat: string, role: string) => {
    if (!data || saving) return;
    setSaving(true);
    setStatus(null);
    const next: Record<string, string[]> = {};
    data.categories.forEach((c) => { next[c] = data.routes[c].slice(); });
    const i = next[cat].indexOf(role);
    if (i >= 0) next[cat].splice(i, 1); else next[cat].push(role);
    try {
      await saveMessageRoutes(next);
      refetch();
      setStatus({ ok: true, text: 'Saved' });
    } catch (e) {
      setStatus({ ok: false, text: e instanceof Error ? e.message : 'Failed to save' });
    } finally {
      setSaving(false);
    }
  };

  const doSend = async () => {
    if (!msg.trim() || sending) return;
    setSending(true);
    setStatus(null);
    try {
      const res = await sendTelegramBroadcast(mtype, msg.trim());
      setMsg('');
      setStatus({ ok: true, text: `Sent to ${res.sent} device(s)` });
    } catch (e) {
      setStatus({
        ok: false,
        text: e instanceof Error ? e.message : 'Failed to send — try again',
      });
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="page animate-in">
      <h1 className="page-title">Message Routing</h1>
      <p className="page-subtitle">Which role receives which message type</p>
      {loading || !data ? (
        <LoadingSpinner />
      ) : (
        <>
          <div style={{
            background: COLORS.surface, borderRadius: 12, padding: 16,
            marginBottom: 12, boxShadow: '0 1px 3px rgba(0,0,0,0.06)',
          }}>
            {data.categories.map((cat) => (
              <div key={cat} style={{
                display: 'flex', justifyContent: 'space-between',
                alignItems: 'center', padding: '4px 0', fontSize: '0.78rem',
              }}>
                <span style={{ color: COLORS.ink }}>{cat}</span>
                <span>
                  {data.roles.map((role) => {
                    const on = data.routes[cat]?.includes(role) ?? false;
                    return (
                      <button
                        key={role}
                        onClick={() => toggle(cat, role)}
                        disabled={saving}
                        style={{
                          border: 'none', borderRadius: 100,
                          padding: '2px 10px', fontSize: '0.65rem',
                          fontWeight: 600, cursor: saving ? 'default' : 'pointer',
                          marginLeft: 4,
                          background: on ? COLORS.primary : COLORS.border,
                          color: on ? '#fff' : COLORS.inkMuted,
                        }}
                      >
                        {role}
                      </button>
                    );
                  })}
                </span>
              </div>
            ))}
            <p style={{ fontSize: '0.65rem', color: COLORS.inkMuted, marginTop: 4 }}>
              Devices without a role set receive every type.
            </p>
            {status && (
              <div style={{ fontSize: '0.65rem', marginTop: 2 }}>
                <span style={{ color: status.ok ? COLORS.score0 : COLORS.score3 }}>
                  {status.ok ? '✓ ' : '✗ '}{status.text}
                </span>
              </div>
            )}
          </div>

          <div style={{
            background: COLORS.surface, borderRadius: 12, padding: 16,
            boxShadow: '0 1px 3px rgba(0,0,0,0.06)',
          }}>
            <div style={{ fontWeight: 700, marginBottom: 8, color: COLORS.ink }}>
              Send Message
            </div>
            <select
              value={mtype}
              onChange={(e) => setMtype(e.target.value)}
              style={{
                background: COLORS.bg, border: `1px solid ${COLORS.border}`,
                borderRadius: 8, padding: '3px 8px', font: 'inherit',
                fontSize: '0.7rem', color: COLORS.ink, cursor: 'pointer',
              }}
            >
              {data.categories.map((cat) => (
                <option key={cat} value={cat}>{cat}</option>
              ))}
            </select>
            <textarea
              value={msg}
              onChange={(e) => setMsg(e.target.value)}
              placeholder="Type your message..."
              style={{
                width: '100%', height: 90, border: `1px solid ${COLORS.border}`,
                borderRadius: 8, padding: 8, font: 'inherit', fontSize: '0.85rem',
                background: COLORS.bg, color: COLORS.ink, resize: 'none',
                marginTop: 6, boxSizing: 'border-box',
              }}
            />
            <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: 8 }}>
              <button
                onClick={doSend}
                disabled={sending || !msg.trim()}
                style={{
                  border: 'none', background: COLORS.primary, color: '#fff',
                  borderRadius: 8, padding: '7px 14px', fontSize: '0.75rem',
                  fontWeight: 700, cursor: sending || !msg.trim() ? 'default' : 'pointer',
                  opacity: sending || !msg.trim() ? 0.6 : 1,
                }}
              >
                {sending ? 'Sending…' : 'Send'}
              </button>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
