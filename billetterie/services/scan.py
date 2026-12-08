"""F6 – Validation d'un billet à l'entrée, à usage unique.

Le passage à « entré » se fait en UNE requête conditionnelle :
    UPDATE participant SET entre_le = now, scanne_par = … WHERE code = … AND entre_le IS NULL
La base garantit qu'une seule requête peut modifier la ligne : si deux téléphones
scannent le même billet au même instant, un seul obtient « Valide ».
"""
from dataclasses import dataclass

from django.utils import timezone

from ..models import Journal, Participant, journaliser, normaliser_code

VALIDE = "valide"
DEJA_UTILISE = "deja_utilise"
INCONNU = "inconnu"
SUSPENDU = "suspendu"


@dataclass
class ResultatScan:
    statut: str
    nom: str = ""
    entre_le: object = None

    @property
    def titre(self):
        return {VALIDE: "Valide", DEJA_UTILISE: "Déjà utilisé", INCONNU: "Billet inconnu", SUSPENDU: "Accès suspendu"}[self.statut]

    @property
    def detail(self):
        if self.statut == DEJA_UTILISE and self.entre_le:
            heure = timezone.localtime(self.entre_le)
            if heure.date() == timezone.localdate():
                return f"Premier passage à {heure:%H:%M:%S}"
            return f"Premier passage le {heure:%d/%m/%Y à %H:%M:%S}"
        if self.statut == SUSPENDU:
            return "Accès suspendu par l'organisation : entrée refusée."
        if self.statut == INCONNU:
            return "Ce code ne correspond à aucun billet."
        return ""


def valider_billet(code_brut, controleur):
    code = normaliser_code(code_brut)
    if not code or len(code) > 64:
        journaliser(Journal.Action.SCAN_INCONNU, utilisateur=controleur, code_scanne=(code_brut or "")[:64])
        return ResultatScan(INCONNU)

    maintenant = timezone.now()
    valide = Participant.objects.filter(code=code, entre_le__isnull=True, suspendu_le__isnull=True).update(
        entre_le=maintenant, scanne_par=controleur
    )
    participant = Participant.objects.filter(code=code).only("pk", "nom", "entre_le", "suspendu_le").first()

    if valide:
        journaliser(Journal.Action.SCAN_VALIDE, participant=participant, utilisateur=controleur, code_scanne=code)
        return ResultatScan(VALIDE, nom=participant.nom, entre_le=maintenant)
    if participant and participant.suspendu_le:
        journaliser(Journal.Action.SCAN_SUSPENDU, participant=participant, utilisateur=controleur, code_scanne=code)
        return ResultatScan(SUSPENDU, nom=participant.nom)
    if participant:
        journaliser(Journal.Action.SCAN_DEJA_UTILISE, participant=participant, utilisateur=controleur,
                    code_scanne=code)
        return ResultatScan(DEJA_UTILISE, nom=participant.nom, entre_le=participant.entre_le)
    journaliser(Journal.Action.SCAN_INCONNU, utilisateur=controleur, code_scanne=code)
    return ResultatScan(INCONNU)


def nombre_entrees():
    return Participant.objects.filter(entre_le__isnull=False).count()


def nombre_attendus():
    """Participants dont le billet est encore valable (les suspendus ne sont pas attendus)."""
    return Participant.objects.filter(suspendu_le__isnull=True).count()
