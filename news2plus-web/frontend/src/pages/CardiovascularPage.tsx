import { useSocket } from '../hooks/useSocket';
import { useApi } from '../hooks/useApi';
import { getPPGFeatures } from '../utils/api';
import StatusDot from '../components/StatusDot';
import DataTable from '../components/DataTable';
import LoadingSpinner from '../components/LoadingSpinner';
import { COLORS } from '../theme';
import { formatValue, trendArrow, formatTime } from '../utils/formatting';

export default function CardiovascularPage() {
  const { connected, snapshot, lastUpdate } = useSocket();
  const { data: ppgRows, loading } = useApi(() => getPPGFeatures(20));

  const ppg = snapshot?.ppg;

  const metrics = [
    { label: 'HR (PPG)', value: formatValue(ppg?.hr_ppg_mean, ' BPM') },
    { label: 'SDNN', value: formatValue(ppg?.sdnn_mean, ' ms'), hint: '≥50 good, <30 low' },
    { label: 'RMSSD', value: formatValue(ppg?.rmssd_mean, ' ms'), hint: '≥25 good, <15 low' },
    { label: 'pNN50', value: formatValue(ppg?.pnn50_mean, '%') },
    { label: 'Perfusion Index', value: formatValue(ppg?.pi_mean, '%'), hint: `${trendArrow(ppg?.pi_trend)} ${ppg?.pi_trend ?? '--'}` },
    { label: 'Signal Quality', value: formatValue(ppg?.quality_mean, '/100') },
    { label: 'PPG Resp Rate', value: formatValue(ppg?.ppg_rr_mean, ' bpm') },
    { label: 'Motion Artifact', value: ppg?.motion_artifact_pct != null ? `${(ppg.motion_artifact_pct * 100).toFixed(0)}%` : '--' },
  ];

  return (
    <div className="page animate-in">
      <div className="flex-between">
        <h1 className="page-title">Cardiovascular</h1>
        <StatusDot connected={connected} lastUpdate={lastUpdate} />
      </div>
      <p className="page-subtitle">PPG-derived metrics · source: {ppg?.source ?? 'unknown'}</p>

      {/* Metrics grid */}
      <div className="grid-2" style={{ marginBottom: 12 }}>
        {metrics.map((m) => (
          <div key={m.label} className="card" style={{ textAlign: 'center' }}>
            <div className="card-header">{m.label}</div>
            <div style={{ fontSize: '1.25rem', fontWeight: 700 }}>{m.value}</div>
            {m.hint && <div className="text-xs text-muted mt-2">{m.hint}</div>}
          </div>
        ))}
      </div>

      {/* Persisted PPG features table */}
      <div className="card">
        <div className="card-header">PPG Features History</div>
        {loading ? <LoadingSpinner /> : (
          <DataTable
            columns={[
              { key: 'timestamp', header: 'Time', render: (v) => formatTime(v as string) },
              { key: 'source', header: 'Src' },
              { key: 'hr_ppg_mean', header: 'HR', render: (v) => formatValue(v as number) },
              { key: 'rmssd_mean', header: 'RMSSD', render: (v) => formatValue(v as number) },
              { key: 'pi_mean', header: 'PI', render: (v) => v != null ? (v as number).toFixed(2) : '--' },
              { key: 'quality_mean', header: 'Qual', render: (v) => formatValue(v as number) },
              { key: 'ppg_rr_mean', header: 'PPG-RR', render: (v) => formatValue(v as number) },
            ]}
            rows={(ppgRows ?? []) as Record<string, unknown>[]}
            pageSize={10}
          />
        )}
      </div>
    </div>
  );
}
