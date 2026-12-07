from django.shortcuts import render
from django.urls import path

from .permissions import controleur_requis, gerant_requis
from .views import accueil, importer


def _a_venir(titre, decorateur):
    return decorateur(lambda request: render(request, "billetterie/en_construction.html", {"titre": titre}))


urlpatterns = [
    path("", accueil.accueil, name="accueil"),
    path("suivi/", _a_venir("Suivi", gerant_requis), name="suivi"),
    path("importer/", importer.importer, name="importer"),
    path("importer/modele.xlsx", importer.telecharger_modele, name="modele_import"),
    path("importer/<int:pk>/", importer.rapport_import, name="rapport_import"),
    path("envoi/", _a_venir("Envoi", gerant_requis), name="envoi"),
    path("scan/", _a_venir("Scan", controleur_requis), name="scan"),
]
