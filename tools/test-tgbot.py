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
import re
import sys
import tempfile
import time
import urllib.error
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TMP = tempfile.mkdtemp(prefix="infradash-test-tgbot-")
os.environ["INFRADASH_EXEC_FILE"] = os.path.join(TMP, "exec.json")
os.environ["INFRADASH_TELEGRAM_FILE"] = os.path.join(TMP, "telegram.json")
os.environ["INFRADASH_PILOT_STOP_FILE"] = os.path.join(TMP, "pilot.stop")
os.environ.pop("INFRADASH_STAGING", None)
from infradash import agenda, pilot, remedy, state, tgbot  # noqa: E402
from infradash.state import STATE  # noqa: E402

# Rien dans data/ : les premiers appels à notify() passent par le vrai module pilote (avant le témoin), les événements vont au dossier temporaire.
state.EVENTS_FILE = os.path.join(TMP, "events.jsonl")
pilot.FILE = os.path.join(TMP, "pilot.json")
pilot.JOURNAL = os.path.join(TMP, "pilot.jsonl")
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
check("bouton : texte fabriqué refusé", all(tgbot.parse_callback(x) is None for x in ("v:abcd1234:2; rm -rf /", "y:abcd1234:0", "v:ABCD1234:0", "v:abcd:0", "v:abcd1234:12", "", None)))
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

# ----------------------------------------------------------------------------------------------------------- pilote
class FauxPilote:
    """Témoin du pilote : note les appels, rend ce qu'on lui a préparé. Rien n'est lu ni écrit."""
    MAJ_CLASSES, CLASSES = pilot.MAJ_CLASSES, pilot.CLASSES   # tables fixes du vrai pilote, lues par tgbot (phrases et durées par classe)

    def __init__(self):
        self.notices, self.msgs, self.appels, self.stop_ok, self.oppose_ok = [], [], [], True, True
        self.etat = {"stopped": False, "staging": False, "classes": []}

    def pending_notices(self):
        return list(self.notices)

    def notice_sent(self, item_id, now):
        self.appels.append(("notice_sent", item_id))
        self.notices = [n for n in self.notices if n["item_id"] != item_id]

    def oppose(self, tok):
        self.appels.append(("oppose", tok))
        return {"ok": True, "title": "x"} if self.oppose_ok else {"ok": False, "error": "Préavis introuvable : déjà déposé, retiré ou expiré."}

    def pending_messages(self):
        return [{"id": f"{i:012x}", "text": t} for i, t in enumerate(self.msgs)]

    def message_sent(self, mid):
        self.appels.append(("message_sent", mid))
        self.msgs = [t for i, t in enumerate(self.msgs) if f"{i:012x}" != mid]

    def stop(self, origin):
        self.appels.append(("stop", origin))
        return {"ok": True, "cancelled": 1} if self.stop_ok else {"ok": False, "error": "/home/jeff/secret/stop impossible", "cancelled": 1}

    def public(self):
        return self.etat


PI = FauxPilote()
tgbot.pilot = PI
tgbot._api = fake_api
PREV = {"item_id": "restart:nas:immich", "tok": "0a1b2c3d", "title": "Redémarrer <immich> sur 192.168.2.3", "host": "nas", "at": NOW + 900}
HHMM = datetime.fromtimestamp(PREV["at"], tgbot.TZ).strftime("%H:%M")
tgbot._S["seen"] = {e["id"]: e["status"] for e in entries()}
tgbot.PROPOSE_AT, tgbot.URGENT_HOURS = "99:99", (0, 0)

check("bouton : la lettre x est admise, rien d'autre de nouveau", tgbot.parse_callback("x:0a1b2c3d:0") == ("x", "0a1b2c3d", 0) and tgbot.parse_callback("y:0a1b2c3d:0") is None)
PI.notices = [PREV]
CALLS.clear()
tgbot.notify()
env = [p for m, p in CALLS if m == "sendMessage"]
check("préavis : envoyé une fois, avec le bouton « S'opposer »", len(env) == 1 and env[0]["reply_markup"]["inline_keyboard"][0][0]["callback_data"] == "x:0a1b2c3d:0"
      and "S'opposer" in env[0]["reply_markup"]["inline_keyboard"][0][0]["text"])
