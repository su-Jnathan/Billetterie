"""F4 – Envoi des billets via Gmail (SMTP).

Garanties :
- un seul envoi en série à la fois (verrou dans EtatEnvoi) ;
- chaque participant passe « envoyé » juste après l'envoi de SON mail : une reprise
  (après limite Gmail, plantage ou arrêt) ne renvoie jamais un billet déjà parti ;
- limite Gmail calculée sur 24 h glissantes à partir du Journal ; arrivé à la limite,
  l'envoi s'arrête proprement et reprend automatiquement le lendemain (tâche planifiée).
"""
import logging
import smtplib
import time
from datetime import timedelta

from django.conf import settings
from django.core.mail import get_connection
from django.db import transaction
from django.utils import timezone

from ..models import EtatEnvoi, Journal, Participant, journaliser
from .mails import construire_message, participant_fictif

logger = logging.getLogger("billetterie.envoi")

ACTIONS_COMPTEES = (Journal.Action.ENVOI, Journal.Action.RENVOI, Journal.Action.ENVOI_TEST)
ERREURS_CONSECUTIVES_MAX = 3
VERROU_EXPIRE_APRES = timedelta(minutes=10)  # un envoi sans nouvelles depuis 10 min est considéré planté


class ErreurEnvoi(Exception):
    pass


class QuotaAtteint(ErreurEnvoi):
    pass


# ---------------------------------------------------------------- outils


def conf():
    return settings.BILLETTERIE


def envois_24h():
    depuis = timezone.now() - timedelta(hours=24)
    return Journal.objects.filter(action__in=ACTIONS_COMPTEES, horodatage__gte=depuis).count()


def quota_restant():
    return max(0, conf()["LIMITE_MAILS_JOUR"] - envois_24h())


def est_erreur_quota(exc):
    """Gmail signale la limite par un code 550 5.4.5 (ou 421 4.7.x / « limit exceeded »)."""
    if not isinstance(exc, smtplib.SMTPException):
        return False
    texte = " ".join(str(a) for a in getattr(exc, "args", ())).lower()
    if isinstance(exc, smtplib.SMTPResponseException):
        texte += " " + (exc.smtp_error.decode(errors="ignore") if isinstance(exc.smtp_error, bytes) else str(exc.smtp_error)).lower()
    return "5.4.5" in texte or "sending limit" in texte or "limit exceeded" in texte or "quota" in texte


MESSAGE_GMAIL_NON_CONFIGURE = (
    "Le compte Gmail d'envoi n'est pas configuré : renseignez GMAIL_ADRESSE et GMAIL_MOT_DE_PASSE_APP "
    "dans le fichier .env, puis redémarrez le site et les tâches de fond."
)
MESSAGE_AUTH = (
    "Gmail refuse la connexion : vérifiez GMAIL_ADRESSE et le mot de passe d'application "
    "dans le fichier .env (validation en 2 étapes requise)."
)


def gmail_configure():
    """Faux seulement pour un vrai envoi SMTP sans identifiants (les tests utilisent un autre moteur)."""
    if settings.EMAIL_BACKEND != "django.core.mail.backends.smtp.EmailBackend":
        return True
    return bool(settings.EMAIL_HOST_USER and settings.EMAIL_HOST_PASSWORD)


def message_erreur_smtp(exc):
    """Traduit une erreur SMTP en message compréhensible pour le gérant.

    Attention : toutes les erreurs SMTP héritent d'OSError ; les cas précis passent donc avant.
    """
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        return MESSAGE_AUTH
    if est_erreur_quota(exc):
        return "Limite d'envoi quotidienne de Gmail atteinte."
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        return "Adresse du destinataire refusée par Gmail."
    if isinstance(exc, smtplib.SMTPResponseException):
        if exc.smtp_code in (530, 534, 535):
            return MESSAGE_AUTH if gmail_configure() else MESSAGE_GMAIL_NON_CONFIGURE
        texte = exc.smtp_error.decode(errors="ignore") if isinstance(exc.smtp_error, bytes) else str(exc.smtp_error)
        return f"Gmail a refusé l'envoi (code {exc.smtp_code}) : {texte.splitlines()[0][:150] if texte else ''}"
    if isinstance(exc, (smtplib.SMTPServerDisconnected, smtplib.SMTPConnectError, ConnectionError, TimeoutError)):
        return "Connexion au serveur Gmail impossible : vérifiez la connexion Internet du serveur."
    if isinstance(exc, OSError):
        return f"Connexion au serveur Gmail impossible ({exc})."
    return f"Erreur d'envoi : {exc}"


