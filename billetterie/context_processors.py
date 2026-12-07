from .permissions import est_controleur, est_gerant


def roles(request):
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {"est_gerant": False, "est_controleur": False, "role_libelle": ""}
    gerant = est_gerant(user)
    if user.is_superuser:
        libelle = "Administrateur"
    elif gerant:
        libelle = "Gérant"
    else:
        libelle = "Contrôleur"
    return {"est_gerant": gerant, "est_controleur": est_controleur(user), "role_libelle": libelle}
