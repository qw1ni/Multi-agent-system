import React from 'react';
import { Container, Box, Typography, Button, Paper } from '@mui/material';
import { useNavigate } from 'react-router-dom';
import SearchOffIcon from '@mui/icons-material/SearchOff';
import ThemeToggle from '../../components/ThemeToggle/ThemeToggle';

const NotFoundPage = () => {
    const navigate = useNavigate();

    return (
        <>
        <Box sx={{ position: 'fixed', top: 12, right: 12 }}><ThemeToggle /></Box>
        <Container maxWidth="md">
            <Box
                sx={{
                    display: 'flex',
                    flexDirection: 'column',
                    alignItems: 'center',
                    justifyContent: 'center',
                    minHeight: '80vh',
                    textAlign: 'center',
                }}
            >
                <Paper
                    elevation={0}
                    variant="outlined"
                    sx={{
                        p: 5,
                        borderRadius: '16px',
                        bgcolor: 'var(--surface)',
                        display: 'flex',
                        flexDirection: 'column',
                        alignItems: 'center',
                        maxWidth: '500px',
                    }}
                >
                    <Box
                        sx={{
                            width: '80px',
                            height: '80px',
                            borderRadius: '50%',
                            bgcolor: 'var(--surface-muted)',
                            display: 'flex',
                            alignItems: 'center',
                            justifyContent: 'center',
                            mb: 3,
                        }}
                    >
                        <SearchOffIcon sx={{ fontSize: '45px', color: '#6c757d' }} />
                    </Box>

                    <Typography variant="h1" sx={{ fontSize: '5rem', fontWeight: 800, color: '#343a40', lineHeight: 1 }}>
                        404
                    </Typography>

                    <Typography variant="h6" sx={{ fontWeight: 'bold', mt: 2, mb: 1, color: '#212529' }}>
                        Страница не найдена
                    </Typography>

                    <Typography variant="body2" color="text.secondary" sx={{ mb: 4 }}>
                        К сожалению, запрашиваемая вами страница не существует, была удалена или перемещена по новому адресу
                    </Typography>

                    <Button
                        variant="contained"
                        onClick={() => navigate('/')}
                        sx={{
                            bgcolor: 'var(--accent)',
                            px: 4,
                            py: 1,
                            borderRadius: '10px',
                            textTransform: 'none',
                            fontWeight: 'bold',
                            boxShadow: 'none',
                            '&:hover': { bgcolor: 'var(--accent-hover)', boxShadow: 'none' },
                        }}
                    >
                        Вернуться на главную
                    </Button>
                </Paper>
            </Box>
        </Container>
        </>
    );
};

export default NotFoundPage;