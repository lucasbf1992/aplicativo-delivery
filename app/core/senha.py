"""Senha da interface /admin guardada como hash scrypt (biblioteca padrão, sem dependência nova).

Formato: `scrypt$<n>$<r>$<p>$<sal base64>$<hash base64>`.
"""

import base64
import hashlib
import hmac
import secrets

N, R, P = 2**14, 8, 1


def gerar_hash(senha: str) -> str:
    sal = secrets.token_bytes(16)
    digest = hashlib.scrypt(senha.encode(), salt=sal, n=N, r=R, p=P, dklen=32)
    return (
        f"scrypt${N}${R}${P}${base64.b64encode(sal).decode()}${base64.b64encode(digest).decode()}"
    )


def verificar_senha(senha: str, armazenado: str | None) -> bool:
    if not armazenado:
        return False
    try:
        algoritmo, n, r, p, sal64, digest64 = armazenado.split("$")
        if algoritmo != "scrypt":
            return False
        esperado = base64.b64decode(digest64)
        calculado = hashlib.scrypt(
            senha.encode(),
            salt=base64.b64decode(sal64),
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=len(esperado),
        )
    except ValueError:
        return False
    return hmac.compare_digest(calculado, esperado)
