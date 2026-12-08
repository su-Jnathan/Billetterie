from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html

from .models import EtatEnvoi, Import, Journal, Participant


@admin.register(Participant)
class ParticipantAdmin(admin.ModelAdmin):
    list_display = ("nom", "email", "statut_mail", "envoye_le", "entre_le", "scanne_par", "suspendu_le",
                    "invitation_animee")
    list_filter = ("statut_mail", ("entre_le", admin.EmptyFieldListFilter), ("suspendu_le", admin.EmptyFieldListFilter),
                   "import_origine")
    search_fields = ("nom", "email", "code")
    readonly_fields = ("code", "envoye_le", "entre_le", "scanne_par", "import_origine", "suspendu_le",
                       "suspendu_par", "cree_le")
    fields = (
        "nom",
        "email",
        "code",
        "statut_mail",
        "raison_rejet",
        "envoye_le",
        "entre_le",
        "scanne_par",
        "import_origine",
        "suspendu_le",
        "suspendu_par",
        "cree_le",
    )
    list_per_page = 100

    @admin.display(description="Invitation animée")
    def invitation_animee(self, obj):
        return format_html('<a href="{}" target="_blank" rel="noopener noreferrer">Ouvrir</a>',
                           reverse("invitation", args=[obj.code]))


@admin.register(Import)
class ImportAdmin(admin.ModelAdmin):
    list_display = ("importe_le", "importe_par", "ajoutes", "ignores", "rejetes")
    readonly_fields = ("fichier", "importe_par", "importe_le", "ajoutes", "ignores", "rejetes", "rapport")

    def has_add_permission(self, request):
        return False  # un import passe par la page « Importer »


@admin.register(Journal)
class JournalAdmin(admin.ModelAdmin):
    list_display = ("horodatage", "action", "participant", "utilisateur", "code_scanne", "adresse_ip", "detail")
    list_filter = ("action",)
    search_fields = ("participant__nom", "participant__email", "code_scanne", "message_id", "detail", "adresse_ip")
    list_per_page = 200

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser


@admin.register(EtatEnvoi)
class EtatEnvoiAdmin(admin.ModelAdmin):
    list_display = ("__str__", "en_cours", "envoyes", "total", "echecs", "quota_atteint_le", "reprise_auto")

    def has_add_permission(self, request):
        return False


# Connexion à l'admin : même limite de tentatives que la page /connexion/.
from .securite import FormulaireConnexionAdmin  # noqa: E402

admin.site.login_form = FormulaireConnexionAdmin
