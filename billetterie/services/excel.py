"""Lecture et écriture des fichiers Excel (openpyxl)."""
import unicodedata
from io import BytesIO

from openpyxl import Workbook, load_workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Font

COLONNES_NOM = {"nom", "name", "nomcomplet", "nometprenom", "prenometnom"}
LIGNES_MAX = 20_000  # garde-fou contre un fichier piégé (des millions de lignes vides compressées)
COLONNES_EMAIL = {"email", "e-mail", "mail", "courriel", "adressemail", "adresseemail", "adressee-mail"}


class FichierInvalide(Exception):
    """Le fichier n'est pas un .xlsx lisible ou n'a pas les colonnes attendues."""


def _cle_entete(valeur):
    """« E-mail  » → « e-mail », « Nom » → « nom » : insensible à la casse, aux espaces et aux accents."""
    texte = "".join(str(valeur or "").split()).lower()
    texte = unicodedata.normalize("NFKD", texte)
    return "".join(c for c in texte if not unicodedata.combining(c))


def _texte(valeur):
    if valeur is None:
        return ""
    if isinstance(valeur, float) and valeur.is_integer():
        valeur = int(valeur)
    return str(valeur).strip()


def lire_participants(fichier):
    """Renvoie la liste des (numéro de ligne Excel, nom, email) des lignes non vides."""
    try:
        fichier.seek(0)
        classeur = load_workbook(fichier, read_only=True, data_only=True)
    except Exception as e:  # InvalidFileException, zip corrompu, format inconnu…
        raise FichierInvalide("Fichier illisible : choisissez un fichier Excel au format .xlsx.") from e

    try:
        feuille = classeur.worksheets[0]
        # min_row=1 explicite : le numéro de ligne affiché correspond à celui d'Excel.
        lignes = enumerate(feuille.iter_rows(min_row=1, values_only=True), start=1)
        entetes = None
        for _, valeurs in lignes:
            if any(_texte(v) for v in valeurs):
                entetes = valeurs
                break
        if not entetes:
            raise FichierInvalide("Le fichier est vide.")

        cles = [_cle_entete(v) for v in entetes]
        col_nom = next((i for i, c in enumerate(cles) if c in COLONNES_NOM), None)
        col_email = next((i for i, c in enumerate(cles) if c in COLONNES_EMAIL), None)
        if col_nom is None or col_email is None:
            manquantes = [n for n, c in (("Nom", col_nom), ("Email", col_email)) if c is None]
            raise FichierInvalide(
                f"Colonne(s) introuvable(s) : {', '.join(manquantes)}. "
                "La première ligne doit contenir les titres « Nom » et « Email » "
                "(téléchargez le modèle vide)."
            )

        resultat = []
        largeur = max(col_nom, col_email) + 1
        for numero, valeurs in lignes:
            valeurs = list(valeurs) + [None] * (largeur - len(valeurs))
            nom = _texte(valeurs[col_nom])
            email = _texte(valeurs[col_email])
            if not nom and not email:
                continue
            if len(resultat) >= LIGNES_MAX:
                raise FichierInvalide(
                    f"Fichier trop long : {LIGNES_MAX} lignes maximum. Découpez-le en plusieurs fichiers."
                )
            resultat.append((numero, nom, email))
        return resultat
    finally:
        classeur.close()


def _heure_locale(valeur):
    from django.utils import timezone

    return timezone.localtime(valeur).replace(tzinfo=None) if valeur else None


def _texte_sur(ws, valeur):
    """Cellule de texte, jamais interprétée comme une formule : un nom comme « =HYPERLINK(…) »
    reste du texte dans Excel (injection de formule, CWE-1236)."""
    if not isinstance(valeur, str):
        return valeur
    cellule = WriteOnlyCell(ws, value=valeur)
    cellule.data_type = "s"
    return cellule


def exporter_participants(participants):
    """Liste des participants en .xlsx (sert aussi de liste de secours le jour J)."""
    from ..models import formater_code

    wb = Workbook(write_only=True)
    ws = wb.create_sheet("Participants")
    largeurs = [30, 36, 24, 12, 40, 18, 8, 18, 16, 18]
    for i, largeur in enumerate(largeurs):
        ws.column_dimensions[chr(ord("A") + i)].width = largeur
    ws.append(["Nom", "Email", "Code", "Statut mail", "Raison du rejet", "Envoyé le", "Entré", "Entré le",
               "Scanné par", "Suspendu le"])
    for p in participants.iterator(chunk_size=500):
        ws.append([_texte_sur(ws, v) for v in [
            p.nom,
            p.email,
            formater_code(p.code),
            p.statut_affiche,
            p.raison_rejet,
            _heure_locale(p.envoye_le),
            "oui" if p.entre_le else "non",
            _heure_locale(p.entre_le),
            p.scanne_par.username if p.scanne_par else "",
            _heure_locale(p.suspendu_le),
        ]])
    tampon = BytesIO()
    wb.save(tampon)
    return tampon.getvalue()


def modele_vide():
    """Modèle .xlsx vide à télécharger (colonnes Nom et Email)."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Participants"
    ws.append(["Nom", "Email"])
    for cellule in ws[1]:
        cellule.font = Font(bold=True)
    ws.column_dimensions["A"].width = 32
    ws.column_dimensions["B"].width = 40
    ws.freeze_panes = "A2"
    tampon = BytesIO()
    wb.save(tampon)
    return tampon.getvalue()
