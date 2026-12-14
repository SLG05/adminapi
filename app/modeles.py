"""Modèles pydantic : ce que l'API reçoit et ce qu'elle renvoie."""

from typing import Literal

from pydantic import BaseModel, Field

from .config import MOTIF_NOM

ImageAutorisee = Literal["nginx:alpine", "redis:alpine", "httpd:alpine"]


class Conteneur(BaseModel):
    id: str = Field(description="Identifiant Docker complet (64 caractères)")
    name: str
    image: str
    state: str = Field(description="État Docker : running, exited, created…")


class ConteneurACreer(BaseModel):
    name: str = Field(pattern=MOTIF_NOM, examples=["web1"])
    image: ImageAutorisee


class Alerte(BaseModel):
    alert: Literal["container_down"]
    container: str = Field(pattern=MOTIF_NOM, examples=["web1"])


class ReponseAlerte(BaseModel):
    container: str
    action: Literal["redemarre", "aucune"]