def _raison_refus(exc):
    try:
        code, texte = next(iter(exc.recipients.values()))
        texte = texte.decode(errors="ignore") if isinstance(texte, bytes) else str(texte)
        return f"adresse refusée par Gmail ({code} {texte})"[:500]
    except Exception:  # noqa: BLE001
        return "adresse refusée par Gmail"


# ---------------------------------------------------------------- envois unitaires


def envoyer_billet(participant, connexion=None, action=Journal.Action.ENVOI, utilisateur=None):
    """Envoie le billet d'un participant puis le marque « envoyé ». Lève l'erreur SMTP éventuelle."""
    msg, message_id = construire_message(participant, connexion=connexion)
    msg.send()
    maintenant = timezone.now()
    Participant.objects.filter(pk=participant.pk).update(
        statut_mail=Participant.StatutMail.ENVOYE, envoye_le=maintenant, raison_rejet=""
    )
    journaliser(action, participant=participant, utilisateur=utilisateur, message_id=message_id,
                detail=f"Billet envoyé à {participant.email}")
    return message_id


def renvoyer_billet(participant, utilisateur=None):
    """Bouton « Renvoyer le billet » : même code, à l'adresse actuelle du participant."""
    if participant.est_suspendu:
        raise ErreurEnvoi("l'accès de ce participant est suspendu : redonnez-lui l'accès d'abord.")
    if not gmail_configure():
        raise ErreurEnvoi(MESSAGE_GMAIL_NON_CONFIGURE)
    if quota_restant() <= 0:
        raise QuotaAtteint("Limite d'envoi Gmail atteinte : réessayez plus tard.")
    try:
        envoyer_billet(participant, action=Journal.Action.RENVOI, utilisateur=utilisateur)
    except Exception as e:  # noqa: BLE001
        journaliser(Journal.Action.ENVOI_ECHEC, participant=participant, utilisateur=utilisateur,
                    detail=message_erreur_smtp(e))
        raise ErreurEnvoi(message_erreur_smtp(e)) from e


def envoyer_test(destinataire, utilisateur=None):
    """Envoie un mail de test (participant fictif, code inexistant en base) à `destinataire`."""
    if not gmail_configure():
        raise ErreurEnvoi(MESSAGE_GMAIL_NON_CONFIGURE)
    fictif = participant_fictif(nom=(utilisateur.get_full_name() if utilisateur else "") or "Camille Exemple")
    try:
        msg, message_id = construire_message(fictif, destinataire=destinataire, sujet_prefixe="[TEST] ")
        msg.send()
    except Exception as e:  # noqa: BLE001 – toute erreur est rapportée au gérant
        logger.warning("Échec du mail de test vers %s : %s", destinataire, e)
        raise ErreurEnvoi(message_erreur_smtp(e)) from e
    journaliser(Journal.Action.ENVOI_TEST, utilisateur=utilisateur, message_id=message_id,
                detail=f"Test envoyé à {destinataire}")
    return message_id


# ---------------------------------------------------------------- envoi en série


def a_envoyer():
    return Participant.objects.filter(statut_mail=Participant.StatutMail.A_ENVOYER, suspendu_le__isnull=True)


def lancer_envoi():
    """Pose le verrou et confie l'envoi en série à django-q2. Renvoie (lancé, message)."""
    from django_q.tasks import async_task

    pret, message = preparer_envoi()
    if pret:
        async_task("billetterie.tasks.envoyer_billets_en_attente", task_name="Envoi des billets")
    return pret, message


def preparer_envoi(automatique=False):
    """Pose le verrou d'envoi. Renvoie (True, message) si l'envoi peut démarrer."""
    if not gmail_configure():
        return False, MESSAGE_GMAIL_NON_CONFIGURE
    with transaction.atomic():
        etat = EtatEnvoi.charger()
        maintenant = timezone.now()
        if etat.en_cours and maintenant - etat.mis_a_jour_le < VERROU_EXPIRE_APRES:
            return False, "Un envoi est déjà en cours."
        nombre = a_envoyer().count()
        if nombre == 0:
            if automatique:
                etat.reprise_auto = False
                etat.save()
            return False, "Aucun billet à envoyer : tous les participants valides ont déjà reçu le leur."
        if quota_restant() <= 0:
            return False, "Limite d'envoi Gmail atteinte : l'envoi reprendra automatiquement."
        etat.en_cours = True
        etat.arret_demande = False
        etat.reprise_auto = False
        etat.total = nombre
        etat.envoyes = 0
        etat.echecs = 0
        etat.demarre_le = maintenant
        etat.message = "Envoi en cours…"
        etat.save()
    return True, f"Envoi lancé : {nombre} billet(s) à envoyer."


