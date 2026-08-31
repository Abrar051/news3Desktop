import { useSocket } from '../hooks/useSocket';
import { useApi } from '../hooks/useApi';
import { getDashboard } from '../utils/api';
import VitalCard from '../components/VitalCard';
import News2Badge from '../components/News2Badge';
import StatusDot from '../components/StatusDot';
import ErrorBanner from '../components/ErrorBanner';
import LoadingSpinner from '../components/LoadingSpinner';
import { COLORS } from '../theme';
import { formatValue } from '../utils/formatting';
import { useState } from 'react';
import type { DashboardSnapshot } from '../types';

export default function DashboardPage() {
  const { connected, snapshot: live, lastUpdate } = useSocket();
  const { data: initial, loading, error } = useApi<DashboardSnapshot>(getDashboard);
  const [showDisclaimer, setShowDisclaimer] = useState(true);

  // Prefer WebSocket data, fall back to REST
  const data = live ?? initial;

  if (loading && !data) return <LoadingSpinner text="Loading dashboard..." />;

  const v = data?.vitals;
  const n = data?.news2;
  const r = data?.risk;
  const ppg = data?.ppg;
  const adh = data?.adherence;

  const subDetails = n?.sub_scores
    ? `RR:${n.sub_scores.rr ?? '-'}  SpO₂:${n.sub_scores.spo2 ?? '-'}  T:${n.sub_scores.temp ?? '-'}  HR:${n.sub_scores.hr ?? '-'}  BP:${n.sub_scores.bp ?? '-'}  A:${n.sub_scores.acvpu ?? '-'}`
    : '';

  return (
    <div className="page animate-in">
      <div className="flex-between" style={{ marginBottom: 4 }}>
        <h1 className="page-title">Dashboard</h1>
        <StatusDot connected={connected} lastUpdate={lastUpdate} />
      </div>

      {error && <ErrorBanner message={error} />}

      {/* Disclaimer */}
      {showDisclaimer && r?.disclaimer && (
        <div style={{
          background: COLORS.score2Bg, color: COLORS.score2,
          padding: '8px 12px', borderRadius: 10, fontSize: '0.7rem',
          display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 8,
          marginBottom: 12,
        }}>
          <span>⚠ {r.disclaimer}</span>
          <button onClick={() => setShowDisclaimer(false)} style={{
            background: 'none', border: 'none', color: COLORS.score2, fontSize: '1rem', cursor: 'pointer',
          }}>✕</button>
        </div>
      )}

      {/* Vital signs grid — 2 columns on mobile */}
      <div className="grid-2" style={{ marginBottom: 12 }}>
        <VitalCard
          label="Heart Rate" value={formatValue(v?.heart_rate)} unit=" BPM"
          score={n?.sub_scores.hr ?? undefined}
          status={n ? `Score ${n.sub_scores.hr}` : undefined}
        />
        <VitalCard
          label="SpO₂" value={formatValue(v?.spo2)} unit="%"
          score={n?.sub_scores.spo2 ?? undefined}
          status={v?.air_or_oxygen === 'oxygen' ? 'Scale 2 (O₂)' : 'Scale 1 (Air)'}
        />
        <VitalCard
          label="Resp. Rate" value={formatValue(v?.respiratory_rate)} unit=" bpm"
          score={n?.sub_scores.rr ?? undefined}
        />
        <VitalCard
          label="Temperature" value={v?.temperature_c != null ? v!.temperature_c!.toFixed(1) : '--'} unit="°C"
          score={n?.sub_scores.temp ?? undefined}
        />
        <VitalCard
          label="Blood Pressure" value={formatValue(v?.systolic_bp)} unit=" mmHg"
          score={n?.sub_scores.bp ?? undefined}
        />
        <VitalCard
          label="ACVPU" value={v?.acvpu_label ?? v?.acvpu_code ?? '--'}
          score={n?.sub_scores.acvpu ?? undefined}
        />
      </div>

      {/* NEWS2 Badge */}
      <News2Badge
        total={n?.total ?? null}
        risk={n?.clinical_risk ?? null}
        details={subDetails}
      />

      {/* Risk Score (compact) */}
      {r && r.score != null && (
        <div className="card" style={{ textAlign: 'center' }}>
          <div className="card-header">Deterioration Risk</div>
          <div style={{
            display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 8,
          }}>
            <span style={{ fontSize: '2rem', fontWeight: 800, color: COLORS.ink }}>
              {r.score}
            </span>
            <span className="badge" style={{
              background: r.risk_band === 'high' ? COLORS.riskHighBg :
                r.risk_band === 'elevated' ? COLORS.score2Bg :
                  r.risk_band === 'moderate' ? COLORS.riskMediumBg : COLORS.riskLowBg,
              color: r.risk_band === 'high' ? COLORS.riskHigh :
                r.risk_band === 'elevated' ? COLORS.score2 :
                  r.risk_band === 'moderate' ? COLORS.riskMedium : COLORS.riskLow,
              fontSize: '0.8rem', padding: '4px 12px',
            }}>
              {r.risk_band?.toUpperCase()}
            </span>
          </div>
          {r.driver_summary && (
            <p style={{ fontSize: '0.7rem', color: COLORS.inkMuted, marginTop: 8 }}>
              {r.driver_summary}
            </p>
          )}
        </div>
      )}

      {/* PPG summary */}
      {ppg && ppg.hr_ppg_mean != null && (
        <div className="card">
          <div className="card-header">PPG Metrics ({ppg.source ?? 'unknown'})</div>
          <div className="grid-3">
            <div style={{ textAlign: 'center' }}>
              <div style={{ fontSize: '1.1rem', fontWeight: 700 }}>{formatValue(ppg.hr_ppg_mean)}</div>
              <div className="text-xs text-muted">HR (PPG)</div>
            </div>
            <div style={{ textAlign: 'center' }}>
              <div style={{ fontSize: '1.1rem', fontWeight: 700 }}>{formatValue(ppg.rmssd_mean, ' ms')}</div>
              <div className="text-xs text-muted">RMSSD</div>
            </div>
            <div style={{ textAlign: 'center' }}>
              <div style={{ fontSize: '1.1rem', fontWeight: 700 }}>{formatValue(ppg.pi_mean, '%')}</div>
              <div className="text-xs text-muted">Perf. Index</div>
            </div>
          </div>
        </div>
      )}

      {/* Adherence */}
      {adh && adh.total > 0 && (
        <div className="card">
          <div className="card-header">Today's Adherence</div>
          <div className="flex" style={{ gap: 12, alignItems: 'center' }}>
            <div style={{
              width: 48, height: 48, borderRadius: '50%',
              background: `conic-gradient(${COLORS.score0} ${Math.round(adh.taken / adh.total * 100)}%, ${COLORS.border} 0)`,
              display: 'flex', alignItems: 'center', justifyContent: 'center',
              fontSize: '0.75rem', fontWeight: 700,
            }}>
              {Math.round(adh.taken / adh.total * 100)}%
            </div>
            <div style={{ fontSize: '0.75rem' }}>
              Taken: {adh.taken} · Late: {adh.late} · Missed: {adh.missed} · Pending: {adh.pending}
            </div>
          </div>
        </div>
      )}

      <p className="text-xs text-muted text-center" style={{ marginTop: 16 }}>
        NEWS2+ Patient Monitoring · {connected ? 'Live data' : 'REST fallback'}
      </p>
    </div>
  );
}