check("préavis : notice_sent appelé après l'envoi réussi", PI.appels == [("notice_sent", "restart:nas:immich")])
check("préavis : texte fixé avec l'heure du dépôt", env[0]["text"].startswith("🤖 <b>") and f"Le pilote lancera cette action à {HHMM}, sauf opposition." in env[0]["text"])
check("préavis : ni adresse IP, ni commande, ni balise du titre", "192.168" not in env[0]["text"] and "docker" not in env[0]["text"] and "<immich>" not in env[0]["text"]
      and "&lt;immich&gt;" in env[0]["text"])
CALLS.clear()
tgbot.notify()
check("préavis : pas renvoyé au passage suivant", CALLS == [] and PI.notices == [])


def api_en_panne(method, params=None, timeout=15):
    raise RuntimeError("Telegram sendMessage : HTTP 500")


PI.notices, PI.appels = [PREV], []
tgbot._api = api_en_panne
try:
    tgbot.notify()
except RuntimeError:
    pass
check("préavis : envoi refusé → notice_sent jamais appelé (renvoyé au passage suivant)", PI.appels == [] and PI.notices == [PREV])
tgbot._api = fake_api

PI.msgs = ["Disjoncteur : 3 échecs sur 192.168.2.3 (clé token=abcdef12345), pilote suspendu <vite>"]
CALLS.clear()
tgbot.notify()
env = [p for m, p in CALLS if m == "sendMessage" and "Disjoncteur" in p["text"]]
check("alerte du pilote : relayée, sans adresse IP ni secret, HTML échappé", len(env) == 1 and "192.168" not in env[0]["text"] and "abcdef12345" not in env[0]["text"]
      and "<vite>" not in env[0]["text"])
check("alerte du pilote : retirée de la file seulement après l'envoi accepté", PI.msgs == [] and ("message_sent", "000000000000") in PI.appels)
CALLS.clear()
tgbot.notify()
check("alerte du pilote : une seule fois (file vidée)", [m for m, p in CALLS] == [])
# M5 : une alerte (disjonction…) n'est plus perdue sur une erreur Telegram : elle reste en file et part au passage suivant, une fois
PI.msgs, PI.appels = ["Pilote : disjonction"], []
tgbot._api = api_en_panne
try:
    tgbot.notify()
except RuntimeError:
    pass
tgbot._api = fake_api
check("alerte du pilote : envoi refusé → gardée en file, rien marqué envoyé", PI.msgs == ["Pilote : disjonction"] and PI.appels == [])
CALLS.clear()
tgbot.notify()
tgbot.notify()
check("alerte du pilote : renvoyée au passage suivant, une seule fois", PI.msgs == []
      and len([p for m, p in CALLS if m == "sendMessage" and "disjonction" in p["text"]]) == 1)
_pm = PI.pending_messages
PI.pending_messages = lambda: (_ for _ in ()).throw(RuntimeError("pilote illisible"))
CALLS.clear()
try:
    tgbot.notify()
    leve = False
except Exception:  # noqa
    leve = True
PI.pending_messages = _pm
check("pilote illisible : notify ne lève pas, le reste des envois continue", not leve)

PI.appels = []
check("bouton x d'un inconnu : ignoré, pilote non appelé", press("x:0a1b2c3d:0", user=666) == ["answerCallbackQuery"] and PI.appels == [])
check("bouton x d'une autre discussion : ignoré, pilote non appelé", press("x:0a1b2c3d:0", chat=-1001) == ["answerCallbackQuery"] and PI.appels == [])
seq = press("x:0a1b2c3d:0")
check("bouton x valide : opposition enregistrée", PI.appels == [("oppose", "0a1b2c3d")] and seq == ["answerCallbackQuery", "editMessageText"]
      and last("editMessageText")["text"] == "🚫 Opposition enregistrée : rien ne sera lancé pour cette action pendant 24 h.")
