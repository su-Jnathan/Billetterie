"""F4 – Rebonds : lecture IMAP de la boîte Gmail d'envoi.

Toutes les 15 minutes, on lit les messages d'erreur de livraison (« Delivery Status
Notification ») des derniers jours, on retrouve le participant concerné et on le passe
« rejeté » avec la raison.

Rapprochement, dans l'ordre :
1. par le Message-ID du mail d'origine (cité dans le rebond), à condition que ce soit
   bien le DERNIER envoi à ce participant (un vieux rebond ne doit pas rejeter un billet
   renvoyé depuis à une adresse corrigée) ;
2. sinon par l'adresse en échec (X-Failed-Recipients / Final-Recipient), si le
   participant est « envoyé » à cette adresse.
Le traitement est idempotent : relire un rebond déjà traité ne change rien.
"""
import email
import email.policy
import imaplib
import logging
import re
from dataclasses import dataclass, field
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from ..models import Journal, Participant, journaliser

logger = logging.getLogger("billetterie.rebonds")

JOURS_A_RELIRE = 4
CRITERE_IMAP = '(SINCE "{date}" OR FROM "mailer-daemon" FROM "postmaster")'
ACTIONS_ENVOI = (Journal.Action.ENVOI, Journal.Action.RENVOI)
RE_EMAIL = re.compile(r"[\w.!#$%&'*+/=?^`{|}~-]+@[\w-]+(?:\.[\w-]+)+")

STATUTS = {
    "5.1.1": "boîte mail inexistante",
    "5.1.2": "domaine inexistant",
    "5.1.10": "adresse inexistante",
    "5.2.1": "boîte mail désactivée",
    "5.2.2": "boîte mail pleine",
    "5.4.1": "adresse refusée par le serveur destinataire",
    "5.4.4": "domaine injoignable",
    "5.7.1": "refusé par le serveur destinataire (filtrage)",
}


@dataclass
class Rebond:
    destinataires: list = field(default_factory=list)
    message_id: str = ""
    raison: str = "mail rejeté par le serveur destinataire"
    definitif: bool = True


def _texte(partie):
    try:
        contenu = partie.get_content()
    except (KeyError, LookupError, AttributeError):
        contenu = partie.get_payload(decode=True) or b""
    if isinstance(contenu, bytes):
        contenu = contenu.decode("utf-8", errors="ignore")
    return contenu if isinstance(contenu, str) else ""


def _adresse(valeur):
    trouve = RE_EMAIL.search(valeur or "")
    return trouve.group(0).lower() if trouve else ""


def _lire_entetes_origine(partie):
    """Message-ID du mail d'origine, depuis une partie message/rfc822 ou text/rfc822-headers."""
    if partie.get_content_type() == "message/rfc822":
        charge = partie.get_payload()
        origine = charge[0] if isinstance(charge, list) else charge
        return (origine.get("Message-ID") or "").strip() if origine is not None else ""
    entetes = email.message_from_string(_texte(partie), policy=email.policy.default)
    return (entetes.get("Message-ID") or "").strip()


def est_rebond(msg):
    expediteur = (msg.get("From") or "").lower()
    sujet = (msg.get("Subject") or "").lower()
    return (
        msg.get_content_type() == "multipart/report"
        or "mailer-daemon" in expediteur
        or "postmaster" in expediteur
        or "delivery status notification" in sujet
        or "undeliver" in sujet
        or "non remis" in sujet
    )


