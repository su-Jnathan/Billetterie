"""F1 – Page « Importer » : fichier Excel ou ajout manuel (gérant uniquement)."""
import re

from django import forms
from django.conf import settings
from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from ..models import Import
from ..permissions import gerant_requis
from ..services.envoi import a_envoyer, lancer_envoi
from ..services.excel import FichierInvalide, modele_vide
from ..services.importation import AjoutRefuse, ajouter_participant, importer_fichier
from ..services.verification import VerificationImpossible

TAILLE_MAX = 10 * 1024 * 1024  # 10 Mo : largement assez pour quelques milliers de lignes


class FormulaireImport(forms.Form):
    fichier = forms.FileField(label="Fichier Excel (.xlsx)")

    def clean_fichier(self):
        f = self.cleaned_data["fichier"]
        if not f.name.lower().endswith(".xlsx"):
            raise forms.ValidationError("Le fichier doit être au format .xlsx (Excel).")
        if f.size > TAILLE_MAX:
            raise forms.ValidationError("Fichier trop volumineux (10 Mo maximum).")
        return f


class FormulaireAjout(forms.Form):
    nom = forms.CharField(label="Nom", max_length=200)
    email = forms.CharField(label="Email", max_length=254)


def _envoi_automatique(request):
    """Lance l'envoi des billets « à envoyer » si l'envoi automatique est activé."""
    if settings.BILLETTERIE["ENVOI_AUTO_APRES_IMPORT"] and a_envoyer().exists():
        lance, message = lancer_envoi()
        (messages.success if lance else messages.warning)(request, message)


def _page(request, form=None, form_ajout=None):
    derniers = Import.objects.select_related("importe_par")[:10]
    return render(request, "billetterie/importer.html", {
        "form": form or FormulaireImport(),
        "form_ajout": form_ajout or FormulaireAjout(),
        "derniers": derniers,
        "envoi_auto": settings.BILLETTERIE["ENVOI_AUTO_APRES_IMPORT"],
    })


@gerant_requis
def importer(request):
    if request.method == "POST":
        form = FormulaireImport(request.POST, request.FILES)
        if form.is_valid():
            try:
                resultat = importer_fichier(form.cleaned_data["fichier"], request.user)
            except (FichierInvalide, VerificationImpossible) as e:
                messages.error(request, str(e))
            else:
                imp = resultat.import_
                messages.success(
                    request,
                    f"Import terminé : {imp.ajoutes} ajouté(s), {imp.ignores} ignoré(s), {imp.rejetes} rejeté(s).",
                )
                # Aussi quand l'import n'ajoute personne : les billets encore « à envoyer » partent.
                _envoi_automatique(request)
                return redirect("rapport_import", pk=imp.pk)
    else:
        form = FormulaireImport()
    return _page(request, form=form)


@gerant_requis
@require_POST
def ajouter(request):
    form = FormulaireAjout(request.POST)
    if form.is_valid():
        try:
            participant = ajouter_participant(form.cleaned_data["nom"], form.cleaned_data["email"], request.user)
        except (AjoutRefuse, VerificationImpossible) as e:
            form.add_error(None, str(e))
        else:
            messages.success(request, f"{participant.nom} ({participant.email}) a été ajouté.")
            _envoi_automatique(request)
            return redirect("importer")
    return _page(request, form_ajout=form)


RE_LIGNE_RAPPORT = re.compile(r"^Ligne (\d+) : (.*)$")


def lire_rapport(texte):
    """« Ligne 5 : domaine inexistant … » → [{"ligne": 5, "raison": "domaine inexistant …"}]."""
    rejets = []
    for brut in texte.splitlines():
        brut = brut.strip()
        if not brut:
            continue
        trouve = RE_LIGNE_RAPPORT.match(brut)
        rejets.append({"ligne": int(trouve[1]), "raison": trouve[2]} if trouve else {"ligne": "—", "raison": brut})
    return rejets


@gerant_requis
def rapport_import(request, pk):
    imp = get_object_or_404(Import, pk=pk)
    return render(request, "billetterie/rapport_import.html", {"imp": imp, "rejets": lire_rapport(imp.rapport)})


@gerant_requis
def telecharger_modele(request):
    reponse = HttpResponse(
        modele_vide(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    reponse["Content-Disposition"] = 'attachment; filename="modele-participants.xlsx"'
    return reponse
