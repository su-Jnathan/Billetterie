"""Lot 4 : envoi en série via Gmail, quota et reprise, statuts, rebonds IMAP."""
import smtplib
from datetime import timedelta
from unittest import mock

from django.conf import settings
from django.core import mail
from django.core.mail.backends.locmem import EmailBackend
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from billetterie.models import EtatEnvoi, Journal, Participant
from billetterie.services import envoi as service
from billetterie.services.rebonds import analyser_rebond, appliquer_rebond, lire_rebonds

from .outils import creer_controleur, creer_gerant, creer_roles

S = Participant.StatutMail


def conf(**valeurs):
    return override_settings(BILLETTERIE={**settings.BILLETTERIE, "PAUSE_ENTRE_MAILS": 0, **valeurs})


def creer_participants(n, prefixe="p"):
    return [Participant.objects.create(nom=f"Participant {i}", email=f"{prefixe}{i}@example.com") for i in range(n)]


def destinataires_envoyes():
    return [m.to[0] for m in mail.outbox]


def vieillir_journal(heures=25):
    Journal.objects.update(horodatage=timezone.now() - timedelta(hours=heures))


@conf(LIMITE_MAILS_JOUR=500)
class EnvoiSerieTests(TestCase):
    def test_envoi_de_tous_les_billets_a_envoyer(self):
        creer_participants(4)
        deja = Participant.objects.create(nom="Déjà", email="deja@example.com", statut_mail=S.ENVOYE,
                                          envoye_le=timezone.now())
        rejete = Participant.objects.create(nom="Rejeté", email="rejete@example.com", statut_mail=S.REJETE)

        pret, _ = service.preparer_envoi()
        self.assertTrue(pret)
        service.executer_envoi()

        self.assertEqual(len(mail.outbox), 4)
        self.assertNotIn(deja.email, destinataires_envoyes())
        self.assertNotIn(rejete.email, destinataires_envoyes())
        self.assertEqual(Participant.objects.filter(statut_mail=S.ENVOYE).count(), 5)
        self.assertFalse(Participant.objects.filter(statut_mail=S.ENVOYE, envoye_le__isnull=True).exists())
        etat = EtatEnvoi.charger()
        self.assertFalse(etat.en_cours)
        self.assertEqual((etat.envoyes, etat.total, etat.pourcentage), (4, 4, 100))
        self.assertEqual(Journal.objects.filter(action=Journal.Action.ENVOI).count(), 4)
        self.assertTrue(all(j.message_id for j in Journal.objects.filter(action=Journal.Action.ENVOI)))

    def test_un_seul_envoi_a_la_fois(self):
        creer_participants(2)
        self.assertTrue(service.preparer_envoi()[0])
        pret, message = service.preparer_envoi()
        self.assertFalse(pret)
        self.assertIn("déjà en cours", message)

    def test_verrou_plante_libere_apres_10_minutes(self):
        creer_participants(1)
        service.preparer_envoi()
        EtatEnvoi.objects.filter(pk=1).update(mis_a_jour_le=timezone.now() - timedelta(minutes=11))
        self.assertTrue(service.preparer_envoi()[0])

    def test_rien_a_envoyer(self):
        pret, message = service.preparer_envoi()
        self.assertFalse(pret)
        self.assertIn("Aucun billet", message)

    def test_arret_demande(self):
        creer_participants(3)
        service.preparer_envoi()
        service.demander_arret()
        service.executer_envoi()
        self.assertEqual(len(mail.outbox), 0)
        self.assertIn("arrêté", EtatEnvoi.charger().message)

    def test_pause_entre_deux_mails(self):
        creer_participants(3)
        service.preparer_envoi()
        with conf(PAUSE_ENTRE_MAILS=4), mock.patch("billetterie.services.envoi.time.sleep") as dodo:
            service.executer_envoi()
        self.assertEqual([c.args[0] for c in dodo.call_args_list], [4, 4])  # pas de pause après le dernier

    def test_adresse_refusee_passe_rejete_et_envoi_continue(self):
        a, b, c = creer_participants(3)
        envoi_reel = EmailBackend.send_messages

        def faux_envoi(backend, messages):
            if messages[0].to == [b.email]:
                raise smtplib.SMTPRecipientsRefused({b.email: (550, b"5.1.1 No such user")})
            return envoi_reel(backend, messages)

        service.preparer_envoi()
        with mock.patch.object(EmailBackend, "send_messages", faux_envoi):
            service.executer_envoi()
        b.refresh_from_db()
        self.assertEqual(b.statut_mail, S.REJETE)
        self.assertIn("5.1.1", b.raison_rejet)
        self.assertEqual(destinataires_envoyes(), [a.email, c.email])

    def test_erreur_passagere_reessaie_une_fois(self):
        creer_participants(2)
        envoi_reel = EmailBackend.send_messages
        appels = {"n": 0}

        def coupure_unique(backend, messages):
            appels["n"] += 1
            if appels["n"] == 1:
                raise smtplib.SMTPServerDisconnected("coupure")
            return envoi_reel(backend, messages)

        service.preparer_envoi()
        with mock.patch.object(EmailBackend, "send_messages", coupure_unique):
            service.executer_envoi()
        self.assertEqual(len(mail.outbox), 2)
        self.assertFalse(Participant.objects.filter(statut_mail=S.A_ENVOYER).exists())

    def test_gmail_injoignable_libere_le_verrou(self):
        creer_participants(3)
        service.preparer_envoi()
        with mock.patch.object(EmailBackend, "send_messages", side_effect=OSError("réseau")):
            service.executer_envoi()
        etat = EtatEnvoi.charger()
        self.assertFalse(etat.en_cours)
        self.assertIn("interrompu", etat.message)
        self.assertEqual(Participant.objects.filter(statut_mail=S.A_ENVOYER).count(), 3)


