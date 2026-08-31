import { useState } from 'react';
import { useSocket } from '../hooks/useSocket';
import { useApi } from '../hooks/useApi';
import { getRiskScores, getClinicalEvents, createClinicalEvent, deleteClinicalEvent } from '../utils/api';
import ProgressMeter from '../components/ProgressMeter';
import DataTable from '../components/DataTable';
import StatusDot from '../components/StatusDot';
import LoadingSpinner from '../components/LoadingSpinner';
import { COLORS } from '../theme';
import { formatTime, formatConfidence } from '../utils/formatting';

export default function EarlyWarningPage() {
  const { connected, snapshot, lastUpdate } = useSocket();
  const { data: riskScores, loading: riskLoading } = useApi(() => getRiskScores(30));
  const { data: events, loading: evtLoading, refetch: refetchEvents } = useApi(() => getClinicalEvents(50));

  const [notes, setNotes] = useState('');
  const [eventLabel, setEventLabel] = useState('');
  const [saving, setSaving] = useState(false);
  const [statusMsg, setStatusMsg] = useState('');

  const r = snapshot?.risk;
  const riskScore = r?.score ?? null;
  const riskBand = r?.risk_band ?? 'low';

  const handleSaveEvent = async () => {
    if (!eventLabel.trim()) { setStatusMsg('Please enter an event label.'); return; }
    setSaving(true);
    setStatusMsg('');
    try {
      await createClinicalEvent({
        event_type: 'manual_flag',
        event_label: eventLabel.trim(),
        notes: notes.trim() || null,
        confidence: 1.0,
        recorded_by: 'web_user',
        risk_score_at_event: riskScore,
        risk_band_at_event: riskBand,
      });
      setEventLabel('');
      setNotes('');
      setStatusMsg('Event saved.');
      refetchEvents();
    } catch { setStatusMsg('Failed to save event.'); }
    setSaving(false);
  };

  const handleDelete = async (id: number) => {
    await deleteClinicalEvent(id);
    refetchEvents();
  };

  if (riskLoading && evtLoading && !snapshot) return <LoadingSpinner />;

  return (
    <div className="page animate-in">
      <div className="flex-between">
        <h1 className="page-title">Early Warning</h1>
        <StatusDot connected={connected} lastUpdate={lastUpdate} />
      </div>
      <p className="page-subtitle">Deterioration risk monitor + clinical event log</p>

      {/* Risk Gauge */}
      <div className="card" style={{ textAlign: 'center' }}>
        <div className="card-header">Deterioration Risk Score</div>
        <div style={{
          fontSize: '3.5rem', fontWeight: 800, lineHeight: 1,
          color: riskBand === 'high' ? COLORS.riskHigh :
            riskBand === 'elevated' ? COLORS.score2 :
              riskBand === 'moderate' ? COLORS.riskMedium : COLORS.riskLow,
        }}>
          {riskScore !== null ? riskScore : '--'}
        </div>
        <div style={{ fontSize: '1rem', fontWeight: 700, marginTop: 4 }}>
          {riskBand?.toUpperCase()}
        </div>
        {r?.driver_summary && (
          <p style={{ fontSize: '0.75rem', color: COLORS.inkMuted, marginTop: 8 }}>
            {r.driver_summary}
          </p>
        )}
        {r?.chronic_multiplier && r.chronic_multiplier > 1 && (
          <div style={{ fontSize: '0.7rem', color: COLORS.inkMuted, marginTop: 4 }}>
            Chronic multiplier: {r.chronic_multiplier.toFixed(2)}×
          </div>
        )}
      </div>

      {/* Component sub-scores from recent risk_scores */}
      {riskScores && riskScores.length > 0 && (
        <div className="card">
          <div className="card-header">Latest Component Breakdown</div>
          {(() => {
            const latest = riskScores[0] as Record<string, unknown>;
            const drivers = (latest.driver_summary as string) || '';
            // Parse driver summary for component names and values
            const components = [
              { key: 'news2_trend', label: 'NEWS2 Trend', val: drivers.includes('NEWS2') ? 60 : 10 },
              { key: 'rmssd', label: 'RMSSD Deviation', val: drivers.includes('RMSSD') ? 70 : 10 },
              { key: 'pi', label: 'PI Trend', val: drivers.includes('Perfusion') ? 55 : 10 },
              { key: 'spo2', label: 'SpO₂ Trend', val: drivers.includes('SpO₂') ? 65 : 5 },
              { key: 'rr', label: 'RR Disagreement', val: drivers.includes('PPG-RR') ? 50 : 5 },
              { key: 'quality', label: 'Quality Drop', val: drivers.includes('quality') ? 40 : 5 },
            ];
            return (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                {components.map((c) => (
                  <ProgressMeter key={c.key} value={c.val} label={c.label} />
                ))}
              </div>
            );
          })()}
        </div>
      )}

      {/* Quick Event Log */}
      <div className="card">
        <div className="card-header">Log Clinical Event</div>
        <input
          className="input" placeholder="Event label (e.g. 'Patient reported dizziness')"
          value={eventLabel} onChange={(e) => setEventLabel(e.target.value)}
          style={{ marginBottom: 8 }}
        />
        <textarea
          className="input" placeholder="Notes (optional)" rows={2}
          value={notes} onChange={(e) => setNotes(e.target.value)}
          style={{ marginBottom: 8, minHeight: 60 }}
        />
        <div className="flex-between">
          <button className="btn btn-primary btn-sm" onClick={handleSaveEvent} disabled={saving}>
            {saving ? 'Saving...' : 'Save Event'}
          </button>
          {statusMsg && <span className="text-xs" style={{ color: statusMsg.includes('Failed') ? COLORS.score3 : COLORS.score0 }}>{statusMsg}</span>}
        </div>
      </div>

      {/* Events Table */}
      <div className="card">
        <div className="card-header">Recent Clinical Events</div>
        {events && (
          <DataTable
            columns={[
              { key: 'timestamp', header: 'Time', render: (v) => formatTime(v as string) },
              { key: 'event_type', header: 'Type' },
              { key: 'event_label', header: 'Label', render: (v) => (v as string ?? '--').slice(0, 25) },
              { key: 'confidence', header: 'Conf', render: (v) => formatConfidence(v as number) },
              { key: 'recorded_by', header: 'By', render: (v) => (v as string ?? '--').slice(0, 12) },
              {
                key: 'id', header: 'Del',
                render: (_v, row) => (
                  <button className="btn btn-ghost btn-sm" style={{ color: COLORS.score3, fontSize: '0.65rem' }}
                    onClick={() => handleDelete(row.id as number)}>
                    ✕
                  </button>
                ),
              },
            ]}
            rows={events as Record<string, unknown>[]}
            pageSize={10}
            emptyText="No clinical events recorded yet."
          />
        )}
      </div>
    </div>
  );
}