PI.appels, PI.oppose_ok = [], False
seq = press("x:0a1b2c3d:0")
check("bouton x trop tard : refus expliqué, message inchangé", seq == ["answerCallbackQuery"] and last("answerCallbackQuery")["show_alert"] and "introuvable" in last("answerCallbackQuery")["text"])
PI.oppose_ok = True

PI.appels = []
check("/stop d'un inconnu : rien", say("/stop", user=666) == [] and PI.appels == [])
seq = say("/stop")
check("/stop : pilote arrêté, sans phrase secrète, relance renvoyée à l'app", PI.appels == [("stop", "telegram")] and seq == ["sendMessage"]
      and last("sendMessage")["text"] == "⛔ Pilote arrêté. Pour le relancer : dans l'app, avec la phrase secrète.")
PI.stop_ok = False
say("/stop")
check("/stop impossible à écrire : dit la vérité, sans chemin", "n'a pas pu" in last("sendMessage")["text"] and "/home" not in last("sendMessage")["text"] and "app" in last("sendMessage")["text"])
check("/stop impossible à écrire : arrêté pour cette exécution, un redémarrage le lèverait, « Repasser en ombre »",
      "n'est pas suspendu" not in last("sendMessage")["text"] and "redémarrage" in last("sendMessage")["text"]
      and "Repasser en ombre" in last("sendMessage")["text"] and "secret" not in last("sendMessage")["text"])
PI.stop_ok = True
check("aucune commande ne signe ni ne relance", all("signer" not in tgbot.HELP and "/reprendre" not in tgbot.HELP for _ in [0]) and "/stop" in tgbot.HELP and "/pilote" in tgbot.HELP)
PI.appels = []
say("/reprendre")
say("/mandat")
check("commandes de signature ou de reprise : inexistantes", PI.appels == [] and "InfraDash" in last("sendMessage")["text"])

check("/pilote d'un inconnu : rien", say("/pilote", user=666) == [])
PI.etat = {"stopped": False, "staging": False, "classes": [
    {"id": "redemarrage", "label": "Redémarrage de conteneur", "mode": "préavis", "effective": "préavis", "mandate_expires": NOW + 40 * 86400, "tripped_at": None},
    {"id": "maj", "label": "Mises à jour <apt>", "mode": "autonome", "effective": "ombre", "mandate_expires": None, "tripped_at": NOW - 3600}]}
say("/pilote")
T = last("sendMessage")["text"]
check("/pilote : une ligne par classe, mode effectif, échéance, disjoncteur", T.count("•") == 2 and "Redémarrage de conteneur" in T and "préavis" in T
      and "jusqu'au" in T and "disjoncté" in T and "&lt;apt&gt;" in T and "arrêté" not in T)
PI.etat["stopped"] = True
say("/pilote")
check("/pilote : « ⛔ arrêté » en tête, relance renvoyée à l'app", last("sendMessage")["text"].startswith("⛔ arrêté") and "dans l'app" in last("sendMessage")["text"])

PIL = {"id": "p1", "title": "Redémarrer immich", "status": "reporté", "start": NOW, "auto": True, "origin": "pilote", "detail": "x"}
check("créneau du pilote reporté : aucun message", tgbot.changes([PIL], {}) == [])
check("créneau du pilote périmé : aucun message", tgbot.changes([dict(PIL, status="périmé")], {}) == [])
check("créneau du pilote en échec sans lancement : aucun message", tgbot.changes([dict(PIL, status="échec", result={"launched": False})], {}) == []
      and tgbot.changes([dict(PIL, status="échec")], {}) == [])
check("créneau du pilote en échec après lancement : message", len(tgbot.changes([dict(PIL, status="échec", result={"launched": True})], {})) == 1)
check("créneau du pilote fait : message avec « (pilote) »", len(tgbot.changes([dict(PIL, status="fait")], {})) == 1 and "<i>(pilote)</i>" in tgbot.entry_text(dict(PIL, status="fait")).split("\n")[0])
check("créneau manuel reporté : message comme avant", len(tgbot.changes([dict(PIL, origin="maintenant")], {})) == 1 and "(pilote)" not in tgbot.entry_text(dict(PIL, origin="maintenant")))

