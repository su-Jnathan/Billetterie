import getpass

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError

from billetterie.permissions import GROUPE_CONTROLEUR, GROUPE_GERANT

ROLES = {"gerant": GROUPE_GERANT, "controleur": GROUPE_CONTROLEUR}


class Command(BaseCommand):
    help = "Crée un compte gérant ou contrôleur. Exemple : creer_compte porte1 --role controleur"

    def add_arguments(self, parser):
        parser.add_argument("identifiant")
        parser.add_argument("--role", choices=ROLES.keys(), required=True)
        parser.add_argument("--email", default="", help="Adresse du gérant (reçoit les mails de test).")
        parser.add_argument("--mot-de-passe", dest="mot_de_passe", default=None)

    def handle(self, identifiant, role, email, mot_de_passe, **options):
        User = get_user_model()
        if User.objects.filter(username=identifiant).exists():
            raise CommandError(f"Le compte « {identifiant} » existe déjà.")

        if not Group.objects.filter(name=ROLES[role]).exists():
            call_command("init_roles", stdout=self.stdout)

        if mot_de_passe is None:
            mot_de_passe = getpass.getpass("Mot de passe : ")
            if mot_de_passe != getpass.getpass("Confirmer : "):
                raise CommandError("Les mots de passe ne correspondent pas.")

        user = User(username=identifiant, email=email, is_staff=(role == "gerant"))
        try:
            validate_password(mot_de_passe, user)
        except ValidationError as e:
            raise CommandError(" ".join(e.messages))
        user.set_password(mot_de_passe)
        user.save()
        user.groups.add(Group.objects.get(name=ROLES[role]))
        self.stdout.write(self.style.SUCCESS(f"Compte {role} « {identifiant} » créé."))
