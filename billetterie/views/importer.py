"""F1 – Page « Importer » (gérant uniquement)."""
from django import forms
from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render

from ..models import Import
from ..permissions import gerant_requis
from ..services.excel import FichierInvalide, modele_vide
from ..services.importation import importer_fichier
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
                return redirect("rapport_import", pk=imp.pk)
    else:
        form = FormulaireImport()

    derniers = Import.objects.select_related("importe_par")[:10]
    return render(request, "billetterie/importer.html", {"form": form, "derniers": derniers})


@gerant_requis
def rapport_import(request, pk):
    imp = get_object_or_404(Import, pk=pk)
    lignes_rejet = [l for l in imp.rapport.splitlines() if l.strip()]
    return render(request, "billetterie/rapport_import.html", {"imp": imp, "lignes_rejet": lignes_rejet})


@gerant_requis
def telecharger_modele(request):
    reponse = HttpResponse(
        modele_vide(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    reponse["Content-Disposition"] = 'attachment; filename="modele-participants.xlsx"'
    return reponse