# ------------------------------------------------------------------ préavis du soir (maj_images)
SLOT = NOW + 5 * 3600
ECH = NOW + 3 * 3600
H_SLOT = datetime.fromtimestamp(SLOT, tgbot.TZ).strftime("%H:%M")
H_ECH = datetime.fromtimestamp(ECH, tgbot.TZ).strftime("%H:%M")
SOIR = {"item_id": "maj:nas:immich", "tok": "1a2b3c4d", "title": "Mettre à jour <b>immich</b> sur 192.168.2.3", "host": "nas",
        "classe": "maj_images", "at": ECH, "slot": SLOT}
t_soir, kb_soir = tgbot.notice_text(SOIR)
check("préavis du soir : titre en gras, heure du créneau, échéance, planification",
      t_soir.startswith("🤖 <b>") and f"\nMise à jour prévue cette nuit à {H_SLOT}. Sans opposition avant {H_ECH}, elle sera planifiée." in t_soir)
check("préavis du soir : même bouton « S'opposer »", kb_soir == {"inline_keyboard": [[{"text": "✋ S'opposer", "callback_data": "x:1a2b3c4d:0"}]]})
check("préavis du soir : titre nettoyé et échappé, sans IP, sans identifiant d'action, sans version",
      "192.168" not in t_soir and "<b>immich" not in t_soir and "maj:nas" not in t_soir and "item_id" not in t_soir and "&lt;b&gt;" in t_soir)
check("préavis du soir : ne dit pas « lancera cette action »", "lancera" not in t_soir)
t_old, _ = tgbot.notice_text(PREV)
check("préavis redemarrage : texte inchangé mot pour mot",
      t_old == f"🤖 <b>Redémarrer &lt;immich&gt; sur [adresse]</b>\nLe pilote lancera cette action à {HHMM}, sauf opposition.")
check("préavis sans classe ou classe inconnue : texte du redémarrage",
      tgbot.notice_text(dict(PREV, classe="inconnue"))[0] == t_old and tgbot.notice_text(dict(SOIR, classe=None))[0].endswith("sauf opposition."))
check("préavis du soir sans heure lisible : aucun texte (jamais le texte du redémarrage)",
      tgbot.notice_text(dict(SOIR, slot=None)) == (None, None) and tgbot.notice_text(dict(SOIR, at="x")) == (None, None))
PI.notices, PI.appels = [dict(SOIR, slot=None)], []
CALLS.clear()
try:
    tgbot.notify()
    leve = False
except Exception:  # noqa
    leve = True
check("préavis du soir sans heure lisible : pas d'envoi, notice_sent non appelé, aucune exception",
      not leve and [m for m, p in CALLS if m == "sendMessage"] == [] and PI.appels == [])
# titres de maj_images : sans version, sans tag, sans empreinte
TM = tgbot.maj_title
check("titre maj : version courante et cible retirées", TM("Mettre à jour immich 1.2.3 → 1.3.0") == "Mettre à jour immich")
check("titre maj : parenthèse coupée", TM("Mettre à jour l'image X (PostgreSQL 14 → 16)") == "Mettre à jour l'image X")
check("titre maj : v4.0.1 retiré", TM("Mettre à jour sonarr v4.0.1") == "Mettre à jour sonarr")
check("titre maj : flèches -> et =>", TM("Mettre à jour a -> b") == "Mettre à jour a" and TM("Mettre à jour a => b") == "Mettre à jour a")
check("titre maj : tag ou empreinte d'image coupés", not re.search(r"\d|:", TM("Mettre à jour ghcr.io/x/y:1.2")) and "@" not in TM("Mettre à jour x@sha256:abcdef0123456789"))
check("titre maj : lot lisible sans le nombre", TM("Lot de 3 mises à jour d'applications (nas)") == "Lot de mises à jour d'applications")
check("titre maj : « 1.2.3 » seul ou vide → libellé fixe", TM("1.2.3") == "Mise à jour d'images" and TM("") == "Mise à jour d'images" and TM(None) == "Mise à jour d'images")
check("titre maj : trop court → libellé fixe", TM("ab 1.2") == "Mise à jour d'images")
check("I2 titre maj : mot contenant un chiffre coupé (redis7, grafana-11.2.0, nginx1.25, rc1.2)",
      TM("Mettre à jour redis7") == "Mettre à jour" and TM("Mettre à jour grafana-11.2.0") == "Mettre à jour"
      and TM("Mettre à jour nginx1.25") == "Mettre à jour" and TM("Mettre à jour app rc1.2") == "Mettre à jour app")
