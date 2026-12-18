import { createTheme } from '@mui/material/styles';

export function createAppTheme(mode) {
  const dark = mode === 'dark';

  return createTheme({
    palette: {
      mode,
      primary: dark
        ? { main: '#9d8ed4', light: '#c4b8ef', dark: '#7e72b8', contrastText: '#fff' }
        : { main: '#0056b3', light: '#3377B6', dark: '#003B72', contrastText: '#fff' },
      secondary: {
        main: '#E7B15A',
      },
      background: {
        default: dark ? '#141416' : '#f4f6f8',
        paper: dark ? '#1e1e22' : '#ffffff',
      },
      text: {
        primary: dark ? '#f3f3f5' : 'rgba(0, 0, 0, 0.87)',
        secondary: dark ? '#a1a1aa' : 'rgba(0, 0, 0, 0.6)',
      },
      divider: dark ? 'rgba(255, 255, 255, 0.12)' : 'rgba(0, 0, 0, 0.12)',
    },
    typography: {
      fontFamily: "'Play', sans-serif",
      h1: { fontWeight: 700 },
    },
    components: {
      MuiPaper: {
        styleOverrides: {
          root: { backgroundImage: 'none' },
        },
      },
      MuiButton: {
        styleOverrides: {
          root: {
            borderRadius: '8px',
            textTransform: 'none',
            padding: '8px 20px',
            transition: '0.3s ease-out',
            fontSize: '1rem',
          },
          contained: {
            '&:hover': {
              transform: 'scale(1.05)',
              backgroundColor: dark ? '#7e72b8' : '#003f7b',
              color: 'white',
            },
          },
        },
      },
    },
  });
}

const theme = createAppTheme('light');
export default theme;
