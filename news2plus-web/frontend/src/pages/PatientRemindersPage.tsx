import { useState } from 'react';
import { useApi } from '../hooks/useApi';
import { getTelegramDevices, getMedicineSchedule, sendPatientReminder } from '../utils/api';
import type { ReminderType } from '../types';
import LoadingSpinner from '../components/LoadingSpinner';
import { COLORS } from '../theme';

export default function PatientRemindersPage() {
  const { data: devices, loading } = useApi(() => getTelegramDevices());
  const { data: schedule } = useApi(() => getMedicineSchedule());
  const patients = (devices ?? []).filter((d) => d.role === 'Patient');

  const [chatId, setChatId] = useState('');
  const [rtype, setRtype] = useState<ReminderType>('meal');
  const [text, setText] = useState('');
  const [sending, setSending] = useState(false);
  const [status, setStatus] = useState<{ ok: boolean; text: string } | null>(null);
  const [sentMsg, setSentMsg] = useState('');

  const effectiveChat = chatId || (patients[0]?.chat_id ?? '');

  const sendFor = async (type: ReminderType, content: string) => {
    if (!effectiveChat || sending) return;
    if (type === 'other' && !content.trim()) {
      setStatus({ ok: false, text: 'Describe what to remind about' });
      return;
    }
    setSending(true);
    setStatus(null);
    setSentMsg('');
    try {
      const res = await sendPatientReminder(effectiveChat, type, content.trim());
      setSentMsg(res.message);
      setStatus({ ok: true, text: 'Sent' });
    } catch (e) {
      setStatus({
        ok: false,
        text: e instanceof Error ? e.message : 'Failed to send — try again',
      });
    } finally {
      setSending(false);
    }
  };

  const doSend = () => sendFor(rtype, text);

  return (
    <div className="page animate-in">
      <h1 className="page-title">Patient Reminders</h1>
      <p className="page-subtitle">Send a human-worded reminder to a patient's phone</p>
      {loading || !devices ? (
        <LoadingSpinner />
      ) : patients.length === 0 ? (
        <div style={{
          background: COLORS.surface, borderRadius: 12, padding: 16,
          boxShadow: '0 1px 3px rgba(0,0,0,0.06)',
        }}>
          <p style={{ fontSize: '0.8rem', color: COLORS.inkMuted }}>
            No Patient devices found. Set a device's role to Patient in the Devices tab first.
          </p>
        </div>
      ) : (
        <div style={{
          background: COLORS.surface, borderRadius: 12, padding: 16,
          boxShadow: '0 1px 3px rgba(0,0,0,0.06)',
        }}>
          <div style={{ fontWeight: 700, marginBottom: 8, color: COLORS.ink }}>
            Send a Reminder
          </div>
          <select
            value={effectiveChat}
            onChange={(e) => setChatId(e.target.value)}
            style={{
              width: '100%', background: COLORS.bg, border: `1px solid ${COLORS.border}`,
              borderRadius: 8, padding: '6px 8px', font: 'inherit',
              fontSize: '0.8rem', color: COLORS.ink,
            }}
          >
            {patients.map((d, idx) => {
              const displayName = d.name && d.name !== 'Unknown' ? d.name : `Device ${idx + 1}`;
              return (
                <option key={d.chat_id} value={d.chat_id}>
                  {displayName} ({d.chat_id})
                </option>
              );
            })}
          </select>
          <select
            value={rtype}
            onChange={(e) => setRtype(e.target.value as ReminderType)}
            style={{
              width: '100%', background: COLORS.bg, border: `1px solid ${COLORS.border}`,
              borderRadius: 8, padding: '6px 8px', font: 'inherit',
              fontSize: '0.8rem', color: COLORS.ink, marginTop: 8,
            }}
          >
            <option value="meal">🍽 Meal reminder</option>
            <option value="medicine">💊 Medicine reminder</option>
            <option value="other">✨ Other / custom</option>
          </select>
          <textarea
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder={
              rtype === 'other'
                ? 'What should the patient be reminded about?'
                : 'Extra context (optional) — e.g. name of the medicine or meal'
            }
            style={{
              width: '100%', height: 64, border: `1px solid ${COLORS.border}`,
              borderRadius: 8, padding: 8, font: 'inherit', fontSize: '0.8rem',
              background: COLORS.bg, color: COLORS.ink, resize: 'none',
              marginTop: 8, boxSizing: 'border-box',
            }}
          />
          <div style={{ fontSize: '0.75rem', minHeight: '1em', marginTop: 6 }}>
            {status && (
              <span style={{ color: status.ok ? COLORS.score0 : COLORS.score3 }}>
                {status.ok ? '✓ ' : '✗ '}{status.text}
              </span>
            )}
          </div>
          <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: 8 }}>
            <button
              onClick={doSend}
              disabled={sending}
              style={{
                border: 'none', background: COLORS.primary, color: '#fff',
                borderRadius: 8, padding: '7px 14px', fontSize: '0.75rem',
                fontWeight: 700, cursor: sending ? 'default' : 'pointer',
                opacity: sending ? 0.6 : 1,
              }}
            >
              {sending ? 'Wording…' : 'Send Reminder'}
            </button>
          </div>
          {sentMsg && (
            <div style={{
              marginTop: 10, borderTop: `1px solid ${COLORS.border}`, paddingTop: 8,
            }}>
              <div style={{ fontSize: '0.65rem', color: COLORS.inkMuted, marginBottom: 4 }}>
                Sent just now:
              </div>
              <div style={{
                fontSize: '0.8rem', color: COLORS.ink, background: COLORS.bg,
                borderRadius: 8, padding: 8,
              }}>
                {sentMsg}
              </div>
            </div>
          )}
        </div>
      )}

      {!loading && devices && patients.length > 0 && schedule && schedule.schedule.length > 0 && (
        <div style={{
          background: COLORS.surface, borderRadius: 12, padding: 16,
          boxShadow: '0 1px 3px rgba(0,0,0,0.06)', marginTop: 12,
        }}>
          <div style={{ fontWeight: 700, marginBottom: 8, color: COLORS.ink }}>
            Medicine Schedule
          </div>
          {schedule.schedule.map((m) => {
            const times = m.times.length ? ` at ${m.times.join(', ')}` : '';
            return (
              <div key={m.name} style={{
                display: 'flex', justifyContent: 'space-between',
                alignItems: 'center', padding: '4px 0', fontSize: '0.78rem',
              }}>
                <span style={{ color: COLORS.ink }}>
                  {m.name}{m.dosage ? ` — ${m.dosage}` : ''}{times}
                </span>
                <button
                  onClick={() => sendFor('medicine', m.name + (m.dosage ? ' ' + m.dosage : '') + (m.times.length ? ' (scheduled ' + m.times.join(', ') + ')' : ''))}
                  disabled={sending}
                  style={{
                    border: 'none', background: COLORS.border, color: COLORS.ink,
                    borderRadius: 100, padding: '3px 12px', fontSize: '0.65rem',
                    fontWeight: 600, cursor: sending ? 'default' : 'pointer',
                  }}
                >
                  Send reminder
                </button>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
