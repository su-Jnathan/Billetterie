"""Tâches exécutées en arrière-plan par django-q2 (lancer : python manage.py qcluster)."""
from .services import envoi, rebonds


def envoyer_billets_en_attente():
    """Envoi en série (le verrou a été posé par preparer_envoi)."""
    envoi.executer_envoi()


def reprendre_envoi():
    """Planifiée toutes les 30 min : reprise après la limite Gmail."""
    return envoi.reprendre_si_besoin()


def lire_rebonds():
    """Planifiée toutes les 15 min : lecture IMAP des rebonds."""
    return rebonds.lire_rebonds()


def sauvegarder_base():
    """Planifiée chaque jour : copie de la base SQLite."""
    from .services.sauvegarde import sauvegarder

    return str(sauvegarder())
