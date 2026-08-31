/* Design tokens — mirrored from app/ui/theme.py */

export const COLORS = {
  bg: '#F5F7F8',
  surface: '#FFFFFF',
  border: '#DDE3E8',
  ink: '#0B1F33',
  inkMuted: '#5B6B7A',
  primary: '#005EB8',
  primaryDark: '#003D78',
  primaryTint: '#E7F1FB',
  score0: '#1E7A42',
  score0Bg: '#E8F6ED',
  score1: '#7A5D00',
  score1Bg: '#FFF3CD',
  score2: '#B05A00',
  score2Bg: '#FFE5CC',
  score3: '#B01E1E',
  score3Bg: '#FCEAEA',
  fieldBg: '#FBFCFD',
  riskLow: '#1E7A42',
  riskLowBg: '#E8F6ED',
  riskMedium: '#B05A00',
  riskMediumBg: '#FFF3CD',
  riskHigh: '#B01E1E',
  riskHighBg: '#FCEAEA',
} as const;

export const FONT = {
  display: '"Segoe UI", system-ui, sans-serif',
  body: '"Segoe UI", system-ui, sans-serif',
  mono: '"Consolas", "SF Mono", monospace',
} as const;

export function scoreColors(score: number) {
  if (score === 1) return { ink: COLORS.score1, bg: COLORS.score1Bg };
  if (score === 2) return { ink: COLORS.score2, bg: COLORS.score2Bg };
  if (score === 3) return { ink: COLORS.score3, bg: COLORS.score3Bg };
  return { ink: COLORS.score0, bg: COLORS.score0Bg };
}

export function riskColors(band: string) {
  switch (band) {
    case 'high': return { ink: COLORS.riskHigh, bg: COLORS.riskHighBg };
    case 'elevated': return { ink: COLORS.score2, bg: COLORS.score2Bg };
    case 'moderate': return { ink: COLORS.riskMedium, bg: COLORS.riskMediumBg };
    default: return { ink: COLORS.riskLow, bg: COLORS.riskLowBg };
  }
}
