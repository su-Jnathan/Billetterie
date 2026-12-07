from .permissions import est_controleur, est_gerant


def roles(request):
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {"est_gerant": False, "est_controleur": False}
    return {"est_gerant": est_gerant(user), "est_controleur": est_controleur(user)}