def analyser_rebond(brut):
    """Analyse un message brut (octets). Renvoie un Rebond, ou None si ce n'en est pas un."""
    msg = email.message_from_bytes(brut, policy=email.policy.default)
    if not est_rebond(msg):
        return None

    rebond = Rebond()
    statut = diagnostic = ""
    # Gmail ajoute X-Failed-Recipients aux échecs définitifs (pas aux simples retards).
    for valeur in msg.get_all("X-Failed-Recipients") or []:
        for morceau in str(valeur).split(","):
            if _adresse(morceau):
                rebond.destinataires.append(_adresse(morceau))
    echec_constate = bool(rebond.destinataires)
    rapport_dsn = False

    for partie in msg.walk():
        type_ = partie.get_content_type()
        if type_ == "message/delivery-status":
            rapport_dsn = True
            blocs = partie.get_payload()
            for bloc in blocs if isinstance(blocs, list) else []:
                # Seul « Action: failed » est un échec ; « delayed » n'est qu'un retard.
                if (bloc.get("Action") or "").strip().lower() != "failed":
                    continue
                echec_constate = True
                destinataire = _adresse(bloc.get("Final-Recipient") or bloc.get("Original-Recipient") or "")
                if destinataire and destinataire not in rebond.destinataires:
                    rebond.destinataires.append(destinataire)
                statut = statut or (bloc.get("Status") or "").strip()
                diagnostic = diagnostic or " ".join((bloc.get("Diagnostic-Code") or "").split())
        elif type_ in ("message/rfc822", "text/rfc822-headers") and not rebond.message_id:
            rebond.message_id = _lire_entetes_origine(partie)

    if not rebond.destinataires and not rebond.message_id:
        return None
    # Sans rapport DSN normalisé, on se fie à X-Failed-Recipients ou à un Message-ID cité.
    rebond.definitif = echec_constate if rapport_dsn else bool(rebond.destinataires or rebond.message_id)
    if statut and not statut.startswith("5"):
        rebond.definitif = False

    libelle = STATUTS.get(statut, "mail rejeté par le serveur destinataire")
    detail = diagnostic.replace("smtp;", "").strip()
    rebond.raison = f"{libelle} ({detail})"[:500] if detail else libelle
    return rebond


def appliquer_rebond(rebond):
    """Passe le participant concerné en « rejeté ». Renvoie le participant, ou None."""
    if not rebond.definitif:
        return None
    participant = None

    if rebond.message_id:
        envoi = (Journal.objects.filter(message_id=rebond.message_id, action__in=ACTIONS_ENVOI)
                 .select_related("participant").first())
        if envoi and envoi.participant:
            dernier = (Journal.objects.filter(participant=envoi.participant, action__in=ACTIONS_ENVOI)
                       .order_by("-horodatage", "-pk").first())
            if dernier and dernier.message_id == rebond.message_id:
                participant = envoi.participant
            else:
                return None  # rebond d'un ancien envoi : le billet a été renvoyé depuis

    if participant is None and rebond.destinataires:
        participant = Participant.objects.filter(
            email__in=rebond.destinataires, statut_mail=Participant.StatutMail.ENVOYE
        ).first()

    if participant is None:
        return None
    mis_a_jour = Participant.objects.filter(pk=participant.pk).exclude(
        statut_mail=Participant.StatutMail.REJETE
    ).update(statut_mail=Participant.StatutMail.REJETE, raison_rejet=rebond.raison)
    if mis_a_jour:
        journaliser(Journal.Action.REBOND, participant=participant, message_id=rebond.message_id,
                    detail=rebond.raison)
        return participant
    return None


def lire_rebonds():
    """Lit la boîte Gmail en IMAP et traite les rebonds. Renvoie le nombre de participants rejetés."""
    utilisateur = settings.EMAIL_HOST_USER
    mot_de_passe = settings.EMAIL_HOST_PASSWORD
    if not utilisateur or not mot_de_passe:
        logger.info("Lecture des rebonds ignorée : compte Gmail non configuré.")
        return 0

    depuis = (timezone.now() - timedelta(days=JOURS_A_RELIRE)).strftime("%d-%b-%Y")
    rejetes = 0
    imap = imaplib.IMAP4_SSL(settings.BILLETTERIE["IMAP_HOTE"])
    try:
        imap.login(utilisateur, mot_de_passe)
        imap.select("INBOX", readonly=True)  # lecture seule : on ne touche pas à la boîte
        statut, donnees = imap.uid("SEARCH", None, CRITERE_IMAP.format(date=depuis))
        if statut != "OK":
            return 0
        for uid in (donnees[0] or b"").split():
            statut, contenu = imap.uid("FETCH", uid, "(BODY.PEEK[])")
            if statut != "OK" or not contenu or not isinstance(contenu[0], tuple):
                continue
            rebond = analyser_rebond(contenu[0][1])
            if rebond and appliquer_rebond(rebond):
                rejetes += 1
    finally:
        try:
            imap.logout()
        except Exception:  # noqa: BLE001
            pass
    if rejetes:
        logger.info("%s participant(s) passé(s) « rejeté » suite à un rebond.", rejetes)
    return rejetes