check("I2 titre maj : coupé à CVE- et GHSA-, toute casse", TM("Corriger GHSA-abcd-efgh dans x") == "Corriger" and TM("Corriger cve-xxxx") == "Corriger"
      and TM("Corriger Cve-2024-1234") == "Corriger" and TM("Mettre à jour x ghsa-wxyz") == "Mettre à jour x")
check("I2 titre maj : lot toujours lisible", TM("Lot de 12 mises à jour d'applications") == "Lot de mises à jour d'applications")
check("I2 titre maj : adresse IP retirée", TM("Mettre à jour x sur 192.168.2.3").startswith("Mettre à jour x") and "192" not in TM("Mettre à jour x sur 192.168.2.3"))
# I2 : comptes rendus d'un créneau maj_images du pilote : titre sans version, phrase fixe, rien du détail de l'agenda
PMAJ = {"id": "pm1", "title": "Mettre à jour nginx 1.25.3 → 1.27.0", "status": "en cours", "start": NOW, "auto": True, "origin": "pilote",
        "mandate": {"id": "m", "classe": "maj_images"}, "n_units": 1,
        "detail": "a échoué à l'étape « docker compose up -d nginx » : Error response from daemon sur 192.168.2.3. "
                  "Pour revenir en arrière : images actuelles nginx:1.25.3",
        "result": {"launched": True, "done": 0, "total": 1, "undo": None}}


def tmaj(**kw):
    r = dict(PMAJ["result"], **kw.pop("result", {}))
    return tgbot.entry_text(dict(PMAJ, result=r, **kw))


def propre(t):
    return not re.search(r"\d+\.\d+|nginx:|docker|daemon|192\.168|revenir en arrière|images actuelles", t)


check("I2 compte rendu maj : titre sans version, « (pilote) »", tmaj().split("\n")[0] == "▶️ <b>Mettre à jour nginx</b> <i>(pilote)</i>" and propre(tmaj()))
check("I2 compte rendu maj : échec après lancement sans retour arrière → à confirmer, sans commande ni image ni sortie",
      propre(tmaj(status="échec")) and "à confirmer" in tmaj(status="échec") and "remise" not in tmaj(status="échec"))
check("I2 compte rendu maj : retour arrière fait et done 0 → remise", "remise" in tmaj(status="échec", result={"undo": "fait", "done": 0})
      and propre(tmaj(status="échec", result={"undo": "fait", "done": 0})))
check("I2 compte rendu maj : retour arrière fait, done 1 / « 0 » / faux / absent → partiel, jamais « remise »",
      all("remise" not in t and "partiel" in t and propre(t) for t in (tmaj(status="échec", result={"undo": "fait", "done": 1, "total": 2}),
                                                                        tmaj(status="échec", result={"undo": "fait", "done": "0"}),
                                                                        tmaj(status="échec", result={"undo": "fait", "done": False}),
                                                                        tmaj(status="échec", result={"undo": "fait", "done": None}))))
check("I2 compte rendu maj : fait complet / partiel", "faite (2/2" in tmaj(status="fait", result={"done": 2, "total": 2})
      and "partielle (1/2" in tmaj(status="fait", result={"done": 1, "total": 2}) and propre(tmaj(status="fait", result={"done": 1, "total": 2})))
check("I2 compte rendu maj : à confirmer, machine non relue", "à confirmer" in tmaj(status="à confirmer").lower() and propre(tmaj(status="à confirmer")))
check("I2 compte rendu maj : reporté ou périmé après lancement → interrompue, à confirmer",
      "interrompue après lancement, à confirmer" in tmaj(status="reporté") and propre(tmaj(status="périmé")))
