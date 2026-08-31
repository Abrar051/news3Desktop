import { useApi } from '../hooks/useApi';
import { getReadings } from '../utils/api';
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from 'recharts';
import LoadingSpinner from '../components/LoadingSpinner';
import { COLORS } from '../theme';
import { useState } from 'react';
import type { Reading } from '../types';

const FIELDS: { key: string; label: string; color: string }[] = [
  { key: 'heart_rate', label: 'HR (BPM)', color: '#005EB8' },
  { key: 'spo2', label: 'SpO₂ (%)', color: '#B01E1E' },
  { key: 'respiratory_rate', label: 'RR (bpm)', color: '#1E7A42' },
  { key: 'temperature_c', label: 'Temp (°C)', color: '#B05A00' },
  { key: 'systolic_bp', label: 'BP (mmHg)', color: '#7A5D00' },
  { key: 'news2_total', label: 'NEWS2', color: '#5B6B7A' },
];

export default function TrendAnalysisPage() {
  const [field, setField] = useState(FIELDS[0]);
  const { data, loading } = useApi<Reading[]>(() => getReadings({ limit: 500 }));

  const chartData = (data ?? []).map((r) => ({
    time: (r.timestamp ?? '').slice(11, 16),
    value: r[field.key as keyof Reading] as number | null,
  })).reverse();

  // Simple linear trend
  const vals = chartData.filter((d) => d.value != null).map((d) => d.value as number);
  const trend = vals.length >= 2
    ? (vals[vals.length - 1] - vals[0]) / vals.length * 100 / (vals[0] || 1)
    : 0;

  return (
    <div className="page animate-in">
      <h1 className="page-title">Trend Analysis</h1>
      <p className="page-subtitle">Historical data with trend direction</p>

      <div className="flex gap-2 mb-3" style={{ flexWrap: 'wrap' }}>
        {FIELDS.map((f) => (
          <button key={f.key} className={`btn btn-sm ${f.key === field.key ? 'btn-primary' : 'btn-secondary'}`}
            onClick={() => setField(f)}>{f.label}</button>
        ))}
      </div>

      {loading ? <LoadingSpinner /> : (
        <div className="card" style={{ padding: 8 }}>
          <div style={{ fontSize: '0.8rem', color: COLORS.inkMuted, marginBottom: 8, textAlign: 'center' }}>
            {field.label} · {vals.length} readings · Trend: {' '}
            <span style={{ color: trend > 2 ? COLORS.score3 : trend < -2 ? COLORS.score0 : COLORS.ink }}>
              {trend > 2 ? '↑ Rising' : trend < -2 ? '↓ Falling' : '→ Stable'}
            </span>
          </div>
          <ResponsiveContainer width="100%" height={300}>
            <LineChart data={chartData}>
              <CartesianGrid strokeDasharray="3 3" stroke={COLORS.border} />
              <XAxis dataKey="time" tick={{ fontSize: 10, fill: COLORS.inkMuted }} interval="preserveStartEnd" />
              <YAxis tick={{ fontSize: 10, fill: COLORS.inkMuted }} width={45} />
              <Tooltip contentStyle={{ fontSize: 12, borderRadius: 8 }} />
              <Line type="monotone" dataKey="value" name={field.label} stroke={field.color}
                dot={false} strokeWidth={2} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  );
}
