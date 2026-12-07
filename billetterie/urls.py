from django.shortcuts import render
from django.urls import path

from .permissions import controleur_requis, gerant_requis
from .views import accueil, envoi, importer, scan


def _a_venir(titre, decorateur):
    return decorateur(lambda request: render(request, "billetterie/en_construction.html", {"titre": titre}))


urlpatterns = [
    path("", accueil.accueil, name="accueil"),
    path("suivi/", _a_venir("Suivi", gerant_requis), name="suivi"),
    path("importer/", importer.importer, name="importer"),
    path("importer/modele.xlsx", importer.telecharger_modele, name="modele_import"),
    path("importer/<int:pk>/", importer.rapport_import, name="rapport_import"),
    path("envoi/", envoi.envoi, name="envoi"),
    path("envoi/apercu/", envoi.apercu, name="apercu_mail"),
    path("envoi/test/", envoi.envoyer_un_test, name="envoyer_test"),
    path("envoi/lancer/", envoi.lancer, name="lancer_envoi"),
    path("envoi/arreter/", envoi.arreter, name="arreter_envoi"),
    path("envoi/progression/", envoi.progression, name="progression_envoi"),
    path("participants/<int:pk>/renvoyer/", envoi.renvoyer, name="renvoyer_billet"),
    path("scan/", scan.scan, name="scan"),
    path("scan/valider/", scan.valider, name="scan_valider"),
    path("scan/compteur/", scan.compteur, name="scan_compteur"),
]
