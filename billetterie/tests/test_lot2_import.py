"""Lot 2 : import Excel, vérification des adresses, rapport.

Le DNS est simulé : les tests tournent sans réseau.
"""
import shutil
import tempfile
from io import BytesIO
from unittest import mock

from django.conf import settings
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from openpyxl import load_workbook

from billetterie.models import Import, Journal, Participant
from billetterie.services.excel import FichierInvalide, lire_participants
from billetterie.services.importation import importer_fichier
from billetterie.services.verification import VerificateurEmails, VerificationImpossible

from .outils import creer_controleur, creer_gerant, creer_roles, fichier_excel

# Domaine → réponse DNS simulée. Tout domaine absent = inexistant.
DNS_SIMULE = {
    "gmail.com": "ok",
    "example.com": "ok",
    "orange.fr": "ok",
    "sansmx.fr": "sans_mx",
}


def faux_dns(domaine):
    return DNS_SIMULE.get(domaine, "inexistant")


def dns_hors_ligne(domaine):
    raise VerificationImpossible("Impossible de vérifier les domaines : pas de connexion.")


MEDIA_TEMP = tempfile.mkdtemp(prefix="billetterie-tests-")


@override_settings(MEDIA_ROOT=MEDIA_TEMP)
@mock.patch("billetterie.services.verification.resoudre_mx", side_effect=faux_dns)
class ImportTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_TEMP, ignore_errors=True)

    def setUp(self):
        creer_roles()
        self.gerant = creer_gerant()

    def test_fichier_de_recette_produit_le_bon_rapport(self, _dns):
        """Critère de recette : valides, mal formées, domaine inexistant et doublons."""
        f = fichier_excel([
            ("Alice Martin", "alice@gmail.com"),          # 2 valide
            ("Bob", "  Bob@Example.com "),                # 3 valide (espaces, majuscules)
            ("Carla", "carla.gmail.com"),                 # 4 mal formée
            ("Denis", "denis@gmial.com"),                 # 5 domaine inexistant
            ("Alice bis", "ALICE@gmail.com"),             # 6 doublon dans le fichier
            ("Eve", "eve@@orange.fr"),                    # 7 mal formée
            (None, None),                                 # 8 ligne vide : ignorée sans bruit
            ("", "sansnom@orange.fr"),                    # 9 nom manquant
            ("Fred", "fred@sansmx.fr"),                   # 10 domaine sans MX
            ("Gaëlle", "gaelle@orange.fr"),               # 11 valide
        ])
        res = importer_fichier(f, self.gerant)
        imp = res.import_

        self.assertEqual((imp.ajoutes, imp.ignores, imp.rejetes), (3, 1, 5))
        self.assertEqual(
            set(Participant.objects.values_list("email", flat=True)),
            {"alice@gmail.com", "bob@example.com", "gaelle@orange.fr"},
        )
        lignes = {r.ligne: r.raison for r in res.rejets}
        self.assertEqual(set(lignes), {4, 5, 7, 9, 10})
        self.assertIn("mal formée", lignes[4])
        self.assertIn("domaine inexistant", lignes[5])
        self.assertIn("nom manquant", lignes[9])
        self.assertIn("serveur de messagerie", lignes[10])
        self.assertIn("Ligne 5 : domaine inexistant (gmial.com)", imp.rapport)
        self.assertEqual(res.ignores[0].ligne, 6)
        self.assertTrue(Journal.objects.filter(action=Journal.Action.IMPORT).exists())
        self.assertTrue(imp.fichier.name.startswith("imports/"))

    def test_domaines_apple_acceptes(self, _dns):
        """Critère de recette : iCloud et adresses masquées Apple acceptées."""
        f = fichier_excel([
            ("A", "a@icloud.com"),
            ("B", "b@me.com"),
            ("C", "c@mac.com"),
            ("D", "x7k2abcd9@privaterelay.appleid.com"),
        ])
        imp = importer_fichier(f, self.gerant).import_
        self.assertEqual((imp.ajoutes, imp.rejetes), (4, 0))

    def test_reimport_n_ajoute_que_les_nouvelles_lignes(self, _dns):
        """Critère de recette : même fichier complété → seules les nouvelles lignes."""
        lignes = [("Alice", "alice@gmail.com"), ("Bob", "bob@example.com")]
        importer_fichier(fichier_excel(lignes), self.gerant)
        codes_avant = dict(Participant.objects.values_list("email", "code"))

        lignes.append(("Chloé", "chloe@orange.fr"))
        imp = importer_fichier(fichier_excel(lignes), self.gerant).import_

        self.assertEqual((imp.ajoutes, imp.ignores, imp.rejetes), (1, 2, 0))
        self.assertEqual(Participant.objects.count(), 3)
        for email, code in codes_avant.items():
            self.assertEqual(Participant.objects.get(email=email).code, code)  # pas de nouveau code

    def test_entetes_insensibles_casse_et_espaces(self, _dns):
        f = fichier_excel([("Zoé", "zoe@gmail.com")], entetes=("  NOM ", " E-Mail  "))
        self.assertEqual(importer_fichier(f, self.gerant).import_.ajoutes, 1)
        # Colonnes dans l'ordre inverse : l'import se base sur les titres, pas sur la position.
        f = fichier_excel([("yan@gmail.com", "Yan")], entetes=("email", "nom"))
        self.assertEqual(importer_fichier(f, self.gerant).import_.ajoutes, 1)

    def test_colonnes_manquantes(self, _dns):
        with self.assertRaisesMessage(FichierInvalide, "Email"):
            importer_fichier(fichier_excel([("A", "a@gmail.com")], entetes=("Nom", "Téléphone")), self.gerant)
        self.assertEqual(Import.objects.count(), 0)

    def test_fichier_illisible(self, _dns):
        faux = SimpleUploadedFile("liste.xlsx", b"ceci n'est pas un fichier excel")
        with self.assertRaises(FichierInvalide):
            lire_participants(faux)

    def test_pas_de_connexion_arrete_l_import(self, dns):
        dns.side_effect = dns_hors_ligne
        with self.assertRaises(VerificationImpossible):
            importer_fichier(fichier_excel([("A", "a@gmail.com")]), self.gerant)
        self.assertEqual(Participant.objects.count(), 0)
        self.assertEqual(Import.objects.count(), 0)

    def test_coupure_en_cours_d_import_n_enregistre_rien(self, dns):
        appels = {"n": 0}

        def coupure(domaine):
            appels["n"] += 1
            if appels["n"] > 2:
                raise VerificationImpossible("coupure")
            return "ok"

        dns.side_effect = coupure
        f = fichier_excel([("A", "a@a.fr"), ("B", "b@b.fr"), ("C", "c@c.fr")])
        with self.assertRaises(VerificationImpossible):
            importer_fichier(f, self.gerant)
        self.assertEqual(Participant.objects.count(), 0)

    def test_cache_dns_par_domaine(self, dns):
        f = fichier_excel([(f"P{i}", f"p{i}@gmail.com") for i in range(50)])
        importer_fichier(f, self.gerant)
        self.assertEqual(dns.call_count, 2)  # test de connexion + gmail.com une seule fois

    # --- Pages ---

    def test_page_import_et_rapport(self, _dns):
        self.client.force_login(self.gerant)
        self.assertEqual(self.client.get(reverse("importer")).status_code, 200)
        f = fichier_excel([("Alice", "alice@gmail.com"), ("X", "x@gmial.com")])
        r = self.client.post(reverse("importer"), {"fichier": f}, follow=True)
        # Rapport en tableau : n° de ligne et raison dans deux colonnes
        self.assertContains(
            r,
            '<tr><td class="num">3</td><td>domaine inexistant (gmial.com) : x@gmial.com</td></tr>',
            html=True,
        )
        self.assertContains(r, "1 ajouté(s), 0 ignoré(s), 1 rejeté(s)")

    def test_import_lance_l_envoi_des_billets(self, _dns):
        """Les billets partent dès l'import, sans cliquer sur « Envoyer les billets »."""
        self.client.force_login(self.gerant)
        f = fichier_excel([("Alice", "alice@gmail.com"), ("Bob", "bob@example.com")])
        r = self.client.post(reverse("importer"), {"fichier": f}, follow=True)
        self.assertContains(r, "Envoi lancé : 2 billet(s)")
        self.assertEqual(sorted(m.to[0] for m in mail.outbox), ["alice@gmail.com", "bob@example.com"])
        self.assertFalse(Participant.objects.filter(statut_mail=Participant.StatutMail.A_ENVOYER).exists())

    def test_reimport_sans_ajout_envoie_les_billets_en_attente(self, _dns):
        """Un participant importé avant l'envoi automatique reçoit son billet au prochain import."""
        Participant.objects.create(nom="Ancien", email="ancien@gmail.com")
        self.client.force_login(self.gerant)
        self.client.post(reverse("importer"), {"fichier": fichier_excel([("Ancien", "ancien@gmail.com")])})
        self.assertEqual([m.to[0] for m in mail.outbox], ["ancien@gmail.com"])

    def test_envoi_automatique_desactivable(self, _dns):
        self.client.force_login(self.gerant)
        with override_settings(BILLETTERIE={**settings.BILLETTERIE, "ENVOI_AUTO_APRES_IMPORT": False}):
            self.client.post(reverse("importer"), {"fichier": fichier_excel([("A", "a@gmail.com")])})
        self.assertEqual(mail.outbox, [])
        self.assertEqual(Participant.objects.get().statut_mail, Participant.StatutMail.A_ENVOYER)

    def test_page_import_hors_ligne_affiche_un_message(self, dns):
        dns.side_effect = dns_hors_ligne
        self.client.force_login(self.gerant)
        r = self.client.post(reverse("importer"), {"fichier": fichier_excel([("A", "a@gmail.com")])})
        self.assertContains(r, "pas de connexion")

    def test_refuse_autre_chose_qu_un_xlsx(self, _dns):
        self.client.force_login(self.gerant)
        f = SimpleUploadedFile("liste.csv", b"Nom,Email\nA,a@gmail.com")
        r = self.client.post(reverse("importer"), {"fichier": f})
        self.assertContains(r, "format .xlsx")
        self.assertEqual(Participant.objects.count(), 0)

    def test_modele_vide_telechargeable(self, _dns):
        self.client.force_login(self.gerant)
        r = self.client.get(reverse("modele_import"))
        self.assertEqual(r.status_code, 200)
        ws = load_workbook(BytesIO(r.content)).active
        self.assertEqual([c.value for c in ws[1]], ["Nom", "Email"])
        self.assertEqual(ws.max_row, 1)

    def test_controleur_refuse_sur_import(self, _dns):
        """Critère de recette : le compte contrôleur n'accède pas à l'import."""
        self.client.force_login(creer_controleur())
        self.assertEqual(self.client.get(reverse("importer")).status_code, 403)
        r = self.client.post(reverse("importer"), {"fichier": fichier_excel([("A", "a@gmail.com")])})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(Participant.objects.count(), 0)


