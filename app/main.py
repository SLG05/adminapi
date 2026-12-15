"""Micro-API d'administration : pilote les conteneurs Docker étiquetés adminapi.managed=true
et tient leur inventaire à jour dans NetBox.

Cohérence Docker / NetBox (il n'y a pas de transaction entre deux API) :
- création : on COMPENSE. Si le démarrage ou NetBox échoue, le conteneur tout juste créé
  est supprimé et l'API répond 502 : on ne laisse pas de conteneur sans fiche d'inventaire ;
- arrêt, démarrage, suppression : on SIGNALE. L'action Docker est faite, l'échec NetBox est
  journalisé et l'API répond 502. definir_statut() recrée une fiche manquante, donc la
  prochaine action sur le conteneur remet NetBox d'accord avec Docker ;
- webhook : la remédiation prime. Le conteneur est redémarré même si NetBox est en panne
  (l'échec est journalisé), car c'est le service qui compte pour l'émetteur d'alertes.
"""

import logging

from fastapi import Depends, FastAPI, Request, Response, status
from fastapi.responses import JSONResponse, PlainTextResponse

from . import docker_client, netbox_client
from .erreurs import Conflit, ErreurAmont, Introuvable
from .modeles import Alerte, Conteneur, ConteneurACreer, ReponseAlerte
from .securite import exiger_admin, exiger_lecteur, exiger_secret_webhook

journal = logging.getLogger("adminapi")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

app = FastAPI(title="API d'administration de conteneurs", version="1.0.0")


# ---- traduction des erreurs métier en HTTP ----------------------------------------------


@app.exception_handler(Introuvable)
def _introuvable(request: Request, erreur: Introuvable):
    return JSONResponse(status_code=404, content={"detail": "Conteneur inconnu ou non géré"})


@app.exception_handler(Conflit)
def _conflit(request: Request, erreur: Conflit):
    return JSONResponse(status_code=409, content={"detail": str(erreur)})


@app.exception_handler(ErreurAmont)
def _amont(request: Request, erreur: ErreurAmont):
    # 502 et pas 500 : ce n'est pas notre API qui est en faute, mais le service derrière.
    journal.error("%s %s : %s", request.method, request.url.path, erreur)
    return JSONResponse(status_code=502, content={"detail": str(erreur)})


# ---- supervision -------------------------------------------------------------------------


@app.get("/health")
def sante() -> dict:
    return {"status": "ok"}


@app.get("/metrics", response_class=PlainTextResponse)
def metriques() -> str:
    comptes = {"running": 0, "exited": 0, **docker_client.compter_par_etat()}
    lignes = [
        "# HELP adminapi_containers Nombre de conteneurs gérés, par état.",
        "# TYPE adminapi_containers gauge",
    ]
    for etat in sorted(comptes):
        lignes.append(f'adminapi_containers{{state="{etat}"}} {comptes[etat]}')
    return "\n".join(lignes) + "\n"


# ---- lecture (TP3) -----------------------------------------------------------------------


@app.get("/containers", response_model=list[Conteneur], dependencies=[Depends(exiger_lecteur)])
def lister():
    return docker_client.lister()


@app.get(
    "/containers/{identifiant}", response_model=Conteneur, dependencies=[Depends(exiger_lecteur)]
)
def lire(identifiant: str):
    return docker_client.lire(identifiant)


# ---- écriture (TP4), NetBox (TP6) --------------------------------------------------------


@app.post(
    "/containers",
    status_code=status.HTTP_201_CREATED,
    response_model=Conteneur,
    dependencies=[Depends(exiger_admin)],
)
def creer(demande: ConteneurACreer):
    identifiant = docker_client.creer(demande.name, demande.image)
    try:
        docker_client.demarrer(identifiant)
        netbox_client.creer(demande.name)
    except (ErreurAmont, Conflit, Introuvable):
        journal.warning("création de %s annulée : suppression du conteneur", demande.name)
        try:
            docker_client.supprimer(identifiant)
        except (ErreurAmont, Introuvable):
            journal.error("compensation impossible : %s reste dans Docker", demande.name)
        raise
    return docker_client.lire(identifiant)


@app.post(
    "/containers/{identifiant}/stop",
    response_model=Conteneur,
    dependencies=[Depends(exiger_admin)],
)
def arreter(identifiant: str):
    conteneur = docker_client.lire(identifiant)  # 404 s'il n'est pas géré
    docker_client.arreter(conteneur["id"])
    netbox_client.definir_statut(conteneur["name"], "offline")
    return docker_client.lire(conteneur["id"])


@app.post(
    "/containers/{identifiant}/start",
    response_model=Conteneur,
    dependencies=[Depends(exiger_admin)],
)
def demarrer(identifiant: str):
    conteneur = docker_client.lire(identifiant)
    docker_client.demarrer(conteneur["id"])
    netbox_client.definir_statut(conteneur["name"], "active")
    return docker_client.lire(conteneur["id"])


@app.delete(
    "/containers/{identifiant}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    dependencies=[Depends(exiger_admin)],
)
def supprimer(identifiant: str):
    conteneur = docker_client.lire(identifiant)
    docker_client.supprimer(conteneur["id"])
    netbox_client.supprimer(conteneur["name"])
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---- webhook (TP7) -----------------------------------------------------------------------


@app.post(
    "/webhooks/alerts",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=ReponseAlerte,
    dependencies=[Depends(exiger_secret_webhook)],
)
def recevoir_alerte(alerte: Alerte):
    conteneur = docker_client.lire(alerte.container)  # 404 s'il n'est pas géré
    if conteneur["state"] == "running":
        return {"container": conteneur["name"], "action": "aucune"}
    try:
        docker_client.demarrer(conteneur["id"])
    except Conflit:  # une autre alerte l'a redémarré entre-temps : idempotent
        return {"container": conteneur["name"], "action": "aucune"}
    journal.info("remédiation : %s redémarré", conteneur["name"])
    try:
        netbox_client.definir_statut(conteneur["name"], "active")
    except ErreurAmont as erreur:
        journal.error("remédiation de %s : NetBox non mis à jour (%s)", conteneur["name"], erreur)
    return {"container": conteneur["name"], "action": "redemarre"}
