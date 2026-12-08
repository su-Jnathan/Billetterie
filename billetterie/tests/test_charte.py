"""Charte graphique DSNT : pages, polices locales, gabarit du mail."""
import re
from pathlib import Path

from django.contrib.staticfiles import finders
from django.test import TestCase
from django.urls import reverse

from billetterie.models import EtatEnvoi, Participant, formater_code
from billetterie.services.mails import QR_AFFICHE_PX, construire_message, rendre_texte
from billetterie.views.importer import lire_rapport

from .outils import creer_controleur, creer_gerant, creer_roles

TEMPLATES = Path(__file__).resolve().parent.parent / "templates"


class PolicesEtRessourcesTests(TestCase):
    def test_polices_hebergees_localement(self):
        for nom in ("poppins-400", "poppins-600", "poppins-700", "poppins-800", "pinyon-script-400", "great-vibes-400"):
            chemin = finders.find(f"billetterie/fonts/{nom}.woff2")
            self.assertIsNotNone(chemin, nom)
            self.assertEqual(Path(chemin).read_bytes()[:4], b"wOF2")
        css = Path(finders.find("billetterie/css/style.css")).read_text(encoding="utf-8")
        self.assertIn("--bord: #6e1020", css)
        self.assertIn("--creme: #f5f1ea", css)

    def test_aucune_ressource_externe_ni_generation_cote_navigateur(self):
        for gabarit in TEMPLATES.rglob("*.html"):
            contenu = gabarit.read_text(encoding="utf-8")
            for interdit in ("fonts.googleapis", "qrcode-generator", "html2canvas", "cdn.jsdelivr"):
                self.assertNotIn(interdit, contenu, f"{interdit} dans {gabarit.name}")


class PagesTests(TestCase):
    def setUp(self):
        creer_roles()

    def test_connexion(self):
        r = self.client.get(reverse("login"))
        self.assertContains(r, "Département des sciences<br>numériques &amp; techniques")
        self.assertContains(r, 'class="titre-carte">Connexion')
        self.assertContains(r, "billetterie/css/style.css")

    def test_navigation_selon_le_role(self):
        self.client.force_login(creer_controleur())
        r = self.client.get(reverse("scan"))
        self.assertContains(r, 'href="/scan/" class="actif"')
        for lien in ('href="/suivi/"', 'href="/importer/"', 'href="/envoi/"', 'href="/admin/"'):
            self.assertNotContains(r, lien)

        self.client.force_login(creer_gerant())
        r = self.client.get(reverse("suivi"))
        self.assertContains(r, 'href="/suivi/" class="actif"')
        for lien in ('href="/importer/"', 'href="/envoi/"', 'href="/scan/"', 'href="/admin/"'):
            self.assertContains(r, lien)

    def test_pages_d_erreur(self):
        r = self.client.get("/page-qui-n-existe-pas/")
        self.assertEqual(r.status_code, 404)
        self.assertContains(r, "Page introuvable", status_code=404)
        self.assertContains(r, "style.css", status_code=404)
        self.client.force_login(creer_controleur())
        r = self.client.get(reverse("suivi"))
        self.assertContains(r, "Accès refusé", status_code=403)

    def test_message_limite_gmail_sur_la_page_envoi(self):
        self.client.force_login(creer_gerant())
        r = self.client.get(reverse("envoi"))
        self.assertContains(r, 'id="alerte-quota" role="status" hidden')
        EtatEnvoi.objects.update_or_create(pk=1, defaults={"reprise_auto": True})
        r = self.client.get(reverse("envoi"))
        self.assertContains(r, "Limite d'envoi Gmail atteinte.")
        self.assertNotContains(r, 'id="alerte-quota" role="status" hidden')

    def test_apercu_du_billet_dans_le_suivi(self):
        self.client.force_login(creer_gerant())
        p = Participant.objects.create(nom="Awa Koné", email="awa@example.com")
        r = self.client.get(reverse("suivi"))
        self.assertContains(r, 'class="apercu-billet" src="/envoi/apercu/"')
        self.assertContains(r, f'/envoi/apercu/?participant={p.pk}')
        r = self.client.get(reverse("apercu_mail"), {"participant": p.pk})
        self.assertContains(r, "Awa Koné")
        self.assertContains(r, formater_code(p.code))
        self.assertEqual(r["X-Frame-Options"], "SAMEORIGIN")
        self.assertEqual(self.client.get(reverse("apercu_mail"), {"participant": 999}).status_code, 404)

    def test_apercu_refuse_au_controleur(self):
        self.client.force_login(creer_controleur())
        self.assertEqual(self.client.get(reverse("apercu_mail")).status_code, 403)

    def test_lecture_du_rapport(self):
        self.assertEqual(
            lire_rapport("Ligne 4 : adresse mal formée : x\n\nLigne 12 : domaine inexistant (a.zz) : b@a.zz"),
            [{"ligne": 4, "raison": "adresse mal formée : x"},
             {"ligne": 12, "raison": "domaine inexistant (a.zz) : b@a.zz"}],
        )