check("I2 compte rendu maj : classe illisible (mandat absent ou classe inconnue) → phrase fixe aussi",
      propre(tgbot.entry_text(dict(PMAJ, status="échec", mandate=None))) and propre(tgbot.entry_text(dict(PMAJ, status="échec", mandate={"classe": "zz"}))))
check("I2 compte rendu redemarrage du pilote : inchangé mot pour mot",
      tgbot.entry_text(dict(PIL, status="échec", detail="d", mandate={"id": "m"})) == "❌ <b>Redémarrer immich</b> <i>(pilote)</i>\nÉchec — d"
      and tgbot.entry_text(dict(PIL, status="échec", detail="d", mandate={"id": "m", "classe": "redemarrage"})) == "❌ <b>Redémarrer immich</b> <i>(pilote)</i>\nÉchec — d")
check("I2 compte rendu d'un créneau de l'utilisateur : inchangé (détail gardé)",
      tgbot.entry_text(dict(PMAJ, origin="proposé", status="échec", detail="d 1.2")) == "❌ <b>Mettre à jour nginx 1.25.3 → 1.27.0</b>\nÉchec — d 1.2")
_AT = tgbot.agenda_text([dict(PMAJ, status="planifié"), dict(PMAJ, id="pm2", status="fait"),
                         dict(PMAJ, id="u1", origin="proposé", status="planifié", title="Mettre à jour x 1.2")], NOW)
check("I2 /agenda : créneau maj_images du pilote sans version, créneau de l'utilisateur inchangé",
      _AT.count("Mettre à jour nginx") == 2 and "1.25" not in _AT and "Mettre à jour x 1.2" in _AT)
SV = dict(SOIR, title="Mettre à jour immich 1.2.3 → 1.3.0")
check("préavis du soir : aucune version dans le message complet", "Mettre à jour immich</b>" in tgbot.notice_text(SV)[0] and not re.search(r"\d+\.\d+", tgbot.notice_text(SV)[0]))
PI.etat = {"stopped": False, "staging": False, "classes": [{"id": "maj_images", "label": "Mise à jour d'images", "effective": "préavis", "mandate_expires": None, "tripped_at": None,
    "tonight": {"title": "Mettre à jour immich 1.2.3 → 1.3.0", "slot": SLOT, "deposited": False}}]}
say("/pilote")
check("/pilote : « cette nuit » sans version", "cette nuit : Mettre à jour immich à" in last("sendMessage")["text"] and not re.search(r"\d+\.\d+", last("sendMessage")["text"]))
PI.notices, PI.appels = [SOIR], []
CALLS.clear()
tgbot.notify()
env = [p for m, p in CALLS if m == "sendMessage"]
check("préavis du soir : envoyé une fois puis notice_sent avec la clé de l'élément",
      len(env) == 1 and env[0]["text"] == t_soir and PI.appels == [("notice_sent", "maj:nas:immich")])
PI.oppose = lambda tok: {"ok": True, "title": "x", "classe": "maj_images"}
seq = press("x:1a2b3c4d:0")
check("opposition (maj_images) : « noté, le pilote n'y touche plus pendant 7 jours »",
      seq == ["answerCallbackQuery", "editMessageText"] and "noté, le pilote n'y touche plus pendant 7 jours" in last("editMessageText")["text"]
      and "24 h" not in last("editMessageText")["text"])
del PI.oppose
seq = press("x:0a1b2c3d:0")
check("opposition (redemarrage) : texte 24 h inchangé", last("editMessageText")["text"] == "🚫 Opposition enregistrée : rien ne sera lancé pour cette action pendant 24 h.")
PI.etat = {"stopped": False, "staging": False, "classes": [
    {"id": "redemarrage", "label": "Redémarrage de conteneur", "effective": "préavis", "mandate_expires": None, "tripped_at": None},
    {"id": "maj_images", "label": "Mise à jour d'images", "effective": "préavis", "mandate_expires": None, "tripped_at": None,
     "tonight": {"title": "Mettre à jour immich sur 192.168.2.3", "slot": SLOT, "deposited": False}}]}
