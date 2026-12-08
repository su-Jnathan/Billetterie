"""F6 – Page de scan (téléphone du contrôleur) et API de validation."""
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from ..permissions import controleur_requis
from ..services.scan import nombre_attendus, nombre_entrees, valider_billet


@controleur_requis
@never_cache
def scan(request):
    return render(request, "billetterie/scan.html", {
        "entrees": nombre_entrees(),
        "total": nombre_attendus(),
    })


@controleur_requis
@require_POST
@never_cache
def valider(request):
    resultat = valider_billet(request.POST.get("code", ""), request.user)
    return JsonResponse({
        "statut": resultat.statut,
        "titre": resultat.titre,
        "nom": resultat.nom,
        "detail": resultat.detail,
        "entrees": nombre_entrees(),
    })


@controleur_requis
@require_GET
@never_cache
def compteur(request):
    return JsonResponse({"entrees": nombre_entrees(), "total": nombre_attendus()})