class QuotaTests(TestCase):
    """Critère de recette : un envoi interrompu par la limite Gmail reprend sans doublon."""

    @conf(LIMITE_MAILS_JOUR=3)
    def test_limite_atteinte_puis_reprise_le_lendemain_sans_doublon(self):
        creer_participants(5)
        service.preparer_envoi()
        service.executer_envoi()

        self.assertEqual(len(mail.outbox), 3)
        etat = EtatEnvoi.charger()
        self.assertFalse(etat.en_cours)
        self.assertTrue(etat.reprise_auto)
        self.assertIn("Limite Gmail atteinte", etat.message)
        self.assertEqual(Participant.objects.filter(statut_mail=S.A_ENVOYER).count(), 2)
        self.assertTrue(Journal.objects.filter(action=Journal.Action.QUOTA).exists())

        # Même jour : la reprise automatique ne fait rien, le bouton refuse.
        self.assertFalse(service.reprendre_si_besoin())
        self.assertFalse(service.preparer_envoi()[0])
        self.assertEqual(len(mail.outbox), 3)

        # 24 h plus tard : reprise là où l'envoi s'était arrêté.
        vieillir_journal(25)
        self.assertTrue(service.reprendre_si_besoin())
        self.assertEqual(len(mail.outbox), 5)
        destinataires = destinataires_envoyes()
        self.assertEqual(len(destinataires), len(set(destinataires)))  # aucun doublon
        self.assertFalse(Participant.objects.filter(statut_mail=S.A_ENVOYER).exists())
        self.assertFalse(EtatEnvoi.charger().reprise_auto)

    @conf(LIMITE_MAILS_JOUR=500)
    def test_limite_signalee_par_gmail_arret_propre(self):
        creer_participants(4)
        envoi_reel = EmailBackend.send_messages
        compteur = {"n": 0}

        def gmail_limite(backend, messages):
            compteur["n"] += 1
            if compteur["n"] > 2:
                raise smtplib.SMTPDataError(550, b"5.4.5 Daily user sending limit exceeded.")
            return envoi_reel(backend, messages)

        service.preparer_envoi()
        with mock.patch.object(EmailBackend, "send_messages", gmail_limite):
            service.executer_envoi()

        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(Participant.objects.filter(statut_mail=S.A_ENVOYER).count(), 2)  # pas « rejetés »
        self.assertTrue(EtatEnvoi.charger().reprise_auto)

        service.reprendre_si_besoin()  # quota local non atteint → reprend
        self.assertEqual(len(mail.outbox), 4)
        self.assertEqual(len(set(destinataires_envoyes())), 4)

    @conf(LIMITE_MAILS_JOUR=2)
    def test_le_mail_de_test_compte_dans_le_quota(self):
        service.envoyer_test("chef@example.com")
        self.assertEqual(service.quota_restant(), 1)


@override_settings(EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend", EMAIL_HOST_USER="",
                   EMAIL_HOST_PASSWORD="")
