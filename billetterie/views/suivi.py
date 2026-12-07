"""F5 – Tableau de suivi et export Excel (gérant uniquement)."""
from datetime import timedelta

from django.conf import settings
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone

from ..models import Participant
from ..permissions import gerant_requis
from ..services.excel import exporter_participants

S = Participant.StatutMail
FILTRES_STATUT = {
    "a_envoyer": ("À envoyer", lambda limite: Q(statut_mail=S.A_ENVOYER)),
    "envoye": ("Envoyé (moins de 24 h)", lambda limite: Q(statut_mail=S.ENVOYE, envoye_le__gt=limite)),
    "recu": ("Reçu (envoyé, sans rebond depuis 24 h)", lambda limite: Q(statut_mail=S.ENVOYE, envoye_le__lte=limite)),
    "rejete": ("Rejeté", lambda limite: Q(statut_mail=S.REJETE)),
}
FILTRES_ENTREE = {"oui": ("Entrés", Q(entre_le__isnull=False)), "non": ("Pas encore entrés", Q(entre_le__isnull=True))}
PAR_PAGE = 100


def _limite_recu():
    return timezone.now() - timedelta(hours=settings.BILLETTERIE["DELAI_RECU_HEURES"])


def participants_filtres(params):
    qs = Participant.objects.select_related("scanne_par")
    statut = params.get("statut", "")
    if statut in FILTRES_STATUT:
        qs = qs.filter(FILTRES_STATUT[statut][1](_limite_recu()))
    entree = params.get("entree", "")
    if entree in FILTRES_ENTREE:
        qs = qs.filter(FILTRES_ENTREE[entree][1])
    recherche = params.get("q", "").strip()
    if recherche:
        qs = qs.filter(Q(nom__icontains=recherche) | Q(email__icontains=recherche.lower()))
    return qs.order_by("nom", "pk")


def compteurs():
    return Participant.objects.aggregate(
        total=Count("pk"),
        a_envoyer=Count("pk", filter=Q(statut_mail=S.A_ENVOYER)),
        envoyes=Count("pk", filter=Q(statut_mail=S.ENVOYE)),
        rejetes=Count("pk", filter=Q(statut_mail=S.REJETE)),
        entres=Count("pk", filter=Q(entre_le__isnull=False)),
    )


@gerant_requis
def suivi(request):
    qs = participants_filtres(request.GET)
    page = Paginator(qs, PAR_PAGE).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    return render(request, "billetterie/suivi.html", {
        "page": page,
        "compteurs": compteurs(),
        "filtres_statut": [(k, v[0]) for k, v in FILTRES_STATUT.items()],
        "filtres_entree": [(k, v[0]) for k, v in FILTRES_ENTREE.items()],
        "statut": request.GET.get("statut", ""),
        "entree": request.GET.get("entree", ""),
        "q": request.GET.get("q", ""),
        "params": params.urlencode(),
        "url_courante": request.get_full_path(),
    })


@gerant_requis
def exporter(request):
    """Export Excel de toute la liste (ou de la liste filtrée), avec les codes : liste de secours du jour J."""
    qs = participants_filtres(request.GET)
    horodatage = timezone.localtime().strftime("%Y%m%d-%H%M")
    reponse = HttpResponse(
        exporter_participants(qs),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    reponse["Content-Disposition"] = f'attachment; filename="participants-{horodatage}.xlsx"'
    return reponse
