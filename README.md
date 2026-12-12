# Billetterie QR

Application Django qui envoie à chaque participant payant un billet par mail avec un QR code unique,
puis contrôle ces billets à l'entrée depuis un téléphone (usage unique).
Les inscriptions et paiements sont gérés hors ligne : le gérant fournit la liste dans un fichier Excel.

- **Gérant** : importe le fichier Excel, envoie les billets, suit les statuts, exporte la liste, admin Django.
- **Contrôleur** : n'accède qu'à la page de scan.

Guides d'utilisation : [gérant](docs/guide-gerant.md) · [contrôleur](docs/guide-controleur.md) ·
mise en ligne : [deploy/DEPLOIEMENT.md](deploy/DEPLOIEMENT.md).

## Installation locale

Prérequis : Python 3.12 ou plus récent.

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt          # Windows : .venv\Scripts\pip
cp .env.example .env                                # puis éditer : DEBUG=True pour le développement
python manage.py migrate
python manage.py init_roles
python manage.py createsuperuser
python manage.py creer_compte gerant --role gerant --email vous@example.com
python manage.py creer_compte porte1 --role controleur
python manage.py planifier_taches
```

Lancer, dans deux terminaux :

```bash
python manage.py runserver        # site : http://localhost:8000
python manage.py qcluster         # tâches de fond : envois, rebonds, sauvegardes
```

Sans le second processus, l'envoi (lancé après l'import ou par le bouton « Envoyer les billets ») reste en file d'attente sans s'exécuter.

> **Windows** : si la protection « Dossiers contrôlés » de Windows Defender est active et que le projet est dans
> `Documents`, Python ne peut pas y créer de dossiers. Placez l'environnement virtuel ailleurs
> (ex. `C:\Users\<vous>\.venvs\billetterie`) ou autorisez `python.exe` dans les paramètres de Defender.

La page de scan a besoin de **HTTPS** pour accéder à la caméra (sauf sur `localhost`).
Pour tester avec un vrai téléphone en local, utilisez un tunnel HTTPS ou testez directement sur le serveur.

## Configuration Gmail

1. Créez un compte Gmail dédié à l'événement (ex. `billets.monevenement@gmail.com`).
2. Activez la **validation en 2 étapes**, puis créez un **mot de passe d'application**
   (Compte Google → Sécurité → Mots de passe des applications).
3. Dans les paramètres Gmail, vérifiez que l'**accès IMAP** est activé (lecture des rebonds).
4. Renseignez `GMAIL_ADRESSE` et `GMAIL_MOT_DE_PASSE_APP` dans `.env`.
5. Réglez `LIMITE_MAILS_JOUR` : 500 pour un compte gratuit, 2000 pour Google Workspace.

## Réglages (.env)

| Variable | Rôle |
|---|---|
| `SECRET_KEY`, `DEBUG`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` | Django |
| `SITE_URL` | adresse publique du site (images du modèle de mail) |
| `GMAIL_ADRESSE`, `GMAIL_MOT_DE_PASSE_APP`, `EXPEDITEUR_NOM` | expéditeur |
| `REPLY_TO` | adresse de réponse (vide : les réponses arrivent sur le compte Gmail) |
| `LIMITE_MAILS_JOUR`, `PAUSE_ENTRE_MAILS` | quota sur 24 h glissantes, pause entre deux mails (s) |
| `ENVOI_AUTO_APRES_IMPORT` | `True` (défaut) : les billets partent dès l'import ; `False` : bouton « Envoyer les billets » |
| `NOM_EVENEMENT`, `DATE_EVENEMENT`, `LIEU_EVENEMENT`, `SUJET_MAIL` | contenu du mail |
| `MODELE_MAIL_HTML`, `MODELE_MAIL_TEXTE` | chemins des fichiers du designer (vides : modèles fournis) |
| `IMAP_HOTE`, `REBONDS_INTERVALLE_MINUTES` | lecture des rebonds |

## Charte graphique (UIYA)

Bordeaux `#6e1020`, crème `#f5f1ea`, encre `#1a1a1a` ; Poppins pour le texte, Pinyon Script et Great Vibes pour
les titres. Tout est dans `billetterie/static/billetterie/css/style.css`. Les polices sont hébergées dans
`billetterie/static/billetterie/fonts/` (licence SIL OFL 1.1, fichiers `OFL-*.txt`) : aucun appel à Google Fonts.
Le vert et le rouge du résultat de scan sont des couleurs d'état, indépendantes de la charte.

