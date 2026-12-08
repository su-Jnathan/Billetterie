"""Données du tableau de bord du gérant (vue JSON + rendu initial)."""
from collections import Counter
from datetime import date, datetime, timedelta

from django.conf import settings
from django.db.models import Count, Q
from django.utils import timezone

from ..models import Journal, Participant
from .envoi import envois_24h

JOURS_COURTS = ["Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim"]
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
        "novembre", "décembre"]
JOURS_ENVOIS = 14
HEURES_JOUR_J = range(8, 24)  # 8 h → 23 h


def date_evenement():
    try:
        return date.fromisoformat(settings.BILLETTERIE["DATE_EVENEMENT_ISO"])
    except (KeyError, TypeError, ValueError):
        return None


def horaires():
    """« Parrainage=9H30,Soirée=18H30 » → [("Parrainage", "9H30"), ("Soirée", "18H30")]."""
    brut = settings.BILLETTERIE.get("HORAIRES_EVENEMENT", "")
    return [tuple(p.strip() for p in morceau.split("=", 1)) for morceau in brut.split(",") if "=" in morceau]


def date_longue(jour):
    return f"{jour.day} {MOIS[jour.month - 1]} {jour.year}"


def compteurs():
    S = Participant.StatutMail
    c = Participant.objects.filter(suspendu_le__isnull=True).aggregate(
        total=Count("pk"),
        a_envoyer=Count("pk", filter=Q(statut_mail=S.A_ENVOYER)),
        envoyes=Count("pk", filter=Q(statut_mail=S.ENVOYE)),
        rejetes=Count("pk", filter=Q(statut_mail=S.REJETE)),
        entres=Count("pk", filter=Q(entre_le__isnull=False)),
    )
    return c


def _pourcent(part, total):
    return round(100 * part / total) if total else 0


def barres(c):
    limite = settings.BILLETTERIE["LIMITE_MAILS_JOUR"]
    utilises = envois_24h()
    traites = c["envoyes"] + c["rejetes"]
    return [
        {"cle": "envoi", "libelle": "Progression de l'envoi", "valeur": _pourcent(traites, c["total"]),
         "detail": f"{traites} / {c['total']} billets traités"},
        {"cle": "entree", "libelle": "Taux d'entrée", "valeur": _pourcent(c["entres"], c["total"]),
         "detail": f"{c['entres']} / {c['total']} participants entrés"},
        {"cle": "quota", "libelle": "Quota Gmail (24 h)", "valeur": min(100, _pourcent(utilises, limite)),
         "detail": f"{utilises} / {limite} mails utilisés"},
    ]


def courbe(maintenant=None):
    """Jour J (ou après) : entrées par heure. Avant : billets envoyés par jour (14 derniers jours)."""
    maintenant = maintenant or timezone.now()
    aujourd_hui = timezone.localdate(maintenant)
    jour_j = date_evenement()

    if jour_j and aujourd_hui >= jour_j:
        heures = Counter(
            timezone.localtime(t).hour
            for t in Participant.objects.filter(entre_le__isnull=False).values_list("entre_le", flat=True)
            if timezone.localtime(t).date() == jour_j
        )
        plage = sorted(set(HEURES_JOUR_J) | set(heures))
        return {
            "mode": "entrees",
            "titre": f"Entrées par heure – {jour_j:%d.%m.%Y}",
            "unite": "entrée(s)",
            "points": [{"etiquette": f"{h}h", "valeur": heures.get(h, 0)} for h in plage],
        }

    debut = aujourd_hui - timedelta(days=JOURS_ENVOIS - 1)
    debut_dt = timezone.make_aware(datetime.combine(debut, datetime.min.time()))
    jours = Counter(
        timezone.localtime(t).date()
        for t in Journal.objects.filter(
            action__in=(Journal.Action.ENVOI, Journal.Action.RENVOI), horodatage__gte=debut_dt
        ).values_list("horodatage", flat=True)
    )
    points = []
    for i in range(JOURS_ENVOIS):
        jour = debut + timedelta(days=i)
        points.append({"etiquette": f"{jour:%d/%m}", "valeur": jours.get(jour, 0)})
    return {
        "mode": "envois",
        "titre": f"Billets envoyés par jour ({JOURS_ENVOIS} derniers jours)",
        "unite": "billet(s)",
        "points": points,
    }


def calendrier(maintenant=None):
    """Semaine de l'événement, jour J mis en avant, compte à rebours."""
    jour_j = date_evenement()
    if not jour_j:
        return None
    aujourd_hui = timezone.localdate(maintenant or timezone.now())
    lundi = jour_j - timedelta(days=jour_j.weekday())
    ecart = (jour_j - aujourd_hui).days
    if ecart > 1:
        rebours = f"J-{ecart}"
        rebours_detail = f"Dans {ecart} jours"
    elif ecart == 1:
        rebours, rebours_detail = "J-1", "Demain"
    elif ecart == 0:
        rebours, rebours_detail = "Jour J", "Aujourd'hui"
    else:
        rebours, rebours_detail = "Terminé", f"Il y a {-ecart} jour(s)"
    return {
        "titre": date_longue(jour_j),
        "jours": [
            {"nom": JOURS_COURTS[i], "numero": (lundi + timedelta(days=i)).day,
             "evenement": lundi + timedelta(days=i) == jour_j,
             "aujourdhui": lundi + timedelta(days=i) == aujourd_hui}
            for i in range(7)
        ],
        "rebours": rebours,
        "rebours_detail": rebours_detail,
        "horaires": horaires(),
    }


def donnees_tableau(maintenant=None):
    c = compteurs()
    return {
        "compteurs": c,
        "repartition": {
            "total": c["total"],
            "segments": [
                {"cle": "envoye", "libelle": "Envoyé", "valeur": c["envoyes"]},
                {"cle": "a_envoyer", "libelle": "À envoyer", "valeur": c["a_envoyer"]},
                {"cle": "rejete", "libelle": "Rejeté", "valeur": c["rejetes"]},
            ],
        },
        "barres": barres(c),
        "courbe": courbe(maintenant),
    }
