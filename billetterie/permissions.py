"""Accès par rôle : groupes « Gérant » et « Contrôleur »."""
from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied

GROUPE_GERANT = "Gérant"
GROUPE_CONTROLEUR = "Contrôleur"


def est_gerant(user):
    if not user.is_authenticated:
        return False
    return user.is_superuser or user.groups.filter(name=GROUPE_GERANT).exists()


def est_controleur(user):
    """Le gérant peut aussi scanner ; le contrôleur ne peut faire que ça."""
    if not user.is_authenticated:
        return False
    return est_gerant(user) or user.groups.filter(name=GROUPE_CONTROLEUR).exists()


def _exiger(test):
    def decorateur(vue):
        @wraps(vue)
        def enveloppe(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            if not test(request.user):
                raise PermissionDenied("Accès réservé.")
            return vue(request, *args, **kwargs)

        return enveloppe

    return decorateur


gerant_requis = _exiger(est_gerant)
controleur_requis = _exiger(est_controleur)
