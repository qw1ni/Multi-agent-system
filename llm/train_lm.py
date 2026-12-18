"""Своя языковая модель с нуля на текстах конвертера.

Веса случайные, готовая нейросеть не загружается. Свой словарь BPE учится
на этих же методичках. Запуск внутри контейнера ias-app (там уже есть PyTorch
и tokenizers):

    /app/doc_converter/.venv/bin/python /app/llm/train_lm.py --big

--big: новая модель около 90 млн параметров, папка _llm_big.
Старая модель в _llm не перезаписывается. Конвертер на видеокарте
должен быть остановлен.

Результат: /app/doc_converter/data/converted/_llm/model.pt и tokenizer.json.
Проверка:

    /app/doc_converter/.venv/bin/python /app/llm/train_lm.py sample --prompt "Дисциплина"
"""

from __future__ import annotations

import argparse
import json
import math
import random
import re
import time
from pathlib import Path

import torch
import torch.nn as nn
import torch.nn.functional as F
from tokenizers import Tokenizer
from tokenizers.decoders import ByteLevel as ByteLevelDecoder
from tokenizers.models import BPE
from tokenizers.pre_tokenizers import ByteLevel
from tokenizers.trainers import BpeTrainer

DATA_DIR = Path("/app/doc_converter/data/converted")
OUT_DIR = Path("/app/doc_converter/data/converted/_llm")
MIN_CHARS = 200
VOCAB = 8192
SPECIAL = ["<pad>", "<unk>", "<s>", "</s>"]


def read_texts(root: Path) -> list[str]:
    texts = []
    if not root.is_dir():
        return texts
    for path in sorted(root.rglob("document.txt")):
        if "_llm" in path.parts:
            continue
        try:
            text = path.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if len(text) >= MIN_CHARS:
            texts.append(text)
    return texts


def train_tokenizer(texts: list[str], path: Path) -> Tokenizer:
    tokenizer = Tokenizer(BPE(unk_token="<unk>"))
    tokenizer.pre_tokenizer = ByteLevel(add_prefix_space=False)
    tokenizer.decoder = ByteLevelDecoder()
    trainer = BpeTrainer(vocab_size=VOCAB, special_tokens=SPECIAL, min_frequency=2)
    tokenizer.train_from_iterator(texts, trainer)
    path.parent.mkdir(parents=True, exist_ok=True)
    tokenizer.save(str(path))
    return tokenizer


def load_tokenizer(path: Path) -> Tokenizer:
    return Tokenizer.from_file(str(path))


def short_text(text: str, limit: int) -> str:
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    cut = text[:limit]
    dot = max(cut.rfind("."), cut.rfind("!"), cut.rfind("?"))
    if dot >= 80:
        return cut[: dot + 1]
    return cut.rsplit(" ", 1)[0]


_WORD = re.compile(r"[а-яёa-z0-9]+", re.IGNORECASE)
_STOP = {
    "и", "в", "во", "на", "по", "с", "со", "к", "ко", "о", "об", "от", "до", "из", "за",
    "для", "что", "как", "это", "при", "не", "ни", "же", "ли", "бы", "а", "но", "или",
    "том", "где", "когда", "чем", "про", "говорится", "какие", "какая", "какой", "чем",
}


def words(text: str) -> set[str]:
    return {w for w in _WORD.findall(text.lower()) if len(w) > 2 and w not in _STOP}


def iter_chunks(root: Path):
    for path in sorted(root.rglob("chunks.jsonl")):
        if "_llm" in path.parts:
            continue
        title = path.parent.name.split("_", 1)[-1].replace("_", " ")
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for line in lines:
            try:
                chunk = json.loads(line)
            except json.JSONDecodeError:
                continue
            text = " ".join(str(chunk.get("text") or "").split())
            if len(text) < 80:
                continue
            headings = [h for h in (chunk.get("headings") or []) if h]
            topic = headings[-1] if headings else title
            yield topic, text


