import React, { createContext, useContext, useMemo, useState } from 'react';
import { ThemeProvider } from '@mui/material/styles';
import CssBaseline from '@mui/material/CssBaseline';
import { createAppTheme } from './theme';

const STORAGE_KEY = 'ias-color-mode';
const ColorModeContext = createContext({ mode: 'light', toggle: () => {} });

export function cssVar(name, fallback) {
  if (typeof document === 'undefined') return fallback;
  const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return value || fallback;
}

export function chartAccent(mode) {
  if (mode === 'dark') {
    return { fill: 'rgba(157, 142, 212, 0.72)', stroke: '#9d8ed4' };
  }
  return { fill: 'rgba(0, 86, 179, 0.7)', stroke: '#0056b3' };
}

function readMode() {
  try {
    return localStorage.getItem(STORAGE_KEY) === 'dark' ? 'dark' : 'light';
  } catch {
    return 'light';
  }
}

export function ColorModeProvider({ children }) {
  const [mode, setMode] = useState(() => {
    const next = readMode();
    document.documentElement.setAttribute('data-theme', next);
    return next;
  });

  if (document.documentElement.getAttribute('data-theme') !== mode) {
    document.documentElement.setAttribute('data-theme', mode);
  }

  const toggle = () => {
    setMode((current) => {
      const next = current === 'dark' ? 'light' : 'dark';
      localStorage.setItem(STORAGE_KEY, next);
      return next;
    });
  };

  const theme = useMemo(() => createAppTheme(mode), [mode]);
  const value = useMemo(() => ({ mode, toggle }), [mode]);

  return (
    <ColorModeContext.Provider value={value}>
      <ThemeProvider theme={theme}>
        <CssBaseline />
        {children}
      </ThemeProvider>
    </ColorModeContext.Provider>
  );
}

export function useColorMode() {
  return useContext(ColorModeContext);
}