say("/pilote")
T = last("sendMessage")["text"]
check("/pilote : deux classes, « cette nuit » avec heure du créneau, sans IP",
      T.count("•") == 2 and f"cette nuit : " in T and H_SLOT in T and "192.168" not in T and "immich" in T)
PI.etat["classes"][1]["tonight"] = None
say("/pilote")
check("/pilote : pas de « cette nuit » sans élément retenu", "cette nuit" not in last("sendMessage")["text"])
PI.etat["classes"][1]["tonight"] = {"title": "<i>x</i>", "slot": "pas un nombre", "deposited": True}
say("/pilote")
check("/pilote : tonight au créneau illisible ou titre HTML : échappé, sans exception", "<i>" not in last("sendMessage")["text"])

# ------------------------------------------------------------------ reconstructions d'images maison (maj_maison)
MAISON = dict(SOIR, item_id="maison:nas:app", title="Reconstruire <b>mon-app</b> 1.2.3 (CVE-2026-1234) sur 192.168.2.3 : docker compose build", classe="maj_maison")
t_mai, kb_mai = tgbot.notice_text(MAISON)
check("maj_maison préavis : texte exact, heure du créneau et échéance",
      t_mai == f"🤖 <b>Reconstruire &lt;b&gt;mon-app&lt;/b&gt;</b>\nReconstruction prévue cette nuit à {H_SLOT}. Sans opposition avant {H_ECH}, elle sera planifiée.")
check("maj_maison préavis : même bouton « S'opposer »", kb_mai == kb_soir)
check("maj_maison préavis : ni version, ni tag, ni CVE, ni HTML, ni adresse, ni commande",
      not re.search(r"\d+\.\d+|CVE|192|<b>mon|docker|build|:nas", t_mai) and "lancera" not in t_mai)
check("maj_maison préavis : titre échappé, jamais de HTML brut",
      "&lt;i&gt;" in tgbot.notice_text(dict(MAISON, title="<i>x</i> app"))[0] and "<i>" not in tgbot.notice_text(dict(MAISON, title="<i>x</i> app"))[0])
check("maj_maison préavis sans heure lisible : aucun texte",
      tgbot.notice_text(dict(MAISON, slot=None)) == (None, None) and tgbot.notice_text(dict(MAISON, at="x")) == (None, None)
      and tgbot.notice_text(dict(MAISON, at=True)) == (None, None))
check("préavis maj_images et redemarrage : inchangés mot pour mot",
      t_soir.endswith(f"Mise à jour prévue cette nuit à {H_SLOT}. Sans opposition avant {H_ECH}, elle sera planifiée.") and tgbot.notice_text(PREV)[0] == t_old)
PI.notices, PI.appels = [dict(MAISON, slot=None)], []
CALLS.clear()
tgbot.notify()
check("maj_maison préavis sans heure lisible : pas d'envoi, notice_sent non appelé", [m for m, p in CALLS if m == "sendMessage"] == [] and PI.appels == [])
PI.notices, PI.appels = [MAISON], []
CALLS.clear()
tgbot.notify()
env = [p for m, p in CALLS if m == "sendMessage"]
check("maj_maison préavis : envoyé une fois, notice_sent avec la clé de l'élément",
      len(env) == 1 and env[0]["text"] == t_mai and PI.appels == [("notice_sent", "maison:nas:app")])
PI.oppose = lambda tok: {"ok": True, "title": "x", "classe": "maj_maison"}
press("x:1a2b3c4d:0")
check("maj_maison opposition : « 7 jours », jamais « 24 h »",
      last("editMessageText")["text"] == "🚫 Opposition enregistrée : noté, le pilote n'y touche plus pendant 7 jours.")
PI.oppose = lambda tok: {"ok": True, "title": "x", "classe": "maj_images"}
press("x:1a2b3c4d:0")
check("maj_images opposition : texte inchangé", last("editMessageText")["text"] == "🚫 Opposition enregistrée : noté, le pilote n'y touche plus pendant 7 jours.")
del PI.oppose
MAIS = dict(PMAJ, id="mm1", title="Reconstruire mon-app 1.2.3 → 1.2.4", mandate={"id": "m", "classe": "maj_maison"})


