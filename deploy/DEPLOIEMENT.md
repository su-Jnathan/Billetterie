# Mise en ligne (VPS Ubuntu/Debian, HTTPS)

Exemple pour un VPS à 5–10 €/mois et le domaine `billets.mon-evenement.fr` (à remplacer partout).
Prérequis : un nom de domaine dont l'enregistrement DNS `A` pointe vers l'adresse IP du VPS.

## 1. Paquets et utilisateur

```bash
sudo apt update && sudo apt install -y python3 python3-venv nginx certbot python3-certbot-nginx git sqlite3
sudo adduser --system --group --home /srv/billetterie billetterie
sudo -u billetterie git clone <URL_DU_DEPOT> /srv/billetterie/app
sudo -u billetterie python3 -m venv /srv/billetterie/venv
sudo -u billetterie /srv/billetterie/venv/bin/pip install -r /srv/billetterie/app/requirements.txt
```

## 2. Configuration (.env)

```bash
cd /srv/billetterie/app
sudo -u billetterie cp .env.example .env
sudo -u billetterie nano .env      # SECRET_KEY, ALLOWED_HOSTS, CSRF_TRUSTED_ORIGINS, SITE_URL, Gmail, événement
sudo chmod 600 .env
```

Générer la clé : `/srv/billetterie/venv/bin/python -c "from django.core.management.utils import get_random_secret_key as g; print(g())"`.
Garder `DEBUG=False`.

## 3. Base, fichiers statiques, rôles et comptes

```bash
cd /srv/billetterie/app
PY=/srv/billetterie/venv/bin/python
sudo -u billetterie $PY manage.py migrate
sudo -u billetterie $PY manage.py collectstatic --noinput
sudo -u billetterie $PY manage.py init_roles
sudo -u billetterie $PY manage.py createsuperuser                       # vous (administrateur technique)
sudo -u billetterie $PY manage.py creer_compte gerant --role gerant --email adresse.du.gerant@example.com
sudo -u billetterie $PY manage.py creer_compte porte1 --role controleur
sudo -u billetterie $PY manage.py planifier_taches                     # rebonds 15 min, reprise envois, sauvegarde
sudo -u billetterie $PY manage.py check --deploy
# Données personnelles (base, sauvegardes, fichiers importés) : lisibles par le seul compte billetterie
sudo -u billetterie mkdir -p backups media
sudo chmod 700 /srv/billetterie/app/backups /srv/billetterie/app/media
sudo chmod 600 /srv/billetterie/app/db.sqlite3
```

## 4. Services

```bash
sudo cp deploy/billetterie.service deploy/billetterie-q.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now billetterie billetterie-q
sudo systemctl status billetterie billetterie-q
```

## 5. Nginx et certificat HTTPS (Let's Encrypt, gratuit)

```bash
sudo mkdir -p /var/www/certbot
# 1) Obtenir le certificat (nginx doit répondre sur le port 80)
sudo certbot certonly --nginx -d billets.mon-evenement.fr
# 2) Installer la configuration du site
sudo cp deploy/nginx-billetterie.conf /etc/nginx/sites-available/billetterie
sudo ln -s /etc/nginx/sites-available/billetterie /etc/nginx/sites-enabled/
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t && sudo systemctl reload nginx
```

Le renouvellement du certificat est automatique (`systemctl list-timers | grep certbot`).

## 6. Sauvegardes

- Automatique : chaque nuit vers `/srv/billetterie/app/backups/` (30 dernières conservées), via la tâche planifiée.
- **La veille du jour J** : `sudo -u billetterie $PY manage.py sauvegarder_base`, puis copiez le fichier hors du serveur
  (`scp`) avec l'export Excel des participants.

## 7. Mise à jour du code

```bash
cd /srv/billetterie/app && sudo -u billetterie git pull
sudo -u billetterie /srv/billetterie/venv/bin/pip install -r requirements.txt
sudo -u billetterie $PY manage.py migrate && sudo -u billetterie $PY manage.py collectstatic --noinput
sudo systemctl restart billetterie billetterie-q
```

N'interrompez pas `billetterie-q` pendant un envoi en série : attendez la fin, ou cliquez d'abord sur « Arrêter l'envoi ».

## Hébergement de type Render / Railway

Possible mais déconseillé avec SQLite : le disque doit être persistant (volume) pour la base et les sauvegardes,
et il faut deux processus (web : `gunicorn config.wsgi -c deploy/gunicorn.conf.py`, worker : `python manage.py qcluster`)
qui partagent ce même volume.