class GmailNonConfigureTests(TestCase):
    def test_envoi_refuse_avec_message_clair(self):
        creer_participants(2)
        pret, message = service.preparer_envoi()
        self.assertFalse(pret)
        self.assertIn("n'est pas configuré", message)
        self.assertFalse(EtatEnvoi.charger().en_cours)
        with self.assertRaisesMessage(service.ErreurEnvoi, "n'est pas configuré"):
            service.envoyer_test("chef@example.com")
        with self.assertRaisesMessage(service.ErreurEnvoi, "n'est pas configuré"):
            service.renvoyer_billet(Participant.objects.first())

    def test_traduction_des_erreurs_smtp(self):
        erreur_530 = smtplib.SMTPSenderRefused(530, b"5.7.0 Authentication Required.", "x@gmail.com")
        self.assertIn("n'est pas configuré", service.message_erreur_smtp(erreur_530))
        with override_settings(EMAIL_HOST_USER="b@gmail.com", EMAIL_HOST_PASSWORD="motdepasse"):
            self.assertIn("mot de passe d'application", service.message_erreur_smtp(erreur_530))
        refus = smtplib.SMTPDataError(552, b"5.7.0 Message rejected\nsuite")
        self.assertEqual(service.message_erreur_smtp(refus), "Gmail a refusé l'envoi (code 552) : 5.7.0 Message rejected")
        self.assertIn("Connexion au serveur Gmail impossible", service.message_erreur_smtp(ConnectionRefusedError()))


@conf(LIMITE_MAILS_JOUR=500)
class RenvoiTests(TestCase):
    def test_renvoyer_garde_le_meme_code(self):
        p = Participant.objects.create(nom="Léa", email="lea@exemple.fr", statut_mail=S.REJETE,
                                       raison_rejet="boîte mail inexistante")
        code = p.code
        p.email = "lea@example.com"  # adresse corrigée par le gérant
        p.save()
        service.renvoyer_billet(p)
        p.refresh_from_db()
        self.assertEqual(p.code, code)
        self.assertEqual(p.statut_mail, S.ENVOYE)
        self.assertEqual(p.raison_rejet, "")
        self.assertEqual(mail.outbox[0].to, ["lea@example.com"])
        self.assertTrue(Journal.objects.filter(action=Journal.Action.RENVOI, participant=p).exists())


# ------------------------------------------------------------------ rebonds

def rebond_gmail(destinataire, message_id, statut="5.1.1", action="failed", x_failed=True):
    """Rebond au format de Gmail (multipart/report + message/delivery-status + en-têtes d'origine)."""
    x = f"X-Failed-Recipients: {destinataire}\r\n" if x_failed else ""
    return (
        "Delivered-To: billets.monevenement@gmail.com\r\n"
        "From: Mail Delivery Subsystem <mailer-daemon@googlemail.com>\r\n"
        "To: billets.monevenement@gmail.com\r\n"
        f"{x}"
        "Subject: Delivery Status Notification (Failure)\r\n"
        "MIME-Version: 1.0\r\n"
        'Content-Type: multipart/report; boundary="B"; report-type=delivery-status\r\n'
        "\r\n"
        "--B\r\n"
        "Content-Type: text/plain; charset=UTF-8\r\n\r\n"
        "Adresse introuvable. Votre message n'a pas pu être distribué.\r\n"
        "--B\r\n"
        "Content-Type: message/delivery-status\r\n\r\n"
        "Reporting-MTA: dns; googlemail.com\r\n\r\n"
        f"Final-Recipient: rfc822; {destinataire}\r\n"
        f"Action: {action}\r\n"
        f"Status: {statut}\r\n"
        f"Diagnostic-Code: smtp; 550 {statut} The email account that you tried to reach does not exist.\r\n"
        "\r\n"
        "--B\r\n"
        "Content-Type: text/rfc822-headers\r\n\r\n"
        "From: Billetterie <billets.monevenement@gmail.com>\r\n"
        f"To: {destinataire}\r\n"
        "Subject: Votre billet\r\n"
        f"Message-ID: {message_id}\r\n"
        "\r\n"
        "--B--\r\n"
    ).encode()


