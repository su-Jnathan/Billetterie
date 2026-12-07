"""Outils communs aux tests."""
from io import BytesIO, StringIO

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from openpyxl import Workbook

from billetterie.permissions import GROUPE_CONTROLEUR, GROUPE_GERANT

MOT_DE_PASSE = "Mot-de-passe-test-2026"


def creer_roles():
    call_command("init_roles", stdout=StringIO())


def creer_utilisateur(identifiant, groupe=None, **extra):
    User = get_user_model()
    user = User.objects.create_user(identifiant, password=MOT_DE_PASSE, **extra)
    if groupe:
        g, _ = Group.objects.get_or_create(name=groupe)
        user.groups.add(g)
    return user


def creer_gerant(identifiant="gerant", email="gerant@example.com"):
    return creer_utilisateur(identifiant, GROUPE_GERANT, email=email, is_staff=True)


def creer_controleur(identifiant="porte1"):
    return creer_utilisateur(identifiant, GROUPE_CONTROLEUR)


def fichier_excel(lignes, entetes=("Nom", "Email"), nom="participants.xlsx"):
    """Construit un .xlsx en mémoire et le renvoie comme fichier téléversable."""
    from django.core.files.uploadedfile import SimpleUploadedFile

    wb = Workbook()
    ws = wb.active
    ws.append(list(entetes))
    for ligne in lignes:
        ws.append(list(ligne))
    tampon = BytesIO()
    wb.save(tampon)
    return SimpleUploadedFile(
        nom,
        tampon.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
