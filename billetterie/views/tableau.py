"""Tableau de bord du gérant, données JSON des graphiques, page d'aperçu du billet."""
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.cache import never_cache

from ..models import Participant
from ..permissions import gerant_requis
from ..services.mails import billet_png_participant, participant_fictif
from ..services.tableau import calendrier, donnees_tableau


@gerant_requis
def tableau_de_bord(request):
    return render(request, "billetterie/tableau_de_bord.html", {
        "donnees": donnees_tableau(),
        "calendrier": calendrier(),
    })


@gerant_requis
@never_cache
def donnees(request):
    """JSON des graphiques (réservé au gérant)."""
    return JsonResponse(donnees_tableau())


def _participant_demande(request):
    if request.GET.get("participant", "").isdigit():
        return get_object_or_404(Participant, pk=int(request.GET["participant"]))
    return None


@gerant_requis
def billet(request):
    """Aperçu du billet (image identique à celle jointe au mail)."""
    return render(request, "billetterie/billet.html", {"participant": _participant_demande(request)})


@gerant_requis
@never_cache
def billet_image(request):
    """Billet PNG 1600 × 600 : participant réel avec ?participant=<id>, sinon participant fictif."""
    participant = _participant_demande(request) or participant_fictif()
    reponse = HttpResponse(billet_png_participant(participant), content_type="image/png")
    reponse["Content-Disposition"] = f'inline; filename="billet-{participant.code[:4]}.png"'
    return reponse
