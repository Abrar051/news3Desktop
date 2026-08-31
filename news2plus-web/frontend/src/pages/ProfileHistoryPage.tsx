import { useApi } from '../hooks/useApi';
import { getPatientProfiles } from '../utils/api';
import DataTable from '../components/DataTable';
import LoadingSpinner from '../components/LoadingSpinner';
import { formatDate } from '../utils/formatting';

export default function ProfileHistoryPage() {
  const { data, loading } = useApi(() => getPatientProfiles(30));

  return (
    <div className="page animate-in">
      <h1 className="page-title">Profile History</h1>
      <p className="page-subtitle">All saved patient profiles (audit trail)</p>
      {loading ? <LoadingSpinner /> : (
        <DataTable
          columns={[
            { key: 'timestamp', header: 'Date', render: (v) => formatDate(v as string) },
            { key: 'age', header: 'Age' },
            { key: 'sex', header: 'Sex' },
            { key: 'bmi', header: 'BMI', render: (v) => v != null ? (v as number).toFixed(1) : '--' },
            { key: 'smoking_status', header: 'Smoking' },
            { key: 'total_cholesterol', header: 'Total Chol', render: (v) => v != null ? (v as number).toFixed(1) : '--' },
            { key: 'hba1c', header: 'HbA1c', render: (v) => v != null ? `${(v as number).toFixed(1)}%` : '--' },
          ]}
          rows={(data ?? []) as Record<string, unknown>[]}
          pageSize={15}
          emptyText="No saved profiles yet."
        />
      )}
    </div>
  );
}
