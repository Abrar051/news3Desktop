import { COLORS, scoreColors, riskColors } from '../theme';

export function formatValue(val: number | null | undefined, unit = ''): string {
  if (val === null || val === undefined) return '--';
  if (Number.isInteger(val)) return `${val}${unit}`;
  return `${val.toFixed(1)}${unit}`;
}

export function formatTime(iso: string | null | undefined): string {
  if (!iso) return '--';
  // Extract HH:MM from ISO timestamp
  const match = iso.match(/T(\d{2}):(\d{2})/);
  return match ? `${match[1]}:${match[2]}` : iso.slice(0, 16);
}

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return '--';
  return iso.slice(0, 10);
}

export function formatConfidence(val: number | null | undefined): string {
  if (val === null || val === undefined) return '--';
  return `${Math.round(val * 100)}%`;
}

export function trendArrow(trend: string | null | undefined): string {
  switch (trend) {
    case 'rising': return '▲';
    case 'falling': return '▼';
    default: return '—';
  }
}

export function riskEmoji(band: string | null | undefined): string {
  switch (band) {
    case 'low': return 'Low';
    case 'moderate': return 'Moderate';
    case 'elevated': return 'Elevated';
    case 'high': return 'High';
    default: return '--';
  }
}

export function adherencePct(taken: number, total: number): number {
  if (total === 0) return 0;
  return Math.round((taken / total) * 100);
}

export function adherenceEmoji(pct: number): string {
  if (pct >= 80) return 'Good';
  if (pct >= 50) return 'Fair';
  return 'Low';
}

export { COLORS, scoreColors, riskColors };
