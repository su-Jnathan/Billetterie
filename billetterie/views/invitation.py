"""Page publique « Votre invitation » : animation puis billet du participant avec son QR code.

L'adresse /invitation/<code>/ reprend le code aléatoire du billet (module `secrets`, ~79 bits) :
c'est déjà l'identifiant non devinable du participant, jamais son identifiant numérique.
Quiconque a ce lien voit le QR code, exactement comme quiconque a le mail du billet.
"""
from django.http import Http404
from django.shortcuts import render
from django.views.decorators.http import require_GET

from ..models import LONGUEUR_CODE, Participant
from ..services.billets import qr_data_uri


@require_GET
def invitation(request, token):
    participant = None
    if len(token) == LONGUEUR_CODE:
        participant = Participant.objects.filter(code=token, suspendu_le__isnull=True).only("nom", "code").first()
    if participant is None:
        # Code inconnu, ou accès suspendu : la page n'existe pas.
        raise Http404("Invitation introuvable.")
    reponse = render(request, "billetterie/invitation_reveal.html", {
        "nom_invite": participant.nom,
        # Même fonction et même contenu que le QR du billet : uniquement le code.
        "qr_code_src": qr_data_uri(participant.code),
    })
    reponse["X-Robots-Tag"] = "noindex, nofollow"
    reponse["Referrer-Policy"] = "no-referrer"  # le code ne part pas dans l'en-tête Referer
    reponse["Cache-Control"] = "private, no-store"
    return reponse
