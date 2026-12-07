"""Lot 1 : modèles, comptes gérant et contrôleur, admin."""
from datetime import timedelta
from io import StringIO

from django.contrib.auth.models import Group
from django.core.management import call_command
from django.db import IntegrityError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from billetterie.models import ALPHABET_CODE, LONGUEUR_CODE, Participant, formater_code, normaliser_code
from billetterie.permissions import GROUPE_CONTROLEUR, GROUPE_GERANT

from .outils import MOT_DE_PASSE, creer_controleur, creer_gerant, creer_roles


class CodeTests(TestCase):
    def test_code_genere_a_la_creation(self):
        p = Participant.objects.create(nom="Alice", email="alice@example.com")
        self.assertEqual(len(p.code), LONGUEUR_CODE)
        self.assertGreaterEqual(len(p.code), 16)
        self.assertTrue(set(p.code) <= set(ALPHABET_CODE))

    def test_codes_tous_differents(self):
        codes = {Participant(nom="x", email=f"p{i}@example.com").code for i in range(2000)}
        self.assertEqual(len(codes), 2000)

    def test_normalisation_et_affichage(self):
        self.assertEqual(normaliser_code(" abcd-efgh jkmn-pqrs "), "ABCDEFGHJKMNPQRS")
        self.assertEqual(formater_code("ABCDEFGHJKMNPQRS"), "ABCD-EFGH-JKMN-PQRS")


class ParticipantTests(TestCase):
    def test_email_en_minuscules_et_unique(self):
        p = Participant.objects.create(nom="  Bob  ", email="  Bob@Example.COM ")
        self.assertEqual(p.email, "bob@example.com")
        self.assertEqual(p.nom, "Bob")
        with self.assertRaises(IntegrityError):
            Participant.objects.create(nom="Bob 2", email="BOB@example.com")

    def test_statut_par_defaut(self):
        p = Participant.objects.create(nom="C", email="c@example.com")
        self.assertEqual(p.statut_mail, Participant.StatutMail.A_ENVOYER)
        self.assertIsNone(p.envoye_le)
        self.assertIsNone(p.entre_le)

    def test_recu_apres_24h_sans_rebond(self):
        p = Participant.objects.create(
            nom="D", email="d@example.com", statut_mail=Participant.StatutMail.ENVOYE,
            envoye_le=timezone.now() - timedelta(hours=2),
        )
        self.assertFalse(p.est_recu)
        self.assertEqual(p.statut_affiche, "Envoyé")
        p.envoye_le = timezone.now() - timedelta(hours=25)
        self.assertTrue(p.est_recu)
        self.assertEqual(p.statut_affiche, "Reçu")


class RolesTests(TestCase):
    def test_init_roles_cree_les_groupes(self):
        call_command("init_roles", stdout=StringIO())
        gerant = Group.objects.get(name=GROUPE_GERANT)
        controleur = Group.objects.get(name=GROUPE_CONTROLEUR)
        self.assertTrue(gerant.permissions.filter(codename="change_participant").exists())
        self.assertEqual(controleur.permissions.count(), 0)
        call_command("init_roles", stdout=StringIO())  # relançable sans erreur

    def test_creer_compte(self):
        call_command("creer_compte", "porte1", role="controleur", mot_de_passe=MOT_DE_PASSE, stdout=StringIO())
        call_command(
            "creer_compte", "chef", role="gerant", email="chef@example.com",
            mot_de_passe=MOT_DE_PASSE, stdout=StringIO(),
        )
        from django.contrib.auth import get_user_model

        User = get_user_model()
        self.assertFalse(User.objects.get(username="porte1").is_staff)
        self.assertTrue(User.objects.get(username="chef").is_staff)


class AccesTests(TestCase):
    def setUp(self):
        creer_roles()
        self.gerant = creer_gerant()
        self.controleur = creer_controleur()

    def test_anonyme_redirige_vers_connexion(self):
        r = self.client.get(reverse("suivi"))
        self.assertRedirects(r, f"{reverse('login')}?next={reverse('suivi')}")

    def test_accueil_selon_le_role(self):
        self.client.force_login(self.gerant)
        self.assertRedirects(self.client.get(reverse("accueil")), reverse("tableau_de_bord"))
        self.client.force_login(self.controleur)
        self.assertRedirects(self.client.get(reverse("accueil")), reverse("scan"))

    def test_controleur_limite_au_scan(self):
        self.client.force_login(self.controleur)
        self.assertEqual(self.client.get(reverse("scan")).status_code, 200)
        for nom in ("suivi", "importer", "envoi"):
            self.assertEqual(self.client.get(reverse(nom)).status_code, 403, nom)
        r = self.client.get(reverse("admin:index"))
        self.assertNotEqual(r.status_code, 200)

    def test_gerant_accede_a_tout(self):
        self.client.force_login(self.gerant)
        for nom in ("tableau_de_bord", "suivi", "importer", "envoi", "billet", "scan", "admin:index"):
            self.assertEqual(self.client.get(reverse(nom)).status_code, 200, nom)
        r = self.client.get(reverse("admin:billetterie_participant_changelist"))
        self.assertEqual(r.status_code, 200)
