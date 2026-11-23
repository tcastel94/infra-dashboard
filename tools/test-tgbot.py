#!/usr/bin/env python3
"""Tests du bot Telegram de maintenance (infradash/tgbot.py) sur des exemples écrits à la main.

@author : Jeff Pomponne

Aucun appel à Telegram, aucune machine contactée, rien d'exécuté : l'API du bot est remplacée par un témoin qui note les appels.
La configuration, l'agenda et la phrase secrète de test vivent dans un dossier temporaire.

Lancer :  python3 -I tools/test-tgbot.py
Sortie :  une ligne par test, code retour 1 au premier échec.
"""
import json
import os
import sys
import tempfile
import time
import urllib.error

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TMP = tempfile.mkdtemp(prefix="infradash-test-tgbot-")
os.environ["INFRADASH_EXEC_FILE"] = os.path.join(TMP, "exec.json")
os.environ["INFRADASH_TELEGRAM_FILE"] = os.path.join(TMP, "telegram.json")
os.environ.pop("INFRADASH_STAGING", None)
from infradash import agenda, remedy, tgbot  # noqa: E402
from infradash.state import STATE  # noqa: E402

agenda.FILE = os.path.join(TMP, "agenda.json")
tgbot.STATE_FILE = os.path.join(TMP, "tgbot.json")
SALT = "00" * 16
with open(remedy.CFG_FILE, "w") as f:
    json.dump({"enabled": True, "salt": SALT, "hash": remedy.hash_pin("phrase de test", bytes.fromhex(SALT))}, f)
os.chmod(remedy.CFG_FILE, 0o600)
TOKEN = "1234567890:JETON-SECRET-DE-TEST"
ME = 42
N = [0]


def check(name, cond):
    N[0] += 1
    print(("ok    " if cond else "ÉCHEC ") + name)
    if not cond:
        sys.exit(1)


def write_cfg(mode=0o600, **kw):
    with open(tgbot.CFG_FILE, "w") as f:
        json.dump(dict({"enabled": True, "token": TOKEN, "chat_id": ME}, **kw), f)
    os.chmod(tgbot.CFG_FILE, mode)


# ---------------------------------------------------------------------------------------------------- configuration
check("configuration : sans fichier, bot inactif", tgbot.config() == (None, "non configuré"))
write_cfg(0o644)
check("configuration : droits trop larges → refus", tgbot.config()[0] is None and "600" in tgbot.config()[1])
write_cfg(chat_id="42")
check("configuration : identifiant de discussion non numérique → refus", tgbot.config()[0] is None)
write_cfg()
os.environ["INFRADASH_STAGING"] = "1"
check("configuration : une instance de test ne parle jamais à Telegram", tgbot.config() == (None, "instance de test"))
del os.environ["INFRADASH_STAGING"]
CFG = tgbot.config()[0]
check("configuration : valide", CFG and CFG["chat_id"] == ME)

# ---------------------------------------------------------------------------------------------------------- textes
c = tgbot.clean("échec sur 192.168.2.3 : postgres://aura:motdepasse@10.0.0.5/db image sha256:" + "a" * 64 + " " + "x" * 600)
check("texte : adresses IP retirées", "192.168" not in c and "10.0.0.5" not in c and "[adresse]" in c)
check("texte : mot de passe d'URL retiré", "motdepasse" not in c)
check("texte : empreinte d'image raccourcie", "a" * 20 not in c)
check("texte : tronqué", len(c) <= tgbot.DETAIL_MAX and c.endswith("…"))
NOW = time.time()
S1, S2, S3 = NOW + 6 * 3600, NOW + 30 * 3600, NOW + 54 * 3600


def slot(t, lab):
    return {"start": t, "end": t + 900, "score": 94, "label": lab, "reasons": ["Calme les 4 derniers mardis observés sur ce créneau.", "x"]}


C_IMMICH = "cd /mnt/user/appdata/immich && docker compose pull && docker compose up -d"
C_PG = "cd /mnt/user/appdata/ile && docker compose pull db && docker compose up -d db"
SSH = "ssh root@192.168.2.3"
ACTIONS = [{"id": "a1", "host": "nas", "title": "Mettre à jour Immich <3.4>", "commands": [SSH, C_IMMICH]},
           {"id": "a2", "host": "nas", "title": "Mettre à jour PostgreSQL 16", "commands": [SSH, C_PG]}]
