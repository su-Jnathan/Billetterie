"""F1 – Page « Importer » (gérant uniquement)."""
import re

from django import forms
from django.conf import settings
from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render

from ..models import Import
from ..permissions import gerant_requis
from ..services.envoi import a_envoyer, lancer_envoi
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
                # Aussi quand l'import n'ajoute personne : les billets encore « à envoyer » partent.
                if settings.BILLETTERIE["ENVOI_AUTO_APRES_IMPORT"] and a_envoyer().exists():
                    lance, message = lancer_envoi()
                    (messages.success if lance else messages.warning)(request, message)
                return redirect("rapport_import", pk=imp.pk)
    else:
        form = FormulaireImport()

    derniers = Import.objects.select_related("importe_par")[:10]
    return render(request, "billetterie/importer.html", {"form": form, "derniers": derniers})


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
