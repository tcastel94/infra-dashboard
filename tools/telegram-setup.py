#!/usr/bin/env python3
"""Relie InfraDash à son bot Telegram de maintenance (ou le débranche).

@author : Jeff Pomponne

Crée ~/.config/infradash/telegram.json (mode 600) : le jeton du bot et l'identifiant de TA discussion avec lui. Le jeton n'est
jamais affiché ni écrit ailleurs. Sans ce fichier, InfraDash n'envoie rien à Telegram.

Avant de lancer ce script, dans Telegram :
  1. ouvre une discussion avec @BotFather, envoie /newbot, choisis un nom (ex. « InfraDash maison ») et un identifiant en …bot ;
  2. BotFather te donne un jeton de la forme 1234567890:AA… : garde-le pour l'étape suivante ;
  3. ouvre la discussion avec ton nouveau bot (lien donné par BotFather).

  python3 tools/telegram-setup.py            # relier le bot (le jeton est demandé sans être affiché)
  python3 tools/telegram-setup.py --disable  # débrancher (supprime le fichier)
"""
import getpass
import json
import os
import sys
import time
import urllib.error
import urllib.request

PATH = os.environ.get("INFRADASH_TELEGRAM_FILE", os.path.expanduser("~/.config/infradash/telegram.json"))


def api(token, method, params=None, timeout=15):
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/{method}", data=json.dumps(params or {}).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.loads(r.read())
    except urllib.error.HTTPError as e:
        sys.exit(f"Telegram a refusé ({method}, HTTP {e.code}) : jeton incorrect ?")
    except OSError as e:
        sys.exit(f"Telegram injoignable ({type(e).__name__}) : vérifie l'accès à api.telegram.org (AdGuard ?).")
    if not d.get("ok"):
        sys.exit(f"Telegram a refusé ({method}).")
    return d["result"]


if "--disable" in sys.argv:
    try:
        os.remove(PATH)
        print("Bot débranché (fichier supprimé). InfraDash n'enverra plus rien à Telegram.")
    except FileNotFoundError:
        print("Rien à faire : le bot n'était pas configuré.")
    sys.exit(0)

os.makedirs(os.path.dirname(PATH), mode=0o700, exist_ok=True)
token = getpass.getpass("Jeton du bot (donné par @BotFather, saisie masquée) : ").strip()
if ":" not in token:
    sys.exit("Ce n'est pas un jeton de bot (forme attendue : chiffres, deux-points, lettres).")
me = api(token, "getMe")
print(f"Bot reconnu : {me.get('first_name')} (@{me.get('username')}).")
api(token, "deleteWebhook")   # ce bot est interrogé en sortie : aucun webhook ne doit rester
old = api(token, "getUpdates", {"timeout": 0})
offset = max([u["update_id"] for u in old] + [-1]) + 1   # on ignore tout ce qui a été écrit au bot avant maintenant
print(f"\nMaintenant, dans Telegram, envoie /start à @{me.get('username')} (j'attends 2 minutes)…")
chat, t0 = None, time.time()
while time.time() - t0 < 120 and not chat:
    for u in api(token, "getUpdates", {"offset": offset, "timeout": 20, "allowed_updates": ["message"]}, timeout=30):
        offset = u["update_id"] + 1
        m = u.get("message") or {}
        if (m.get("chat") or {}).get("type") == "private" and m.get("from"):
            chat = m
            break
if not chat:
    sys.exit("Aucun message reçu : relance le script et envoie /start au bot pendant l'attente.")
who = chat["from"]
print(f"Message reçu de : {who.get('first_name', '')} {who.get('last_name', '')} (@{who.get('username', '—')}), identifiant {who['id']}.")
if input("C'est bien toi ? Seul ce compte pourra piloter la maintenance. [o/N] ").strip().lower() not in ("o", "oui"):
    sys.exit("Abandon : rien n'a été écrit.")
api(token, "getUpdates", {"offset": offset, "timeout": 0})   # accuse réception : InfraDash ne retraitera pas ce /start
tmp = PATH + ".tmp"
with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
    json.dump({"enabled": True, "token": token, "chat_id": who["id"]}, f)
os.replace(tmp, PATH)
api(token, "setMyCommands", {"commands": [{"command": "creneaux", "description": "Créneaux de maintenance proposés"},
                                          {"command": "agenda", "description": "Créneaux validés et résultats"},
                                          {"command": "aide", "description": "Aide"}]})
api(token, "sendMessage", {"chat_id": who["id"], "text": "InfraDash est relié. Envoie /creneaux pour voir les propositions."})
print(f"\nFichier écrit : {PATH} (mode 600). Aucun redémarrage nécessaire : InfraDash le lit dans la minute.")
