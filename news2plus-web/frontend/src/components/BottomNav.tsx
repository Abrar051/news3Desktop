import { NavLink, useLocation } from 'react-router-dom';
import { COLORS } from '../theme';
import { useState } from 'react';

const PRIMARY_TABS = [
  { path: '/', label: 'Home' },
  { path: '/graphs', label: 'Graphs' },
  { path: '/early-warning', label: 'Risk' },
  { path: '/history', label: 'History' },
  { path: '/ai', label: 'AI' },
];

const MORE_TABS = [
  { path: '/cardiovascular', label: 'Cardio' },
  { path: '/risk-profile', label: 'Profile' },
  { path: '/food', label: 'Food' },
  { path: '/medicine', label: 'Meds' },
  { path: '/schedule', label: 'Schedule' },
  { path: '/acvpu', label: 'ACVPU' },
  { path: '/trend-analysis', label: 'Trends' },
  { path: '/profile-history', label: 'History' },
  { path: '/devices', label: 'Devices' },
  { path: '/routing', label: 'Routing' },
  { path: '/reminders', label: 'Reminders' },
];

export default function BottomNav() {
  const location = useLocation();
  const [showMore, setShowMore] = useState(false);

  const isActive = (path: string) => {
    if (path === '/') return location.pathname === '/';
    return location.pathname.startsWith(path);
  };

  const activeStyle = (path: string): React.CSSProperties => ({
    background: isActive(path) ? COLORS.primaryTint : 'transparent',
    borderRadius: 10,
  });

  return (
    <>
      {/* More menu overlay */}
      {showMore && (
        <>
          <div
            onClick={() => setShowMore(false)}
            style={{
              position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.3)',
              zIndex: 90,
            }}
          />
          <div style={{
            position: 'fixed', bottom: 72, left: 16, right: 16,
            background: COLORS.surface, borderRadius: 16,
            boxShadow: '0 4px 24px rgba(0,0,0,0.15)',
            zIndex: 100, padding: 12,
            display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: 8,
            maxWidth: 400, margin: '0 auto',
          }}>
            {MORE_TABS.map((tab) => (
              <NavLink
                key={tab.path}
                to={tab.path}
                onClick={() => setShowMore(false)}
                style={{
                  display: 'flex', flexDirection: 'column', alignItems: 'center',
                  justifyContent: 'center',
                  padding: '10px 4px', borderRadius: 12, textDecoration: 'none',
                  background: isActive(tab.path) ? COLORS.primaryTint : 'transparent',
                }}
              >
                <span style={{
                  fontSize: '0.75rem', fontWeight: 600,
                  color: isActive(tab.path) ? COLORS.primary : COLORS.inkMuted,
                }}>
                  {tab.label}
                </span>
              </NavLink>
            ))}
          </div>
        </>
      )}

      {/* Bottom bar */}
      <nav style={{
        position: 'fixed', bottom: 0, left: 0, right: 0,
        background: COLORS.surface,
        borderTop: `1px solid ${COLORS.border}`,
        display: 'flex', justifyContent: 'space-around',
        paddingBottom: 'env(safe-area-inset-bottom, 0px)',
        zIndex: 80,
        height: 64,
      }}>
        {PRIMARY_TABS.map((tab) => (
          <NavLink
            key={tab.path}
            to={tab.path}
            style={{
              display: 'flex', flexDirection: 'column', alignItems: 'center',
              justifyContent: 'center', flex: 1, textDecoration: 'none',
              minWidth: 0, padding: '2px 6px',
              margin: '6px 2px',
              borderRadius: 10,
              background: isActive(tab.path) ? COLORS.primaryTint : 'transparent',
              transition: 'background 0.15s',
            }}
          >
            <span style={{
              fontSize: '0.72rem', fontWeight: isActive(tab.path) ? 700 : 500,
              color: isActive(tab.path) ? COLORS.primary : COLORS.inkMuted,
            }}>
              {tab.label}
            </span>
          </NavLink>
        ))}
        {/* More button */}
        <button
          onClick={() => setShowMore(!showMore)}
          style={{
            display: 'flex', flexDirection: 'column', alignItems: 'center',
            justifyContent: 'center', flex: 1, border: 'none',
            background: showMore ? COLORS.primaryTint : 'transparent',
            cursor: 'pointer', borderRadius: 10,
            padding: '2px 6px', margin: '6px 2px',
          }}
        >
          <span style={{
            fontSize: '0.72rem', fontWeight: 500,
            color: showMore ? COLORS.primary : COLORS.inkMuted,
          }}>
            More
          </span>
        </button>
      </nav>
    </>
  );
}
