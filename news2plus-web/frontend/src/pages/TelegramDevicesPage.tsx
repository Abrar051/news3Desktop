import { useState } from 'react';
import { useApi } from '../hooks/useApi';
import { getTelegramDevices, setTelegramDeviceRole } from '../utils/api';
import type { TelegramDevice } from '../types';
import LoadingSpinner from '../components/LoadingSpinner';
import { COLORS } from '../theme';

const DEVICE_ROLES = ['Clinician', 'Relative', 'Patient'];

export default function TelegramDevicesPage() {
  const { data, loading, refetch } = useApi(() => getTelegramDevices());
  const [roleError, setRoleError] = useState<{ chatId: string; text: string } | null>(null);

  const tgUser = window.Telegram?.WebApp?.initDataUnsafe?.user as
    { id?: number } | undefined;
  const myChatId = tgUser?.id != null ? String(tgUser.id) : null;

  const setRole = async (d: TelegramDevice, role: string) => {
    try {
      await setTelegramDeviceRole(d.chat_id, role);
      setRoleError(null);
      refetch();
    } catch (e) {
      setRoleError({
        chatId: d.chat_id,
        text: e instanceof Error ? e.message : 'Failed to save role',
      });
    }
  };

  return (
    <div className="page animate-in">
      <h1 className="page-title">Devices</h1>
      <p className="page-subtitle">Mobiles connected to the Telegram bot</p>
      {loading ? (
        <LoadingSpinner />
      ) : (
        <>
          <button
            onClick={refetch}
            style={{
              border: 'none', background: COLORS.border, color: COLORS.ink,
              borderRadius: 8, padding: '6px 14px', fontSize: '0.75rem',
              fontWeight: 600, cursor: 'pointer', marginBottom: 12,
            }}
          >
            ⟳ Refresh
          </button>
          {(data ?? []).length === 0 ? (
            <p style={{ fontSize: '0.8rem', color: COLORS.inkMuted }}>
              No devices connected yet. Open the bot in Telegram and press
              /start or send any message.
            </p>
          ) : (
            (data ?? []).map((d: TelegramDevice, idx: number) => {
              const isMe = myChatId !== null && d.chat_id === myChatId;
              const displayName = d.name && d.name !== 'Unknown' ? d.name : `Device ${idx + 1}`;
              return (
                <div
                  key={d.chat_id}
                  style={{
                    background: COLORS.surface, borderRadius: 12,
                    padding: 16, marginBottom: 12,
                    boxShadow: '0 1px 3px rgba(0,0,0,0.06)',
                  }}
                >
                  <div style={{
                    display: 'flex', justifyContent: 'space-between',
                    alignItems: 'center', marginBottom: 8,
                  }}>
                    <span style={{ fontWeight: 700, fontSize: '0.9rem', color: COLORS.ink }}>
                      {displayName}
                    </span>
                    {isMe && (
                      <span style={{
                        background: COLORS.primary, color: '#fff',
                        padding: '2px 8px', borderRadius: 100,
                        fontSize: '0.65rem', fontWeight: 700,
                      }}>
                        This device
                      </span>
                    )}
                  </div>
                  <div style={{
                    display: 'flex', justifyContent: 'space-between',
                    fontSize: '0.78rem', padding: '3px 0',
                  }}>
                    <span style={{ color: COLORS.inkMuted }}>Chat ID</span>
                    <strong style={{ color: COLORS.ink, fontSize: '0.7rem' }}>{d.chat_id}</strong>
                  </div>
                  <div style={{ marginTop: 2 }}>
                    <select
                      value={d.role && DEVICE_ROLES.includes(d.role) ? d.role : ''}
                      onChange={(e) => { if (e.target.value) setRole(d, e.target.value); }}
                      style={{
                        background: COLORS.bg, border: `1px solid ${COLORS.border}`,
                        borderRadius: 8, padding: '3px 8px', font: 'inherit',
                        fontSize: '0.7rem', color: COLORS.ink, cursor: 'pointer',
                      }}
                    >
                      {(!d.role || !DEVICE_ROLES.includes(d.role)) && (
                        <option value="" disabled>Set role…</option>
                      )}
                      <option value="Clinician">Clinician</option>
                      <option value="Relative">Relative</option>
                      <option value="Patient">Patient</option>
                    </select>
                    {roleError?.chatId === d.chat_id && (
                      <div style={{ fontSize: '0.65rem', color: COLORS.score3 }}>
                        {roleError.text}
                      </div>
                    )}
                  </div>
                  {d.username && (
                    <div style={{
                      display: 'flex', justifyContent: 'space-between',
                      fontSize: '0.78rem', padding: '3px 0',
                    }}>
                      <span style={{ color: COLORS.inkMuted }}>Username</span>
                      <strong style={{ color: COLORS.ink }}>@{d.username}</strong>
                    </div>
                  )}
                </div>
              );
            })
          )}
        </>
      )}
    </div>
  );
}
