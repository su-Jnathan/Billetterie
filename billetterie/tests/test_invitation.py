"""Page publique « Votre invitation » et son lien dans le mail du billet."""
import base64
import re

from django.conf import settings
from django.test import TestCase, override_settings
from django.urls import reverse

from billetterie.models import Participant
from billetterie.services.billets import generer_qr_png, qr_data_uri
from billetterie.services.importation import suspendre_participant
from billetterie.services.mails import construire_message, rendre_texte

from .outils import creer_gerant, creer_roles

SITE = "https://billets.exemple.ci"


def conf(**valeurs):
    return override_settings(BILLETTERIE={**settings.BILLETTERIE, **valeurs})


class PageInvitationTests(TestCase):
    def setUp(self):
        self.p = Participant.objects.create(nom="Awa Koné", email="awa@example.com")
        self.url = reverse("invitation", args=[self.p.code])

    def test_token_valide_page_avec_nom_et_qr_sans_connexion(self):
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Awa Koné")
        self.assertContains(r, 'class="b-qr"><img src="data:image/png;base64,')
        self.assertTemplateUsed(r, "billetterie/invitation_reveal.html")

    def test_qr_identique_a_celui_du_billet(self):
        r = self.client.get(self.url)
        src = re.search(r'class="b-qr"><img src="([^"]+)"', r.content.decode()).group(1)
        self.assertEqual(src, qr_data_uri(self.p.code))
        # même image PNG que celle jointe au mail du billet, qui n'encode que le code
        self.assertEqual(base64.b64decode(src.split(",", 1)[1]), generer_qr_png(self.p.code))

    def test_en_tetes_noindex(self):
        r = self.client.get(self.url)
        self.assertIn("noindex", r["X-Robots-Tag"])
        self.assertEqual(r["Referrer-Policy"], "no-referrer")
        self.assertContains(r, '<meta name="robots" content="noindex, nofollow">')

    def test_token_invalide_404(self):
        for token in ("INCONNU", "A" * 16, self.p.code.lower(), str(self.p.pk)):
            with self.subTest(token=token):
                self.assertEqual(self.client.get(reverse("invitation", args=[token])).status_code, 404)

    def test_acces_suspendu_404(self):
        creer_roles()
        suspendre_participant(self.p, creer_gerant())
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_page_ne_modifie_pas_le_billet(self):
        self.client.get(self.url)
        self.p.refresh_from_db()
        self.assertIsNone(self.p.entre_le)


@conf(SITE_URL=SITE)
class MailInvitationTests(TestCase):
    def setUp(self):
        self.p = Participant.objects.create(nom="Awa Koné", email="awa@example.com")
        msg, _ = construire_message(self.p)
        self.html = msg.alternatives[0][0]
        self.url_page = f"{SITE}/invitation/{self.p.code}/"
        self.url_gif = f"{SITE}/static/invitations/reveal/img/invitation-parrainage.gif"

    def test_mail_contient_les_url_absolues_de_la_page_et_du_gif(self):
        self.assertIn(f'href="{self.url_page}"', self.html)
        self.assertIn(f'src="{self.url_gif}"', self.html)
        self.assertIn("Ouvrir mon invitation", self.html)

    def test_bloc_en_haut_du_mail_sans_retirer_le_billet(self):
        self.assertLess(self.html.index(self.url_gif), self.html.index('alt="Votre billet'))
        self.assertIn('alt="QR code', self.html)

    def test_version_texte_avec_le_lien(self):
        self.assertIn(f"Ouvrir mon invitation : {self.url_page}", rendre_texte(self.p))

    def test_gif_non_joint_au_mail(self):
        msg, _ = construire_message(self.p)
        noms = [part.get_filename() for part in msg.message().walk() if part.get_filename()]
        self.assertNotIn("invitation-parrainage.gif", noms)
        self.assertLessEqual(len(noms), 2)


class LienSuiviTests(TestCase):
    def test_lien_invitation_dans_le_suivi(self):
        creer_roles()
        self.client.force_login(creer_gerant())
        p = Participant.objects.create(nom="Awa Koné", email="awa@example.com")
        r = self.client.get(reverse("suivi"))
        self.assertContains(r, f'href="/invitation/{p.code}/"')
        self.assertContains(r, "Invitation animée")
