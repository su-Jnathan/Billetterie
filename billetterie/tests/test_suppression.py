"""Suppression d'un participant : accès retiré, billet refusé au scan, plus aucun envoi."""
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
    retablir_participant,
    supprimer_participant,
)
from billetterie.services.scan import ANNULE, VALIDE, valider_billet

from .outils import creer_controleur, creer_gerant, creer_roles, fichier_excel
from .test_lot2_import import faux_dns

MEDIA_TEMP = tempfile.mkdtemp(prefix="billetterie-tests-suppr-")


@override_settings(MEDIA_ROOT=MEDIA_TEMP)
@mock.patch("billetterie.services.verification.resoudre_mx", side_effect=faux_dns)
class SuppressionTests(TestCase):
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

    def test_billet_supprime_refuse_au_scan(self, _dns):
        supprimer_participant(self.p, self.gerant)
        resultat = valider_billet(self.p.code, self.controleur)
        self.assertEqual((resultat.statut, resultat.titre), (ANNULE, "Billet annulé"))
        self.p.refresh_from_db()
        self.assertIsNone(self.p.entre_le)
        self.assertTrue(Journal.objects.filter(action=Journal.Action.SCAN_ANNULE, participant=self.p).exists())

    def test_api_scan_renvoie_billet_annule(self, _dns):
        supprimer_participant(self.p, self.gerant)
        self.client.force_login(self.controleur)
        donnees = self.client.post(reverse("scan_valider"), {"code": self.p.code}).json()
        self.assertEqual(donnees["statut"], "annule")
        self.assertEqual(donnees["nom"], "Alice")

    def test_supprime_apres_entree_reste_refuse(self, _dns):
        valider_billet(self.p.code, self.controleur)
        supprimer_participant(self.p, self.gerant)
        self.assertEqual(valider_billet(self.p.code, self.controleur).statut, ANNULE)

    def test_retablir_rend_le_meme_billet_valable(self, _dns):
        code = self.p.code
        supprimer_participant(self.p, self.gerant)
        retablir_participant(self.p, self.gerant)
        self.p.refresh_from_db()
        self.assertEqual(self.p.code, code)
        self.assertEqual(valider_billet(code, self.controleur).statut, VALIDE)

    def test_plus_aucun_envoi_pour_un_supprime(self, _dns):
        supprimer_participant(self.p, self.gerant)
        self.assertFalse(service.a_envoyer().filter(pk=self.p.pk).exists())
        with self.assertRaisesMessage(service.ErreurEnvoi, "supprimé"):
            service.renvoyer_billet(self.p, self.gerant)
        self.assertEqual(len(mail.outbox), 0)

    def test_reimport_ne_recree_pas_le_participant(self, _dns):
        supprimer_participant(self.p, self.gerant)
        resultat = importer_fichier(fichier_excel([("Alice", "alice@gmail.com")]), self.gerant)
        self.assertEqual(resultat.import_.ajoutes, 0)
        self.assertEqual(Participant.objects.filter(email="alice@gmail.com").count(), 1)
        self.p.refresh_from_db()
        self.assertTrue(self.p.est_supprime)

    def test_ajout_manuel_d_un_supprime_refuse_avec_explication(self, _dns):
        supprimer_participant(self.p, self.gerant)
        with self.assertRaisesMessage(AjoutRefuse, "a été supprimé"):
            ajouter_participant("Alice", "alice@gmail.com", self.gerant)

    def test_page_de_confirmation_ne_supprime_pas(self, _dns):
        r = self.client.get(reverse("supprimer_participant", args=[self.p.pk]), {"suivant": "/suivi/?q=al"})
        self.assertContains(r, "Supprimer Alice ?")
        self.assertContains(r, 'value="/suivi/?q=al"')
        self.p.refresh_from_db()
        self.assertFalse(self.p.est_supprime)

    def test_page_de_confirmation_ignore_un_retour_externe(self, _dns):
        r = self.client.get(reverse("supprimer_participant", args=[self.p.pk]),
                            {"suivant": "javascript:alert(1)"})
        self.assertNotContains(r, "javascript:")

    def test_suppression_par_le_suivi(self, _dns):
        r = self.client.post(reverse("supprimer_participant", args=[self.p.pk]), {"suivant": "/suivi/?q=al"})
        self.assertRedirects(r, "/suivi/?q=al", fetch_redirect_response=False)
        self.p.refresh_from_db()
        self.assertTrue(self.p.est_supprime)
        self.assertEqual(self.p.supprime_par, self.gerant)
        self.assertTrue(Journal.objects.filter(action=Journal.Action.SUPPRESSION, participant=self.p).exists())
        page = self.client.get(reverse("suivi"))
        self.assertContains(page, "Rétablir")
        self.assertEqual(page.context["compteurs"]["total"], 0)
        self.assertEqual(page.context["compteurs"]["supprimes"], 1)
        filtre = self.client.get(reverse("suivi"), {"statut": "supprime"})
        self.assertEqual(filtre.context["page"].paginator.count, 1)

    def test_retablissement_par_le_suivi(self, _dns):
        supprimer_participant(self.p, self.gerant)
        self.client.post(reverse("retablir_participant", args=[self.p.pk]))
        self.p.refresh_from_db()
        self.assertFalse(self.p.est_supprime)
        self.assertTrue(Journal.objects.filter(action=Journal.Action.RETABLISSEMENT).exists())

    def test_controleur_ne_peut_pas_supprimer(self, _dns):
        self.client.force_login(self.controleur)
        self.client.post(reverse("supprimer_participant", args=[self.p.pk]))
        self.p.refresh_from_db()
        self.assertFalse(self.p.est_supprime)

    def test_export_indique_la_suppression(self, _dns):
        supprimer_participant(self.p, self.gerant)
        ws = load_workbook(BytesIO(self.client.get(reverse("exporter")).content)).active
        lignes = list(ws.values)
        self.assertEqual(lignes[0][-1], "Supprimé le")
        self.assertEqual(lignes[1][3], "Supprimé")
        self.assertTrue(lignes[1][-1])

    def test_compteur_du_scan_ne_compte_pas_les_supprimes(self, _dns):
        Participant.objects.create(nom="Bob", email="bob@gmail.com")
        supprimer_participant(self.p, self.gerant)
        self.client.force_login(self.controleur)
        self.assertEqual(self.client.get(reverse("scan_compteur")).json()["total"], 1)
