"""Modèles de la billetterie.

- Participant et Import : les deux tables du cahier des charges.
- Journal : trace des envois et des scans (exigence « journal conservé pour vérification »).
- EtatEnvoi : une seule ligne, pour la barre de progression et le quota Gmail du jour.
"""
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone

# Alphabet sans caractères ambigus (0/O, 1/I/L) pour faciliter la saisie manuelle.
ALPHABET_CODE = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
LONGUEUR_CODE = 16  # 31^16 ≈ 7×10^23 combinaisons (~79 bits)


def generer_code():
    """Code de billet aléatoire, généré par le module cryptographique `secrets`."""
    return "".join(secrets.choice(ALPHABET_CODE) for _ in range(LONGUEUR_CODE))


def normaliser_code(saisie):
    """Normalise un code lu ou saisi : majuscules, sans espaces ni tirets."""
    return "".join(c for c in (saisie or "").upper() if c.isalnum())


def formater_code(code):
    """Affichage lisible par groupes de 4 : ABCD-EFGH-JKMN-PQRS."""
    return "-".join(code[i : i + 4] for i in range(0, len(code), 4))


def normaliser_email(email):
    return (email or "").strip().lower()


class Import(models.Model):
    fichier = models.FileField("fichier", upload_to="imports/")
    importe_par = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="imports",
        verbose_name="importé par",
    )
    importe_le = models.DateTimeField("importé le", auto_now_add=True)
    ajoutes = models.PositiveIntegerField("ajoutés", default=0)
    ignores = models.PositiveIntegerField("ignorés (doublons)", default=0)
    rejetes = models.PositiveIntegerField("rejetés", default=0)
    rapport = models.TextField("détail des lignes rejetées", blank=True)

    class Meta:
        verbose_name = "import"
        verbose_name_plural = "imports"
        ordering = ["-importe_le"]

    def __str__(self):
        date = timezone.localtime(self.importe_le).strftime("%d/%m/%Y %H:%M") if self.importe_le else "?"
        return f"Import du {date}"


class Participant(models.Model):
    class StatutMail(models.TextChoices):
        A_ENVOYER = "a_envoyer", "À envoyer"
        ENVOYE = "envoye", "Envoyé"
        REJETE = "rejete", "Rejeté"

    nom = models.CharField("nom", max_length=200)
    email = models.EmailField("email", max_length=254, unique=True)
    code = models.CharField("code", max_length=32, unique=True, default=generer_code, editable=False)
    statut_mail = models.CharField(
        "statut du mail", max_length=12, choices=StatutMail.choices, default=StatutMail.A_ENVOYER, db_index=True
    )
    raison_rejet = models.TextField("raison du rejet", blank=True)
    envoye_le = models.DateTimeField("envoyé le", null=True, blank=True)
    entre_le = models.DateTimeField("entré le", null=True, blank=True, db_index=True)
    scanne_par = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="scans",
        verbose_name="scanné par",
    )
    # « import » est un mot réservé en Python : le champ s'appelle import_origine.
    import_origine = models.ForeignKey(
        Import,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="participants",
        verbose_name="import d'origine",
    )
    # Suspension = accès retiré, réversible : la ligne reste pour que le scan refuse le billet
    # et qu'un réimport du même email ne recrée pas la personne (ni ne lui renvoie de billet).
    suspendu_le = models.DateTimeField("suspendu le", null=True, blank=True, db_index=True)
    suspendu_par = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="suspendu par",
    )
    cree_le = models.DateTimeField("créé le", auto_now_add=True)

    class Meta:
        verbose_name = "participant"
        verbose_name_plural = "participants"
        ordering = ["nom"]

    def __str__(self):
        return f"{self.nom} <{self.email}>"

    def save(self, *args, **kwargs):
        self.email = normaliser_email(self.email)
        self.nom = (self.nom or "").strip()
        super().save(*args, **kwargs)

    @property
    def code_affiche(self):
        return formater_code(self.code)

    @property
    def est_suspendu(self):
        return self.suspendu_le is not None

    @property
    def est_entre(self):
        return self.entre_le is not None

    @property
    def est_recu(self):
        """Gmail ne confirme pas la livraison : « envoyé » sans rebond après 24 h = reçu."""
        if self.statut_mail != self.StatutMail.ENVOYE or not self.envoye_le:
            return False
        delai = timedelta(hours=settings.BILLETTERIE["DELAI_RECU_HEURES"])
        return timezone.now() - self.envoye_le >= delai

    @property
    def statut_affiche(self):
        if self.est_suspendu:
            return "Suspendu"
        if self.est_recu:
            return "Reçu"
        return self.get_statut_mail_display()


