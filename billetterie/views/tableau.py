"""Tableau de bord du gérant, données JSON des graphiques, page d'aperçu du billet."""
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.cache import never_cache

from ..models import Participant
from ..permissions import gerant_requis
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


@gerant_requis
def billet(request):
    """Aperçu du billet dans le cadre de l'application (iframe vers l'aperçu du mail)."""
    participant = None
    if request.GET.get("participant", "").isdigit():
        participant = get_object_or_404(Participant, pk=int(request.GET["participant"]))
    return render(request, "billetterie/billet.html", {"participant": participant})