def find_fragment(question: str, root: Path) -> str | None:
    """Ищет абзац методички по словам вопроса. Пользователь этот абзац не вводит."""
    query = words(question)
    if not query:
        return None
    best_score = 0
    best_text = None
    for topic, text in iter_chunks(root):
        topic_words = words(topic)
        body_words = words(text[:800])
        score = sum(3 if word in topic_words else 1 for word in query if word in topic_words or word in body_words)
        if score > best_score:
            best_score = score
            best_text = text
    if best_text is None or best_score < 2:
        return None
    return short_text(best_text, 500)


def answer_examples(root: Path) -> list[tuple[str, str, str]]:
    """Вопрос, фрагмент и ответ. Ответ — фраза из того же фрагмента, без внешней модели."""
    examples = []
    for topic, text in iter_chunks(root):
        question = f"Что говорится про «{topic}»?"
        fragment = short_text(text, 500)
        answer = short_text(text, 280)
        examples.append((question, fragment, answer))
    return examples


def encode_answer(tokenizer: Tokenizer, question: str, fragment: str, answer: str, block: int):
    bos = tokenizer.token_to_id("<s>")
    eos = tokenizer.token_to_id("</s>")
    prompt = f"Вопрос: {question}\nФрагмент: {fragment}\nОтвет: "
    prompt_ids = [bos] + tokenizer.encode(prompt).ids
    answer_ids = tokenizer.encode(answer).ids + [eos]
    ids = (prompt_ids + answer_ids)[:block]
    if len(prompt_ids) >= len(ids) - 1:
        return None
    labels = [-100] * (len(prompt_ids) - 1) + ids[len(prompt_ids) :]
    labels = labels[: len(ids) - 1]
    return ids[:-1], labels


def encode_corpus(tokenizer: Tokenizer, texts: list[str]) -> torch.Tensor:
    bos = tokenizer.token_to_id("<s>")
    eos = tokenizer.token_to_id("</s>")
    ids: list[int] = []
    for text in texts:
        ids.append(bos)
        ids.extend(tokenizer.encode(text).ids)
        ids.append(eos)
    if len(ids) < 2:
        raise SystemExit("После токенизации корпус пустой.")
    return torch.tensor(ids, dtype=torch.long)


class Decoder(nn.Module):
    """Небольшой декодер. Словарик входа и выхода общий."""

    def __init__(self, vocab: int, d_model: int, layers: int, heads: int, ff: int, block: int, dropout: float):
        super().__init__()
        self.block = block
        self.embed = nn.Embedding(vocab, d_model)
        self.pos = nn.Embedding(block, d_model)
        layer = nn.TransformerEncoderLayer(
            d_model=d_model,
            nhead=heads,
            dim_feedforward=ff,
            dropout=dropout,
            batch_first=True,
            norm_first=True,
            activation="gelu",
        )
        self.blocks = nn.TransformerEncoder(layer, num_layers=layers)
        self.norm = nn.LayerNorm(d_model)
        self.drop = nn.Dropout(dropout)
        self.apply(self._init)

    @staticmethod
    def _init(module: nn.Module):
        if isinstance(module, (nn.Linear, nn.Embedding)):
            nn.init.normal_(module.weight, mean=0.0, std=0.02)
        if isinstance(module, nn.Linear) and module.bias is not None:
            nn.init.zeros_(module.bias)

    def forward(self, tokens: torch.Tensor) -> torch.Tensor:
        batch, length = tokens.shape
        pos = torch.arange(length, device=tokens.device)
        x = self.drop(self.embed(tokens) + self.pos(pos))
        mask = nn.Transformer.generate_square_subsequent_mask(length, device=tokens.device)
        x = self.blocks(x, mask=mask, is_causal=True)
        return self.norm(x) @ self.embed.weight.transpose(0, 1)


def param_count(model: nn.Module) -> int:
    return sum(p.numel() for p in model.parameters())


def split_docs(texts: list[str], val_ratio: float, seed: int) -> tuple[list[str], list[str]]:
    order = list(texts)
    random.Random(seed).shuffle(order)
    n_val = max(1, int(len(order) * val_ratio)) if len(order) > 10 else 0
    return order[n_val:], order[:n_val]