Mise en page des pages du gérant (`templates/billetterie/base.html`) : barre latérale fixe (menu burger sous 1100 px),
barre supérieure avec recherche et rôle, contenu en cartes. Le gérant arrive sur la page **Participants** (`/suivi/`),
qui affiche les compteurs et la liste. Connexion, scan et pages d'erreur gardent la mise en page simple (`base_simple.html`).

Le **billet** reprend la maquette du ticket (bande des filières, sceau, bloc Date / Lieu, talon perforé, encoches) :
un **PNG 1600 × 600 (8:3)** dessiné avec Pillow et les polices de `static/` (`services/images_billet.py`, `billet_png`),
affiché sur la page **Aperçu du billet** (`/billet/`, image `/billet/image.png`).

Le **mail** (`templates/billetterie/mail/billet.html`) est volontairement sobre, pour la délivrabilité : un court texte
(nom, date, lieu), le billet en **une image** (600 px de large au plus), puis le **QR code seul à 240 px** (sur un
téléphone, le QR du billet réduit ne mesure plus qu'environ 1 cm et ne se lit pas), et le code en clair. Les deux
images sont intégrées au corps (`Content-Disposition: inline`, `Content-ID`) ; aucune autre pièce jointe. Une version
texte (`billet.txt`) reprend les mêmes informations et le code. Le sceau est `static/billetterie/mail/sceau.png`.
Aperçu : page Suivi → « Aperçu du billet », ou bouton « Billet » d'un participant.

## Modèle de mail du designer

Le designer livre un fichier HTML (et une version texte). Repères à placer :

| Repère | Remplacé par |
|---|---|
| `{{ nom }}` | nom du participant |
| `{{ billet }}` | balise `<img>` complète du billet (PNG 1600 × 600 affiché sur 600 px au plus, intégré au mail) |
| `{{ billet_src }}` | source seule de l'image du billet |
| `{{ qr_code }}` | balise `<img>` complète du QR code seul (240 × 240 px, intégré au mail) |
| `{{ qr_code_src }}` | si le designer écrit sa propre balise : `<img src="{{ qr_code_src }}" …>` |
| `{{ code }}` | code du billet en texte (`ABCD-EFGH-JKMN-PQRS`) |
| `{{ nom_evenement }}`, `{{ date_evenement }}`, `{{ lieu_evenement }}`, `{{ site_url }}` | réglages du `.env` |

Seules les images citées par le modèle sont intégrées au mail. Contraintes (vérifiées en partie automatiquement sur la page « Envoi ») : 600 à 700 px, mise en page en tableaux,
styles en ligne, pas de JavaScript, moins de 100 Ko, images hébergées sur le site
(`billetterie/static/billetterie/mail/…`, adresse `{{ site_url }}/static/billetterie/mail/…`) de moins de 200 Ko
avec texte alternatif, informations importantes en texte, zone du QR code claire (blanche ou crème), d'au moins 200 × 200 px.
Le fichier est un gabarit Django : un texte comme `{{ … }}` ou `{% … %}` y est interprété.

Placez les fichiers sur le serveur et indiquez leurs chemins dans `MODELE_MAIL_HTML` / `MODELE_MAIL_TEXTE`,
ou remplacez `billetterie/templates/billetterie/mail/billet.html` et `billet.txt`.

## Fonctionnement

- **Invitation animée** : page publique `/invitation/<code>/` (sans connexion, `noindex`) qui rejoue l'animation enveloppe, lettre et billet, puis affiche le billet avec le nom et le QR code du participant, produit par `generer_qr_png` comme celui du mail. Le lien est le code du billet ; un code inconnu ou un accès suspendu donne une 404. Le mail commence par un bloc avec le GIF `invitations/reveal/img/invitation-parrainage.gif` et le bouton « Ouvrir mon invitation » (URL absolues construites avec `SITE_URL`, le GIF n'est pas joint). Lien « Invitation animée » sur chaque ligne de la page Participants et dans l'admin.
- **Suspension d'un participant** (page Suivi, bouton « Suspendre » puis confirmation) : QR code refusé au scan (« Accès suspendu »), plus aucun envoi, réimport sans effet ; statut « Suspendu ». « Redonner l'accès » rend le même QR code valable. Inscrit au Journal.
- **Ajout manuel** (page Importer) : un participant à la fois, mêmes vérifications que l'import, adresse déjà inscrite refusée, inscrit au Journal (« Ajout manuel »).
- **Import** : colonnes Nom / Email (casse et espaces ignorés). Adresses vérifiées (format + serveur de messagerie MX ;
  domaines Apple acceptés). Réimporter un fichier complété n'ajoute que les nouvelles adresses.
  Sans accès au DNS, l'import s'arrête sans rien enregistrer.
