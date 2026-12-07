from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect

from ..permissions import est_controleur, est_gerant


@login_required
def accueil(request):
    """Envoie chacun vers sa page : le gérant vers le tableau de bord, le contrôleur vers le scan."""
    if est_gerant(request.user):
        return redirect("tableau_de_bord")
    if est_controleur(request.user):
        return redirect("scan")
    raise PermissionDenied("Ce compte n'a aucun rôle : demandez au gérant de l'ajouter à un groupe.")