ITEMS = [{"id": "a1", "title": "Mettre à jour Immich <3.4>", "host": "nas", "auto": True, "remote_ok": True, "priority": "haute", "duration_min": 15,
          "impact": "le ou les conteneurs concernés redémarrent", "actions": ["a1"], "titles": ["Mettre à jour Immich <3.4>"],
          "slots": [slot(S1, "mardi 24/11 de 02:30 à 02:45"), slot(S2, "mercredi 25/11 de 02:30 à 02:45"), slot(S3, "jeudi 26/11 de 02:30 à 02:45")],
          "alt": [dict(slot(S3 + 86400, "vendredi 27/11 de 01:30 à 01:45"), reasons=None)]},
         {"id": "a2", "title": "Mettre à jour PostgreSQL 16", "host": "nas", "auto": True, "remote_ok": False, "priority": "basse", "duration_min": 20,
          "impact": "x", "actions": ["a2"], "titles": ["Mettre à jour PostgreSQL 16"], "slots": [slot(S1, "mardi 24/11 de 09:00 à 09:20")], "alt": []},
         {"id": "k1", "title": "Redémarrer le homelab", "host": "homelab", "auto": False, "remote_ok": False, "priority": "haute", "duration_min": 20,
          "impact": "x", "actions": ["k1"], "titles": ["Redémarrer le homelab"], "slots": [slot(S1, "mardi 24/11 de 08:00 à 08:20")], "alt": []}]
STATE.set("slow", "vulns", {"actions": ACTIONS})
STATE.set("slow", "maint", {"items": ITEMS, "jobs": {}})
TXT, KB = tgbot.proposal(ITEMS[0], "abcd1234")
BTN = [b for row in KB["inline_keyboard"] for b in row]
check("proposition : titre échappé pour HTML", "Immich &lt;3.4&gt;" in TXT and "<3.4>" not in TXT)
check("proposition : les 3 créneaux et leur première justification", TXT.count("(note 94)") == 3 and "Calme les 4 derniers mardis" in TXT)
check("proposition : un bouton par créneau, Maintenant, Autres, Refuser", [b["callback_data"] for b in BTN] == ["v:abcd1234:0", "v:abcd1234:1", "v:abcd1234:2", "m:abcd1234:0", "o:abcd1234:0", "r:abcd1234:0"])
check("proposition : un bouton ne transporte ni commande ni heure", all(len(b["callback_data"]) <= 20 and "docker" not in b["callback_data"] for b in BTN))
check("proposition : ni adresse IP ni commande dans le texte", "192.168" not in TXT and "docker" not in TXT and "cd /" not in TXT)
check("proposition : créneaux de rechange sans bouton « Autres »", "o:" not in json.dumps(tgbot.proposal(ITEMS[0], "abcd1234", ITEMS[0]["alt"], alt=True)[1]))
AO = tgbot.app_only(ITEMS)
check("rappel « dans l'app » : base de données et action manuelle", "PostgreSQL 16" in AO and "homelab" in AO and "(manuelle)" in AO and "Immich" not in AO)
check("rappel « dans l'app » : rien à dire s'il n'y en a pas", tgbot.app_only([ITEMS[0]]) is None)
check("bouton : forme valide", tgbot.parse_callback("v:abcd1234:2") == ("v", "abcd1234", 2))
check("bouton : texte fabriqué refusé", all(tgbot.parse_callback(x) is None for x in ("v:abcd1234:2; rm -rf /", "x:abcd1234:0", "v:ABCD1234:0", "v:abcd:0", "v:abcd1234:12", "", None)))
check("à proposer : seulement le validable à distance", [i["id"] for i in tgbot.to_propose(ITEMS, set(), {}, NOW)] == ["a1"])
check("à proposer : pas une action déjà planifiée ou refusée", tgbot.to_propose(ITEMS, {"a1"}, {}, NOW) == [])
check("à proposer : pas avant 3 jours", tgbot.to_propose(ITEMS, set(), {"a1": NOW - 86400}, NOW) == [] and len(tgbot.to_propose(ITEMS, set(), {"a1": NOW - 4 * 86400}, NOW)) == 1)
check("à proposer : /creneaux force le renvoi", len(tgbot.to_propose(ITEMS, set(), {"a1": NOW - 60}, NOW, force=True)) == 1)
check("à proposer : urgente → une seule fois, sans attendre le soir", len(tgbot.to_propose(ITEMS, set(), {}, NOW, urgent_only=True)) == 1 and tgbot.to_propose(ITEMS, set(), {"a1": NOW - 9 * 86400}, NOW, urgent_only=True) == [])

# ------------------------------------------------------------------------------------------------ boutons, messages
CALLS = []


def fake_api(method, params=None, timeout=15):
    CALLS.append((method, params or {}))
    return {"message_id": 100 + len(CALLS)} if method == "sendMessage" else []


