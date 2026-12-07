"""Lot 5 : page de scan au téléphone et validation à usage unique."""
import threading
import time

from django.db import close_old_connections, connection
from django.test import TestCase, TransactionTestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from billetterie.models import Journal, Participant, formater_code, generer_code
from billetterie.services.scan import DEJA_UTILISE, INCONNU, VALIDE, valider_billet

from .outils import creer_controleur, creer_gerant, creer_roles


class ValidationTests(TestCase):
    def setUp(self):
        creer_roles()
        self.controleur = creer_controleur()
        self.p = Participant.objects.create(nom="Léa Martin", email="lea@example.com")

    def test_premier_scan_valide_puis_deja_utilise(self):
        """Critère de recette : un billet scanné deux fois est refusé la seconde fois."""
        r1 = valider_billet(self.p.code, self.controleur)
        self.assertEqual((r1.statut, r1.titre, r1.nom), (VALIDE, "Valide", "Léa Martin"))
        self.p.refresh_from_db()
        self.assertIsNotNone(self.p.entre_le)
        self.assertEqual(self.p.scanne_par, self.controleur)
        premier_passage = self.p.entre_le

        r2 = valider_billet(self.p.code, creer_controleur("porte2"))
        self.assertEqual((r2.statut, r2.titre), (DEJA_UTILISE, "Déjà utilisé"))
        self.assertIn("Premier passage à", r2.detail)
        self.p.refresh_from_db()
        self.assertEqual(self.p.entre_le, premier_passage)  # heure du 1er passage conservée
        self.assertEqual(self.p.scanne_par, self.controleur)

    def test_code_invente_refuse(self):
        """Critère de recette : un code inventé est refusé."""
        for code in (generer_code(), "N'IMPORTE QUOI", "", "x" * 500, "' OR 1=1 --"):
            self.assertEqual(valider_billet(code, self.controleur).statut, INCONNU, code)
        self.assertEqual(Participant.objects.filter(entre_le__isnull=False).count(), 0)

    def test_saisie_manuelle_tolerante(self):
        saisie = formater_code(self.p.code).lower().replace("-", " ")  # « abcd efgh … »
        self.assertEqual(valider_billet(saisie, self.controleur).statut, VALIDE)

    def test_une_seule_requete_conditionnelle(self):
        with CaptureQueriesContext(connection) as requetes:
            valider_billet(self.p.code, self.controleur)
        updates = [q["sql"] for q in requetes.captured_queries if q["sql"].startswith("UPDATE")]
        self.assertEqual(len(updates), 1)
        self.assertIn('"entre_le" IS NULL', updates[0])

    def test_journal_des_scans(self):
        valider_billet(self.p.code, self.controleur)
        valider_billet(self.p.code, self.controleur)
        valider_billet("INCONNU123", self.controleur)
        actions = list(Journal.objects.order_by("pk").values_list("action", flat=True))
        self.assertEqual(actions, [Journal.Action.SCAN_VALIDE, Journal.Action.SCAN_DEJA_UTILISE,
                                   Journal.Action.SCAN_INCONNU])


class ScanConcurrentTests(TransactionTestCase):
    """Critère de recette : refusé la 2e fois même depuis deux téléphones en même temps."""

    def test_plusieurs_telephones_en_meme_temps(self):
        creer_roles()
        controleurs = [creer_controleur(f"porte{i}") for i in range(6)]
        billets = [Participant.objects.create(nom=f"P{i}", email=f"p{i}@example.com") for i in range(5)]

        for billet in billets:
            depart = threading.Barrier(len(controleurs))
            resultats, erreurs = [], []

            def scanner(controleur, code=billet.code):
                try:
                    depart.wait()
                    resultats.append(valider_billet(code, controleur).statut)
                except Exception as e:  # noqa: BLE001
                    erreurs.append(e)
                finally:
                    close_old_connections()
                    connection.close()

            fils = [threading.Thread(target=scanner, args=(c,)) for c in controleurs]
            for f in fils:
                f.start()
            for f in fils:
                f.join(30)

            self.assertEqual(erreurs, [])
            self.assertEqual(resultats.count(VALIDE), 1, resultats)
            self.assertEqual(resultats.count(DEJA_UTILISE), len(controleurs) - 1)


class PageScanTests(TestCase):
    def setUp(self):
        creer_roles()
        self.controleur = creer_controleur()
        self.client.force_login(self.controleur)
        self.p = Participant.objects.create(nom="Léa", email="lea@example.com")

    def test_page_scan(self):
        r = self.client.get(reverse("scan"))
        self.assertContains(r, "html5-qrcode.min.js")
        self.assertContains(r, 'name="csrf-token"')
        self.assertContains(r, "Entrées : <strong id=\"entrees\">0</strong> / 1", html=False)
        self.assertNotContains(r, "lea@example.com")  # pas de liste de participants

    def test_api_valider_rapide(self):
        debut = time.perf_counter()
        donnees = self.client.post(reverse("scan_valider"), {"code": self.p.code}).json()
        self.assertLess(time.perf_counter() - debut, 1.0)  # réponse < 1 s
        self.assertEqual(donnees, {"statut": "valide", "titre": "Valide", "nom": "Léa", "detail": "",
                                   "entrees": 1})
        donnees = self.client.post(reverse("scan_valider"), {"code": self.p.code}).json()
        self.assertEqual(donnees["statut"], "deja_utilise")
        self.assertIn("Premier passage", donnees["detail"])
        donnees = self.client.post(reverse("scan_valider"), {"code": "FAUXCODE"}).json()
        self.assertEqual((donnees["statut"], donnees["titre"]), ("inconnu", "Billet inconnu"))

    def test_api_exige_post_et_csrf(self):
        self.assertEqual(self.client.get(reverse("scan_valider")).status_code, 405)
        from django.test import Client

        client_csrf = Client(enforce_csrf_checks=True)
        client_csrf.force_login(self.controleur)
        self.assertEqual(client_csrf.post(reverse("scan_valider"), {"code": self.p.code}).status_code, 403)

    def test_compteur(self):
        valider_billet(self.p.code, self.controleur)
        self.assertEqual(self.client.get(reverse("scan_compteur")).json(), {"entrees": 1, "total": 1})

    def test_anonyme_et_sans_role_refuses(self):
        self.client.logout()
        r = self.client.post(reverse("scan_valider"), {"code": self.p.code})
        self.assertEqual(r.status_code, 302)
        from .outils import creer_utilisateur

        self.client.force_login(creer_utilisateur("sansrole"))
        self.assertEqual(self.client.post(reverse("scan_valider"), {"code": self.p.code}).status_code, 403)
        self.p.refresh_from_db()
        self.assertIsNone(self.p.entre_le)

    def test_gerant_peut_aussi_scanner(self):
        self.client.force_login(creer_gerant())
        self.assertEqual(self.client.post(reverse("scan_valider"), {"code": self.p.code}).json()["statut"], "valide")
