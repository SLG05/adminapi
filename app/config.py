"""Configuration de l'API : tout vient de l'environnement, rien n'est écrit en dur."""

import os


def _obligatoire(nom: str) -> str:
    """Lit une variable d'environnement qui doit exister et ne pas être vide."""
    valeur = os.environ.get(nom, "").strip()
    if not valeur:
        raise RuntimeError(f"la variable d'environnement {nom} est absente ou vide")
    return valeur


DOCKER_API_URL = _obligatoire("DOCKER_API_URL").rstrip("/")
NETBOX_URL = _obligatoire("NETBOX_URL").rstrip("/")
NETBOX_TOKEN = _obligatoire("NETBOX_TOKEN")
API_TOKEN_ADMIN = _obligatoire("API_TOKEN_ADMIN")
API_TOKEN_READER = _obligatoire("API_TOKEN_READER")
WEBHOOK_SECRET = _obligatoire("WEBHOOK_SECRET")

# Constantes du contrat (pas des secrets ni des adresses).
ETIQUETTE = "adminapi.managed"
CLUSTER_NETBOX = "docker-local"
IMAGES_AUTORISEES = ("nginx:alpine", "redis:alpine", "httpd:alpine")
MOTIF_NOM = r"^[a-z][a-z0-9-]{1,30}$"
