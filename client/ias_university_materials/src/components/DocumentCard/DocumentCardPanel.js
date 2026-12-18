import React from 'react';
import { Box, Chip, Stack, Typography } from '@mui/material';

const Line = ({ label, children }) => (
  <Box sx={{ mb: 2 }}>
    <Typography variant="subtitle2" color="text.secondary" sx={{ fontWeight: 'bold', textTransform: 'uppercase', mb: 1 }}>
      {label}
    </Typography>
    {children}
  </Box>
);

const ChangeList = ({ title, items }) => {
  if (!items?.length) return null;
  return (
    <Box sx={{ mb: 1.5 }}>
      <Typography variant="body2" sx={{ fontWeight: 700, mb: 0.5 }}>{title}</Typography>
      {items.map((item) => (
        <Typography key={item} variant="body2" sx={{ color: 'var(--muted)' }}>{item}</Typography>
      ))}
    </Box>
  );
};

const DocumentCardPanel = ({ card }) => {
  if (!card?.found) return null;
  const diff = card.diff;
  const unchanged = diff && !diff.hours.length && !diff.topicsAdded.length && !diff.topicsRemoved.length
    && !diff.competencesAdded.length && !diff.competencesRemoved.length;

  return (
    <Box sx={{ mb: 4, p: 2.5, borderRadius: 2, border: '1px solid var(--line)', bgcolor: 'var(--surface)' }}>
      <Typography variant="subtitle2" color="primary" sx={{ fontWeight: 'bold', mb: 2 }}>
        Карточка документа
      </Typography>

      <Line label="Вид издания">
        <Chip label={card.documentTypeLabel || 'Не определён'} sx={{ bgcolor: 'var(--chip)' }} />
      </Line>

      {card.specialties?.length > 0 && (
        <Line label="Специальность">
          <Stack direction="row" flexWrap="wrap" gap={1}>
            {card.specialties.map((code) => (
              <Chip key={code} label={code} sx={{ bgcolor: 'var(--chip)' }} />
            ))}
          </Stack>
        </Line>
      )}

      <Line label="Лабораторные работы">
        {card.labs?.length ? card.labs.map((lab) => (
          <Typography key={lab.number} variant="body2" sx={{ color: 'var(--muted)' }}>
            {lab.number}. {lab.title}
          </Typography>
        )) : (
          <Typography variant="body2" color="text.secondary">В карточке не найдены</Typography>
        )}
      </Line>

      {diff && (
        <Box sx={{ mt: 2, pt: 2, borderTop: '1px solid var(--line)' }}>
          <Typography variant="subtitle2" color="primary" sx={{ fontWeight: 'bold', mb: 1 }}>
            Две версии РП: {diff.discipline}
          </Typography>
          <Typography variant="body2" sx={{ mb: 1.5, color: 'var(--muted)' }}>
            {diff.before.year || 'без года'} → {diff.after.year || 'без года'}
          </Typography>
          {unchanged && (
            <Typography variant="body2">Часы, темы и компетенции совпадают.</Typography>
          )}
          {diff.hours.map((row) => (
            <Typography key={row.key} variant="body2">
              {row.label}: {row.before ?? '—'} → {row.after ?? '—'}
            </Typography>
          ))}
          <Box sx={{ mt: 1.5 }}>
            <ChangeList title="Темы добавлены" items={diff.topicsAdded} />
            <ChangeList title="Темы убраны" items={diff.topicsRemoved} />
            <ChangeList title="Компетенции добавлены" items={diff.competencesAdded} />
            <ChangeList title="Компетенции убраны" items={diff.competencesRemoved} />
          </Box>
        </Box>
      )}
    </Box>
  );
};

export default DocumentCardPanel;
