#!/usr/bin/env python3
"""Inventaire (TP2) : relève les conteneurs Docker et l'état de NetBox.

    set -a; source .env; set +a
    python inventaire.py

Écrit inventaire.json et affiche un résumé. Sort avec un code non nul si un service
ne répond pas.
"""

import json
import os
import sys
from datetime import datetime, timezone

import requests

DOCKER = os.environ.get("DOCKER_API_URL", "http://127.0.0.1:2375").rstrip("/")
NETBOX = os.environ.get("NETBOX_URL", "http://127.0.0.1:8080").rstrip("/")
DELAI = 10
FICHIER = "inventaire.json"


def jeton_netbox() -> str:
    jeton = os.environ.get("NETBOX_TOKEN", "")
    if not jeton:
        sys.exit("NETBOX_TOKEN n'est pas défini : chargez le .env (set -a; source .env; set +a)")
    return jeton


def pourcentage_cpu(stats: dict) -> float:
    cpu, avant = stats["cpu_stats"], stats["precpu_stats"]
    delta_cpu = cpu["cpu_usage"]["total_usage"] - avant["cpu_usage"]["total_usage"]
    delta_systeme = cpu.get("system_cpu_usage", 0) - avant.get("system_cpu_usage", 0)
    processeurs = cpu.get("online_cpus") or len(cpu["cpu_usage"].get("percpu_usage") or [1])
    return delta_cpu / delta_systeme * processeurs * 100 if delta_systeme > 0 else 0.0


def releve_docker(docker: requests.Session) -> list[dict]:
    reponse = docker.get(f"{DOCKER}/containers/json", params={"all": "true"}, timeout=DELAI)
    reponse.raise_for_status()
    conteneurs = []
    for c in reponse.json():
        fiche = {"nom": c["Names"][0].lstrip("/"), "image": c["Image"], "etat": c["State"]}
        if c["State"] == "running":
            stats = docker.get(
                f"{DOCKER}/containers/{c['Id']}/stats", params={"stream": "false"}, timeout=DELAI
            )
            stats.raise_for_status()
            mesures = stats.json()
            fiche["cpu_pourcent"] = round(pourcentage_cpu(mesures), 2)
            fiche["memoire_mo"] = round(mesures["memory_stats"].get("usage", 0) / 1024 / 1024, 1)
        conteneurs.append(fiche)
    return conteneurs


def releve_netbox(netbox: requests.Session) -> dict:
    statut = netbox.get(f"{NETBOX}/api/status/", timeout=DELAI)
    statut.raise_for_status()
    version = statut.json().get("netbox-version")

    # Pagination : on suit « next » jusqu'au bout.
    compte, annonce = 0, None
    url, params = f"{NETBOX}/api/core/object-types/", {"limit": 50}
    while url:
        page = netbox.get(url, params=params, timeout=DELAI)
        page.raise_for_status()
        donnees = page.json()
        annonce = donnees["count"]
        compte += len(donnees["results"])
        url, params = donnees["next"], None  # « next » contient déjà les paramètres
    return {"version": version, "types_objets": compte, "types_objets_annonces": annonce}


def main() -> None:
    docker = requests.Session()
    netbox = requests.Session()
    netbox.headers.update({"Authorization": f"Bearer {jeton_netbox()}", "Accept": "application/json"})

    try:
        conteneurs = releve_docker(docker)
    except requests.RequestException as erreur:
        sys.exit(f"API Docker injoignable sur {DOCKER} ({type(erreur).__name__}). "
                 "Lancez l'environnement : docker compose up -d")
    try:
        infos_netbox = releve_netbox(netbox)
    except requests.RequestException as erreur:
        sys.exit(f"NetBox injoignable ou token refusé sur {NETBOX} ({type(erreur).__name__}).")

    inventaire = {
        "date": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "conteneurs": conteneurs,
        "netbox": infos_netbox,
    }
    with open(FICHIER, "w", encoding="utf-8") as fichier:
        json.dump(inventaire, fichier, indent=2, ensure_ascii=False)

    print(f"Relevé du {inventaire['date']}")
    print(f"{len(conteneurs)} conteneur(s) :")
    for c in conteneurs:
        mesures = f"  {c['cpu_pourcent']:5.1f} % CPU  {c['memoire_mo']:7.1f} Mo" if "cpu_pourcent" in c else ""
        print(f"  {c['nom']:<25} {c['image']:<20} {c['etat']:<10}{mesures}")
    print(f"NetBox {infos_netbox['version']} : {infos_netbox['types_objets']} types d'objets "
          f"(NetBox en annonce {infos_netbox['types_objets_annonces']})")
    print(f"Écrit dans {FICHIER}")


if __name__ == "__main__":
    main()
