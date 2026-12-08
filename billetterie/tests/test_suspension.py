"""Suspension d'un participant : QR code refusé au scan, plus aucun envoi ; accès redonné avec le même code."""
import shutil
import tempfile
from io import BytesIO
from unittest import mock

from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from openpyxl import load_workbook

from billetterie.models import Journal, Participant
from billetterie.services import envoi as service
from billetterie.services.importation import (
    AjoutRefuse,
    ajouter_participant,
    importer_fichier,
    redonner_acces,
    suspendre_participant,
)
from billetterie.services.scan import SUSPENDU, VALIDE, valider_billet

from .outils import creer_controleur, creer_gerant, creer_roles, fichier_excel
from .test_lot2_import import faux_dns

MEDIA_TEMP = tempfile.mkdtemp(prefix="billetterie-tests-susp-")


@override_settings(MEDIA_ROOT=MEDIA_TEMP)
@mock.patch("billetterie.services.verification.resoudre_mx", side_effect=faux_dns)
class SuspensionTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_TEMP, ignore_errors=True)

    def setUp(self):
        creer_roles()
        self.gerant = creer_gerant()
        self.controleur = creer_controleur()
        self.p = Participant.objects.create(nom="Alice", email="alice@gmail.com")
        self.client.force_login(self.gerant)

    def test_billet_suspendu_refuse_au_scan(self, _dns):
        suspendre_participant(self.p, self.gerant)
        resultat = valider_billet(self.p.code, self.controleur)
        self.assertEqual((resultat.statut, resultat.titre), (SUSPENDU, "Accès suspendu"))
        self.p.refresh_from_db()
        self.assertIsNone(self.p.entre_le)
        self.assertTrue(Journal.objects.filter(action=Journal.Action.SCAN_SUSPENDU, participant=self.p).exists())

    def test_api_scan_renvoie_acces_suspendu(self, _dns):
        suspendre_participant(self.p, self.gerant)
        self.client.force_login(self.controleur)
        donnees = self.client.post(reverse("scan_valider"), {"code": self.p.code}).json()
        self.assertEqual(donnees["statut"], "suspendu")
        self.assertEqual(donnees["nom"], "Alice")

    def test_suspendu_apres_entree_reste_refuse(self, _dns):
        valider_billet(self.p.code, self.controleur)
        suspendre_participant(self.p, self.gerant)
        self.assertEqual(valider_billet(self.p.code, self.controleur).statut, SUSPENDU)

    def test_redonner_l_acces_rend_le_meme_billet_valable(self, _dns):
        code = self.p.code
        suspendre_participant(self.p, self.gerant)
        redonner_acces(self.p, self.gerant)
        self.p.refresh_from_db()
        self.assertEqual(self.p.code, code)
        self.assertEqual(valider_billet(code, self.controleur).statut, VALIDE)

    def test_plus_aucun_envoi_pour_un_suspendu(self, _dns):
        suspendre_participant(self.p, self.gerant)
        self.assertFalse(service.a_envoyer().filter(pk=self.p.pk).exists())
        with self.assertRaisesMessage(service.ErreurEnvoi, "suspendu"):
            service.renvoyer_billet(self.p, self.gerant)
        self.assertEqual(len(mail.outbox), 0)

    def test_reimport_ne_recree_pas_le_participant(self, _dns):
        suspendre_participant(self.p, self.gerant)
        resultat = importer_fichier(fichier_excel([("Alice", "alice@gmail.com")]), self.gerant)
        self.assertEqual(resultat.import_.ajoutes, 0)
        self.assertEqual(Participant.objects.filter(email="alice@gmail.com").count(), 1)
        self.p.refresh_from_db()
        self.assertTrue(self.p.est_suspendu)

    def test_ajout_manuel_d_un_suspendu_refuse_avec_explication(self, _dns):
        suspendre_participant(self.p, self.gerant)
        with self.assertRaisesMessage(AjoutRefuse, "accès suspendu"):
            ajouter_participant("Alice", "alice@gmail.com", self.gerant)

    def test_page_de_confirmation_ne_suspend_pas(self, _dns):
        r = self.client.get(reverse("suspendre_participant", args=[self.p.pk]), {"suivant": "/suivi/?q=al"})
        self.assertContains(r, "Suspendre l'accès de Alice ?")
        self.assertContains(r, 'value="/suivi/?q=al"')
        self.p.refresh_from_db()
        self.assertFalse(self.p.est_suspendu)

    def test_page_de_confirmation_ignore_un_retour_externe(self, _dns):
        r = self.client.get(reverse("suspendre_participant", args=[self.p.pk]),
                            {"suivant": "javascript:alert(1)"})
        self.assertNotContains(r, "javascript:")

    def test_suspension_par_le_suivi(self, _dns):
        r = self.client.post(reverse("suspendre_participant", args=[self.p.pk]), {"suivant": "/suivi/?q=al"})
        self.assertRedirects(r, "/suivi/?q=al", fetch_redirect_response=False)
        self.p.refresh_from_db()
        self.assertTrue(self.p.est_suspendu)
        self.assertEqual(self.p.suspendu_par, self.gerant)
        self.assertTrue(Journal.objects.filter(action=Journal.Action.SUSPENSION, participant=self.p).exists())
        page = self.client.get(reverse("suivi"))
        self.assertContains(page, "Redonner l'accès")
        self.assertEqual(page.context["compteurs"]["total"], 0)
        self.assertEqual(page.context["compteurs"]["suspendus"], 1)
        filtre = self.client.get(reverse("suivi"), {"statut": "suspendu"})
        self.assertEqual(filtre.context["page"].paginator.count, 1)

    def test_acces_redonne_par_le_suivi(self, _dns):
        suspendre_participant(self.p, self.gerant)
        self.client.post(reverse("redonner_acces", args=[self.p.pk]))
        self.p.refresh_from_db()
        self.assertFalse(self.p.est_suspendu)
        self.assertTrue(Journal.objects.filter(action=Journal.Action.RETABLISSEMENT).exists())

    def test_controleur_ne_peut_pas_suspendre(self, _dns):
        self.client.force_login(self.controleur)
        self.client.post(reverse("suspendre_participant", args=[self.p.pk]))
        self.p.refresh_from_db()
        self.assertFalse(self.p.est_suspendu)

    def test_export_indique_la_suspension(self, _dns):
        suspendre_participant(self.p, self.gerant)
        ws = load_workbook(BytesIO(self.client.get(reverse("exporter")).content)).active
        lignes = list(ws.values)
        self.assertEqual(lignes[0][-1], "Suspendu le")
        self.assertEqual(lignes[1][3], "Suspendu")
        self.assertTrue(lignes[1][-1])

    def test_compteur_du_scan_ne_compte_pas_les_suspendus(self, _dns):
        Participant.objects.create(nom="Bob", email="bob@gmail.com")
        suspendre_participant(self.p, self.gerant)
        self.client.force_login(self.controleur)
        self.assertEqual(self.client.get(reverse("scan_compteur")).json()["total"], 1)
