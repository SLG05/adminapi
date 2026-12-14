"""Authentification : deux tokens (admin, lecteur) et le secret du webhook."""

import hmac

from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .config import API_TOKEN_ADMIN, API_TOKEN_READER, WEBHOOK_SECRET

# auto_error=False : c'est nous qui répondons 401 quand le header manque.
porteur = HTTPBearer(auto_error=False)


def _egal(a: str, b: str) -> bool:
    """Comparaison en temps constant, pour ne pas laisser deviner un secret au chronomètre."""
    return hmac.compare_digest(a.encode(), b.encode())


def _non_authentifie() -> HTTPException:
    return HTTPException(
        status.HTTP_401_UNAUTHORIZED,
        detail="Token absent ou inconnu",
        headers={"WWW-Authenticate": "Bearer"},
    )


def exiger_lecteur(
    identifiants: HTTPAuthorizationCredentials | None = Depends(porteur),
) -> str:
    """Token admin ou lecteur valide. Renvoie le rôle."""
    if identifiants is None or not identifiants.credentials:
        raise _non_authentifie()
    jeton = identifiants.credentials
    if _egal(jeton, API_TOKEN_ADMIN):
        return "admin"
    if _egal(jeton, API_TOKEN_READER):
        return "lecteur"
    raise _non_authentifie()


def exiger_admin(role: str = Depends(exiger_lecteur)) -> str:
    """Token admin exigé : 403 pour un lecteur."""
    if role != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Rôle admin requis")
    return role


def exiger_secret_webhook(
    x_webhook_secret: str | None = Header(default=None),
) -> None:
    if not x_webhook_secret or not _egal(x_webhook_secret, WEBHOOK_SECRET):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Secret de webhook absent ou faux")
