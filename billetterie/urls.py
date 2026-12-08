from django.urls import path

from .views import accueil, envoi, importer, invitation, scan, suivi, tableau

urlpatterns = [
    path("", accueil.accueil, name="accueil"),
    # Gérant
    path("billet/", tableau.billet, name="billet"),
    path("billet/image.png", tableau.billet_image, name="billet_image"),
    path("suivi/", suivi.suivi, name="suivi"),
    path("suivi/export.xlsx", suivi.exporter, name="exporter"),
    path("importer/", importer.importer, name="importer"),
    path("importer/ajouter/", importer.ajouter, name="ajout_manuel"),
    path("importer/modele.xlsx", importer.telecharger_modele, name="modele_import"),
    path("importer/<int:pk>/", importer.rapport_import, name="rapport_import"),
    path("envoi/", envoi.envoi, name="envoi"),
    path("envoi/apercu/", envoi.apercu, name="apercu_mail"),
    path("envoi/test/", envoi.envoyer_un_test, name="envoyer_test"),
    path("envoi/lancer/", envoi.lancer, name="lancer_envoi"),
    path("envoi/arreter/", envoi.arreter, name="arreter_envoi"),
    path("envoi/progression/", envoi.progression, name="progression_envoi"),
    path("participants/<int:pk>/renvoyer/", envoi.renvoyer, name="renvoyer_billet"),
    path("participants/<int:pk>/suspendre/", suivi.suspendre, name="suspendre_participant"),
    path("participants/<int:pk>/redonner-acces/", suivi.redonner, name="redonner_acces"),
    # Public : invitation animée du participant (lien envoyé dans le mail)
    path("invitation/<str:token>/", invitation.invitation, name="invitation"),
    # Contrôleur (et gérant)
    path("scan/", scan.scan, name="scan"),
    path("scan/valider/", scan.valider, name="scan_valider"),
    path("scan/compteur/", scan.compteur, name="scan_compteur"),
]
