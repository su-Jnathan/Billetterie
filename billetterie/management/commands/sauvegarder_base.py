from django.core.management.base import BaseCommand

from billetterie.services.sauvegarde import sauvegarder


class Command(BaseCommand):
    help = "Copie la base SQLite dans le dossier backups/ (à lancer aussi la veille du jour J)."

    def add_arguments(self, parser):
        parser.add_argument("--dossier", default=None, help="Dossier de destination (défaut : backups/).")

    def handle(self, *args, dossier=None, **options):
        chemin = sauvegarder(dossier)
        self.stdout.write(self.style.SUCCESS(f"Sauvegarde créée : {chemin}"))
