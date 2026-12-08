"""Lot 3 : codes et QR codes, modèle du designer, envoi de test."""
import email
import email.policy
import tempfile
from io import BytesIO
from pathlib import Path

import qrcode
from django.conf import settings
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from billetterie.models import Journal, Participant, formater_code
from billetterie.services.billets import MARGE_MODULES, TAILLE_MIN_PX, generer_qr_png
from billetterie.services.mails import construire_message, verifier_modele

from .outils import creer_controleur, creer_gerant, creer_roles


def conf(**valeurs):
    return override_settings(BILLETTERIE={**settings.BILLETTERIE, **valeurs})


class QRCodeTests(TestCase):
    def test_qr_fonce_sur_blanc_taille_et_marge(self):
        image = Image.open(BytesIO(generer_qr_png("ABCDEFGHJKMNPQRS"))).convert("L")
        self.assertGreaterEqual(image.width, TAILLE_MIN_PX)
        self.assertGreaterEqual(image.height, TAILLE_MIN_PX)
        teintes = set(image.getdata())
        self.assertEqual(len(teintes), 2)  # deux teintes seulement : modules et fond
        self.assertIn(255, teintes)  # fond blanc
        self.assertLess(min(teintes), 64)  # modules bordeaux très foncés : lus comme du noir
        for x, y in ((0, 0), (image.width - 1, 0), (0, image.height - 1), (image.width - 1, image.height - 1)):
            self.assertEqual(image.getpixel((x, y)), 255)  # marge blanche

    def test_qr_encode_uniquement_le_code(self):
        """Le motif de l'image correspond exactement à un QR code contenant seulement le code."""
        code = "ABCDEFGHJKMNPQRS"
        image = Image.open(BytesIO(generer_qr_png(code))).convert("L")
        attendu = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=0)
        attendu.add_data(code)
        attendu.make(fit=True)
        n = attendu.modules_count
        module = image.width // (n + 2 * MARGE_MODULES)
        for ligne in range(n):
            for col in range(n):
                x = (col + MARGE_MODULES) * module + module // 2
                y = (ligne + MARGE_MODULES) * module + module // 2
                self.assertEqual(image.getpixel((x, y)) < 128, attendu.modules[ligne][col])


class MailTests(TestCase):
    def setUp(self):
        self.p = Participant.objects.create(nom="Léa <Dupont>", email="lea@example.com")

    def _analyser(self, msg):
        return email.message_from_bytes(msg.message().as_bytes(), policy=email.policy.default)

    @conf(REPLY_TO="contact@example.org", SUJET_MAIL="Votre billet pour Le Gala")
    def test_structure_du_mail(self):
        msg, message_id = construire_message(self.p)
        brut = self._analyser(msg)

        self.assertEqual(brut["Subject"], "Votre billet pour Le Gala")
        self.assertEqual(brut["To"], "lea@example.com")
        self.assertEqual(brut["Reply-To"], "contact@example.org")
        self.assertEqual(brut["Message-ID"], message_id)
        # Pas de multipart/mixed : aucune pièce jointe « attachment », seulement des images intégrées
        self.assertEqual(brut.get_content_type(), "multipart/related")
        alternative, *images = brut.get_payload()
        texte, html = alternative.get_payload()
        self.assertEqual(texte.get_content_type(), "text/plain")
        self.assertEqual(html.get_content_type(), "text/html")

        # Le billet complet (1600 × 600) puis le QR code seul, tous deux cités par le HTML
        billet, qr = images
        for image in images:
            self.assertEqual(image.get_content_type(), "image/png")
            self.assertEqual(image.get_content_disposition(), "inline")
            self.assertIn(f'src="cid:{image["Content-ID"].strip("<>")}"', html.get_content())
        self.assertEqual(Image.open(BytesIO(billet.get_content())).size, (1600, 600))
        self.assertEqual(qr.get_content(), generer_qr_png(self.p.code))

        # Nom (échappé en HTML) et code dans les deux versions
        self.assertIn("Léa &lt;Dupont&gt;", html.get_content())
        self.assertIn(formater_code(self.p.code), html.get_content())
        self.assertIn("Léa <Dupont>", texte.get_content())
        self.assertIn(formater_code(self.p.code), texte.get_content())

    def test_au_plus_deux_pieces_jointes_et_content_id_dans_le_html(self):
        """Délivrabilité : Gmail n'affiche que le billet (et le QR code), intégrés au corps du mail."""
        brut = self._analyser(construire_message(self.p)[0])
        html = next(p for p in brut.walk() if p.get_content_type() == "text/html").get_content()
        pieces = [p for p in brut.walk() if not p.is_multipart() and p.get_content_maintype() != "text"]
        self.assertLessEqual(len(pieces), 2)
        self.assertTrue(pieces)
        for piece in pieces:
            self.assertEqual(piece.get_content_disposition(), "inline")
            self.assertTrue(piece["Content-ID"])
            self.assertIn(f'cid:{piece["Content-ID"].strip("<>")}', html)

    def test_version_texte_avec_le_code_en_clair(self):
        brut = self._analyser(construire_message(self.p)[0])
        texte = next(p for p in brut.walk() if p.get_content_type() == "text/plain").get_content()
        self.assertIn(f"Code du billet : {formater_code(self.p.code)}", texte)
        self.assertIn("Léa <Dupont>", texte)
        self.assertNotIn("<img", texte)

    def test_pas_de_reply_to_par_defaut(self):
        with conf(REPLY_TO=""):
            msg, _ = construire_message(self.p)
        self.assertIsNone(self._analyser(msg)["Reply-To"])

    def test_modele_par_defaut_conforme(self):
        self.assertEqual(verifier_modele(), [])

    def test_modele_du_designer_et_controles(self):
        with tempfile.TemporaryDirectory() as dossier:
            html = Path(dossier) / "designer.html"
            texte = Path(dossier) / "designer.txt"
            texte.write_text("Bonjour {{ nom }}, code {{ code }}", encoding="utf-8")

            html.write_text("<p>Salut {{ nom }}</p>{{ qr_code }}<p>{{ code }}</p>", encoding="utf-8")
            with conf(MODELE_MAIL_HTML=str(html), MODELE_MAIL_TEXTE=str(texte)):
                self.assertEqual(verifier_modele(), [])
                msg, _ = construire_message(self.p)
                self.assertIn("Salut Léa", msg.alternatives[0][0])
                # Le modèle n'affiche que le QR code : le billet complet n'est pas joint
                parties = [p for p in self._analyser(msg).walk() if p.get_content_maintype() == "image"]
                self.assertEqual(len(parties), 1)

            html.write_text("<p>{{ nom }} {{ code }}</p><script>alert(1)</script>" + "x" * 110_000, encoding="utf-8")
            with conf(MODELE_MAIL_HTML=str(html), MODELE_MAIL_TEXTE=str(texte)):
                avertissements = " ".join(verifier_modele())
            self.assertIn("qr_code", avertissements)
            self.assertIn("JavaScript", avertissements)
            self.assertIn("100 Ko", avertissements)

    def test_taille_du_html_sous_100_ko(self):
        msg, _ = construire_message(self.p)
        self.assertLess(len(msg.alternatives[0][0].encode()), 100 * 1024)


