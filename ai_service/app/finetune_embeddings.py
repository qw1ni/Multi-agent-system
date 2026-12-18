"""Небольшое контрастивное дообучение MiniLM на карточках и чанках конвертера.

Запуск (существующий venv конвертера, им же поднимается ai_service):

    cd ai_service
    ../doc_converter/.venv/bin/python -m app.finetune_embeddings

Базовые веса не перезаписываются. Новая модель пишется в
models/paraphrase-multilingual-MiniLM-L12-v2-domain.
Поиск подхватывает её через ModelLoader.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import sys
from pathlib import Path

os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")
os.environ.setdefault("PYTORCH_MPS_HIGH_WATERMARK_RATIO", "0.0")

import torch
from dotenv import load_dotenv
from sentence_transformers import SentenceTransformer
from sentence_transformers.sentence_transformer.losses import MultipleNegativesRankingLoss

AI_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = AI_ROOT.parent
load_dotenv(AI_ROOT / ".env")

BASE_MODEL_NAME = "paraphrase-multilingual-MiniLM-L12-v2"
DOMAIN_MODEL_NAME = "paraphrase-multilingual-MiniLM-L12-v2-domain"
BASE_PATH = AI_ROOT / "models" / BASE_MODEL_NAME
OUT_PATH = AI_ROOT / "models" / DOMAIN_MODEL_NAME

MIN_DOCS = 4
MIN_CHUNKS = 100
MIN_TOKENS = 8
MIN_CHARS = 12
EPOCHS = 2
BATCH_DOCS = 8
LR = 1e-5
TRAIN_FROM_LAYER = 8
SEED = 42


def _converted_dir() -> Path:
    raw = os.getenv("CONVERTED_DIR", str(PROJECT_ROOT / "doc_converter" / "data" / "converted"))
    path = Path(raw)
    if not path.is_absolute():
        path = (AI_ROOT / path).resolve()
    return path


def _folder_title(doc_dir: Path) -> str:
    name = doc_dir.name
    prefix, _, rest = name.partition("_")
    title = rest if prefix.isdigit() and rest else name
    return title.replace("_", " ").strip()


def _clean(value) -> str:
    return " ".join(str(value or "").split())


def _catalog_lines(card: dict, doc_dir: Path, db_line: str | None) -> list[str]:
    """Короткие строки в том виде, в каком каталог кодирует материал: «название. специальности»."""
    folder = _folder_title(doc_dir)
    lines: list[str] = []
    if db_line:
        lines.append(db_line)
    title = _clean(card.get("title"))
    specs = _clean(" ".join(card.get("specialties") or []))
    if title:
        lines.append(f"{title}. {specs}".strip())
    lines.append(f"{folder}. {specs}".strip())
    type_label = _clean(card.get("document_type_label"))
    authors = _clean(" ".join(card.get("authors") or []))
    if type_label or authors:
        lines.append(_clean(" ".join(part for part in (type_label, folder, authors) if part)))
    for key in ("know", "can", "own"):
        for item in (card.get(key) or [])[:2]:
            text = _clean(item)
            if len(text) >= MIN_CHARS:
                lines.append(text)
    unique: list[str] = []
    seen: set[str] = set()
    for line in lines:
        key = line.casefold()
        if len(line) >= MIN_CHARS and key not in seen:
            seen.add(key)
            unique.append(line)
    return unique


def _load_db_catalog(material_ids: set[int]) -> dict[int, str]:
    """Строки ровно как в ReindexService: title + названия специальностей. Без секретов в выводе."""
    if not material_ids:
        return {}
    try:
        import psycopg2
    except ImportError:
        print("psycopg2 нет, пары каталога только из card.json")
        return {}
    params = {
        "dbname": os.getenv("DB_NAME"),
        "user": os.getenv("DB_USER"),
        "password": os.getenv("DB_PASSWORD"),
        "host": os.getenv("DB_HOST"),
        "port": os.getenv("DB_PORT"),
    }
    if not params["dbname"]:
        return {}
    query = """
        SELECT m.id, m.title,
               COALESCE((
                   SELECT STRING_AGG(
                       REGEXP_REPLACE(s.spec_name, '^[0-9\\s-]+', '', 'g'),
                       ' '
                   )
                   FROM material_specialties ms
                   JOIN specialties s ON ms.spec_code = s.spec_code
                   WHERE ms.material_id = m.id
               ), '') AS specs
        FROM materials m
        WHERE m.id = ANY(%s)
    """
    try:
        with psycopg2.connect(**params) as conn:
            with conn.cursor() as cur:
                cur.execute(query, (list(material_ids),))
                rows = cur.fetchall()
    except Exception as exc:
        print(f"Каталог БД недоступен ({type(exc).__name__}), пары только из card.json")
        return {}
    found: dict[int, str] = {}
    for material_id, title, specs in rows:
        text = f"{_clean(title)}. {_clean(specs)}".strip()
        if len(text) >= MIN_CHARS:
            found[int(material_id)] = text
    print(f"Строк каталога из БД (как в индексе материалов): {len(found)}")
    return found


def load_documents(converted: Path) -> tuple[list[dict], dict]:
    files = sorted(converted.rglob("chunks.jsonl"))
    material_ids: set[int] = set()
    raw_docs: list[tuple[Path, list[dict]]] = []
    stats = {
        "chunk_files": len(files),
        "chunks": 0,
        "usable_chunks": 0,
        "embed_chars": 0,
        "cards": 0,
        "card_chars": 0,
    }
    for path in files:
        chunks = []
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                obj = json.loads(line)
                stats["chunks"] += 1
                text = (obj.get("text_for_embedding") or obj.get("text") or "").strip()
                tokens = int(obj.get("tokens") or 0)
                if tokens < MIN_TOKENS or len(text) < MIN_CHARS:
                    continue
                stats["usable_chunks"] += 1
                stats["embed_chars"] += len(text)
                mid = obj.get("material_id")
                if isinstance(mid, int):
                    material_ids.add(mid)
                headings = [str(h).strip() for h in (obj.get("headings") or []) if str(h).strip()]
                chunks.append({
                    "text": text,
                    "headings": headings,
                    "material_id": mid if isinstance(mid, int) else None,
                })
        if chunks:
            raw_docs.append((path.parent, chunks))

    db_catalog = _load_db_catalog(material_ids)
    documents = []
    for doc_dir, chunks in raw_docs:
        card_path = doc_dir / "card.json"
        card: dict = {}
        if card_path.is_file():
            card = json.loads(card_path.read_text(encoding="utf-8"))
            stats["cards"] += 1
            stats["card_chars"] += card_path.stat().st_size
        db_line = None
        for chunk in chunks:
            if chunk["material_id"] in db_catalog:
                db_line = db_catalog[chunk["material_id"]]
                break
        queries = _catalog_lines(card, doc_dir, db_line)
        folder = _folder_title(doc_dir)
        heading_queries = []
        for chunk in chunks:
            if chunk["headings"]:
                heading_queries.append(f"{folder}. {' / '.join(chunk['headings'])}")
            else:
                heading_queries.append("")
        documents.append({
            "id": str(doc_dir.relative_to(converted)),
            "chunks": [chunk["text"] for chunk in chunks],
            "queries": queries,
            "heading_queries": heading_queries,
            "db_catalog": db_line or "",
        })
    stats["documents"] = len(documents)
    stats["db_catalog_lines"] = len(db_catalog)
    stats["query_lines"] = sum(len(doc["queries"]) for doc in documents)
    stats["heading_queries"] = sum(1 for doc in documents for q in doc["heading_queries"] if q)
    return documents, stats


def _pairs_for_step(docs: list[dict], step: int, order: list[int]) -> list[tuple[str, str, str]]:
    picked = order[: min(BATCH_DOCS, len(order))]
    pairs = []
    for di in picked:
        doc = docs[di]
        chunks = doc["chunks"]
        i = step % len(chunks)
        j = (i + 1 + (step % max(1, len(chunks) - 1))) % len(chunks)
        if j == i:
            j = (i + 1) % len(chunks)
        mode = (step + di) % 3
        kind = "passage"
        if mode == 0 and doc["queries"]:
            anchor = doc["queries"][(step + di) % len(doc["queries"])]
            positive = chunks[i]
            kind = "catalog"
        elif mode == 1 and doc["heading_queries"][i]:
            anchor = doc["heading_queries"][i]
            positive = chunks[i]
            kind = "heading"
        else:
            anchor = chunks[i]
            positive = chunks[j]
        if (
            len(anchor.strip()) < MIN_CHARS
            or len(positive.strip()) < MIN_CHARS
            or anchor.strip() == positive.strip()
        ):
            anchor = chunks[i]
            positive = chunks[j]
            kind = "passage"
        pairs.append((anchor, positive, kind))
    return pairs


def _features(model: SentenceTransformer, texts: list[str], device: str) -> dict:
    encoded = model.preprocess(texts)
    moved = {}
    for key, value in encoded.items():
        moved[key] = value.to(device) if torch.is_tensor(value) else value
    return moved


def _freeze(model: SentenceTransformer) -> int:
    bert = model[0].auto_model
    for param in bert.parameters():
        param.requires_grad = False
    for layer in bert.encoder.layer[TRAIN_FROM_LAYER:]:
        for param in layer.parameters():
            param.requires_grad = True
    bert.embeddings.eval()
    for index, layer in enumerate(bert.encoder.layer):
        layer.train(index >= TRAIN_FROM_LAYER)
    if getattr(bert, "pooler", None) is not None:
        bert.pooler.eval()
    return sum(param.numel() for param in bert.parameters() if param.requires_grad)


def _probe(model: SentenceTransformer, docs: list[dict]) -> dict:
    queries = []
    own_groups = []
    other_groups = []
    for index, doc in enumerate(docs):
        query = doc["queries"][0] if doc["queries"] else doc["chunks"][0][:180]
        queries.append(query)
        own_groups.append(doc["chunks"][:3])
        others = []
        for other_index, other in enumerate(docs):
            if other_index != index and other["chunks"]:
                others.append(other["chunks"][0])
        other_groups.append(others[:6])
    q_vec = model.encode(queries, convert_to_numpy=True, show_progress_bar=False, normalize_embeddings=True)
    same_scores = []
    cross_scores = []
    for index, doc in enumerate(docs):
        own = model.encode(own_groups[index], convert_to_numpy=True, show_progress_bar=False, normalize_embeddings=True)
        other = model.encode(other_groups[index], convert_to_numpy=True, show_progress_bar=False, normalize_embeddings=True)
        same_scores.append(float((own @ q_vec[index]).mean()))
        cross_scores.append(float((other @ q_vec[index]).mean()))
    return {
        "same_doc_cosine": round(sum(same_scores) / len(same_scores), 4),
        "cross_doc_cosine": round(sum(cross_scores) / len(cross_scores), 4),
    }


def _file_fingerprint(path: Path) -> dict:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return {"bytes": path.stat().st_size, "sha256": digest.hexdigest()}


def _pick_device() -> str:
    if torch.cuda.is_available():
        return "cuda"
    if torch.backends.mps.is_available():
        return "mps"
    return "cpu"


def _find_weight(path: Path) -> Path | None:
    names = ("model.safetensors", "pytorch_model.bin")
    for folder in (path, path / "0_Transformer"):
        for name in names:
            candidate = folder / name
            if candidate.is_file():
                return candidate
    return None


def _hub_model_dirs() -> list[Path]:
    roots = [
        Path.home() / ".cache" / "huggingface" / "hub",
        Path("/root/.cache/huggingface/hub"),
    ]
    for key in ("HF_HOME", "HUGGINGFACE_HUB_CACHE", "SENTENCE_TRANSFORMERS_HOME"):
        raw = os.environ.get(key)
        if raw:
            roots.append(Path(raw) / "hub")
            roots.append(Path(raw))
    found: list[Path] = []
    folder_name = "models--sentence-transformers--paraphrase-multilingual-MiniLM-L12-v2"
    for root in roots:
        snapshots = root / folder_name / "snapshots"
        if not snapshots.is_dir():
            continue
        for snap in snapshots.iterdir():
            if _find_weight(snap):
                found.append(snap)
    return found


def resolve_base() -> tuple[Path, Path]:
    weight = _find_weight(BASE_PATH)
    if weight:
        return BASE_PATH, weight
    for snap in _hub_model_dirs():
        weight = _find_weight(snap)
        if weight:
            return snap, weight
    raise SystemExit(
        "Нет базовых весов MiniLM. Искал model.safetensors и pytorch_model.bin в "
        f"{BASE_PATH} и в кэше Hugging Face."
    )


def train() -> dict:
    base_dir, base_weight = resolve_base()
    if OUT_PATH.resolve() == base_dir.resolve():
        raise SystemExit("Отказ: выходной путь совпал с базовыми весами")
    converted = _converted_dir()
    if not converted.is_dir():
        raise SystemExit(f"Нет каталога конвертации: {converted}")

    docs, stats = load_documents(converted)
    print(
        f"Документов: {stats['documents']}, чанков в индексе: {stats['usable_chunks']}/"
        f"{stats['chunks']}, символов text_for_embedding: {stats['embed_chars']}, "
        f"карточек: {stats['cards']}"
    )
    if stats["documents"] < MIN_DOCS or stats["usable_chunks"] < MIN_CHUNKS:
        print(
            "Слишком мало конвертированного текста для дообучения "
            f"(нужно ≥{MIN_DOCS} документов и ≥{MIN_CHUNKS} чанков). Остановка."
        )
        return {"stopped": True, "reason": "too_little_text", **stats}

    base_fp = _file_fingerprint(base_weight)
    device = _pick_device()
    print(f"Устройство: {device}. Загрузка базы: {base_dir} ({base_weight.name})")
    model = SentenceTransformer(str(base_dir), device=device)
    before = _probe(model, docs)
    print(f"До обучения: свой документ {before['same_doc_cosine']}, чужой {before['cross_doc_cosine']}")

    trainable = _freeze(model)
    print(f"Обучаемых параметров (слои {TRAIN_FROM_LAYER}–11): {trainable}")
    loss_fn = MultipleNegativesRankingLoss(model)
    params = [param for param in model.parameters() if param.requires_grad]
    optimizer = torch.optim.AdamW(params, lr=LR, weight_decay=0.01)
    steps_per_epoch = max(len(doc["chunks"]) for doc in docs)
    total_steps = steps_per_epoch * EPOCHS
    warmup = max(1, total_steps // 10)

    def lr_lambda(step: int) -> float:
        if step < warmup:
            return float(step + 1) / float(warmup)
        remain = max(1, total_steps - warmup)
        return max(0.0, 1.0 - ((step - warmup) / remain))

    scheduler = torch.optim.lr_scheduler.LambdaLR(optimizer, lr_lambda)
    rng = random.Random(SEED)
    kind_counts = {"catalog": 0, "heading": 0, "passage": 0}
    losses_log: list[float] = []
    global_step = 0

    model.train()
    _freeze(model)
    for epoch in range(EPOCHS):
        order_base = list(range(len(docs)))
        for step in range(steps_per_epoch):
            order = order_base[:]
            rng.shuffle(order)
            batch = _pairs_for_step(docs, step, order)
            if len(batch) < 2:
                continue
            anchors = [item[0] for item in batch]
            positives = [item[1] for item in batch]
            for _, _, kind in batch:
                kind_counts[kind] += 1
            optimizer.zero_grad(set_to_none=True)
            features = [
                _features(model, anchors, device),
                _features(model, positives, device),
            ]
            labels = torch.zeros(len(batch), device=device)
            loss = loss_fn(sentence_features=features, labels=labels)
            if not torch.isfinite(loss):
                raise SystemExit(f"Потеря стала нечисловой на шаге {global_step}")
            loss.backward()
            torch.nn.utils.clip_grad_norm_(params, 1.0)
            optimizer.step()
            scheduler.step()
            value = float(loss.detach().cpu())
            losses_log.append(round(value, 4))
            global_step += 1
            if global_step == 1 or global_step % 40 == 0:
                print(f"эпоха {epoch + 1}/{EPOCHS} шаг {global_step}/{total_steps} loss {value:.4f}")
            _freeze(model)

    after = _probe(model, docs)
    print(f"После обучения: свой документ {after['same_doc_cosine']}, чужой {after['cross_doc_cosine']}")

    OUT_PATH.mkdir(parents=True, exist_ok=True)
    model.save(str(OUT_PATH))
    meta = {
        "stopped": False,
        "base_model": str(base_dir),
        "output_model": str(OUT_PATH),
        "base_safetensors_sha256": base_fp["sha256"],
        "epochs": EPOCHS,
        "steps": global_step,
        "batch_docs": BATCH_DOCS,
        "learning_rate": LR,
        "train_from_layer": TRAIN_FROM_LAYER,
        "trainable_parameters": trainable,
        "device": device,
        "loss_first": losses_log[0] if losses_log else None,
        "loss_last": losses_log[-1] if losses_log else None,
        "pair_presentations": kind_counts,
        "probe_before": before,
        "probe_after": after,
        **stats,
    }
    (OUT_PATH / "training_meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    after_fp = _file_fingerprint(base_weight)
    if after_fp != base_fp:
        raise SystemExit("Базовые веса изменились — это ошибка, доменная копия не должна их трогать")
    print(f"Сохранено: {OUT_PATH}")
    print("Базовые веса не изменены.")
    return meta


if __name__ == "__main__":
    result = train()
    if result.get("stopped"):
        sys.exit(2)
