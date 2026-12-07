"""F4 – Page « Envoi » : aperçu, mail de test, envoi en série, progression, renvoi."""
from django import forms
from django.conf import settings
from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from ..models import EtatEnvoi
from ..permissions import gerant_requis
from ..services.envoi import ErreurEnvoi, envoyer_test
from ..services.mails import apercu_html, verifier_modele


class FormulaireTest(forms.Form):
    adresse = forms.EmailField(label="Adresse de test")


def _adresse_gerant(user):
    return user.email or settings.EMAIL_HOST_USER


@gerant_requis
def envoi(request):
    contexte = {
        "form_test": FormulaireTest(initial={"adresse": _adresse_gerant(request.user)}),
        "avertissements": verifier_modele(),
        "etat": EtatEnvoi.charger(),
        "conf": settings.BILLETTERIE,
        "gmail_configure": bool(settings.EMAIL_HOST_USER and settings.EMAIL_HOST_PASSWORD),
    }
    return render(request, "billetterie/envoi.html", contexte)


@gerant_requis
def apercu(request):
    """Aperçu du mail dans le navigateur, avec un participant fictif."""
    reponse = HttpResponse(apercu_html())
    reponse["Content-Security-Policy"] = "script-src 'none'"
    return reponse


@gerant_requis
@require_POST
def envoyer_un_test(request):
    form = FormulaireTest(request.POST)
    if not form.is_valid():
        messages.error(request, "Adresse de test invalide.")
        return redirect("envoi")
    adresse = form.cleaned_data["adresse"]
    try:
        envoyer_test(adresse, request.user)
    except ErreurEnvoi as e:
        messages.error(request, str(e))
    else:
        messages.success(
            request,
            f"Mail de test envoyé à {adresse}. Vérifiez qu'il arrive en boîte de réception "
            "(et non en courrier indésirable), sur Gmail et sur iCloud.",
        )
    return redirect("envoi")