class Journal(models.Model):
    class Action(models.TextChoices):
        IMPORT = "import", "Import"
        AJOUT = "ajout", "Ajout manuel"
        SUSPENSION = "suspension", "Accès suspendu"
        RETABLISSEMENT = "retablissement", "Accès redonné"
        ENVOI = "envoi", "Envoi"
        ENVOI_ECHEC = "envoi_echec", "Échec d'envoi"
        ENVOI_TEST = "envoi_test", "Envoi de test"
        RENVOI = "renvoi", "Renvoi"
        QUOTA = "quota", "Limite Gmail atteinte"
        REBOND = "rebond", "Rebond"
        SCAN_VALIDE = "scan_valide", "Scan valide"
        SCAN_DEJA_UTILISE = "scan_deja_utilise", "Scan : déjà utilisé"
        SCAN_INCONNU = "scan_inconnu", "Scan : billet inconnu"
        SCAN_SUSPENDU = "scan_suspendu", "Scan : accès suspendu"
        CONNEXION_ECHEC = "connexion_echec", "Connexion refusée"

    horodatage = models.DateTimeField("date", auto_now_add=True, db_index=True)
    action = models.CharField("action", max_length=20, choices=Action.choices, db_index=True)
    participant = models.ForeignKey(
        Participant, on_delete=models.SET_NULL, null=True, blank=True, related_name="journal"
    )
    utilisateur = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    code_scanne = models.CharField("code scanné", max_length=64, blank=True)
    message_id = models.CharField("Message-ID", max_length=255, blank=True, db_index=True)
    detail = models.TextField("détail", blank=True)
    adresse_ip = models.GenericIPAddressField("adresse IP", null=True, blank=True)

    class Meta:
        verbose_name = "entrée du journal"
        verbose_name_plural = "journal"
        ordering = ["-horodatage"]

    def __str__(self):
        return f"{self.get_action_display()} – {self.horodatage:%d/%m/%Y %H:%M:%S}"


def journaliser(action, **champs):
    return Journal.objects.create(action=action, **champs)


class EtatEnvoi(models.Model):
    """Ligne unique (pk=1) : progression de l'envoi en série et arrêt sur limite Gmail.

    Le quota est calculé sur 24 h glissantes à partir du Journal (comme le fait Gmail).
    """

    en_cours = models.BooleanField(default=False)
    arret_demande = models.BooleanField(default=False)
    total = models.PositiveIntegerField(default=0)
    envoyes = models.PositiveIntegerField(default=0)
    echecs = models.PositiveIntegerField(default=0)
    quota_atteint_le = models.DateTimeField(null=True, blank=True)
    reprise_auto = models.BooleanField(default=False)
    message = models.CharField(max_length=500, blank=True)
    demarre_le = models.DateTimeField(null=True, blank=True)
    mis_a_jour_le = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "état de l'envoi"
        verbose_name_plural = "état de l'envoi"

    def __str__(self):
        return "État de l'envoi"

    @classmethod
    def charger(cls):
        etat, _ = cls.objects.get_or_create(pk=1)
        return etat

    @property
    def pourcentage(self):
        return round(100 * self.envoyes / self.total) if self.total else 0