@mock.patch("billetterie.services.verification.resoudre_mx", side_effect=faux_dns)
class AjoutManuelTests(TestCase):
    """Ajout d'un participant à la main, en plus du fichier Excel."""

    def setUp(self):
        creer_roles()
        self.gerant = creer_gerant()
        self.client.force_login(self.gerant)

    def ajouter(self, nom, email, **kw):
        return self.client.post(reverse("ajout_manuel"), {"nom": nom, "email": email}, follow=True, **kw)

    def test_formulaire_sur_la_page_import(self, _dns):
        r = self.client.get(reverse("importer"))
        self.assertContains(r, 'action="%s"' % reverse("ajout_manuel"))
        self.assertContains(r, "Ajouter un participant")

    def test_ajout_valide_journal_et_billet_envoye(self, _dns):
        r = self.ajouter("  Awa   Koné ", " Awa@Gmail.com ")
        p = Participant.objects.get()
        self.assertEqual((p.nom, p.email), ("Awa Koné", "awa@gmail.com"))
        self.assertContains(r, "Awa Koné (awa@gmail.com) a été ajouté.")
        j = Journal.objects.get(action=Journal.Action.AJOUT)
        self.assertEqual((j.participant, j.utilisateur), (p, self.gerant))
        # Le billet part tout de suite, comme après un import
        self.assertEqual([m.to[0] for m in mail.outbox], ["awa@gmail.com"])
        p.refresh_from_db()
        self.assertNotEqual(p.statut_mail, Participant.StatutMail.A_ENVOYER)

    def test_adresse_deja_inscrite_refusee(self, _dns):
        Participant.objects.create(nom="Awa", email="awa@gmail.com")
        r = self.ajouter("Autre", "AWA@gmail.com")
        self.assertContains(r, "awa@gmail.com est déjà inscrit (au nom de Awa).")
        self.assertEqual(Participant.objects.count(), 1)
        self.assertEqual(mail.outbox, [])

    def test_adresse_invalide_refusee_et_saisie_conservee(self, _dns):
        for email, raison in (("denis@gmial.com", "domaine inexistant (gmial.com)"),
                              ("denis.gmail.com", "pas de @"),
                              ("denis@sansmx.fr", "pas de serveur de messagerie")):
            r = self.ajouter("Denis", email)
            self.assertContains(r, raison)
            self.assertContains(r, f'value="{email}"')
        self.assertEqual(Participant.objects.count(), 0)
        self.assertFalse(Journal.objects.filter(action=Journal.Action.AJOUT).exists())

    def test_nom_obligatoire(self, _dns):
        r = self.ajouter("   ", "a@gmail.com")
        self.assertContains(r, "Ce champ est obligatoire.")
        self.assertEqual(Participant.objects.count(), 0)

    def test_hors_ligne_rien_enregistre(self, dns):
        dns.side_effect = dns_hors_ligne
        r = self.ajouter("A", "a@gmail.com")
        self.assertContains(r, "pas de connexion")
        self.assertEqual(Participant.objects.count(), 0)

    def test_sans_envoi_automatique_le_billet_attend(self, _dns):
        with override_settings(BILLETTERIE={**settings.BILLETTERIE, "ENVOI_AUTO_APRES_IMPORT": False}):
            self.ajouter("A", "a@gmail.com")
        self.assertEqual(mail.outbox, [])
        self.assertEqual(Participant.objects.get().statut_mail, Participant.StatutMail.A_ENVOYER)

    def test_reserve_au_gerant_et_en_post(self, _dns):
        self.assertEqual(self.client.get(reverse("ajout_manuel")).status_code, 405)
        self.client.force_login(creer_controleur())
        r = self.client.post(reverse("ajout_manuel"), {"nom": "A", "email": "a@gmail.com"})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(Participant.objects.count(), 0)


class VerificateurTests(TestCase):
    @mock.patch("billetterie.services.verification.resoudre_mx", side_effect=faux_dns)
    def test_normalisation(self, _dns):
        v = VerificateurEmails()
        self.assertEqual(v.verifier(" Jean.Dupont @Gmail.com "), ("jean.dupont@gmail.com", None))
        self.assertEqual(v.verifier("")[1], "email manquant")
        self.assertIn("mal formée", v.verifier("jean@")[1])
        self.assertIn("mal formée", v.verifier("jean dupont@@gmail.com")[1])
