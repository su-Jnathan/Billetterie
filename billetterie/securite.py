"""Protections transverses : limite des tentatives de connexion et politique de sécurité du contenu (CSP).

Force brute : chaque échec de connexion est inscrit au Journal (identifiant + adresse IP).
    - 5 échecs pour un même identifiant depuis une même adresse en 15 min → ce couple est bloqué ;
    - 20 échecs depuis une même adresse en 15 min, tous identifiants confondus → l'adresse est bloquée.
Le blocage vise l'adresse de l'attaquant : le contrôleur reste connectable depuis son téléphone.
Le compteur est en base (et non en mémoire) : il est commun aux 3 processus Gunicorn.
"""
import ipaddress
from datetime import timedelta

from django import forms
from django.contrib.admin.forms import AdminAuthenticationForm
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.signals import user_login_failed
from django.dispatch import receiver
from django.utils import timezone

FENETRE = timedelta(minutes=15)
MAX_ECHECS_COMPTE = 5
MAX_ECHECS_ADRESSE = 20
MESSAGE_BLOCAGE = "Trop de tentatives de connexion. Réessayez dans 15 minutes."

PROXYS_DE_CONFIANCE = {"127.0.0.1", "::1"}  # Nginx, sur la même machine (deploy/nginx-billetterie.conf)


def adresse_client(request):
    """Adresse IP du visiteur. Derrière Nginx, la dernière valeur de X-Forwarded-For (écrite par Nginx) ;
    sinon REMOTE_ADDR. Un X-Forwarded-For envoyé directement par un visiteur est ignoré."""
    distante = request.META.get("REMOTE_ADDR", "")
    transmise = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if distante in PROXYS_DE_CONFIANCE and transmise:
        candidate = transmise.split(",")[-1].strip()
        try:
            return str(ipaddress.ip_address(candidate))
        except ValueError:
            pass
    return distante or None


def _detail(identifiant):
    return f"Identifiant : {(identifiant or '')[:150]}"


def _echecs_recents(**filtres):
    from .models import Journal

    return Journal.objects.filter(
        action=Journal.Action.CONNEXION_ECHEC, horodatage__gte=timezone.now() - FENETRE, **filtres
    ).count()


def connexion_bloquee(request, identifiant):
    ip = adresse_client(request)
    return (
        _echecs_recents(adresse_ip=ip, detail=_detail(identifiant)) >= MAX_ECHECS_COMPTE
        or _echecs_recents(adresse_ip=ip) >= MAX_ECHECS_ADRESSE
    )


def noter_echec(request, identifiant):
    from .models import Journal, journaliser

    journaliser(Journal.Action.CONNEXION_ECHEC, adresse_ip=adresse_client(request), detail=_detail(identifiant))


@receiver(user_login_failed, dispatch_uid="billetterie_noter_echec_connexion")
def _sur_echec_connexion(sender, credentials, request=None, **kwargs):
    if request is not None:
        noter_echec(request, credentials.get("username", ""))


class _ProtectionForceBrute:
    def clean(self):
        identifiant = self.cleaned_data.get("username")
        if self.request is not None and identifiant and connexion_bloquee(self.request, identifiant):
            noter_echec(self.request, identifiant)  # chaque essai pendant le blocage le prolonge
            raise forms.ValidationError(MESSAGE_BLOCAGE, code="bloque")
        return super().clean()


class FormulaireConnexion(_ProtectionForceBrute, AuthenticationForm):
    """Formulaire de /connexion/."""


class FormulaireConnexionAdmin(_ProtectionForceBrute, AdminAuthenticationForm):
    """Formulaire de /admin/login/."""


# --- Content-Security-Policy ---
# Aucun script en ligne dans les gabarits (ni dans l'admin Django) : seuls les fichiers de /static/ s'exécutent.
# Styles en ligne autorisés (attributs style="…" des gabarits et de html5-qrcode).
CSP = "; ".join([
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob:",
    "font-src 'self'",
    "connect-src 'self'",
    "media-src 'self' blob:",
    "frame-src 'self'",
    "frame-ancestors 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
])


class PolitiqueContenuMiddleware:
    """Ajoute l'en-tête CSP à toutes les réponses qui n'en définissent pas déjà une (l'aperçu du mail a la sienne)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        reponse = self.get_response(request)
        reponse.headers.setdefault("Content-Security-Policy", CSP)
        return reponse