- **Code** : 16 caractères tirés par `secrets` (≈ 79 bits), sans caractères ambigus. Le QR code ne contient que ce code.
- **Envoi** : lancé automatiquement après chaque import s'il reste des billets « à envoyer » (ou par le bouton) ; tâche de fond django-q2, pause entre deux mails, statut « envoyé » posé après chaque mail.
  Limite Gmail calculée sur 24 h glissantes (journal) ; à la limite, arrêt propre puis reprise automatique.
- **Rebonds** : lecture IMAP (lecture seule) toutes les 15 min, rapprochement par Message-ID ou adresse.
  « Envoyé » sans rebond depuis 24 h = « Reçu ».
- **Scan** : `UPDATE … WHERE entre_le IS NULL` (une seule requête) : deux téléphones ne peuvent pas valider le même billet.
- **Journal** : imports, envois, rebonds et scans (admin → Journal).
- **Sauvegarde** : chaque nuit dans `backups/` (`python manage.py sauvegarder_base` à la demande).

## Sécurité

- **Accès** : chaque page vérifie le rôle (`permissions.py`) ; le contrôleur n'a que le scan, un compte sans rôle n'a rien.
- **Connexion** (`/connexion/` et `/admin/login/`, `billetterie/securite.py`) : 5 échecs pour un identifiant depuis
  une même adresse IP en 15 min, ou 20 échecs depuis une même adresse, bloquent cette adresse 15 min. Les échecs sont
  inscrits au Journal (« Connexion refusée », avec l'adresse IP). Nginx limite en plus ces pages à 10 requêtes/min par IP,
  et la page publique `/invitation/` à 30 requêtes/min par IP. Mots de passe de 12 caractères minimum.
- **En-têtes** : Content-Security-Policy (`script-src 'self'` : aucun script en ligne ni externe), X-Frame-Options,
  nosniff, HSTS, cookies `Secure` + `HttpOnly` en production. L'aperçu du mail interdit tout script. Ces en-têtes
  viennent de Django ; Nginx ne les pose que sur `/static/` (sinon ils seraient en double, et `same-origin`
  annulerait le `no-referrer` de la page d'invitation).
- **Entrées** : formulaires protégés par CSRF, noms échappés partout (pages, mail, JSON lu en `textContent`),
  export Excel sans formule possible (un nom « =… » reste du texte), import limité à 10 Mo et 20 000 lignes,
  redirections internes uniquement.
- **Données** : `.env`, base, sauvegardes et fichiers importés hors du dépôt Git et jamais servis par Nginx.
- Vérifié avec `manage.py check --deploy`, `pip-audit` (dépendances) et `bandit` (code) ; tests dans
  `billetterie/tests/test_securite.py`.

## Tests

```bash
python manage.py test billetterie
```

Le DNS, Gmail (SMTP) et l'IMAP sont simulés : les tests tournent sans réseau ni compte.
Ils couvrent les critères de recette automatisables du cahier des charges (rapport d'import, domaines Apple, réimport,
reprise après limite sans doublon, rebond → rejeté, double scan y compris simultané, code inventé, accès du contrôleur).
Restent à vérifier à la main : rendu du mail sur Gmail / iCloud / Outlook, arrivée en boîte de réception,
scan depuis un écran et depuis une impression, score mail-tester.com ≥ 9/10.

## Structure

```
config/                 réglages Django (lus depuis .env)
billetterie/
  models.py             Participant, Import, Journal, EtatEnvoi
  permissions.py        rôles Gérant / Contrôleur
  services/             logique métier (excel, verification, importation, billets, mails, envoi, rebonds, scan, sauvegarde)
  views/                pages (importer, envoi, suivi, scan)
  tasks.py              tâches django-q2
  management/commands/  init_roles, creer_compte, planifier_taches, sauvegarder_base
  templates/, static/   gabarits, CSS, JS (html5-qrcode 2.3.9, Apache-2.0)
  tests/                un fichier par lot
deploy/                 Gunicorn, Nginx, systemd, guide de mise en ligne
docs/                   guides gérant et contrôleur, modèle Excel vide
```
