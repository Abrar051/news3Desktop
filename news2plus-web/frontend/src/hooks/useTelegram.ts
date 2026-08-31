/** Telegram Mini App integration hook. */

import { useEffect, useState } from 'react';

interface TelegramTheme {
  bg_color: string;
  text_color: string;
  hint_color: string;
  button_color: string;
  button_text_color: string;
  secondary_bg_color: string;
  link_color: string;
}

interface TelegramWebApp {
  ready: () => void;
  expand: () => void;
  close: () => void;
  colorScheme: 'light' | 'dark';
  themeParams: TelegramTheme;
  viewportHeight: number;
  viewportStableHeight: number;
  BackButton: {
    show: () => void;
    hide: () => void;
    onClick: (fn: () => void) => void;
    offClick: (fn: () => void) => void;
  };
  HapticFeedback: {
    impactOccurred: (style: 'light' | 'medium' | 'heavy') => void;
    notificationOccurred: (type: 'error' | 'success' | 'warning') => void;
  };
  onEvent: (event: string, fn: () => void) => void;
  offEvent: (event: string, fn: () => void) => void;
  setHeaderColor: (color: string) => void;
  setBackgroundColor: (color: string) => void;
  isExpanded: boolean;
  initData: string;
  initDataUnsafe: Record<string, unknown>;
  platform: string;
}

declare global {
  interface Window {
    Telegram?: {
      WebApp: TelegramWebApp;
    };
  }
}

export function useTelegram() {
  const [isTG, setIsTG] = useState(false);
  const [colorScheme, setColorScheme] = useState<'light' | 'dark'>('light');
  const [themeParams, setThemeParams] = useState<TelegramTheme | null>(null);

  useEffect(() => {
    if (!window.Telegram?.WebApp) return;

    const tg = window.Telegram.WebApp;
    setIsTG(true);
    tg.ready();
    tg.expand();

    setColorScheme(tg.colorScheme);
    setThemeParams(tg.themeParams);

    const onThemeChange = () => {
      setColorScheme(tg.colorScheme);
      setThemeParams(tg.themeParams);
    };
    tg.onEvent('themeChanged', onThemeChange);

    return () => {
      tg.offEvent('themeChanged', onThemeChange);
    };
  }, []);

  return { isTG, colorScheme, themeParams };
}

export function getTelegramStyles(tp: TelegramTheme | null, dark: boolean) {
  if (!tp) return {};
  return {
    '--tg-bg': tp.secondary_bg_color,
    '--tg-surface': tp.bg_color,
    '--tg-ink': tp.text_color,
    '--tg-ink-muted': tp.hint_color,
    '--tg-primary': tp.button_color,
    '--tg-link': tp.link_color,
  } as React.CSSProperties;
}

export function showTGBackButton(onClick: () => void) {
  const tg = window.Telegram?.WebApp;
  if (!tg) return;
  tg.BackButton.onClick(onClick);
  tg.BackButton.show();
}

export function hideTGBackButton() {
  const tg = window.Telegram?.WebApp;
  if (!tg) return;
  tg.BackButton.hide();
}

export function haptic(style: 'light' | 'medium' | 'heavy' = 'light') {
  window.Telegram?.WebApp?.HapticFeedback?.impactOccurred?.(style);
}