def _maj_etat(**champs):
    EtatEnvoi.objects.filter(pk=1).update(mis_a_jour_le=timezone.now(), **champs)


def executer_envoi():
    """Boucle d'envoi (exécutée en tâche de fond par django-q2). Le verrou doit être posé."""
    pause = conf()["PAUSE_ENTRE_MAILS"]
    tentes = set()  # participants mis de côté pendant cet envoi
    essais = {}
    envoyes = echecs = erreurs_consecutives = 0
    connexion = None
    fin = "Envoi terminé."

    try:
        while True:
            etat = EtatEnvoi.charger()
            if etat.arret_demande:
                fin = "Envoi arrêté à la demande du gérant. Les billets restants partiront au prochain envoi."
                break
            if quota_restant() <= 0:
                raise QuotaAtteint()

            participant = a_envoyer().exclude(pk__in=tentes).order_by("pk").first()
            if participant is None:
                break

            if connexion is None:
                connexion = get_connection()
                connexion.open()
            try:
                envoyer_billet(participant, connexion=connexion)
            except Exception as e:  # noqa: BLE001
                if est_erreur_quota(e):
                    raise QuotaAtteint() from e
                if isinstance(e, smtplib.SMTPRecipientsRefused):
                    # Refus définitif de l'adresse : le participant passe « rejeté ».
                    Participant.objects.filter(pk=participant.pk).update(
                        statut_mail=Participant.StatutMail.REJETE, raison_rejet=_raison_refus(e)
                    )
                    journaliser(Journal.Action.ENVOI_ECHEC, participant=participant, detail=_raison_refus(e))
                    tentes.add(participant.pk)
                    echecs += 1
                    erreurs_consecutives = 0
                else:
                    # Erreur passagère : reconnexion et nouvel essai ; au 2e échec, le participant
                    # est mis de côté (il reste « à envoyer » et repartira au prochain envoi).
                    erreurs_consecutives += 1
                    essais[participant.pk] = essais.get(participant.pk, 0) + 1
                    logger.warning("Échec d'envoi à %s : %s", participant.email, e)
                    journaliser(Journal.Action.ENVOI_ECHEC, participant=participant, detail=message_erreur_smtp(e))
                    _fermer(connexion)
                    connexion = None
                    if essais[participant.pk] >= 2:
                        tentes.add(participant.pk)
                        echecs += 1
                    if erreurs_consecutives >= ERREURS_CONSECUTIVES_MAX:
                        fin = f"Envoi interrompu après {erreurs_consecutives} erreurs : {message_erreur_smtp(e)}"
                        break
                _maj_etat(echecs=echecs)
                continue

            erreurs_consecutives = 0
            envoyes += 1
            _maj_etat(envoyes=envoyes)
            if pause and a_envoyer().exclude(pk__in=tentes).exists():
                time.sleep(pause)

    except QuotaAtteint:
        limite = conf()["LIMITE_MAILS_JOUR"]
        journaliser(Journal.Action.QUOTA, detail=f"Limite de {limite} mails sur 24 h atteinte après {envoyes} envoi(s).")
        _maj_etat(
            en_cours=False, envoyes=envoyes, echecs=echecs, quota_atteint_le=timezone.now(), reprise_auto=True,
            message=(f"Limite Gmail atteinte ({limite} mails sur 24 h). {a_envoyer().count()} billet(s) en attente : "
                     "l'envoi reprendra automatiquement dès que possible, sans doublon."),
        )
        return
    except Exception as e:  # noqa: BLE001 – ne jamais laisser le verrou posé
        logger.exception("Envoi en série interrompu")
        fin = f"Envoi interrompu : {message_erreur_smtp(e)}"
    finally:
        _fermer(connexion)

    restants = a_envoyer().count()
    if restants and fin == "Envoi terminé.":
        fin = f"Envoi terminé : {restants} billet(s) n'ont pas pu partir (voir le journal), relancez l'envoi."
    _maj_etat(en_cours=False, envoyes=envoyes, echecs=echecs, message=fin)


def _fermer(connexion):
    if connexion is not None:
        try:
            connexion.close()
        except Exception:  # noqa: BLE001
            pass


def demander_arret():
    _maj_etat(arret_demande=True, message="Arrêt demandé…")


def reprendre_si_besoin():
    """Tâche planifiée : relance l'envoi interrompu par la limite Gmail dès que le quota le permet."""
    etat = EtatEnvoi.charger()
    if not etat.reprise_auto or quota_restant() <= 0:
        return False
    pret, _ = preparer_envoi(automatique=True)
    if pret:
        executer_envoi()
    return pret