@conf(LIMITE_MAILS_JOUR=500)
class RebondTests(TestCase):
    def setUp(self):
        self.p = Participant.objects.create(nom="Inconnu", email="nexistepas@example.com")
        self.message_id = service.envoyer_billet(self.p)

    def test_analyse_d_un_rebond_gmail(self):
        r = analyser_rebond(rebond_gmail(self.p.email, self.message_id))
        self.assertEqual(r.destinataires, [self.p.email])
        self.assertEqual(r.message_id, self.message_id)
        self.assertTrue(r.definitif)
        self.assertIn("boîte mail inexistante", r.raison)

    def test_rebond_passe_le_participant_rejete(self):
        """Critère de recette : un mail à une adresse inexistante passe en « rejeté »."""
        self.assertEqual(appliquer_rebond(analyser_rebond(rebond_gmail(self.p.email, self.message_id))), self.p)
        self.p.refresh_from_db()
        self.assertEqual(self.p.statut_mail, S.REJETE)
        self.assertIn("inexistante", self.p.raison_rejet)
        self.assertTrue(Journal.objects.filter(action=Journal.Action.REBOND, participant=self.p).exists())
        # Idempotent : relire le même rebond ne fait rien de plus.
        self.assertIsNone(appliquer_rebond(analyser_rebond(rebond_gmail(self.p.email, self.message_id))))

    def test_retard_de_livraison_ignore(self):
        r = analyser_rebond(rebond_gmail(self.p.email, self.message_id, statut="4.2.0", action="delayed",
                                         x_failed=False))
        self.assertIsNone(appliquer_rebond(r))
        self.p.refresh_from_db()
        self.assertEqual(self.p.statut_mail, S.ENVOYE)

    def test_vieux_rebond_apres_renvoi_ignore(self):
        """Un rebond du 1er envoi ne rejette pas le billet renvoyé à l'adresse corrigée."""
        ancien_id = self.message_id
        self.p.email = "corrigee@example.com"
        self.p.save()
        service.renvoyer_billet(self.p)
        self.assertIsNone(appliquer_rebond(analyser_rebond(rebond_gmail("nexistepas@example.com", ancien_id))))
        self.p.refresh_from_db()
        self.assertEqual(self.p.statut_mail, S.ENVOYE)

    def test_rapprochement_par_adresse_si_message_id_absent(self):
        r = analyser_rebond(rebond_gmail(self.p.email, "<inconnu@ailleurs>"))
        r.message_id = ""
        self.assertEqual(appliquer_rebond(r), self.p)

    def test_message_ordinaire_ignore(self):
        brut = b"From: ami@example.com\r\nSubject: Merci !\r\n\r\nA samedi."
        self.assertIsNone(analyser_rebond(brut))

    @override_settings(EMAIL_HOST_USER="billets@gmail.com", EMAIL_HOST_PASSWORD="motdepasseapp")
    def test_lecture_imap(self):
        imap = mock.MagicMock()
        imap.uid.side_effect = [
            ("OK", [b"11 12"]),
            ("OK", [(b"11 (BODY[] {1})", rebond_gmail(self.p.email, self.message_id)), b")"]),
            ("OK", [(b"12 (BODY[] {1})", b"From: ami@example.com\r\nSubject: Salut\r\n\r\nCoucou"), b")"]),
        ]
        with mock.patch("billetterie.services.rebonds.imaplib.IMAP4_SSL", return_value=imap) as imap_ssl:
            self.assertEqual(lire_rebonds(), 1)
        imap_ssl.assert_called_once_with("imap.gmail.com")
        imap.login.assert_called_once_with("billets@gmail.com", "motdepasseapp")
        imap.select.assert_called_once_with("INBOX", readonly=True)
        imap.logout.assert_called_once()
        self.p.refresh_from_db()
        self.assertEqual(self.p.statut_mail, S.REJETE)

    @override_settings(EMAIL_HOST_USER="", EMAIL_HOST_PASSWORD="")
    def test_lecture_imap_sans_compte_configure(self):
        self.assertEqual(lire_rebonds(), 0)


@conf(LIMITE_MAILS_JOUR=500)
class PagesEnvoiTests(TestCase):
    def setUp(self):
        creer_roles()
        self.gerant = creer_gerant()
        self.client.force_login(self.gerant)

    def test_bouton_envoyer_lance_la_tache(self):
        creer_participants(3)
        # En test, django-q2 exécute la tâche immédiatement (mode synchrone).
        r = self.client.post(reverse("lancer_envoi"), follow=True)
        self.assertContains(r, "Envoi lancé : 3 billet(s)")
        self.assertEqual(len(mail.outbox), 3)

    def test_progression_json(self):
        creer_participants(2)
        donnees = self.client.get(reverse("progression_envoi")).json()
        self.assertEqual(donnees["a_envoyer"], 2)
        self.assertFalse(donnees["en_cours"])
        self.assertEqual(donnees["quota_restant"], 500)

    def test_bouton_renvoyer(self):
        p = Participant.objects.create(nom="A", email="a@example.com", statut_mail=S.REJETE)
        r = self.client.post(reverse("renvoyer_billet", args=[p.pk]), {"suivant": "/suivi/?q=a"})
        self.assertRedirects(r, "/suivi/?q=a", fetch_redirect_response=False)
        self.assertEqual(len(mail.outbox), 1)

    def test_renvoyer_refuse_les_redirections_externes(self):
        p = Participant.objects.create(nom="A", email="a@example.com")
        r = self.client.post(reverse("renvoyer_billet", args=[p.pk]), {"suivant": "//evil.example.com"})
        self.assertRedirects(r, reverse("suivi"), fetch_redirect_response=False)

    def test_controleur_refuse(self):
        self.client.force_login(creer_controleur())
        creer_participants(1)
        for nom in ("lancer_envoi", "arreter_envoi"):
            self.assertEqual(self.client.post(reverse(nom)).status_code, 403)
        self.assertEqual(self.client.get(reverse("progression_envoi")).status_code, 403)
        self.assertEqual(len(mail.outbox), 0)
