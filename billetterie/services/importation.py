"""F1 – Import du fichier Excel des participants, ajout manuel et suspension d'un participant.

Ordre des opérations :
1. lecture du fichier (colonnes Nom / Email) ;
2. test de connexion DNS : sans réseau, l'import s'arrête sans rien enregistrer ;
3. vérification de chaque ligne (format, domaine, doublons) ;
4. enregistrement de l'import et des nouveaux participants en une seule transaction.
"""
from dataclasses import dataclass, field

from django.db import transaction
from django.utils import timezone

from ..models import Import, Journal, Participant, journaliser
from .excel import lire_participants
from .verification import VerificateurEmails


@dataclass
class Rejet:
    ligne: int
    raison: str

    def __str__(self):
        return f"Ligne {self.ligne} : {self.raison}"


@dataclass
class ResultatImport:
    import_: Import
    rejets: list = field(default_factory=list)
    ignores: list = field(default_factory=list)


def importer_fichier(fichier, utilisateur):
    """Importe le fichier et renvoie un ResultatImport.

    Lève FichierInvalide (fichier illisible, colonnes absentes)
    ou VerificationImpossible (pas de connexion) sans rien enregistrer.
    """
    lignes = lire_participants(fichier)

    verificateur = VerificateurEmails()
    verificateur.verifier_connexion()

    existants = set(Participant.objects.values_list("email", flat=True))
    vus = {}
    a_creer, rejets, ignores = [], [], []

    for numero, nom, email_brut in lignes:
        email, raison = verificateur.verifier(email_brut)
        if raison:
            rejets.append(Rejet(numero, raison))
            continue
        if not nom:
            rejets.append(Rejet(numero, f"nom manquant : {email}"))
            continue
        if email in existants:
            ignores.append(Rejet(numero, f"déjà importé : {email}"))
            continue
        if email in vus:
            ignores.append(Rejet(numero, f"doublon de la ligne {vus[email]} : {email}"))
            continue
        vus[email] = numero
        a_creer.append((nom[:200], email))

    rapport = "\n".join(str(r) for r in rejets)

    with transaction.atomic():
        imp = Import(
            importe_par=utilisateur,
            ajoutes=0,
            ignores=len(ignores),
            rejetes=len(rejets),
            rapport=rapport,
        )
        fichier.seek(0)
        imp.fichier.save(getattr(fichier, "name", "participants.xlsx"), fichier, save=False)
        imp.save()

        ajoutes = 0
        for nom, email in a_creer:
            # get_or_create : protège d'un import lancé en parallèle (l'email reste unique).
            _, cree = Participant.objects.get_or_create(
                email=email, defaults={"nom": nom, "import_origine": imp}
            )
            if cree:
                ajoutes += 1
            else:
                ignores.append(Rejet(0, f"déjà importé : {email}"))
        imp.ajoutes = ajoutes
        imp.ignores = len(ignores)
        imp.save(update_fields=["ajoutes", "ignores"])

        journaliser(
            Journal.Action.IMPORT,
            utilisateur=utilisateur,
            detail=f"{imp.fichier.name} : {imp.ajoutes} ajoutés, {imp.ignores} ignorés, {imp.rejetes} rejetés",
        )

    return ResultatImport(import_=imp, rejets=rejets, ignores=ignores)


class AjoutRefuse(Exception):
    """Ajout manuel refusé (nom manquant, adresse invalide ou déjà inscrite) : message pour le gérant."""


def ajouter_participant(nom, email_brut, utilisateur):
    """Ajoute un participant à la main, avec les mêmes contrôles qu'une ligne du fichier Excel.

    Lève AjoutRefuse, ou VerificationImpossible (pas de connexion), sans rien enregistrer.
    """
    nom = " ".join((nom or "").split())[:200]
    if not nom:
        raise AjoutRefuse("Le nom est obligatoire.")
    verificateur = VerificateurEmails()
    verificateur.verifier_connexion()
    email, raison = verificateur.verifier(email_brut)
    if raison:
        raise AjoutRefuse(f"Adresse refusée : {raison}.")
    with transaction.atomic():
        participant, cree = Participant.objects.get_or_create(email=email, defaults={"nom": nom})
        if not cree and participant.est_suspendu:
            raise AjoutRefuse(f"{email} ({participant.nom}) a son accès suspendu : redonnez-lui l'accès depuis la page Suivi.")
        if not cree:
            raise AjoutRefuse(f"{email} est déjà inscrit (au nom de {participant.nom}).")
        journaliser(Journal.Action.AJOUT, participant=participant, utilisateur=utilisateur,
                    detail=f"{nom} <{email}>")
    return participant


def suspendre_participant(participant, utilisateur):
    """Suspend l'accès : le billet est refusé au scan et plus aucun mail ne part pour cette personne.

    La ligne est gardée (et non effacée) : sinon un réimport du même fichier Excel la recréerait
    avec un nouveau billet, envoyé automatiquement.
    """
    if participant.est_suspendu:
        return False
    maintenant = timezone.now()
    with transaction.atomic():
        Participant.objects.filter(pk=participant.pk).update(suspendu_le=maintenant, suspendu_par=utilisateur)
        journaliser(Journal.Action.SUSPENSION, participant=participant, utilisateur=utilisateur,
                    detail=f"{participant.nom} <{participant.email}>")
    participant.suspendu_le, participant.suspendu_par = maintenant, utilisateur
    return True


def redonner_acces(participant, utilisateur):
    """Redonne l'accès : le même billet (même code) redevient valable à l'entrée."""
    if not participant.est_suspendu:
        return False
    with transaction.atomic():
        Participant.objects.filter(pk=participant.pk).update(suspendu_le=None, suspendu_par=None)
        journaliser(Journal.Action.RETABLISSEMENT, participant=participant, utilisateur=utilisateur,
                    detail=f"{participant.nom} <{participant.email}>")
    participant.suspendu_le = participant.suspendu_par = None
    return True
