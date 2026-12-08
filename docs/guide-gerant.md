# Guide du gérant

Connectez-vous sur le site avec votre compte gérant. Le menu donne accès à **Suivi**, **Importer**, **Envoi** et **Admin**.

## 1. Préparer le fichier Excel

- Téléchargez le modèle vide depuis la page **Importer** (ou utilisez `modele-participants.xlsx`).
- Une ligne par participant ayant payé : colonne **Nom**, colonne **Email**.
- Vous pourrez ajouter des lignes plus tard et réimporter le même fichier : les personnes déjà importées ne sont pas dupliquées et gardent leur billet.

## 2. Importer

**Importer** → choisissez le fichier → **Importer**. Le rapport affiche :
- **ajoutés** : nouveaux participants ;
- **ignorés** : adresses déjà présentes (ou en double dans le fichier) ;
- **rejetés** : avec le numéro de ligne et la raison (adresse mal formée, domaine inexistant comme `gmial.com`…).

**Les billets partent automatiquement** dès la fin de l'import, vers chaque participant qui n'a pas encore le sien : pas besoin de cliquer sur « Envoyer les billets » (suivez la progression sur la page **Envoi**). Faites donc le mail de test (étape 3) **avant** le premier import.

Corrigez les lignes rejetées dans Excel puis réimportez : seuls les nouveaux participants reçoivent un billet. Si le message « Impossible de vérifier les domaines » s'affiche, la connexion Internet du serveur est coupée : rien n'a été importé, réessayez plus tard.

### Ajouter une personne à la main

Pour une inscription de dernière minute, sans repasser par Excel : page **Importer**, carte **Ajouter un participant**
(nom et email). L'adresse est vérifiée comme dans le fichier ; une adresse déjà inscrite est refusée. Le billet part
aussitôt. Si vous réimportez ensuite un fichier contenant cette personne, elle est simplement ignorée.

## 3. Vérifier et tester le mail

Page **Envoi** :
1. **Voir l'aperçu du mail** pour relire le contenu.
2. **Envoyer un test** à votre adresse, puis à une adresse iCloud : vérifiez qu'il arrive en boîte de réception (pas en indésirables). Le code du mail de test est refusé à l'entrée.

## 4. Envoyer les billets

L'envoi démarre tout seul après chaque import. Le bouton **Envoyer les billets** sert à le relancer (après un arrêt, une erreur ou si l'envoi automatique est désactivé) : le site envoie un billet à chaque participant « à envoyer », avec une pause entre deux mails. Vous pouvez fermer la page ; la barre de progression reprend quand vous revenez.

- Limite Gmail (500 mails par 24 h pour un compte gratuit) : l'envoi s'arrête tout seul et **reprend automatiquement** dès que possible, sans jamais renvoyer un billet déjà parti.
- **Arrêter l'envoi** est possible à tout moment ; relancez plus tard avec le même bouton.

## 5. Suivre

Page **Suivi** : tous les participants, avec filtres et recherche.

| Statut | Signification |
|---|---|
| À envoyer | billet pas encore parti |
| Envoyé | parti il y a moins de 24 h |
| Reçu | parti depuis plus de 24 h sans retour d'erreur |
| Rejeté | adresse refusée ou mail revenu en erreur (raison affichée) |

**Adresse rejetée** : cliquez **Modifier**, corrigez l'email, enregistrez, puis **Renvoyer le billet** (le code reste le même).
Un participant qui a perdu son mail : **Renvoyer le billet**.

**Invitation animée** : le bouton **Invitation animée** d'une ligne ouvre la page que le participant reçoit dans son mail
(« Ouvrir mon invitation »). Elle se termine sur son billet et son QR code, accepté au scan comme celui du mail.

**Suspendre l'accès de quelqu'un** : **Suspendre** sur sa ligne, puis confirmez. Son QR code est refusé à l'entrée
(le contrôleur voit « Accès suspendu »), plus aucun mail ne lui est envoyé, et un réimport du fichier Excel ne le
recrée pas. Il reste dans la liste avec le statut « Suspendu » (filtre « Suspendu »).
**Redonner l'accès** : son QR code (le même) est de nouveau accepté à l'entrée, inutile de lui renvoyer le billet.

## 6. Avant le jour J

- **Exporter en Excel** la liste complète (avec les codes) et gardez-la sur un ordinateur ou une clé : c'est la liste de secours si le réseau tombe.
- Demandez une sauvegarde de la base à la personne qui gère le serveur.
- Vérifiez que chaque contrôleur a son compte et a testé la page de scan.
- Prévoyez un téléphone par entrée, une batterie externe, et deux contrôleurs au-delà de 200 à 300 participants.