tgbot._api = fake_api


def press(data, user=ME, chat=ME, msg_id=7):
    CALLS.clear()
    tgbot.on_callback({"id": "cq1", "from": {"id": user}, "message": {"message_id": msg_id, "chat": {"id": chat}}, "data": data}, CFG, time.time())
    return [c[0] for c in CALLS]


def last(method):
    return next((p for m, p in reversed(CALLS) if m == method), None)


def entries():
    return agenda.public()["entries"]


def newest():
    return max(agenda.public()["entries"], key=lambda e: e["created"])


CALLS.clear()
tgbot.send_proposal(ITEMS[0], NOW)
TOK = next(iter(tgbot._S["props"]))
check("envoi : la proposition part vers la discussion autorisée", CALLS[0][0] == "sendMessage" and CALLS[0][1]["chat_id"] == ME and tgbot._S["sent"]["a1"] == NOW)
check("envoi : état du bot en 600", oct(os.stat(tgbot.STATE_FILE).st_mode & 0o777) == "0o600")
check("inconnu : bouton pressé par un autre compte → rien", press(f"v:{TOK}:0", user=666) == ["answerCallbackQuery"] and entries() == [])
check("inconnu : bon compte mais autre discussion (groupe) → rien", press(f"v:{TOK}:0", chat=-1001) == ["answerCallbackQuery"] and entries() == [])
check("bouton : jeton inconnu → refus", press("v:deadbeef:0") == ["answerCallbackQuery"] and last("answerCallbackQuery")["show_alert"] and entries() == [])
tgbot._S["props"][TOK]["t"] = NOW - 4 * 86400
check("bouton : proposition de plus de 3 jours → expirée", press(f"v:{TOK}:0") == ["answerCallbackQuery"] and "expirée" in last("answerCallbackQuery")["text"] and entries() == [])
tgbot._S["props"][TOK]["t"] = NOW
tgbot._S["props"][TOK]["slots"][2] = NOW - 60
check("bouton : créneau déjà passé → refus", press(f"v:{TOK}:2") == ["answerCallbackQuery"] and "passé" in last("answerCallbackQuery")["text"])
ITEMS[0]["remote_ok"] = False
check("bouton : action devenue non validable à distance → renvoi vers l'app", press(f"v:{TOK}:0") == ["answerCallbackQuery"] and "dans l'app" in last("answerCallbackQuery")["text"] and entries() == [])
ITEMS[0]["remote_ok"] = True
seq = press(f"v:{TOK}:1")
E = entries()[0]
check("validation : créneau enregistré à l'heure proposée, sans phrase secrète", E["status"] == "planifié" and E["start"] == S2 and E["origin"] == "proposé" and E["ip"] == "telegram")
check("validation : scellée comme dans l'app", agenda.seal_ok(agenda._A["entries"][0], remedy.approval_key()))
check("validation : message remplacé, avec un bouton Annuler", seq == ["answerCallbackQuery", "editMessageText"] and last("editMessageText")["reply_markup"]["inline_keyboard"][0][0]["callback_data"] == f"c:{E['id']}:0")
check("validation : deuxième appui → refus, pas de doublon", press(f"v:{TOK}:0") == ["answerCallbackQuery"] and len(entries()) == 1)
press(f"c:{E['id']}:0")
check("annulation par bouton", newest()["status"] == "annulé" and "annulé" in last("editMessageText")["text"])
press(f"m:{TOK}:0")
check("« Maintenant » par bouton", newest()["status"] == "planifié" and newest()["origin"] == "maintenant")
agenda.cancel(newest()["id"])
seq = press(f"o:{TOK}:0")
TOK2 = [k for k in tgbot._S["props"] if k != TOK][0]
check("« Autres créneaux » : message remplacé par les créneaux de rechange, nouveau jeton", seq == ["answerCallbackQuery", "editMessageText"] and f"v:{TOK2}:0" in json.dumps(last("editMessageText")) and "vendredi 27/11" in last("editMessageText")["text"])
press(f"v:{TOK2}:0")
check("validation d'un créneau de rechange", newest()["status"] == "planifié" and newest()["start"] == S3 + 86400)
agenda.cancel(newest()["id"])
press(f"r:{TOK}:0")
check("refus par bouton : 7 jours, avec « Reproposer »", "a1" in agenda.public()["refused"] and "u:" in json.dumps(last("editMessageText")))
seq = press(f"u:{TOK}:0")
check("« Reproposer » : refus levé et nouvelle proposition envoyée", "a1" not in agenda.public()["refused"] and seq[-1] == "sendMessage")
STATE.set("slow", "maint", {"items": ITEMS[1:], "jobs": {}})
check("bouton : action sortie du plan → refus", press(f"v:{TOK}:0") == ["answerCallbackQuery"] and "plus dans le plan" in last("answerCallbackQuery")["text"])
STATE.set("slow", "maint", {"items": ITEMS, "jobs": {}})


