"""Mise en page « tableau de bord » du gérant et données des graphiques."""
from datetime import datetime, timedelta
from unittest import mock

from django.conf import settings
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from io import BytesIO

from PIL import Image

from billetterie.models import Journal, Participant
from billetterie.services.scan import valider_billet
from billetterie.services.tableau import calendrier, courbe, donnees_tableau

from .outils import creer_controleur, creer_gerant, creer_roles

S = Participant.StatutMail


def conf(**valeurs):
    return override_settings(BILLETTERIE={**settings.BILLETTERIE, **valeurs})


def a(jour, heure=12, minute=0):
    return timezone.make_aware(datetime.combine(jour, datetime.min.time()).replace(hour=heure, minute=minute))


@conf(DATE_EVENEMENT_ISO="2026-12-18", HORAIRES_EVENEMENT="Parrainage=9H30,Soirée=18H30", LIMITE_MAILS_JOUR=500)
class DonneesTests(TestCase):
    def setUp(self):
        creer_roles()
        self.controleur = creer_controleur()
        Participant.objects.create(nom="A", email="a@example.com")
        self.b = Participant.objects.create(nom="B", email="b@example.com", statut_mail=S.ENVOYE)
        Participant.objects.create(nom="C", email="c@example.com", statut_mail=S.REJETE)
        self.d = Participant.objects.create(nom="D", email="d@example.com", statut_mail=S.ENVOYE)

    def test_compteurs_repartition_et_barres(self):
        valider_billet(self.b.code, self.controleur)
        d = donnees_tableau()
        self.assertEqual(d["compteurs"], {"total": 4, "a_envoyer": 1, "envoyes": 2, "rejetes": 1, "entres": 1})
        self.assertEqual([(s["cle"], s["valeur"]) for s in d["repartition"]["segments"]],
                         [("envoye", 2), ("a_envoyer", 1), ("rejete", 1)])
        barres = {b["cle"]: b for b in d["barres"]}
        self.assertEqual(barres["envoi"]["valeur"], 75)     # 3 traités sur 4
        self.assertEqual(barres["entree"]["valeur"], 25)    # 1 entré sur 4
        self.assertEqual(barres["quota"]["valeur"], 0)

    def test_avant_l_evenement_envois_par_jour(self):
        maintenant = a(timezone.localdate().replace(year=2026, month=12, day=10), 15)
        Journal.objects.create(action=Journal.Action.ENVOI, participant=self.b)
        Journal.objects.filter(participant=self.b).update(horodatage=maintenant - timedelta(days=1))
        c = courbe(maintenant)
        self.assertEqual(c["mode"], "envois")
        self.assertEqual(len(c["points"]), 14)
        self.assertEqual(c["points"][-1], {"etiquette": "10/12", "valeur": 0})
        self.assertEqual(c["points"][-2], {"etiquette": "09/12", "valeur": 1})

    def test_jour_j_entrees_par_heure(self):
        jour_j = datetime(2026, 12, 18).date()
        Participant.objects.filter(pk=self.b.pk).update(entre_le=a(jour_j, 19, 5))
        Participant.objects.filter(pk=self.d.pk).update(entre_le=a(jour_j, 19, 40))
        c = courbe(a(jour_j, 21))
        self.assertEqual(c["mode"], "entrees")
        self.assertIn("18.12.2026", c["titre"])
        heures = {p["etiquette"]: p["valeur"] for p in c["points"]}
        self.assertEqual(heures["19h"], 2)
        self.assertEqual(heures["9h"], 0)

    def test_calendrier_et_compte_a_rebours(self):
        cal = calendrier(a(datetime(2026, 12, 7).date()))
        self.assertEqual(cal["titre"], "18 décembre 2026")
        self.assertEqual(cal["rebours"], "J-11")
        self.assertEqual([j["numero"] for j in cal["jours"]], [14, 15, 16, 17, 18, 19, 20])
        self.assertEqual([j["nom"] for j in cal["jours"] if j["evenement"]], ["Ven"])
        self.assertEqual(cal["horaires"], [("Parrainage", "9H30"), ("Soirée", "18H30")])
        self.assertEqual(calendrier(a(datetime(2026, 12, 18).date()))["rebours"], "Jour J")


class PagesTableauTests(TestCase):
    def setUp(self):
        creer_roles()
        self.gerant = creer_gerant()

    def test_tableau_de_bord(self):
        self.client.force_login(self.gerant)
        r = self.client.get(reverse("tableau_de_bord"))
        self.assertContains(r, 'id="donnees-initiales"')
        self.assertContains(r, "Répartition des billets")
        self.assertContains(r, 'class="stat plein"')
        self.assertContains(r, "18 décembre 2026")
        self.assertContains(r, "billetterie/js/tableau.js")
        self.assertNotContains(r, "cdn.")

    def test_barre_laterale_et_barre_superieure(self):
        self.client.force_login(self.gerant)
        r = self.client.get(reverse("importer"))
        self.assertContains(r, 'class="laterale"')
        self.assertContains(r, 'href="/importer/" class="actif"')
        for libelle in ("Tableau de bord", "Importer", "Envoi", "Participants", "Aperçu du billet", "Admin",
                        "Se déconnecter"):
            self.assertContains(r, libelle)
        self.assertContains(r, 'action="/suivi/" class="recherche"')
        self.assertContains(r, '<span class="utilisateur-role">Gérant</span>', html=True)

    def test_recherche_de_la_barre_superieure(self):
        self.client.force_login(self.gerant)
        Participant.objects.create(nom="Awa Koné", email="awa@example.com")
        Participant.objects.create(nom="Yao", email="yao@example.com")
        r = self.client.get(reverse("suivi"), {"q": "awa"})
        self.assertEqual([p.nom for p in r.context["page"]], ["Awa Koné"])

    def test_donnees_json_reservees_au_gerant(self):
        self.client.force_login(self.gerant)
        d = self.client.get(reverse("donnees_tableau")).json()
        self.assertEqual(set(d), {"compteurs", "repartition", "barres", "courbe"})
        self.client.force_login(creer_controleur())
        self.assertEqual(self.client.get(reverse("donnees_tableau")).status_code, 403)
        self.assertEqual(self.client.get(reverse("tableau_de_bord")).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("donnees_tableau")).status_code, 302)

    def test_page_apercu_du_billet(self):
        self.client.force_login(self.gerant)
        p = Participant.objects.create(nom="Awa", email="awa@example.com")
        r = self.client.get(reverse("billet"), {"participant": p.pk})
        self.assertContains(r, f'src="/billet/image.png?participant={p.pk}"')
        self.assertContains(r, f'href="/envoi/apercu/?participant={p.pk}"')
        image = self.client.get(reverse("billet_image"), {"participant": p.pk})
        self.assertEqual(image["Content-Type"], "image/png")
        self.assertEqual(Image.open(BytesIO(image.content)).size, (1600, 600))
        self.assertContains(r, 'href="/billet/" class="actif"')

    def test_scan_sans_barre_laterale(self):
        self.client.force_login(creer_controleur())
        r = self.client.get(reverse("scan"))
        self.assertNotContains(r, 'class="laterale"')
        self.assertContains(r, "scan-page")
