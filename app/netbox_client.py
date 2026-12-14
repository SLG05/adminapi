"""Inventaire NetBox : une machine virtuelle par conteneur géré, dans le cluster docker-local."""

import requests

from .config import CLUSTER_NETBOX, NETBOX_TOKEN, NETBOX_URL
from .erreurs import ErreurAmont

session = requests.Session()
session.headers.update(
    {"Authorization": f"Bearer {NETBOX_TOKEN}", "Accept": "application/json"}
)

VM = f"{NETBOX_URL}/api/virtualization/virtual-machines/"  # les URL NetBox finissent par /


def _appel(methode: str, url: str, **options) -> requests.Response:
    try:
        reponse = session.request(methode, url, timeout=10, **options)
    except requests.RequestException as erreur:
        raise ErreurAmont(f"NetBox injoignable : {type(erreur).__name__}") from erreur
    if reponse.status_code >= 400:
        raise ErreurAmont(f"NetBox a répondu {reponse.status_code} ({methode} {url})")
    return reponse


def id_cluster() -> int:
    reponse = _appel(
        "GET", f"{NETBOX_URL}/api/virtualization/clusters/", params={"name": CLUSTER_NETBOX}
    )
    resultats = reponse.json()["results"]
    if not resultats:
        raise ErreurAmont(f"le cluster {CLUSTER_NETBOX} n'existe pas dans NetBox")
    return resultats[0]["id"]


def _trouver(nom: str, cluster: int) -> dict | None:
    resultats = _appel("GET", VM, params={"name": nom, "cluster_id": cluster}).json()["results"]
    return resultats[0] if resultats else None


def definir_statut(nom: str, statut: str) -> None:
    """Met la machine virtuelle au statut voulu, en la créant si elle manque."""
    cluster = id_cluster()
    machine = _trouver(nom, cluster)
    if machine is None:
        _appel("POST", VM, json={"name": nom, "cluster": cluster, "status": statut})
    elif machine["status"]["value"] != statut:
        _appel("PATCH", f"{VM}{machine['id']}/", json={"status": statut})


def creer(nom: str) -> None:
    definir_statut(nom, "active")


def supprimer(nom: str) -> None:
    machine = _trouver(nom, id_cluster())
    if machine is not None:
        _appel("DELETE", f"{VM}{machine['id']}/")
