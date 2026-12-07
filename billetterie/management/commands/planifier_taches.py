from datetime import datetime, time, timedelta

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone
from django_q.models import Schedule


def _demain_a(heure):
    demain = timezone.localdate() + timedelta(days=1)
    return timezone.make_aware(datetime.combine(demain, time(heure)))


class Command(BaseCommand):
    help = "Crée ou met à jour les tâches planifiées (rebonds, reprise des envois, sauvegarde)."

    def handle(self, *args, **options):
        taches = [
            dict(name="Lecture des rebonds", func="billetterie.tasks.lire_rebonds",
                 schedule_type=Schedule.MINUTES,
                 minutes=settings.BILLETTERIE["REBONDS_INTERVALLE_MINUTES"], next_run=timezone.now()),
            dict(name="Reprise des envois après limite Gmail", func="billetterie.tasks.reprendre_envoi",
                 schedule_type=Schedule.MINUTES, minutes=30, next_run=timezone.now()),
            dict(name="Sauvegarde quotidienne de la base", func="billetterie.tasks.sauvegarder_base",
                 schedule_type=Schedule.DAILY, next_run=_demain_a(3)),
        ]
        for tache in taches:
            nom = tache.pop("name")
            _, cree = Schedule.objects.update_or_create(name=nom, defaults={**tache, "repeats": -1})
            self.stdout.write(f"{'Créée' if cree else 'Mise à jour'} : {nom}")
        self.stdout.write(self.style.SUCCESS("Tâches planifiées. Lancez le travailleur : python manage.py qcluster"))
