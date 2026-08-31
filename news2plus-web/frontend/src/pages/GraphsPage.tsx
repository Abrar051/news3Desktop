import { useState } from 'react';
import { useApi } from '../hooks/useApi';
import { getGraphData } from '../utils/api';
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Legend } from 'recharts';
import StatusDot from '../components/StatusDot';
import LoadingSpinner from '../components/LoadingSpinner';
import { COLORS } from '../theme';
import { useSocket } from '../hooks/useSocket';
import type { GraphSeries } from '../types';

const CHART_COLORS = ['#005EB8', '#B01E1E', '#1E7A42', '#B05A00', '#7A5D00', '#5B6B7A'];

const PRESETS: { label: string; minutes: number; fields: string }[] = [
  { label: '1h', minutes: 60, fields: 'heart_rate,spo2,respiratory_rate,temperature_c,systolic_bp,news2_total' },
  { label: '6h', minutes: 360, fields: 'heart_rate,spo2,respiratory_rate,temperature_c,systolic_bp,news2_total' },
  { label: '24h', minutes: 1440, fields: 'heart_rate,spo2,respiratory_rate,temperature_c,systolic_bp,news2_total' },
];

export default function GraphsPage() {
  const { connected, lastUpdate } = useSocket();
  const [presetIdx, setPresetIdx] = useState(0);
  const preset = PRESETS[presetIdx];
  const { data, loading } = useApi<GraphSeries>(() => getGraphData(preset.minutes, preset.fields), [presetIdx]);

  // Transform data for Recharts
  const chartData = data?.timestamps?.map((ts, i) => {
    const point: Record<string, unknown> = { time: ts?.slice(11, 16) ?? i };
    if (data.series) {
      for (const [key, vals] of Object.entries(data.series)) {
        point[key] = vals[i];
      }
    }
    return point;
  }) ?? [];

  const fields = data?.series ? Object.keys(data.series) : [];
  const fieldLabels: Record<string, string> = {
    heart_rate: 'HR (BPM)', spo2: 'SpO₂ (%)', respiratory_rate: 'RR (bpm)',
    temperature_c: 'Temp (°C)', systolic_bp: 'BP (mmHg)', news2_total: 'NEWS2',
  };

  return (
    <div className="page animate-in">
      <div className="flex-between">
        <h1 className="page-title">Vital Sign Trends</h1>
        <StatusDot connected={connected} lastUpdate={lastUpdate} />
      </div>
      <p className="page-subtitle">{data?.count ?? 0} data points · last {preset.label}</p>

      {/* Time preset buttons */}
      <div className="flex gap-2 mb-3">
        {PRESETS.map((p, i) => (
          <button key={p.label} className={`btn btn-sm ${i === presetIdx ? 'btn-primary' : 'btn-secondary'}`}
            onClick={() => setPresetIdx(i)}>
            {p.label}
          </button>
        ))}
      </div>

      {loading ? <LoadingSpinner /> : (
        <div className="card" style={{ padding: 8 }}>
          <ResponsiveContainer width="100%" height={320}>
            <LineChart data={chartData}>
              <CartesianGrid strokeDasharray="3 3" stroke={COLORS.border} />
              <XAxis dataKey="time" tick={{ fontSize: 10, fill: COLORS.inkMuted }} interval="preserveStartEnd" />
              <YAxis tick={{ fontSize: 10, fill: COLORS.inkMuted }} width={40} />
              <Tooltip
                contentStyle={{ fontSize: 12, borderRadius: 8, border: `1px solid ${COLORS.border}` }}
                labelStyle={{ fontWeight: 700 }}
              />
              <Legend wrapperStyle={{ fontSize: 11 }} />
              {fields.map((f, i) => (
                <Line key={f} type="monotone" dataKey={f} name={fieldLabels[f] ?? f}
                  stroke={CHART_COLORS[i % CHART_COLORS.length]} dot={false}
                  strokeWidth={1.5} animationDuration={300} />
              ))}
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  );
}
