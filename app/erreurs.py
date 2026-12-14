"""Exceptions métier, traduites en codes HTTP dans main.py."""


class Introuvable(Exception):
    """Conteneur inconnu ou non géré par l'API (404)."""


class Conflit(Exception):
    """Demande incompatible avec l'état actuel (409)."""


class ErreurAmont(Exception):
    """Docker ou NetBox ne répond pas ou répond mal (502)."""