def tmai(**kw):
    r = dict(PMAJ["result"], **kw.pop("result", {}))
    return tgbot.entry_text(dict(MAIS, result=r, **kw))


check("maj_maison compte rendu : titre sans version, « (pilote) »", tmai().split("\n")[0] == "▶️ <b>Reconstruire mon-app</b> <i>(pilote)</i>" and propre(tmai()))
check("maj_maison compte rendu : fait complet et partiel avec « reconstruction »",
      tmai(status="fait", result={"done": 2, "total": 2}).endswith("Fait — reconstruction faite (2/2 lancée(s)).")
      and "reconstruction partielle (1/2" in tmai(status="fait", result={"done": 1, "total": 2}))
check("maj_maison compte rendu : échec dont le détail a une commande et une adresse → phrase fixe seule",
      tmai(status="échec") == "❌ <b>Reconstruire mon-app</b> <i>(pilote)</i>\nÉchec après lancement (0/1 lancée(s)) — état à confirmer dans l'app."
      and propre(tmai(status="échec")) and "compose" not in tmai(status="échec"))
check("maj_maison compte rendu : non lancée, remise, partiel, à confirmer, interrompue",
      tmai(status="échec", result={"launched": False}).endswith("Échec — non lancée (échec avant lancement).")
      and "image remise" in tmai(status="échec", result={"undo": "fait", "done": 0}) and "mise à jour" not in tmai(status="échec", result={"undo": "fait", "done": 0})
      and "remise" not in tmai(status="échec", result={"undo": "fait", "done": 1, "total": 2}) and "partiel" in tmai(status="échec", result={"undo": "fait", "done": 1, "total": 2})
      and "À confirmer — une commande a pu partir" in tmai(status="à confirmer")
      and "interrompue après lancement, à confirmer" in tmai(status="reporté"))
check("maj_maison compte rendu : aucune phrase ne parle de mise à jour, aucune suite chiffre.chiffre",
      all("mise à jour" not in tmai(status=st, result={"done": 1, "total": 2}) and propre(tmai(status=st, result={"done": 1, "total": 2}))
          for st in ("fait", "échec", "à confirmer", "reporté", "périmé")))
check("maj_images compte rendu : mots « mise à jour » inchangés", "mise à jour faite" in tmaj(status="fait", result={"done": 2, "total": 2}))
_AM = tgbot.agenda_text([dict(MAIS, status="planifié"), dict(MAIS, id="mm2", status="fait")], NOW)
check("maj_maison /agenda : titre sans version", _AM.count("Reconstruire mon-app") == 2 and "1.2" not in _AM)
PI.etat = {"stopped": False, "staging": False, "classes": [
    {"id": "redemarrage", "label": "Redémarrage de conteneur", "effective": "préavis", "mandate_expires": None, "tripped_at": None},
    {"id": "maj_images", "label": "Mise à jour d'images", "effective": "préavis", "mandate_expires": None, "tripped_at": None,
     "tonight": {"title": "Mettre à jour immich sur 192.168.2.3", "slot": SLOT, "deposited": False}},
    {"id": "maj_maison", "label": "Reconstruction d'images maison", "effective": "ombre", "mandate_expires": None, "tripped_at": None,
     "tonight": {"title": "Reconstruire mon-app 1.2.3 sur 192.168.2.3", "slot": SLOT, "deposited": True}}]}
say("/pilote")
T = last("sendMessage")["text"]
check("/pilote : trois classes, une ligne chacune, titre de la nuit sans version ni adresse",
      T.count("•") == 3 and "• Reconstruction d&#x27;images maison : ombre · cette nuit : Reconstruire mon-app à " + H_SLOT + " (planifiée)" in T
      and "192.168" not in T and not re.search(r"\d+\.\d+", T))
check("aide : les images maison que le pilote ne reconstruit pas se valident dans l'app",
      "Les bases de données, les redémarrages de machine et les images maison que le pilote ne reconstruit pas se valident dans l'app." in tgbot.HELP
      and "/stop : arrêt d'urgence du pilote" in tgbot.HELP)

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
