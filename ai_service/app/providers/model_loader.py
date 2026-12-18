import os
from pathlib import Path
from dotenv import load_dotenv
from sentence_transformers import SentenceTransformer

BASE_DIR = Path(__file__).resolve().parent.parent.parent
env_path = BASE_DIR / ".env"

load_dotenv(dotenv_path=env_path)

BASE_MODEL_NAME = "paraphrase-multilingual-MiniLM-L12-v2"
DOMAIN_MODEL_NAME = "paraphrase-multilingual-MiniLM-L12-v2-domain"


def _is_saved_model(path: Path) -> bool:
    return (path / "modules.json").is_file() and (
        (path / "model.safetensors").is_file() or (path / "pytorch_model.bin").is_file()
    )


def resolve_model_dir() -> tuple[Path, str]:
    """Каталог весов для семантического поиска.

    Доменная копия лежит рядом с базой и не заменяет её. Поиск, RAG и оба
    индекса берут её, пока каталог models/paraphrase-multilingual-MiniLM-L12-v2-domain
    содержит сохранённую модель. Иначе остаётся MODEL_NAME / базовая папка.
    """
    models = BASE_DIR / "models"
    name = os.getenv("MODEL_NAME") or BASE_MODEL_NAME
    domain = models / DOMAIN_MODEL_NAME
    base = models / BASE_MODEL_NAME
    requested = models / name
    if name in (BASE_MODEL_NAME, DOMAIN_MODEL_NAME) and _is_saved_model(domain):
        return domain, DOMAIN_MODEL_NAME
    if _is_saved_model(requested):
        return requested, name
    if _is_saved_model(base):
        return base, BASE_MODEL_NAME
    return requested, name


class ModelLoader:
    _instance = None

    @classmethod
    def get_model(cls):
        if cls._instance is None:
            local_path, model_name = resolve_model_dir()

            if _is_saved_model(local_path):
                print(f"Загрузка локальной модели из: {local_path}")
                cls._instance = SentenceTransformer(str(local_path))
            else:
                print(f"Локальная модель не найдена. Загрузка модели: {model_name}")
                cls._instance = SentenceTransformer(model_name)
                local_path.parent.mkdir(parents=True, exist_ok=True)
                cls._instance.save(str(local_path))

        return cls._instance
