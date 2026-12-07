"""Sauvegarde de la base SQLite.

Utilise l'API de sauvegarde à chaud de SQLite sur une connexion dédiée : la copie est
cohérente même si des scans ou des envois écrivent pendant la sauvegarde.
"""
import sqlite3
from pathlib import Path

from django.conf import settings
from django.db import connection
from django.utils import timezone

GARDER = 30  # nombre de sauvegardes conservées


def sauvegarder(dossier=None, garder=GARDER):
    dossier = Path(dossier or settings.BILLETTERIE["DOSSIER_SAUVEGARDES"])
    dossier.mkdir(parents=True, exist_ok=True)
    destination = dossier / f"db-{timezone.localtime():%Y%m%d-%H%M%S}.sqlite3"

    source = sqlite3.connect(str(connection.settings_dict["NAME"]), timeout=30)
    cible = sqlite3.connect(str(destination))
    try:
        source.backup(cible, pages=256, sleep=0.05)
    finally:
        cible.close()
        source.close()

    anciennes = sorted(dossier.glob("db-*.sqlite3"))[:-garder] if garder else []
    for fichier in anciennes:
        fichier.unlink(missing_ok=True)
    return destination
