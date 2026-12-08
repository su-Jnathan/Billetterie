"""F4 – Page « Envoi » : aperçu, mail de test, envoi en série, progression, renvoi."""
from django import forms
from django.conf import settings
from django.contrib import messages
from django.db.models import Count, Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_POST
from django_q.tasks import async_task

from ..models import EtatEnvoi, Participant
from ..permissions import gerant_requis
from ..services import envoi as service
from ..services.mails import apercu_html, verifier_modele


class FormulaireTest(forms.Form):
    adresse = forms.EmailField(label="Adresse de test")


def _adresse_gerant(user):
    return user.email or settings.EMAIL_HOST_USER


def etat_json():
    etat = EtatEnvoi.charger()
    S = Participant.StatutMail
    stats = Participant.objects.aggregate(
        a_envoyer=Count("pk", filter=Q(statut_mail=S.A_ENVOYER)),
        envoyes=Count("pk", filter=Q(statut_mail=S.ENVOYE)),
        rejetes=Count("pk", filter=Q(statut_mail=S.REJETE)),
    )
    return {
        "en_cours": etat.en_cours,
        # Avancement de l'envoi en cours (distinct du nombre total de participants « envoyés »)
        "total": etat.total,
        "lot_envoyes": etat.envoyes,
        "echecs": etat.echecs,
        "pourcentage": etat.pourcentage,
        "message": etat.message,
        "reprise_auto": etat.reprise_auto,
        "quota_restant": service.quota_restant(),
        "limite": settings.BILLETTERIE["LIMITE_MAILS_JOUR"],
        "gmail_configure": service.gmail_configure(),
        "maj": timezone.localtime(etat.mis_a_jour_le).strftime("%H:%M:%S") if etat.mis_a_jour_le else "",
        **stats,
    }


@gerant_requis
def envoi(request):
    contexte = {
        "form_test": FormulaireTest(initial={"adresse": _adresse_gerant(request.user)}),
        "avertissements": verifier_modele(),
        "etat": etat_json(),
        "conf": settings.BILLETTERIE,
        "gmail_configure": service.gmail_configure(),
    }
    return render(request, "billetterie/envoi.html", contexte)


@gerant_requis
def progression(request):
    return JsonResponse(etat_json())


@gerant_requis
@require_POST
def lancer(request):
    pret, message = service.preparer_envoi()
    if pret:
        async_task("billetterie.tasks.envoyer_billets_en_attente", task_name="Envoi des billets")
        messages.success(request, message + " Vous pouvez continuer à utiliser le site pendant l'envoi.")
    else:
        messages.warning(request, message)
    return redirect("envoi")


@gerant_requis
@require_POST
def arreter(request):
    service.demander_arret()
    messages.info(request, "Arrêt demandé : l'envoi s'arrête après le mail en cours.")
    return redirect("envoi")


@gerant_requis
@require_POST
def renvoyer(request, pk):
    participant = get_object_or_404(Participant, pk=pk)
    try:
        service.renvoyer_billet(participant, request.user)
    except service.ErreurEnvoi as e:
        messages.error(request, f"Billet de {participant.nom} non renvoyé : {e}")
    else:
        messages.success(request, f"Billet renvoyé à {participant.email} (même code).")
    suivant = request.POST.get("suivant", "")
    interne = suivant.startswith("/") and url_has_allowed_host_and_scheme(
        suivant, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    )
    return redirect(suivant if interne else "suivi")


@gerant_requis
@xframe_options_sameorigin
def apercu(request):
    """Aperçu du billet dans le navigateur : participant fictif, ou réel avec ?participant=<id>."""
    participant = None
    if request.GET.get("participant", "").isdigit():
        participant = get_object_or_404(Participant, pk=int(request.GET["participant"]))
    reponse = HttpResponse(apercu_html(participant))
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
        service.envoyer_test(adresse, request.user)
    except service.ErreurEnvoi as e:
        messages.error(request, str(e))
    else:
        messages.success(
            request,
            f"Mail de test envoyé à {adresse}. Vérifiez qu'il arrive en boîte de réception "
            "(et non en courrier indésirable), sur Gmail et sur iCloud.",
        )
    return redirect("envoi")
