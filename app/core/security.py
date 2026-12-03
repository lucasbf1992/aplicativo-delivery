"""Assinatura de webhooks Open Delivery (cabeçalho X-App-Signature).

Spec v1.7.1: "lowercased hexadecimal HMAC signature of the webhook HTTP request body,
using the client secret as a key and SHA256 as the hash function".
"""

import hashlib
import hmac


def sign_body(body: bytes, client_secret: str) -> str:
    return hmac.new(client_secret.encode(), body, hashlib.sha256).hexdigest()


def verify_signature(body: bytes, client_secret: str, signature: str | None) -> bool:
    if not signature:
        return False
    return hmac.compare_digest(sign_body(body, client_secret), signature.strip().lower())
