"""Page d'aperçu du billet (gérant)."""
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.cache import never_cache

from ..models import Participant
from ..permissions import gerant_requis
from ..services.mails import billet_png_participant, participant_fictif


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
