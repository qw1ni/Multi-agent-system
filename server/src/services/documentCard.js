import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const CONVERTED_DIR = process.env.CONVERTED_DIR
  ? path.resolve(process.env.CONVERTED_DIR)
  : path.resolve(HERE, '../../../doc_converter/data/converted');

const HOUR_FIELDS = [
  ['lectures_hours', 'Лекции, ч'],
  ['laboratory_hours', 'Лабораторные, ч'],
  ['practical_hours', 'Практические, ч'],
  ['contact_work_hours', 'Контактная работа, ч'],
  ['independent_work_hours', 'Самостоятельная работа, ч'],
  ['total_hours', 'Всего часов'],
  ['credits_zet', 'Зачётные единицы'],
];

let cache = { at: 0, docs: [] };

export function norm(value) {
  return String(value || '')
    .toLowerCase()
    .replace(/ё/g, 'е')
    .replace(/тема\s*\d+\s*[.\-–:]?\s*/g, '')
    .replace(/[^a-zа-я0-9]+/gi, ' ')
    .trim();
}

function readJson(file) {
  try {
    return JSON.parse(fs.readFileSync(file, 'utf8'));
  } catch {
    return null;
  }
}

function walkCards(dir, out) {
  let entries = [];
  try {
    entries = fs.readdirSync(dir, { withFileTypes: true });
  } catch {
    return;
  }
  for (const entry of entries) {
    if (!entry.isDirectory() || entry.name.startsWith('.')) continue;
    const folder = path.join(dir, entry.name);
    const cardPath = path.join(folder, 'card.json');
    if (fs.existsSync(cardPath)) {
      const idMatch = entry.name.match(/^(\d+)_/);
      out.push({
        materialId: idMatch ? Number(idMatch[1]) : null,
        folder: entry.name,
        card: readJson(cardPath),
        rpd: readJson(path.join(folder, 'rpd.json')),
      });
    } else {
      walkCards(folder, out);
    }
  }
}

export function loadDocuments() {
  const now = Date.now();
  if (now - cache.at < 20000) return cache.docs;
  const docs = [];
  walkCards(CONVERTED_DIR, docs);
  cache = { at: now, docs };
  return docs;
}

function workload(rpd) {
  return rpd?.title_page?.workload_summary_table || {};
}

function topicsOf(rpd) {
  const topics = rpd?.section_2_structure_and_content?.subsection_2_1_content?.topics;
  if (!Array.isArray(topics)) return [];
  return topics
    .map((topic) => String(topic?.title || '').trim())
    .filter(Boolean);
}

function codesOf(rpd) {
  const found = new Set();
  const visit = (node) => {
    if (!node || typeof node !== 'object') return;
    if (Array.isArray(node)) {
      node.forEach(visit);
      return;
    }
    if (Array.isArray(node.competency_codes)) {
      node.competency_codes.forEach((code) => found.add(String(code).toUpperCase()));
    }
    Object.values(node).forEach(visit);
  };
  visit(rpd);
  return [...found].sort();
}

function versionView(doc) {
  const page = doc.rpd?.title_page || {};
  return {
    materialId: doc.materialId,
    year: page.year || null,
    discipline: page.discipline_name || doc.card?.title || doc.folder,
    source: doc.rpd?.source_file || doc.folder,
    hours: workload(doc.rpd),
    topics: topicsOf(doc.rpd),
    competences: codesOf(doc.rpd),
  };
}

export function compareVersions(leftDoc, rightDoc) {
  const left = versionView(leftDoc);
  const right = versionView(rightDoc);
  const [older, newer] = [left, right].sort((a, b) => (a.year || 0) - (b.year || 0) || String(a.source).localeCompare(String(b.source)));

  const hours = HOUR_FIELDS.map(([key, label]) => ({
    key,
    label,
    before: older.hours[key] ?? null,
    after: newer.hours[key] ?? null,
  })).filter((row) => row.before !== row.after);

  const beforeTopics = new Map(older.topics.map((title) => [norm(title), title]));
  const afterTopics = new Map(newer.topics.map((title) => [norm(title), title]));
  const topicsRemoved = [...beforeTopics.entries()].filter(([key]) => !afterTopics.has(key)).map(([, title]) => title);
  const topicsAdded = [...afterTopics.entries()].filter(([key]) => !beforeTopics.has(key)).map(([, title]) => title);

  const beforeCodes = new Set(older.competences);
  const afterCodes = new Set(newer.competences);

  return {
    discipline: newer.discipline || older.discipline,
    before: { year: older.year, source: older.source, materialId: older.materialId },
    after: { year: newer.year, source: newer.source, materialId: newer.materialId },
    hours,
    topicsAdded,
    topicsRemoved,
    competencesAdded: [...afterCodes].filter((code) => !beforeCodes.has(code)),
    competencesRemoved: [...beforeCodes].filter((code) => !afterCodes.has(code)),
  };
}

function disciplineKey(doc) {
  const name = doc.rpd?.title_page?.discipline_name || doc.card?.title || '';
  return norm(name);
}

export function cardForMaterial(materialId) {
  const docs = loadDocuments();
  const id = Number(materialId);
  const own = docs.find((doc) => doc.materialId === id && doc.card);
  if (!own) return { found: false };

  const card = own.card;
  let diff = null;
  if (own.rpd) {
    const key = disciplineKey(own);
    const siblings = docs.filter((doc) => doc.rpd && doc.materialId !== id && disciplineKey(doc) === key);
    if (siblings.length) {
      const other = siblings.sort((a, b) => (b.rpd?.title_page?.year || 0) - (a.rpd?.title_page?.year || 0))[0];
      diff = compareVersions(own, other);
    }
  }

  return {
    found: true,
    documentType: card.document_type || null,
    documentTypeLabel: card.document_type_label || null,
    title: card.title || null,
    specialties: card.specialties || [],
    labs: (card.labs || []).map((lab) => ({ number: lab.number, title: lab.title })),
    diff,
  };
}

export function idsByDocumentType(type) {
  const wanted = String(type || '').trim().toLowerCase();
  if (!wanted) return [];
  const ids = new Set();
  for (const doc of loadDocuments()) {
    if (!doc.materialId || !doc.card) continue;
    if (String(doc.card.document_type || '').toLowerCase() === wanted) {
      ids.add(doc.materialId);
    }
  }
  return [...ids];
}
