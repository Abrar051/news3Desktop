import { useState } from 'react';
import { useApi } from '../hooks/useApi';
import { getFoodLog, createFoodLog } from '../utils/api';
import DataTable from '../components/DataTable';
import LoadingSpinner from '../components/LoadingSpinner';
import { formatTime } from '../utils/formatting';
import { COLORS } from '../theme';

const MEAL_TYPES = ['Breakfast', 'Lunch', 'Dinner', 'Snack'];

export default function FoodTrackingPage() {
  const { data, loading, refetch } = useApi(() => getFoodLog({}));
  const [mealType, setMealType] = useState('Snack');
  const [desc, setDesc] = useState('');
  const [calories, setCalories] = useState('');
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState('');

  const handleAdd = async () => {
    if (!desc.trim()) { setMsg('Enter a food description.'); return; }
    setSaving(true);
    try {
      const now = new Date();
      const time = now.toTimeString().slice(0, 5);
      await createFoodLog({
        meal_date: now.toISOString().slice(0, 10),
        meal_type: mealType,
        food_description: desc.trim(),
        scheduled_time: time,
        actual_time: time,
        calories: calories ? parseInt(calories) : null,
      });
      setDesc(''); setCalories(''); setMsg('Meal added.');
      refetch();
    } catch { setMsg('Failed.'); }
    setSaving(false);
  };

  return (
    <div className="page animate-in">
      <h1 className="page-title">Food Tracking</h1>
      <p className="page-subtitle">Log meals and view nutrition history</p>

      {/* Quick Add */}
      <div className="card">
        <div className="card-header">Quick Add Meal</div>
        <div className="flex gap-2 mb-2">
          {MEAL_TYPES.map((t) => (
            <button key={t} className={`btn btn-sm ${t === mealType ? 'btn-primary' : 'btn-secondary'}`}
              onClick={() => setMealType(t)}>{t}</button>
          ))}
        </div>
        <input className="input" placeholder="What did the patient eat?" value={desc}
          onChange={(e) => setDesc(e.target.value)} style={{ marginBottom: 8 }} />
        <div className="flex gap-2" style={{ marginBottom: 8 }}>
          <input className="input" type="number" placeholder="Calories (optional)" value={calories}
            onChange={(e) => setCalories(e.target.value)} style={{ maxWidth: 160 }} />
          <button className="btn btn-primary btn-sm" onClick={handleAdd} disabled={saving}>Add</button>
        </div>
        {msg && <span className="text-xs" style={{ color: msg.includes('Failed') ? COLORS.score3 : COLORS.score0 }}>{msg}</span>}
      </div>

      {loading ? <LoadingSpinner /> : (
        <div className="card">
          <div className="card-header">Recent Meals</div>
          <DataTable
            columns={[
              { key: 'meal_date', header: 'Date' },
              { key: 'meal_type', header: 'Type' },
              { key: 'food_description', header: 'Food', render: (v) => (v as string ?? '--').slice(0, 40) },
              { key: 'actual_time', header: 'Time', render: (v) => v ?? '--' },
              { key: 'calories', header: 'kcal', render: (v) => v ?? '--' },
            ]}
            rows={(data ?? []) as Record<string, unknown>[]}
            pageSize={10}
          />
        </div>
      )}
    </div>
  );
}
