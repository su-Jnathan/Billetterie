"""Lot 6 : tableau de suivi, export Excel, sauvegarde, tâches planifiées."""
import sqlite3
import tempfile
from datetime import timedelta
from io import BytesIO, StringIO
from pathlib import Path

from django.core.management import call_command
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django_q.models import Schedule
from openpyxl import load_workbook

from billetterie.models import Participant, formater_code
from billetterie.services.sauvegarde import sauvegarder
from billetterie.services.scan import valider_billet

from .outils import creer_controleur, creer_gerant, creer_roles

S = Participant.StatutMail


class SuiviTests(TestCase):
    def setUp(self):
        creer_roles()
        self.gerant = creer_gerant()
        self.controleur = creer_controleur()
        self.client.force_login(self.gerant)
        maintenant = timezone.now()
        self.alice = Participant.objects.create(nom="Alice", email="alice@example.com")
        self.bob = Participant.objects.create(nom="Bob", email="bob@example.com", statut_mail=S.ENVOYE,
                                              envoye_le=maintenant - timedelta(hours=1))
        self.chloe = Participant.objects.create(nom="Chloé", email="chloe@example.com", statut_mail=S.ENVOYE,
                                                envoye_le=maintenant - timedelta(hours=30))
        self.denis = Participant.objects.create(nom="Denis", email="denis@exemple.fr", statut_mail=S.REJETE,
                                                raison_rejet="boîte mail inexistante")
        valider_billet(self.chloe.code, self.controleur)

    def noms(self, **params):
        r = self.client.get(reverse("suivi"), params)
        self.assertEqual(r.status_code, 200)
        return [p.nom for p in r.context["page"]]

    def test_tableau_et_compteurs(self):
        r = self.client.get(reverse("suivi"))
        self.assertEqual(r.context["compteurs"],
                         {"total": 4, "a_envoyer": 1, "envoyes": 2, "rejetes": 1, "entres": 1, "suspendus": 0})
        self.assertContains(r, "boîte mail inexistante")
        self.assertContains(r, '<span class="pastille recu">Reçu</span>', html=True)
        self.assertContains(r, "par porte1")

    def test_filtres_par_statut(self):
        self.assertEqual(self.noms(statut="a_envoyer"), ["Alice"])
        self.assertEqual(self.noms(statut="envoye"), ["Bob"])
        self.assertEqual(self.noms(statut="recu"), ["Chloé"])
        self.assertEqual(self.noms(statut="rejete"), ["Denis"])
        self.assertEqual(self.noms(entree="oui"), ["Chloé"])
        self.assertEqual(self.noms(entree="non"), ["Alice", "Bob", "Denis"])
        self.assertEqual(self.noms(statut="inconnu"), ["Alice", "Bob", "Chloé", "Denis"])

    def test_recherche_nom_ou_email(self):
        self.assertEqual(self.noms(q="chlo"), ["Chloé"])
        self.assertEqual(self.noms(q="EXEMPLE.FR"), ["Denis"])
        self.assertEqual(self.noms(q="bob", statut="rejete"), [])

    def test_pagination(self):
        for i in range(120):
            Participant.objects.create(nom=f"Zed {i:03}", email=f"z{i}@example.com")
        r = self.client.get(reverse("suivi"), {"q": "zed", "page": 2})
        self.assertEqual(len(r.context["page"]), 20)
        self.assertContains(r, "Page 2 / 2")

    def test_export_excel(self):
        r = self.client.get(reverse("exporter"))
        self.assertEqual(r.status_code, 200)
        self.assertIn("attachment", r["Content-Disposition"])
        lignes = list(load_workbook(BytesIO(r.content)).active.iter_rows(values_only=True))
        self.assertEqual(lignes[0][:4], ("Nom", "Email", "Code", "Statut mail"))
        self.assertEqual(len(lignes), 5)
        chloe = next(l for l in lignes if l[0] == "Chloé")
        self.assertEqual(chloe[2], formater_code(self.chloe.code))
        self.assertEqual(chloe[3], "Reçu")
        self.assertEqual(chloe[6], "oui")
        self.assertIsNotNone(chloe[7])
        self.assertEqual(chloe[8], "porte1")

    def test_export_filtre(self):
        r = self.client.get(reverse("exporter"), {"statut": "rejete"})
        lignes = list(load_workbook(BytesIO(r.content)).active.iter_rows(values_only=True))
        self.assertEqual([l[0] for l in lignes[1:]], ["Denis"])

    def test_controleur_refuse_sur_liste_et_export(self):
        """Critère de recette : le compte contrôleur n'accède pas à la liste complète."""
        self.client.force_login(self.controleur)
        self.assertEqual(self.client.get(reverse("suivi")).status_code, 403)
        self.assertEqual(self.client.get(reverse("exporter")).status_code, 403)
        self.assertNotEqual(self.client.get(reverse("admin:billetterie_participant_changelist")).status_code, 200)


class SauvegardeTests(TransactionTestCase):
    """TransactionTestCase : la sauvegarde lit la base via sa propre connexion (données validées)."""

    def test_sauvegarde_et_rotation(self):
        Participant.objects.create(nom="A", email="a@example.com")
        with tempfile.TemporaryDirectory() as dossier:
            for i in range(3):
                Path(dossier, f"db-2020010{i}-000000.sqlite3").write_bytes(b"")
            chemin = sauvegarder(dossier, garder=2)
            self.assertTrue(chemin.exists())
            self.assertEqual(len(list(Path(dossier).glob("db-*.sqlite3"))), 2)
            base = sqlite3.connect(chemin)
            try:
                self.assertEqual(base.execute("select count(*) from billetterie_participant").fetchone()[0], 1)
            finally:
                base.close()

    def test_commande(self):
        with tempfile.TemporaryDirectory() as dossier:
            sortie = StringIO()
            call_command("sauvegarder_base", dossier=dossier, stdout=sortie)
            self.assertIn("Sauvegarde créée", sortie.getvalue())


class PlanificationTests(TestCase):
    @override_settings()
    def test_planifier_taches_idempotent(self):
        call_command("planifier_taches", stdout=StringIO())
        call_command("planifier_taches", stdout=StringIO())
        taches = dict(Schedule.objects.values_list("func", "minutes"))
        self.assertEqual(Schedule.objects.count(), 3)
        self.assertEqual(taches["billetterie.tasks.lire_rebonds"], 15)
        self.assertIn("billetterie.tasks.reprendre_envoi", taches)
        self.assertIn("billetterie.tasks.sauvegarder_base", taches)