def say(text, user=ME, chat=ME):
    CALLS.clear()
    tgbot.on_message({"from": {"id": user}, "chat": {"id": chat}, "text": text}, CFG, time.time())
    return [c[0] for c in CALLS]


check("message d'un inconnu : aucune réponse", say("/creneaux", user=666) == [])
check("/aide", say("/aide") == ["sendMessage"] and "/creneaux" in last("sendMessage")["text"])
check("texte libre → aide, jamais interprété", say("docker system prune") == ["sendMessage"] and "InfraDash" in last("sendMessage")["text"])
seq = say("/creneaux")
check("/creneaux : la proposition validable puis le rappel « dans l'app »", seq == ["sendMessage", "sendMessage"] and "reply_markup" in CALLS[0][1] and "À valider dans l'app" in CALLS[1][1]["text"])
agenda.approve("k1", slot=0)
check("/agenda : liste les créneaux validés", say("/agenda") == ["sendMessage"] and "Redémarrer le homelab" in last("sendMessage")["text"] and "Validés" in last("sendMessage")["text"])

# -------------------------------------------------------------------------------------------------- comptes rendus
EN = {"id": "e1", "title": "Mettre à jour Immich", "status": "fait", "start": NOW, "auto": True, "n_units": 1, "detail": "2 conteneur(s) relu(s) en marche sur 192.168.2.3."}
check("changements : un nouvel état qui compte est signalé", tgbot.changes([EN], {}) == [EN])
check("changements : pas deux fois le même état", tgbot.changes([EN], {"e1": "fait"}) == [])
check("changements : « planifié » et « annulé » ne déclenchent rien", tgbot.changes([dict(EN, status="planifié"), dict(EN, id="e2", status="annulé")], {}) == [])
T = tgbot.entry_text(EN)
check("compte rendu : état, titre, détail sans adresse IP", T.startswith("✅ <b>Mettre à jour Immich</b>") and "Fait" in T and "192.168" not in T)
check("compte rendu : échec expurgé et court", len(tgbot.entry_text(dict(EN, status="échec", detail="x 10.1.2.3 " + "y" * 900))) < 520)
check("compte rendu : rappel d'action manuelle", "C'est l'heure" in tgbot.entry_text(dict(EN, status="rappel envoyé", auto=False)))
tgbot._S["seen"] = None
CALLS.clear()
tgbot.PROPOSE_AT = "99:99"
tgbot.URGENT_HOURS = (0, 0)
tgbot.notify()
check("premier démarrage : l'existant sert de point de départ, rien n'est renvoyé", CALLS == [] and isinstance(tgbot._S["seen"], dict))
e0 = next(e for e in agenda._A["entries"] if e["status"] == "planifié")
agenda._set(e0, "fait", "1 conteneur(s) relu(s) en marche.")
tgbot.notify()
check("créneau terminé → un compte rendu, une seule fois", [c[0] for c in CALLS] == ["sendMessage"] and "✅" in CALLS[0][1]["text"])
tgbot.notify()
check("… et pas de répétition au passage suivant", len(CALLS) == 1)

# ------------------------------------------------------------------------------------------------- écoute, jeton
tgbot._S["offset"] = 0
SEEN = []


def api_updates(method, params=None, timeout=15):
    if method == "getUpdates":
        return [{"update_id": 500, "message": {"from": {"id": ME}, "chat": {"id": ME}, "text": "/aide"}}] if (params or {}).get("offset", 0) <= 500 else []
    SEEN.append(method)
    raise RuntimeError("Telegram sendMessage : HTTP 500")


tgbot._api = api_updates
try:
    tgbot.poll()
except RuntimeError:
    pass
check("écoute : une mise à jour qui échoue n'est jamais rejouée", tgbot._S["offset"] == 501 and SEEN == ["sendMessage"])
import importlib  # noqa: E402
real = importlib.reload(tgbot)
real.STATE_FILE = os.path.join(TMP, "tgbot.json")


def boom(req, timeout=0):
    raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", None, None)


real.urllib.request.urlopen = boom
try:
    real._api("getMe")
    msg = ""
except RuntimeError as ex:
    msg = str(ex)
check("erreur d'API : le jeton n'apparaît jamais dans le message", msg == "Telegram getMe : HTTP 401" and TOKEN not in msg)

print(f"{N[0]} tests passés.")
