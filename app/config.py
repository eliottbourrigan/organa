"""Configuration : uniquement des variables d'environnement ORGANA_*, avec des défauts pour le dev.

En prod, stack-deploy les pose dans l'unité systemd (DATA_DIR, PORT, BASE_URL) ;
les secrets applicatifs vont dans /home/organa/env (voir la référence deploy du skill).
"""

import os
from pathlib import Path
from zoneinfo import ZoneInfo

PREFIX = "ORGANA_"


def env(name: str, default: str = "") -> str:
    return os.environ.get(PREFIX + name, default)


TITLE = "Organa"
DATA_DIR = Path(env("DATA_DIR", "data"))
DB_PATH = DATA_DIR / "organa.sqlite3"
HOST = env("HOST", "127.0.0.1")
PORT = int(env("PORT", "8000"))
BASE_URL = env("BASE_URL", f"http://localhost:{PORT}")
SECURE = BASE_URL.startswith("https://")  # cookies Secure + HSTS seulement en HTTPS
TZ = ZoneInfo(env("TZ", "Europe/Paris"))
PUBLIC = env("PUBLIC", "0") == "1"  # 0 = interne : robots Disallow + X-Robots-Tag noindex

# Leia : déploiement Azure OpenAI (Chat Completions + function calling), secrets dans /home/organa/env.
AZURE_ENDPOINT = env("AZURE_OPENAI_ENDPOINT").rstrip("/")
AZURE_KEY = env("AZURE_OPENAI_API_KEY")
AZURE_DEPLOYMENT = env("AZURE_OPENAI_DEPLOYMENT")
AZURE_API_VERSION = env("AZURE_OPENAI_API_VERSION", "2025-01-01-preview")
