import React from 'react';
import { IconButton } from '@mui/material';
import DarkModeOutlinedIcon from '@mui/icons-material/DarkModeOutlined';
import LightModeOutlinedIcon from '@mui/icons-material/LightModeOutlined';
import { useColorMode } from '../../styles/ColorMode';

const ThemeToggle = ({ onBar = false }) => {
  const { mode, toggle } = useColorMode();
  const dark = mode === 'dark';

  return (
    <IconButton
      onClick={toggle}
      aria-label={dark ? 'Светлая тема' : 'Тёмная тема'}
      color={onBar ? 'inherit' : 'default'}
      sx={{ color: onBar ? '#fff' : 'text.primary' }}
    >
      {dark ? <DarkModeOutlinedIcon /> : <LightModeOutlinedIcon />}
    </IconButton>
  );
};

export default ThemeToggle;
