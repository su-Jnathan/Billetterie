# Configuration Gunicorn – lancé par systemd (deploy/billetterie.service).
bind = "127.0.0.1:8001"
workers = 3              # suffisant pour quelques téléphones de scan + le gérant
threads = 2
timeout = 120            # un import de quelques milliers de lignes vérifie les domaines (DNS)
graceful_timeout = 30
max_requests = 2000
max_requests_jitter = 200
accesslog = "-"
errorlog = "-"
loglevel = "info"
forwarded_allow_ips = "127.0.0.1"
