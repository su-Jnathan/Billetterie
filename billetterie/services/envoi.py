"""F4 – Envoi des billets via Gmail (SMTP)."""
import logging
import smtplib

from django.core.mail import get_connection

from ..models import Journal, journaliser
from .mails import construire_message, participant_fictif

logger = logging.getLogger("billetterie.envoi")


class ErreurEnvoi(Exception):
    pass


def message_erreur_smtp(exc):
    """Traduit une erreur SMTP en message compréhensible pour le gérant."""
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        return (
            "Gmail refuse la connexion : vérifiez GMAIL_ADRESSE et le mot de passe d'application "
            "dans le fichier .env (validation en 2 étapes requise)."
        )
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        return "Adresse du destinataire refusée par Gmail."
    if isinstance(exc, (smtplib.SMTPServerDisconnected, smtplib.SMTPConnectError, OSError)):
        return f"Connexion au serveur Gmail impossible ({exc})."
    return f"Erreur d'envoi : {exc}"


def envoyer_test(destinataire, utilisateur=None):
    """Envoie un mail de test (participant fictif, code inexistant en base) à `destinataire`."""
    fictif = participant_fictif(nom=(utilisateur.get_full_name() if utilisateur else "") or "Camille Exemple")
    try:
        with get_connection() as connexion:
            msg, message_id = construire_message(
                fictif, destinataire=destinataire, connexion=connexion, sujet_prefixe="[TEST] "
            )
            msg.send()
    except Exception as e:  # noqa: BLE001 – toute erreur est rapportée au gérant
        logger.warning("Échec du mail de test vers %s : %s", destinataire, e)
        raise ErreurEnvoi(message_erreur_smtp(e)) from e
    compter_envoi_du_jour()
    journaliser(
        Journal.Action.ENVOI_TEST, utilisateur=utilisateur, message_id=message_id, detail=f"Test envoyé à {destinataire}"
    )
    return message_id


def compter_envoi_du_jour(nombre=1):
    """Incrémente le compteur quotidien (quota Gmail). Complété au lot 4."""
    from django.db import transaction
    from django.utils import timezone

    from ..models import EtatEnvoi

    with transaction.atomic():
        etat = EtatEnvoi.charger()
        aujourd_hui = timezone.localdate()
        if etat.jour != aujourd_hui:
            etat.jour = aujourd_hui
            etat.envoyes_jour = 0
        etat.envoyes_jour += nombre
        etat.save(update_fields=["jour", "envoyes_jour", "mis_a_jour_le"])