def batch_at(data: torch.Tensor, batch: int, block: int, device: torch.device):
    starts = torch.randint(0, data.numel() - block - 1, (batch,))
    x = torch.stack([data[i : i + block] for i in starts]).to(device)
    y = torch.stack([data[i + 1 : i + 1 + block] for i in starts]).to(device)
    return x, y


def loss_on(model: nn.Module, data: torch.Tensor, batch: int, block: int, device: torch.device, batches: int) -> float:
    model.eval()
    total = 0.0
    with torch.no_grad():
        for _ in range(batches):
            x, y = batch_at(data, batch, block, device)
            total += F.cross_entropy(model(x).view(-1, model.embed.num_embeddings), y.reshape(-1)).item()
    model.train()
    return total / batches


def train(args: argparse.Namespace) -> None:
    if torch.cuda.is_available():
        torch.backends.cuda.enable_flash_sdp(False)
        torch.backends.cuda.enable_mem_efficient_sdp(False)
        torch.backends.cuda.enable_math_sdp(True)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    texts = read_texts(args.data)
    if len(texts) < 10:
        raise SystemExit(f"Мало текстов в {args.data}: {len(texts)}. Нужны document.txt после конвертации.")
    print(f"Документов: {len(texts)}. Устройство: {device}.", flush=True)

    args.out.mkdir(parents=True, exist_ok=True)
    tok_path = args.out / "tokenizer.json"
    if tok_path.is_file() and not args.fresh:
        tokenizer = load_tokenizer(tok_path)
        print(f"Словарь уже есть: {tok_path}", flush=True)
    else:
        print("Учу словарь BPE на этих текстах...", flush=True)
        tokenizer = train_tokenizer(texts, tok_path)

    train_texts, val_texts = split_docs(texts, args.val_ratio, args.seed)
    train_ids = encode_corpus(tokenizer, train_texts)
    val_ids = encode_corpus(tokenizer, val_texts) if val_texts else None
    print(f"Токенов обучения: {train_ids.numel():,}. Проверка: {0 if val_ids is None else val_ids.numel():,}.", flush=True)

    vocab = tokenizer.get_vocab_size()
    model = Decoder(vocab, args.d_model, args.layers, args.heads, args.ff, args.block, args.dropout).to(device)
    print(f"Параметров: {param_count(model):,}", flush=True)
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=0.01)
    steps = max(1, train_ids.numel() // (args.batch * args.block)) * args.epochs
    warmup = min(100, max(1, steps // 20))

    def lr_at(step: int) -> float:
        if step < warmup:
            return args.lr * (step + 1) / warmup
        progress = (step - warmup) / max(1, steps - warmup)
        return args.lr * 0.5 * (1 + math.cos(math.pi * min(1.0, progress)))

    model.train()
    step = 0
    t0 = time.time()
    log_path = args.out / "train_log.jsonl"
    for epoch in range(1, args.epochs + 1):
        epoch_loss = 0.0
        for _ in range(max(1, train_ids.numel() // (args.batch * args.block))):
            lr = lr_at(step)
            for group in opt.param_groups:
                group["lr"] = lr
            x, y = batch_at(train_ids, args.batch, args.block, device)
            opt.zero_grad(set_to_none=True)
            loss = F.cross_entropy(model(x).view(-1, vocab), y.reshape(-1))
            try:
                loss.backward()
            except RuntimeError as exc:
                if "out of memory" not in str(exc).lower():
                    raise
                raise SystemExit(
                    "Видеокарта переполнена. Останови конвертер и запусти снова с --big --batch 2."
                ) from exc
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            epoch_loss += loss.item()
            step += 1
            if step % args.log_every == 0:
                speed = step * args.batch * args.block / max(1e-6, time.time() - t0)
                print(f"шаг {step}/{steps}  loss {loss.item():.3f}  lr {lr:.2e}  {speed:.0f} ток/с", flush=True)
        mean = epoch_loss / max(1, train_ids.numel() // (args.batch * args.block))
        val = loss_on(model, val_ids, args.batch, args.block, device, batches=20) if val_ids is not None and val_ids.numel() > args.block + 2 else None
        line = {"epoch": epoch, "train_loss": round(mean, 4), "val_loss": None if val is None else round(val, 4)}
        print(f"эпоха {epoch}: train {mean:.3f}" + ("" if val is None else f", val {val:.3f}"), flush=True)
        with log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")
        save(model, args, tok_path)

    print(f"Готово: {args.out / 'model.pt'}", flush=True)


def load_trained(out: Path, device: torch.device, filename: str = "model.pt"):
    ckpt = torch.load(out / filename, map_location=device, weights_only=False)
    cfg = ckpt["config"]
    model = Decoder(
        cfg["vocab"], cfg["d_model"], cfg["layers"], cfg["heads"], cfg["ff"], cfg["block"], cfg["dropout"]
    ).to(device)
    model.load_state_dict(ckpt["model"])
    return model, cfg, load_tokenizer(Path(cfg["tokenizer"]))


def train_answers(args: argparse.Namespace) -> None:
    if torch.cuda.is_available():
        torch.backends.cuda.enable_flash_sdp(False)
        torch.backends.cuda.enable_mem_efficient_sdp(False)
        torch.backends.cuda.enable_math_sdp(True)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    if not (args.out / "model.pt").is_file():
        raise SystemExit(f"Нет {args.out / 'model.pt'}. Сначала нужно обычное обучение.")
    model, cfg, tokenizer = load_trained(args.out, device)
    block = cfg["block"]
    pad = tokenizer.token_to_id("<pad>") or 0
    raw = answer_examples(args.data)
    encoded = []
    for question, fragment, answer in raw:
        pair = encode_answer(tokenizer, question, fragment, answer, block)
        if pair:
            encoded.append(pair)
    if len(encoded) < 20:
        raise SystemExit(f"Мало пар вопрос-ответ: {len(encoded)}.")
    print(f"Пар вопрос-ответ: {len(encoded)}. Устройство: {device}.", flush=True)
    random.Random(args.seed).shuffle(encoded)
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=0.01)
    steps_per = max(1, len(encoded) // args.batch)
    model.train()
    step = 0
    vocab = model.embed.num_embeddings
    for epoch in range(1, args.epochs + 1):
        total = 0.0
        for start in range(0, len(encoded) - args.batch + 1, args.batch):
            batch = encoded[start : start + args.batch]
            width = max(len(ids) for ids, _ in batch)
            xs, ys = [], []
            for ids, labels in batch:
                pad_n = width - len(ids)
                xs.append(ids + [pad] * pad_n)
                ys.append(labels + [-100] * pad_n)
            x = torch.tensor(xs, device=device)
            y = torch.tensor(ys, device=device)
            opt.zero_grad(set_to_none=True)
            loss = F.cross_entropy(model(x).view(-1, vocab), y.reshape(-1), ignore_index=-100)
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            total += loss.item()
            step += 1
            if step % args.log_every == 0:
                print(f"шаг {step}  loss {loss.item():.3f}", flush=True)
        mean = total / steps_per
        print(f"эпоха {epoch}: train {mean:.3f}", flush=True)
        ckpt_path = args.out / "model_answer.pt"
        torch.save({"config": cfg, "model": model.state_dict()}, ckpt_path)
    print(f"Готово: {args.out / 'model_answer.pt'}", flush=True)


def save(model: nn.Module, args: argparse.Namespace, tok_path: Path) -> None:
    config = {
        "vocab": model.embed.num_embeddings,
        "d_model": args.d_model,
        "layers": args.layers,
        "heads": args.heads,
        "ff": args.ff,
        "block": args.block,
        "dropout": args.dropout,
        "tokenizer": str(tok_path),
    }
    torch.save({"config": config, "model": model.state_dict()}, args.out / "model.pt")


@torch.no_grad()
def generate(model: nn.Module, tokenizer: Tokenizer, prompt: str, max_new: int, temperature: float, device: torch.device) -> str:
    bos = tokenizer.token_to_id("<s>")
    eos = tokenizer.token_to_id("</s>")
    ids = [bos] + tokenizer.encode(prompt).ids
    block = model.block
    for _ in range(max_new):
        window = ids[-block:]
        logits = model(torch.tensor([window], device=device))[0, -1]
        logits = logits / temperature
        nxt = int(torch.multinomial(torch.softmax(logits, dim=-1), 1))
        if nxt == eos:
            break
        ids.append(nxt)
    return tokenizer.decode(ids[1:])


@torch.no_grad()
def sample(args: argparse.Namespace) -> None:
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model, _, tokenizer = load_trained(args.out, device)
    model.eval()
    print(generate(model, tokenizer, args.prompt, args.max_new, args.temperature, device))


@torch.no_grad()
def ask(args: argparse.Namespace) -> None:
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    filename = "model_answer.pt" if (args.out / "model_answer.pt").is_file() else "model.pt"
    model, _, tokenizer = load_trained(args.out, device, filename)
    model.eval()
    fragment = args.fragment or find_fragment(args.question, args.data)
    if not fragment:
        print("В методичках по этому вопросу ничего не нашлось.")
        return
    prompt = f"Вопрос: {args.question}\nФрагмент: {fragment}\nОтвет: "
    text = generate(model, tokenizer, prompt, args.max_new, args.temperature, device)
    answer = text.split("Ответ:", 1)[-1].strip()
    print(answer)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd")
    sample_p = sub.add_parser("sample")
    sample_p.add_argument("--prompt", default="Дисциплина")
    sample_p.add_argument("--max-new", type=int, default=120)
    sample_p.add_argument("--temperature", type=float, default=0.9)
    sample_p.add_argument("--out", type=Path, default=OUT_DIR)
    answer_p = sub.add_parser("answer")
    answer_p.add_argument("--data", type=Path, default=DATA_DIR)
    answer_p.add_argument("--out", type=Path, default=OUT_DIR)
    answer_p.add_argument("--epochs", type=int, default=2)
    answer_p.add_argument("--batch", type=int, default=8)
    answer_p.add_argument("--lr", type=float, default=1e-4)
    answer_p.add_argument("--seed", type=int, default=42)
    answer_p.add_argument("--log-every", type=int, default=50)
    ask_p = sub.add_parser("ask")
    ask_p.add_argument("--question", required=True)
    ask_p.add_argument("--data", type=Path, default=DATA_DIR)
    ask_p.add_argument("--fragment", default="")
    ask_p.add_argument("--max-new", type=int, default=80)
    ask_p.add_argument("--temperature", type=float, default=0.3)
    ask_p.add_argument("--out", type=Path, default=OUT_DIR)
    parser.add_argument("--data", type=Path, default=DATA_DIR)
    parser.add_argument("--out", type=Path, default=OUT_DIR)
    parser.add_argument("--epochs", type=int, default=3)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--block", type=int, default=256)
    parser.add_argument("--d-model", type=int, default=384)
    parser.add_argument("--layers", type=int, default=8)
    parser.add_argument("--heads", type=int, default=6)
    parser.add_argument("--ff", type=int, default=1536)
    parser.add_argument("--dropout", type=float, default=0.1)
    parser.add_argument("--lr", type=float, default=3e-4)
    parser.add_argument("--val-ratio", type=float, default=0.02)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--log-every", type=int, default=50)
    parser.add_argument("--fresh", action="store_true")
    parser.add_argument("--big", action="store_true")
    return parser


if __name__ == "__main__":
    args = build_parser().parse_args()
    if args.cmd is None and args.big:
        args.d_model = 768
        args.layers = 12
        args.heads = 12
        args.ff = 3072
        args.block = 256
        args.fresh = True
        if args.epochs == 3:
            args.epochs = 4
        if args.batch == 16:
            args.batch = 4
        if args.out == OUT_DIR:
            args.out = OUT_DIR.with_name("_llm_big")
    if args.cmd == "sample":
        sample(args)
    elif args.cmd == "answer":
        train_answers(args)
    elif args.cmd == "ask":
        ask(args)
    else:
        train(args)
