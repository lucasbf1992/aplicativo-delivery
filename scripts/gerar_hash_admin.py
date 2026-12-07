"""Gera o hash da senha do /admin para colocar em ADMIN_SENHA_HASH no .env.

Uso: uv run python scripts/gerar_hash_admin.py   (a senha é lida sem eco no terminal)
"""

import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.senha import gerar_hash  # noqa: E402


def main() -> int:
    senha = getpass.getpass("Senha do /admin: ")
    if len(senha) < 12:
        print("Erro: use pelo menos 12 caracteres.", file=sys.stderr)
        return 1
    if senha != getpass.getpass("Repita a senha: "):
        print("Erro: as senhas não conferem.", file=sys.stderr)
        return 1
    print(f"ADMIN_SENHA_HASH={gerar_hash(senha)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
