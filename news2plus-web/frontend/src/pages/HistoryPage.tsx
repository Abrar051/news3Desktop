import { useApi } from '../hooks/useApi';
import { getReadings } from '../utils/api';
import DataTable from '../components/DataTable';
import LoadingSpinner from '../components/LoadingSpinner';
import { formatTime } from '../utils/formatting';
import { useState } from 'react';
import type { Reading } from '../types';

const PAGE_SIZE = 20;

export default function HistoryPage() {
  const [offset, setOffset] = useState(0);
  const { data: rows, loading } = useApi<Reading[]>(
    () => getReadings({ limit: PAGE_SIZE, offset }),
    [offset],
  );

  const readings = (rows ?? []) as unknown as Record<string, unknown>[];

  return (
    <div className="page animate-in">
      <h1 className="page-title">Reading History</h1>
      <p className="page-subtitle">Paginated readings from the database</p>

      {loading ? <LoadingSpinner /> : (
        <>
          <DataTable
            columns={[
              { key: 'timestamp', header: 'Time', width: '80px', render: (v) => formatTime(v as string) },
              { key: 'heart_rate', header: 'HR' },
              { key: 'spo2', header: 'SpO₂' },
              { key: 'respiratory_rate', header: 'RR' },
              { key: 'temperature_c', header: 'Temp', render: (v) => v != null ? `${(v as number).toFixed(1)}°C` : '--' },
              { key: 'systolic_bp', header: 'BP' },
              { key: 'news2_total', header: 'NEWS2' },
              { key: 'clinical_risk', header: 'Risk' },
            ]}
            rows={readings}
            pageSize={15}
          />

          {/* Pagination */}
          <div className="flex-between mt-3">
            <button className="btn btn-secondary btn-sm" onClick={() => setOffset((o) => Math.max(0, o - PAGE_SIZE))} disabled={offset === 0}>
              ← Previous
            </button>
            <span className="text-xs text-muted">Offset: {offset}</span>
            <button className="btn btn-secondary btn-sm" onClick={() => setOffset((o) => o + PAGE_SIZE)} disabled={readings.length < PAGE_SIZE}>
              Next →
            </button>
          </div>
        </>
      )}
    </div>
  );
}
