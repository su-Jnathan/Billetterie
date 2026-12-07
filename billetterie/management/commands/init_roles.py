from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand

from billetterie.permissions import GROUPE_CONTROLEUR, GROUPE_GERANT

# Le gérant gère tout dans l'admin Django ; le contrôleur n'a aucune permission de modèle :
# il n'accède qu'à la page de scan (contrôlée par l'appartenance au groupe).
PERMISSIONS_GERANT = {
    "billetterie": ["participant", "import", "journal", "etatenvoi"],
    "django_q": ["schedule", "task", "success", "failure", "ormq"],
}


class Command(BaseCommand):
    help = "Crée (ou met à jour) les groupes « Gérant » et « Contrôleur » et leurs permissions."

    def handle(self, *args, **options):
        gerant, _ = Group.objects.get_or_create(name=GROUPE_GERANT)
        controleur, _ = Group.objects.get_or_create(name=GROUPE_CONTROLEUR)

        perms = Permission.objects.none()
        for app_label, modeles in PERMISSIONS_GERANT.items():
            perms = perms | Permission.objects.filter(
                content_type__app_label=app_label, content_type__model__in=modeles
            )
        gerant.permissions.set(perms)
        controleur.permissions.clear()

        self.stdout.write(
            self.style.SUCCESS(
                f"Groupes prêts : {GROUPE_GERANT} ({gerant.permissions.count()} permissions), {GROUPE_CONTROLEUR}."
            )
        )
