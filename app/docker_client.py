"""Tous les appels à l'API Docker Engine. main.py ne contient aucune URL Docker."""

import json
import re
from urllib.parse import quote

import requests

from .config import DOCKER_API_URL, ETIQUETTE
from .erreurs import Conflit, ErreurAmont, Introuvable

session = requests.Session()

# Un identifiant Docker (hexadécimal) ou un nom de conteneur. Tout le reste est rejeté
# avant d'être placé dans une URL : pas de « ../ », pas de « ? », pas d'espace.
IDENTIFIANT_VALIDE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}$")


def _url(chemin: str) -> str:
    return f"{DOCKER_API_URL}{chemin}"


def _appel(methode: str, chemin: str, timeout: float = 10, **options) -> requests.Response:
    try:
        return session.request(methode, _url(chemin), timeout=timeout, **options)
    except requests.RequestException as erreur:
        raise ErreurAmont(f"API Docker injoignable : {type(erreur).__name__}") from erreur


def _segment(identifiant: str) -> str:
    """Identifiant prêt à être placé dans un chemin d'URL, ou 404 s'il est suspect."""
    if not IDENTIFIANT_VALIDE.match(identifiant):
        raise Introuvable(identifiant)
    return quote(identifiant, safe="")


def _inattendu(reponse: requests.Response, action: str) -> ErreurAmont:
    return ErreurAmont(f"Docker a répondu {reponse.status_code} à « {action} »")


def representer(detail: dict) -> dict:
    """Format du contrat à partir de /containers/{id}/json."""
    return {
        "id": detail["Id"],
        "name": detail["Name"].lstrip("/"),
        "image": detail["Config"]["Image"],
        "state": detail["State"]["Status"],
    }


def est_gere(detail: dict) -> bool:
    labels = detail.get("Config", {}).get("Labels") or {}  # Labels peut valoir None
    return labels.get(ETIQUETTE) == "true"


def inspecter(identifiant: str) -> dict:
    """Détail brut d'un conteneur géré. Introuvable s'il n'existe pas ou n'a pas le label."""
    reponse = _appel("GET", f"/containers/{_segment(identifiant)}/json")
    if reponse.status_code == 404:
        raise Introuvable(identifiant)
    if reponse.status_code != 200:
        raise _inattendu(reponse, "inspect")
    detail = reponse.json()
    if not est_gere(detail):
        raise Introuvable(identifiant)
    return detail


def lire(identifiant: str) -> dict:
    return representer(inspecter(identifiant))


def lister() -> list[dict]:
    filtres = json.dumps({"label": [f"{ETIQUETTE}=true"]})
    reponse = _appel("GET", "/containers/json", params={"all": "true", "filters": filtres})
    if reponse.status_code != 200:
        raise _inattendu(reponse, "list")
    return [
        {
            "id": c["Id"],
            "name": c["Names"][0].lstrip("/"),
            "image": c["Image"],
            "state": c["State"],
        }
        for c in reponse.json()
    ]


def _telecharger_image(image: str) -> None:
    depot, _, etiquette = image.partition(":")
    reponse = _appel(
        "POST", "/images/create", timeout=300, params={"fromImage": depot, "tag": etiquette or "latest"}
    )
    if reponse.status_code != 200:
        raise _inattendu(reponse, f"pull {image}")


def creer(nom: str, image: str) -> str:
    """Crée le conteneur étiqueté (sans le démarrer). Renvoie son identifiant complet."""
    corps = {"Image": image, "Labels": {ETIQUETTE: "true"}}
    reponse = _appel("POST", "/containers/create", params={"name": nom}, json=corps)
    if reponse.status_code == 404:  # image absente de la machine : on la récupère une fois
        _telecharger_image(image)
        reponse = _appel("POST", "/containers/create", params={"name": nom}, json=corps)
    if reponse.status_code == 409:
        raise Conflit(f"le nom {nom} est déjà pris")
    if reponse.status_code != 201:
        raise _inattendu(reponse, "create")
    return reponse.json()["Id"]


def demarrer(identifiant: str) -> None:
    """Démarre le conteneur. Conflit s'il tourne déjà (Docker répond 304)."""
    reponse = _appel("POST", f"/containers/{_segment(identifiant)}/start")
    if reponse.status_code == 304:
        raise Conflit("le conteneur tourne déjà")
    if reponse.status_code == 404:
        raise Introuvable(identifiant)
    if reponse.status_code != 204:
        raise _inattendu(reponse, "start")


def arreter(identifiant: str) -> None:
    """Arrête le conteneur. Conflit s'il est déjà arrêté (Docker répond 304)."""
    reponse = _appel("POST", f"/containers/{_segment(identifiant)}/stop", timeout=30, params={"t": 2})
    if reponse.status_code == 304:
        raise Conflit("le conteneur est déjà arrêté")
    if reponse.status_code == 404:
        raise Introuvable(identifiant)
    if reponse.status_code != 204:
        raise _inattendu(reponse, "stop")


def supprimer(identifiant: str) -> None:
    """Supprime le conteneur, même s'il tourne."""
    reponse = _appel("DELETE", f"/containers/{_segment(identifiant)}", timeout=30, params={"force": "true"})
    if reponse.status_code == 404:
        raise Introuvable(identifiant)
    if reponse.status_code != 204:
        raise _inattendu(reponse, "delete")


def compter_par_etat() -> dict[str, int]:
    comptes: dict[str, int] = {}
    for conteneur in lister():
        comptes[conteneur["state"]] = comptes.get(conteneur["state"], 0) + 1
    return comptes