class GabaritMailTests(TestCase):
    def setUp(self):
        self.p = Participant.objects.create(nom="Awa Koné", email="awa@example.com")
        msg, _ = construire_message(self.p)
        self.html = msg.alternatives[0][0]
        self.texte = rendre_texte(self.p)

    def test_compatible_messageries(self):
        bas = self.html.lower()
        for interdit in ("display:flex", "display: flex", "::before", "::after", "gradient", "<script", "writing-mode"):
            self.assertNotIn(interdit, bas, interdit)
        self.assertIn('width="700"', self.html)  # ≈ 2:1 pour loger le QR de 200 px (choix validé)
        self.assertIn('role="presentation"', self.html)
        self.assertLess(len(self.html.encode("utf-8")), 100 * 1024)

    def test_informations_en_texte(self):
        for info in ("18.12.2026", "Haliat Parc Yamoussoukro", "Rue du Lycée scientifique", "9H30", "18H30",
                     "Tenue élégante exigée", "Soirée de binômage de la nouvelle promo 2026"):
            self.assertIn(info, self.html, info)
        for info in ("18.12.2026", "Haliat Parc Yamoussoukro", "9H30", "18H30", "tenue élégante exigée",
                     "Awa Koné", formater_code(self.p.code)):
            self.assertIn(info, self.texte, info)

    def test_qr_code_au_moins_200_px_et_rien_par_dessus(self):
        self.assertGreaterEqual(QR_AFFICHE_PX, 200)
        img = re.search(r'<img src="cid:[^"]+"[^>]*alt="QR code[^>]*>', self.html).group(0)
        self.assertIn(f'width="{QR_AFFICHE_PX}"', img)
        # La cellule du QR code ne contient que l'image (rien par-dessus), sur la crème du billet
        cellule = re.search(r'<td [^>]*class="zone-qr"[^>]*>(.*?)</td>', self.html, re.S).group(1)
        self.assertEqual(cellule.strip(), img)
        self.assertIn("background:#f5f1ea", img)
        # Équerres bordeaux autour : bandes du haut et du bas, côtés gauche et droit
        for repere in ("equerres-haut", "equerres-bas", "equerres-gauche", "equerres-droite"):
            self.assertIn(f'src="cid:{repere}@billetterie"', self.html)

    def test_mobile_talon_sous_le_corps(self):
        self.assertIn("@media only screen and (max-width: 619px)", self.html)
        self.assertIn("td.col { display: block !important;", self.html)
        self.assertIn('class="col col-talon"', self.html)
        # Le QR garde ses 200 px : il n'a pas la classe des images qui s'adaptent à la largeur
        img = re.search(r'<img src="cid:[^"]+"[^>]*alt="QR code[^>]*>', self.html).group(0)
        self.assertNotIn("fluide", img)

    def test_colonnes_et_hauteurs(self):
        """Largeurs des colonnes = 700 px ; dans le corps et le talon, la somme des hauteurs fait 360 px."""
        from billetterie.services.images_billet import MAIL_COLONNES, MAIL_H
        self.assertEqual(sum(MAIL_COLONNES.values()), 700)
        self.assertEqual(MAIL_H, 360)

    def test_polices_manuscrites_avec_repli(self):
        self.assertIn("'Poppins',Arial,Helvetica,sans-serif", self.html)
        # Les textes manuscrits sont des images (Pinyon Script et Great Vibes ne s'affichent pas dans Gmail)
        self.assertNotIn("Pinyon", self.html)
        # QR code + 13 images du billet, toutes intégrées au mail (aucune image distante) et avec un texte alternatif
        balises = re.findall(r"<img [^>]*>", self.html)
        self.assertEqual(len(balises), 14)
        for balise in balises:
            self.assertRegex(balise, r'src="cid:')
            self.assertIn("alt=", balise)
