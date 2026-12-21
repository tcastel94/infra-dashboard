#!/usr/bin/env python3
"""Crée ~/.config/infradash/arr.json (Sonarr et Radarr) pour le « dernier téléchargement » du widget iPhone.

Lit la clé API de chaque appli dans son config.xml sur le NAS (SSH root, la connexion déjà utilisée par InfraDash), essaie la clé,
puis écrit le fichier en mode 600. Les clés ne sont jamais affichées. Rien n'est modifié sur le NAS.

@author : Jeff Pomponne

Lancer :  python3 -I tools/arr-setup.py
          python3 -I tools/arr-setup.py --sonarr http://192.168.2.3:8990     (si le port n'est pas celui par défaut)
"""
import argparse
import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from infradash import media  # noqa: E402
from infradash.config import HOSTS, SSH_KEY  # noqa: E402

NAS = HOSTS["nas"]["ssh"]
PORTS = {"sonarr": 8989, "radarr": 7878}
CONFIG = "/mnt/user/appdata/binhex-{}/config.xml"   # chemin fixe : aucune entrée n'est passée au shell du NAS


def read_config(text):
    """config.xml -> (clé API, base d'URL). Fonction pure."""
    root = ET.fromstring(text)
    return (root.findtext("ApiKey") or "").strip(), (root.findtext("UrlBase") or "").strip().strip("/")


def fetch(app):
    p = subprocess.run(["ssh", "-i", SSH_KEY, "-p", str(NAS["port"]), "-o", "BatchMode=yes", "-o", "ConnectTimeout=6",
                        f"{NAS['user']}@{NAS['host']}", "cat " + CONFIG.format(app)], capture_output=True, text=True, timeout=20)
    if p.returncode:
        raise OSError(f"{CONFIG.format(app)} illisible sur le NAS")
    return read_config(p.stdout)


def main():
    ap = argparse.ArgumentParser(description="Relie InfraDash à Sonarr et Radarr (lecture seule).")
    for app in PORTS:
        ap.add_argument("--" + app, metavar="URL", help=f"adresse de {app}, par défaut http://{NAS['host']}:{PORTS[app]}")
    args, out = ap.parse_args(), {}
    for app, port in PORTS.items():
        try:
            key, base = fetch(app)
            if not key:
                raise ValueError("clé API absente de config.xml")
            url = (getattr(args, app) or f"http://{NAS['host']}:{port}" + (f"/{base}" if base else "")).rstrip("/")
            item = media.parse(app, media._get(app, {"url": url, "key": key}))
            out[app] = {"url": url, "key": key}
            print(f"ok     {app} : " + (f"{item['title']} {item['detail']}".strip() if item else "joignable, aucun téléchargement dans l'historique"))
        except Exception as e:  # noqa — jamais de clé dans le message
            print(f"ÉCHEC  {app} : {'clé API refusée' if getattr(e, 'code', None) == 401 else e if isinstance(e, (OSError, ValueError)) else type(e).__name__}")
    if not out:
        sys.exit("Rien n'a été écrit.")
    os.makedirs(os.path.dirname(media.CFG_FILE), exist_ok=True)
    tmp = media.CFG_FILE + ".tmp"
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump(out, f)
    os.replace(tmp, media.CFG_FILE)
    print(f"Écrit : {media.CFG_FILE} (mode 600). Pris en compte dans les 5 min, sans redémarrage.")


if __name__ == "__main__":
    main()