class PageEnvoiTests(TestCase):
    def setUp(self):
        creer_roles()
        self.gerant = creer_gerant(email="chef@example.com")
        self.client.force_login(self.gerant)

    def test_page_et_apercu(self):
        r = self.client.get(reverse("envoi"))
        self.assertContains(r, "chef@example.com")
        r = self.client.get(reverse("apercu_mail"))
        self.assertContains(r, "data:image/png;base64,")
        self.assertContains(r, "Camille Exemple")

    def test_envoyer_un_test_vers_le_gerant(self):
        r = self.client.post(reverse("envoyer_test"), {"adresse": "chef@example.com"}, follow=True)
        self.assertContains(r, "Mail de test envoyé")
        self.assertEqual(len(mail.outbox), 1)
        envoye = mail.outbox[0]
        self.assertEqual(envoye.to, ["chef@example.com"])
        self.assertTrue(envoye.subject.startswith("[TEST] "))
        self.assertEqual(Participant.objects.count(), 0)  # participant fictif, rien en base
        self.assertTrue(Journal.objects.filter(action=Journal.Action.ENVOI_TEST).exists())

    def test_erreur_gmail_affichee(self):
        import smtplib
        from unittest import mock

        with mock.patch(
            "django.core.mail.backends.locmem.EmailBackend.send_messages",
            side_effect=smtplib.SMTPAuthenticationError(535, b"bad"),
        ):
            r = self.client.post(reverse("envoyer_test"), {"adresse": "chef@example.com"}, follow=True)
        self.assertContains(r, "mot de passe d")

    def test_controleur_refuse(self):
        self.client.force_login(creer_controleur())
        self.assertEqual(self.client.post(reverse("envoyer_test"), {"adresse": "x@example.com"}).status_code, 403)
        self.assertEqual(len(mail.outbox), 0)


class BilletPngTests(TestCase):
    """Billet joint au mail et affiché sur /billet/ : format de la maquette, QR code lisible et exact."""

    CODE = "ABCDEFGHJKMNPQRS"

    def _billet(self):
        from billetterie.services.images_billet import billet_png

        return Image.open(BytesIO(billet_png("Awa Koné", formater_code(self.CODE), self.CODE))).convert("L")

    def test_format_8_3(self):
        self.assertEqual(self._billet().size, (1600, 600))

    def test_qr_au_moins_200_px_et_encode_uniquement_le_code(self):
        """Repère le QR dans le billet et compare chaque module à un QR code ne contenant que le code."""
        from billetterie.services.images_billet import QR_MODULE_PX, position_qr, qr_px_dans_billet

        image = self._billet()
        cote = qr_px_dans_billet(self.CODE)
        self.assertGreaterEqual(cote, TAILLE_MIN_PX)
        attendu = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=0)
        attendu.add_data(self.CODE)
        attendu.make(fit=True)
        n = attendu.modules_count
        qx, qy = position_qr(self.CODE)
        self.assertTrue(1082 < qx and qx + cote < 1600 and 100 < qy and qy + cote < 400)  # dans le talon
        x0, y0 = qx + MARGE_MODULES * QR_MODULE_PX, qy + MARGE_MODULES * QR_MODULE_PX
        for (x, y) in ((qx + 2, qy + 2), (qx + cote - 3, qy + cote - 3)):
            self.assertGreater(image.getpixel((x, y)), 200)  # zone de silence claire (crème)
        for ligne in range(n):
            for col in range(n):
                x = x0 + col * QR_MODULE_PX + QR_MODULE_PX // 2
                y = y0 + ligne * QR_MODULE_PX + QR_MODULE_PX // 2
                self.assertEqual(image.getpixel((x, y)) < 128, attendu.modules[ligne][col], (ligne, col))
