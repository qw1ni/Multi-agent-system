const ENDINGS = [
  'иями', 'ями', 'ами', 'ого', 'ему', 'ому', 'ыми', 'ими',
  'ая', 'яя', 'ое', 'ее', 'ые', 'ие', 'ой', 'ый', 'ий', 'ых', 'их',
  'ом', 'ем', 'ах', 'ях', 'ам', 'ям', 'ов', 'ев', 'ию', 'ью', 'ия', 'ья',
  'а', 'я', 'ы', 'и', 'о', 'е', 'у', 'ю',
];

export function stemRu(word) {
  const value = String(word || '').toLowerCase().replace(/ё/g, 'е').replace(/[^a-zа-я0-9]/gi, '');
  if (value.length < 5) return value;
  for (const ending of ENDINGS) {
    if (value.endsWith(ending) && value.length - ending.length >= 4) {
      return value.slice(0, -ending.length);
    }
  }
  return value;
}

export function queryStems(query) {
  const stems = String(query || '')
    .split(/\s+/)
    .map(stemRu)
    .filter((stem) => stem.length >= 3);
  return [...new Set(stems)];
}
