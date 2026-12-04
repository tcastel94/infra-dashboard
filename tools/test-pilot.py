#!/usr/bin/env python3
"""Tests du pilote (infradash/pilot.py) : état, mandats signés et conditions de signature, sur des exemples écrits à la main.

@author : Jeff Pomponne

Aucune machine contactée, aucune commande exécutée. L'état du pilote, le journal d'audit, la phrase secrète de test et le fichier
d'arrêt d'urgence vivent dans un dossier temporaire, jamais dans data/ ni ~/.config.

Lancer :  python3 -I tools/test-pilot.py
Sortie :  une ligne par test, code retour 1 au premier échec.
"""
import json
import os
import re
import stat
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TMP = tempfile.mkdtemp(prefix="infradash-test-pilot-")
os.environ["INFRADASH_EXEC_FILE"] = os.path.join(TMP, "exec.json")
os.environ["INFRADASH_PILOT_STOP_FILE"] = os.path.join(TMP, "pilot.stop")
os.environ["INFRADASH_TELEGRAM_FILE"] = os.path.join(TMP, "telegram.json")
os.environ.pop("INFRADASH_STAGING", None)
from infradash import pilot, pilot_enquete, remedy, state, tgbot  # noqa: E402
from infradash.state import STATE  # noqa: E402

state.EVENTS_FILE = os.path.join(TMP, "events.jsonl")   # les événements des tests ne vont pas dans data/
STATE.events.clear()
pilot.FILE = os.path.join(TMP, "pilot.json")
pilot.JOURNAL = os.path.join(TMP, "pilot.jsonl")
remedy.AUDIT_FILE = os.path.join(TMP, "remedy-audit.jsonl")
SALT = "00" * 16


def ecrire_phrase(phrase):
    with open(remedy.CFG_FILE, "w") as f:
        json.dump({"enabled": True, "salt": SALT, "hash": remedy.hash_pin(phrase, bytes.fromhex(SALT))}, f)
    os.chmod(remedy.CFG_FILE, 0o600)


ecrire_phrase("phrase de test")
N = [0]


def check(name, cond):
    N[0] += 1
    print(("ok    " if cond else "ÉCHEC ") + name)
    if not cond:
        sys.exit(1)


def recharger():
    """Oublie la mémoire du module : la prochaine lecture repart du fichier."""
    with pilot._mx:
        pilot._P.update(loaded=False, classes={}, disagree={})
    pilot._STOP["mem"] = False   # un redémarrage perd l'arrêt tenu en mémoire (le fichier, lui, reste)


def poser(**champs):
    """Écrit l'état de la classe dans le fichier, comme si les jours étaient passés."""
    pilot.class_state("redemarrage")
    with pilot._mx:
        pilot._P["classes"]["redemarrage"].update(champs)
        pilot._save()


T = time.time()
J = 86400
# ------------------------------------------------------------------------------------------------ conditions de signature
st = {"mode": "ombre", "shadow_since": T - 14 * J, "mode_since": T - 14 * J, "tripped_at": None, "mandate": None}
check("première signature : 14 j d'ombre et 2 réussites", pilot.can_sign(st, "préavis", T, 2, 0)[0])
check("13 jours d'ombre : refusé", not pilot.can_sign(dict(st, shadow_since=T - 13 * J), "préavis", T, 2, 0)[0])
check("1 seule réussite manuelle : refusé", not pilot.can_sign(st, "préavis", T, 1, 0)[0])
check("un « pas d'accord » en cours : refusé", not pilot.can_sign(st, "préavis", T, 2, 1)[0])
check("ombre → autonome : interdit", not pilot.can_sign(st, "autonome", T, 9, 0)[0])
check("raison fournie en cas de refus", bool(pilot.can_sign(st, "autonome", T, 9, 0)[1]))
check("mode inconnu : refusé", not pilot.can_sign(st, "turbo", T, 9, 0)[0])
pre = dict(st, mode="préavis", mode_since=T - 7 * J)
check("préavis → autonome après 7 j", pilot.can_sign(pre, "autonome", T, 0, 0)[0])
check("préavis → autonome à 6 j : refusé", not pilot.can_sign(dict(pre, mode_since=T - 6 * J), "autonome", T, 0, 0)[0])
check("renouvellement sans réussite manuelle", pilot.can_sign(pre, "préavis", T, 0, 0)[0])
check("renouvellement refusé si disjonction < 30 j", not pilot.can_sign(dict(pre, tripped_at=T - 29 * J), "préavis", T, 0, 0)[0])
check("renouvellement accepté si disjonction >= 30 j", pilot.can_sign(dict(pre, tripped_at=T - 31 * J, mode_since=T - 40 * J), "préavis", T, 0, 0)[0])
trip = dict(st, tripped_at=T - 23 * 3600)
check("réarmement avant 24 h : refusé", not pilot.can_sign(trip, "préavis", T, 0, 0)[0])
check("réarmement après 24 h : préavis", pilot.can_sign(dict(trip, tripped_at=T - 25 * 3600), "préavis", T, 0, 0)[0])
check("réarmement directement en autonome : refusé", not pilot.can_sign(dict(trip, tripped_at=T - 25 * 3600), "autonome", T, 0, 0)[0])

# ------------------------------------------------------------------------------------------------ état : fichier absent ou corrompu
check("classe créée en ombre", pilot.class_state("redemarrage")["mode"] == "ombre")
check("shadow_since renseigné", pilot.class_state("redemarrage")["shadow_since"] > 0)
with open(pilot.FILE, "w") as f:
    f.write("{pas du json")
recharger()
check("vigilance 1 : pilot.json corrompu → ombre sans exception", pilot.class_state("redemarrage")["mode"] == "ombre")
check("vigilance 1 : mode effectif en ombre", pilot.effective_mode("redemarrage") == "ombre")
with open(pilot.FILE, "w") as f:
    f.write("[1, 2]")
recharger()
check("pilot.json de mauvaise forme → ombre", pilot.class_state("redemarrage")["mode"] == "ombre")
with open(pilot.FILE, "w") as f:
    f.write('{"classes": {"redemarrage": {"mode": "autonome", "shadow_since": NaN, "mode_since": Infinity}}}')
recharger()
check("NaN et Infinity refusés : dates remises à maintenant", pilot.class_state("redemarrage")["shadow_since"] > 1e9
      and pilot.class_state("redemarrage")["mode_since"] < 1e11)
os.remove(pilot.FILE)
recharger()
check("pilot.json absent → ombre", pilot.class_state("redemarrage")["mode"] == "ombre")

# ------------------------------------------------------------------------------------------------ signature
r = pilot.sign("inconnue", "préavis", "phrase de test")
check("classe inconnue : refusée", r["ok"] is False)
r = pilot.sign("redemarrage", "préavis", "mauvaise phrase")
check("mauvaise phrase : pin vrai", r["ok"] is False and r["pin"] is True)
r = pilot.sign("redemarrage", "préavis", "phrase de test")
check("ombre trop récente : refusé avec raisons", r["ok"] is False and r["pin"] is False and r["reasons"])
poser(shadow_since=T - 15 * J, mode_since=T - 15 * J)
check("sans réussite manuelle : refusé", pilot.sign("redemarrage", "préavis", "phrase de test")["ok"] is False)

# journal d'audit : lignes à compter
def ligne(**kw):
    rec = {"t": time.time() - J, "ok": True, "origin": None, "steps": [{"kind": "restart"}]}
    rec.update(kw)
    return json.dumps(rec)


check("vigilance 5 : audit absent → 0", pilot.manual_ok_count("redemarrage") == 0)
with open(remedy.AUDIT_FILE, "w") as f:
    f.write(ligne() + "\n{ligne illisible\n" + ligne(origin="depuis 192.168.2.9") + "\n")
check("vigilance 5 : ligne illisible entre deux valides → 2", pilot.manual_ok_count("redemarrage") == 2)
with open(remedy.AUDIT_FILE, "a") as f:
    f.write(ligne(origin="pilote, mandat x") + "\n")
check("origin « pilote… » non comptée", pilot.manual_ok_count("redemarrage") == 2)
with open(remedy.AUDIT_FILE, "a") as f:
    f.write(ligne(t=time.time() - 91 * J) + "\n")
check("ligne de plus de 90 jours non comptée", pilot.manual_ok_count("redemarrage") == 2)
with open(remedy.AUDIT_FILE, "a") as f:
    f.write(ligne(steps=[{"kind": "restart"}, {"kind": "pull"}]) + "\n" + ligne(steps=[{"kind": "pull"}]) + "\n")
check("un kind autre que restart : non comptée", pilot.manual_ok_count("redemarrage") == 2)
with open(remedy.AUDIT_FILE, "a") as f:
    f.write(ligne(ok=False) + "\n" + ligne(steps=[]) + "\n" + "[1]\n")
check("échec, sans étape ou forme étrangère : non comptées", pilot.manual_ok_count("redemarrage") == 2)

recharger()
poser(shadow_since=T - 15 * J, mode_since=T - 15 * J)
with pilot._mx:
    pilot._P["disagree"] = {"d1": time.time() - 3 * J, "d0": time.time() - 20 * J}
    pilot._save()
recharger()
r = pilot.sign("redemarrage", "préavis", "phrase de test")
check("« pas d'accord » de moins de 14 jours bloque", r["ok"] is False)
with pilot._mx:
    pilot._P["disagree"] = {"d0": time.time() - 20 * J}
    pilot._save()
recharger()
r = pilot.sign("redemarrage", "préavis", "phrase de test")
check("« pas d'accord » de plus de 14 jours ignoré : signature", r["ok"] is True)
m = r["mandate"]
check("durée du mandat : 90 jours", m["expires"] - m["signed"] == 90 * J)
check("mandat valide après signature", pilot.mandate_ok("redemarrage")[0])
check("mandat valide avec son identifiant", pilot.mandate_ok("redemarrage", m["id"])[0])
check("autre identifiant : refusé", not pilot.mandate_ok("redemarrage", "autre")[0])
check("fichier en mode 600", stat.S_IMODE(os.stat(pilot.FILE).st_mode) == 0o600)
check("aucun .tmp laissé", not os.path.exists(pilot.FILE + ".tmp"))
check("le mode est enregistré", pilot.class_state("redemarrage")["mode"] == "préavis")
check("instance de test : ombre", (os.environ.__setitem__("INFRADASH_STAGING", "1"), pilot.effective_mode("redemarrage"))[1] == "ombre")
os.environ.pop("INFRADASH_STAGING")
check("préavis sans bot Telegram actif : ombre", pilot.effective_mode("redemarrage") == "ombre")
with open(tgbot.CFG_FILE, "w") as f:
    json.dump({"enabled": True, "token": "x", "chat_id": 1}, f)
os.chmod(tgbot.CFG_FILE, 0o600)
check("préavis avec bot Telegram actif : préavis", pilot.effective_mode("redemarrage") == "préavis")
_cfg = tgbot.config
tgbot.config = lambda: (_ for _ in ()).throw(RuntimeError("panne"))
check("tgbot qui lève : ombre, sans exception", pilot.effective_mode("redemarrage") == "ombre")
tgbot.config = _cfg
os.remove(tgbot.CFG_FILE)
check("bot retiré : ombre", pilot.effective_mode("redemarrage") == "ombre")
check("mandat expiré : refusé", not pilot.mandate_ok("redemarrage", now=m["expires"] + 1)[0])

# autonome : ne dépend pas du bot
m_pre = dict(pilot.class_state("redemarrage")["mandate"])
cle = pilot.mandate_key()
m_auto = dict(m_pre, mode="autonome")
m_auto["mac"] = pilot.mandate_seal(m_auto, cle)
with pilot._mx:
    pilot._P["classes"]["redemarrage"].update(mode="autonome", mandate=m_auto)
check("autonome sans bot Telegram : autonome", pilot.effective_mode("redemarrage") == "autonome")
check("autonome : instance de test → ombre", (os.environ.__setitem__("INFRADASH_STAGING", "1"), pilot.effective_mode("redemarrage"))[1] == "ombre")
os.environ.pop("INFRADASH_STAGING")
with pilot._mx:
    pilot._P["classes"]["redemarrage"].update(mode="préavis", mandate=m_pre)

# mandat modifié à la main
with open(pilot.FILE) as f:
    d = json.load(f)
bon = json.dumps(d)
d["classes"]["redemarrage"]["mandate"]["mode"] = "autonome"
with open(pilot.FILE, "w") as f:
    json.dump(d, f)
recharger()
check("mandat modifié à la main : refusé", not pilot.mandate_ok("redemarrage")[0])
with open(pilot.FILE, "w") as f:
    f.write(bon)
recharger()
check("fichier rétabli : mandat valide", pilot.mandate_ok("redemarrage")[0])
# M2 : échéance non finie écrite à la main (Infinity) : refusée sans exception
d = json.loads(bon)
d["classes"]["redemarrage"]["mandate"]["expires"] = float("inf")
with open(pilot.FILE, "w") as f:
    json.dump(d, f)
recharger()
try:
    _m2 = pilot.mandate_ok("redemarrage")
except Exception as ex:  # noqa
    _m2 = ex
check("mandat avec échéance Infinity : refusé, sans exception", isinstance(_m2, tuple) and _m2[0] is False)
check("mandat avec échéance Infinity : mode effectif ombre", pilot.effective_mode("redemarrage") == "ombre")
with open(pilot.FILE, "w") as f:
    f.write(bon)
recharger()
ecrire_phrase("autre phrase")
check("phrase secrète changée : mandat invalide", not pilot.mandate_ok("redemarrage")[0])
ecrire_phrase("phrase de test")
os.remove(remedy.CFG_FILE)
check("sans exec.json : pas de clé, mandat invalide", pilot.mandate_key() is None and not pilot.mandate_ok("redemarrage")[0])
ecrire_phrase("phrase de test")

# échec d'écriture : ni signature ni révocation silencieuses
_save0 = pilot._save
pilot._save = lambda: False
r = pilot.revoke("redemarrage")
check("écriture impossible : revoke renvoie ok False", r["ok"] is False and bool(r["error"]))
check("écriture impossible : revoke garde l'ombre en mémoire (prudent)", pilot.class_state("redemarrage")["mode"] == "ombre")
pilot._save = _save0
recharger()
check("l'échec n'a rien écrit : l'ancien mandat revient du fichier", pilot.class_state("redemarrage")["mode"] == "préavis")
poser(mode="ombre", mandate=None, shadow_since=T - 20 * J, mode_since=T - 20 * J, tripped_at=None)
with open(remedy.AUDIT_FILE, "w") as f:
    f.write(ligne() + "\n" + ligne() + "\n")
pilot._save = lambda: False
r = pilot.sign("redemarrage", "préavis", "phrase de test")
pilot._save = _save0
check("écriture impossible : sign renvoie ok False", r["ok"] is False and bool(r["error"]))
check("écriture impossible : sign ne laisse aucun mandat en mémoire", pilot.class_state("redemarrage")["mandate"] is None
      and pilot.class_state("redemarrage")["mode"] == "ombre")
d_ro = os.path.join(TMP, "ro")
os.mkdir(d_ro)
FILE0 = pilot.FILE
pilot.FILE = os.path.join(d_ro, "sub", "pilot.json")
os.chmod(d_ro, 0o500)
ok_ro = pilot._save()
os.chmod(d_ro, 0o700)
pilot.FILE = FILE0
check("vraie écriture impossible : _save renvoie False sans .tmp" if os.geteuid() != 0 else "vraie écriture (root : ignorée)", os.geteuid() == 0 or (ok_ro is False))
r = pilot.sign("redemarrage", "préavis", "phrase de test")
check("signature rétablie après l'incident", r["ok"] is True)

# M6 : une disjonction qui tombe pendant la signature (après la lecture de l'état) n'est pas écrasée par le nouveau mandat
poser(mode="préavis", tripped_at=None, mode_since=T - 40 * J, shadow_since=T - 60 * J)
_moc = pilot.manual_ok_count


def _moc_puis_disjonction(classe, now=None):
    with pilot._mx:
        pilot._P["classes"][classe].update(mode="ombre", mandate=None, tripped_at=time.time())
    return 9


pilot.manual_ok_count = _moc_puis_disjonction
r = pilot.sign("redemarrage", "préavis", "phrase de test")
pilot.manual_ok_count = _moc
s6 = pilot.class_state("redemarrage")
check("signature pendant une disjonction : refusée, la disjonction tient", r["ok"] is False and s6["mode"] == "ombre" and s6["mandate"] is None)
poser(tripped_at=None, mode="préavis", mode_since=T - 40 * J)
r = pilot.sign("redemarrage", "préavis", "phrase de test")
check("signature rétablie après le test de concurrence", r["ok"] is True)

# retrait et arrêt d'urgence
avant = pilot.class_state("redemarrage")["shadow_since"]
r = pilot.revoke("redemarrage")
check("revoke : ok", r["ok"] is True)
check("revoke : retour en ombre", pilot.class_state("redemarrage")["mode"] == "ombre")
check("revoke : mandat retiré", not pilot.mandate_ok("redemarrage")[0])
check("revoke : shadow_since inchangé", pilot.class_state("redemarrage")["shadow_since"] == avant)
check("revoke : classe inconnue", pilot.revoke("inconnue")["ok"] is False)
check("arrêt d'urgence absent", pilot.stopped() is False)
open(pilot.STOP_FILE, "w").close()
check("arrêt d'urgence présent", pilot.stopped() is True)
os.remove(pilot.STOP_FILE)

# réarmement : tripped_at posé après le mode courant
poser(mode="ombre", tripped_at=time.time() - 3600, mode_since=time.time() - 10 * J, shadow_since=time.time() - 30 * J)
r = pilot.sign("redemarrage", "préavis", "phrase de test")
check("réarmement avant 24 h : sign refuse", r["ok"] is False)
poser(tripped_at=time.time() - 2 * J)
r = pilot.sign("redemarrage", "préavis", "phrase de test")
check("réarmement après 24 h : sign accepte", r["ok"] is True)
s = pilot.class_state("redemarrage")
check("réarmement : tripped_at conservé, mode_since remis à maintenant", s["tripped_at"] is not None and time.time() - s["mode_since"] < 60)

# ------------------------------------------------------------------------------------------------------- décision (tâche 2)
def elt(**kw):
    it = {"id": "restart:nas:forgejo", "kind": "restart", "host": "nas", "title": "Redémarrer le conteneur forgejo (unhealthy)",
          "auto": True, "remote_ok": True, "actions": ["restart:nas:forgejo"]}
    it.update(kw)
    return it


check("class_of : redémarrage NAS exécutable", pilot.class_of(elt()) == "redemarrage")
check("class_of : redémarrage homelab exécutable", pilot.class_of(elt(host="homelab")) == "redemarrage")
check("class_of : remote_ok faux (base de données vue par maint) écarté", pilot.class_of(elt(remote_ok=False)) is None)
_sans = elt()
del _sans["remote_ok"]
check("class_of : remote_ok absent écarté", pilot.class_of(_sans) is None)
check("class_of : remote_ok non booléen (1) écarté", pilot.class_of(elt(remote_ok=1)) is None)
check("class_of : titre contenant redis écarté", pilot.class_of(elt(title="Redémarrer le conteneur redis-cache (unhealthy)")) is None)
check("class_of : kind nas-compose écarté", pilot.class_of(elt(kind="nas-compose")) is None)
check("class_of : auto faux écarté", pilot.class_of(elt(auto=False)) is None)
check("class_of : machine clawhost écartée", pilot.class_of(elt(host="clawhost")) is None)
check("class_of : deux actions écartées", pilot.class_of(elt(actions=["restart:nas:a", "restart:nas:b"])) is None)
check("class_of : aucune action écartée", pilot.class_of(elt(actions=[])) is None)

# C1 : de vrais éléments, construits par maint (restart_actions → build_items) : une base reconnue à sa seule image, sous un nom neutre,
# n'est jamais du ressort du pilote (l'élément publié ne porte pas l'image, seulement remote_ok calculé avec elle).
from infradash import maint  # noqa: E402
_CTS = {"nas": [{"name": n, "state": "running", "health": "unhealthy", "image": img}
                for n, img in (("nextcloud-cache", "redis:7"), ("paperless-broker", "mariadb:11"), ("forgejo", "codeberg.org/forgejo/forgejo:9"))]}
_t = time.time()
_acts = maint.restart_actions(_CTS, {("nas", c["name"]): _t - maint.UNHEALTHY_MIN_S - 60 for c in _CTS["nas"]}, _t)
_vrais = {i["id"]: i for i in maint.build_items(_acts, {a["id"]: True for a in _acts})}
check("C1 : trois éléments réels construits par maint", set(_vrais) == {"restart:nas:nextcloud-cache", "restart:nas:paperless-broker", "restart:nas:forgejo"})
for _iid in ("restart:nas:nextcloud-cache", "restart:nas:paperless-broker"):
    check(f"C1 : {_iid} (base par l'image, nom neutre) hors de la classe", pilot.class_of(_vrais[_iid]) is None)
check("C1 : le conteneur ordinaire reste dans la classe", pilot.class_of(_vrais["restart:nas:forgejo"]) == "redemarrage")

# ------------------------------------------------------------------------------------------------ classe maj_images : appartenance (§ 5.2)
# Éléments construits par le vrai maint.build_items à partir d'actions écrites à la main ; remedy.all_actions remplacé par un témoin
# qui rend ces mêmes actions. remedy.parse ne fait que lire : aucune commande lancée, aucune machine contactée.
_ALL_ACTIONS = remedy.all_actions
ACTS = []
remedy.all_actions = lambda: list(ACTS)


def maj(aid, title=None, cmds=None, priority="moyenne", kind="nas-compose", host="nas", image=None, projet=None):
    """Action de mise à jour écrite à la main, au format du plan de correction (vulns.py)."""
    p = projet or aid.split(":")[-1]
    a = {"id": aid, "title": title or f"Mettre à jour {p}", "host": host, "priority": priority, "kind": kind, "rank": 1,
         "ssh": "ssh root@192.168.2.3",
         "commands": ["ssh root@192.168.2.3"] + (cmds if cmds is not None else
                                                 [f"cd /mnt/user/appdata/{p} && docker compose pull app && docker compose up -d app"])}
    if image is not None:
        a["image"] = image
    return a


def construire(*acts):
    """Éléments de maint pour ces actions (toutes exécutables), et le témoin de remedy.all_actions qui les rend."""
    ACTS[:] = list(acts)
    return {i["id"]: i for i in maint.build_items(list(acts), {a["id"]: True for a in acts})}


def un(*acts):
    got = list(construire(*acts).values())
    return got[0] if len(got) == 1 else None


simple = un(maj("nas:outil"))
check("maj : nas-compose simple, construit par maint", simple is not None and simple["kind"] == "nas-compose" and simple["remote_ok"] is True)
check("maj : nas-compose simple → maj_images", pilot.class_of(simple) == "maj_images")
check("maj : actions passées en argument → maj_images", pilot.class_of(simple, ACTS) == "maj_images")
_st = pilot.item_steps(simple)
check("item_steps : étapes cd, pull, up avec aid, kind, cwd, services",
      isinstance(_st, list) and [s["kind"] for s in _st] == ["cd", "pull", "up"]
      and all({"aid", "kind", "cwd", "services"} <= set(s) and s["aid"] == "nas:outil" and isinstance(s["services"], list) for s in _st)
      and _st[0]["services"] == [] and _st[1]["services"] == ["app"] and _st[2]["cwd"] == "/mnt/user/appdata/outil")
check("item_steps : actions absentes → None", pilot.item_steps(simple, []) is None)
check("item_steps : élément illisible → None, sans lever", pilot.item_steps(None) is None and pilot.item_steps({"actions": "x"}) is None)

_lots = construire(maj("nas:a1", priority="basse"), maj("nas:a2", priority="basse"))
lot_app = _lots.get("lot:nas:app:1")
check("maj : lot:nas:app:1 de 2 actions construit par maint", lot_app is not None and lot_app["kind"] == "lot" and len(lot_app["actions"]) == 2)
check("maj : lot:nas:app:1 → maj_images", pilot.class_of(lot_app) == "maj_images")
_lots_db = construire(maj("nas:pg1", title="Mettre à jour immich-db", priority="basse"),
                      maj("nas:pg2", title="Mettre à jour nextcloud-db", priority="basse"))
check("maj : lot:nas:db:1 construit par maint", "lot:nas:db:1" in _lots_db)
check("maj : lot:nas:db:1 → None", pilot.class_of(_lots_db["lot:nas:db:1"]) is None)
_cust = ["cd /mnt/user/appdata/{0} && docker compose build --pull app && docker compose up -d app"]
_lots_b = construire(maj("nas:b1", priority="basse", kind="nas-custom", cmds=[_cust[0].format("b1")]),
                     maj("nas:b2", priority="basse", kind="nas-custom", cmds=[_cust[0].format("b2")]))
check("maj : lot:nas:build:1 construit par maint", "lot:nas:build:1" in _lots_b)
# Projet 3a : un lot build n'est jamais maj_images ; il est désormais de la classe maj_maison (avant : None, aucune autre classe)
check("maj : lot:nas:build:1 → jamais maj_images (maj_maison depuis le projet 3a)", pilot.class_of(_lots_b["lot:nas:build:1"]) == "maj_maison")
construire(maj("nas:a1", priority="basse"), maj("nas:a2", priority="basse"))
check("maj : lot d'applications renommé lot:nas:db:1 → None (seul le préfixe lot:nas:app: est admis)",
      pilot.class_of(dict(lot_app, id="lot:nas:db:1")) is None)
check("maj : lot d'applications renommé lot:nas:build:1 → None", pilot.class_of(dict(lot_app, id="lot:nas:build:1")) is None)
check("maj : lot d'applications renommé lot:homelab:app:1 → None", pilot.class_of(dict(lot_app, id="lot:homelab:app:1")) is None)

construire(maj("nas:outil"))
check("maj : même élément sur homelab → None", pilot.class_of(dict(simple, host="homelab")) is None)
_hl = un(maj("homelab:outil", host="homelab",
              cmds=["cd /opt/homelab/outil && sudo docker compose pull app && sudo docker compose up -d app"]))
check("maj : mise à jour réelle du homelab → None", _hl is not None and pilot.class_of(_hl) is None)
ACTS[:] = [maj("nas:outil")]
_noauto = maint.build_items(ACTS, {})[0]
check("maj : auto faux (construit par maint) → None", _noauto["auto"] is False and pilot.class_of(_noauto) is None)
check("maj : auto non booléen (1) → None", pilot.class_of(dict(simple, auto=1)) is None)
_sans = dict(simple)
del _sans["remote_ok"]
check("maj : remote_ok absent → None", pilot.class_of(_sans) is None)
check("maj : remote_ok False → None", pilot.class_of(dict(simple, remote_ok=False)) is None)
check("maj : remote_ok 1 → None", pilot.class_of(dict(simple, remote_ok=1)) is None)
check("maj : genre inconnu → None", pilot.class_of(dict(simple, kind="nas-custom")) is None)
# Genre de chaque action du plan : un lot fabriqué à la main qui contient une action nas-custom (commandes pull/up seulement) est hors classe
construire(maj("nas:a1", priority="basse"), maj("nas:a2", priority="basse"))
check("maj : lot d'applications intact → maj_images (le contrôle suivant n'est pas vide)", pilot.class_of(lot_app) == "maj_images")
ACTS[1] = dict(ACTS[1], kind="nas-custom")
check("maj : lot contenant une action nas-custom aux seules commandes pull/up → None", pilot.class_of(lot_app) is None)
ACTS[1] = {k: v for k, v in ACTS[1].items() if k != "kind"}
check("maj : lot contenant une action sans genre → None", pilot.class_of(lot_app) is None)
construire(maj("nas:outil"))
ACTS[0] = dict(ACTS[0], kind="nas-custom")
check("maj : nas-compose dont l'action du plan est nas-custom → None", pilot.class_of(simple) is None)
construire(maj("nas:outil"))

# base de données : par le titre, les titres des membres, l'image, les commandes
_pg = un(maj("nas:stock", title="Mettre à jour stock", priority="haute", image="postgres:16"))
check("maj : priorité haute, image postgres:16 : remote_ok vrai chez maint", _pg is not None and _pg["remote_ok"] is True)
check("maj : priorité haute, image postgres:16 → None", pilot.class_of(_pg) is None)
_pg = un(maj("nas:stock", title="Mettre à jour stock-db", priority="haute"))
check("maj : priorité haute, titre en -db → None", _pg is not None and _pg["remote_ok"] is True and pilot.class_of(_pg) is None)
_cmd_db = un(maj("nas:outil", priority="haute",
                 cmds=["cd /mnt/user/appdata/outil && docker compose pull app postgres && docker compose up -d app postgres"]))
check("maj : base visible seulement dans une commande (remote_ok vrai) → None",
      _cmd_db is not None and _cmd_db["remote_ok"] is True and pilot.class_of(_cmd_db) is None)
_ctn = maj("nas:outil", priority="haute")
_ctn["containers"] = ["outil", "outil-redis"]
check("maj : conteneur de base parmi les conteneurs de l'action → None", pilot.class_of(un(_ctn)) is None)
construire(maj("nas:a1", priority="basse"), maj("nas:a2", priority="basse"))
_mix = dict(lot_app, titles=[lot_app["titles"][0], "Mettre à jour immich-db"])
check("maj : lot dont un seul membre a un titre en -db → None", pilot.class_of(_mix) is None)
ACTS[1] = dict(ACTS[1], title="Mettre à jour paperless-db")
check("maj : lot dont un membre du plan a un titre en -db → None", pilot.class_of(lot_app) is None)
check("maj : image de base sur l'élément lui-même → None", pilot.class_of(dict(simple, image="mariadb:11")) is None)

# commandes : seulement cd, pull, up ; services nommés ; parse lu sans exécuter
_D = "/mnt/user/appdata/outil"
_sed = f"cd {_D} && sed -i.bak -E 's#image: outil:1#image: outil:2#' docker-compose.yml && docker compose pull app && docker compose up -d app"
check("maj : la commande sed est bien admise par parse (le refus vient de la classe)", [s["kind"] for s in remedy.parse("nas", _sed)][1] == "sed")
_e = un(maj("nas:outil", priority="haute", cmds=[_sed]))
check("item_steps : une étape sed est rendue (services vide), c'est la classe qui la refuse",
      [s["kind"] for s in pilot.item_steps(_e) or []] == ["cd", "sed", "pull", "up"] and pilot.item_steps(_e)[1]["services"] == [])
for _nom, _c in (("sed", _sed),
                 ("build", f"cd {_D} && docker compose build --pull app && docker compose up -d app"),
                 ("tar", f"tar -czf /mnt/user/backups/outil.tar.gz -C /mnt/user/appdata outil && cd {_D} && docker compose pull app "
                         "&& docker compose up -d app"),
                 ("refusée par parse", f"cd {_D} && docker compose down"),
                 ("up -d sans service", f"cd {_D} && docker compose pull app && docker compose up -d"),
                 ("pull sans service", f"cd {_D} && docker compose pull && docker compose up -d app"),
                 ("stop", f"cd {_D} && docker compose stop app && docker compose up -d app"),
                 ("docker pull", f"docker pull outil:2 && cd {_D} && docker compose up -d app")):
    _e = un(maj("nas:outil", priority="haute", cmds=[_c]))
    check(f"maj : commande avec {_nom} → None", _e is not None and pilot.class_of(_e) is None)
_e = un(maj("nas:outil"))
ACTS[:] = []
check("maj : action absente de all_actions → None", pilot.class_of(_e) is None)
ACTS[:] = [maj("nas:outil"), maj("nas:outil", title="Doublon")]
check("maj : identifiant d'action en double dans le plan → None", pilot.class_of(_e) is None)
ACTS[:] = [maj("nas:outil", cmds=[])]
check("maj : action sans commande dans le plan → None", pilot.class_of(_e) is None)
ACTS[:] = [maj("nas:outil", host="homelab")]
check("maj : action du plan sur une autre machine que l'élément → None", pilot.class_of(_e) is None)
_ex = remedy.parse
remedy.parse = lambda host, cmd, today=None: 1 / 0
ACTS[:] = [maj("nas:outil")]
check("maj : parse qui lève autre chose que Refused → None, sans lever", pilot.class_of(_e) is None and pilot.item_steps(_e) is None)
remedy.parse = _ex
remedy.all_actions = lambda: 1 / 0
check("maj : all_actions qui lève → None, sans lever", pilot.class_of(_e) is None and pilot.item_steps(_e) is None)
remedy.all_actions = lambda: list(ACTS)
check("maj : actions de l'élément illisibles → None", pilot.class_of(dict(_e, actions="nas:outil")) is None
      and pilot.class_of(dict(_e, actions=[])) is None and pilot.class_of(dict(_e, actions=["nas:outil", "nas:outil"])) is None)
check("maj : élément non dict → None", pilot.class_of(["x"]) is None and pilot.class_of(None) is None)

# projet retiré, nombre de commandes
_ret = un(maj("nas:n8n", projet="n8n", priority="haute"))
check("maj : projet retiré (n8n) noté par maint", _ret is not None and any("retiré" in n for n in _ret["notes"]))
check("maj : projet retiré → None", pilot.class_of(_ret) is None)
_ret = un(maj("nas:outil", priority="haute", cmds=[f"cd {_D} && docker compose pull nexus-web && docker compose up -d nexus-web"]))
check("maj : service retiré (config.is_retired) → None", pilot.class_of(_ret) is None)
construire(maj("nas:outil"))
check("maj : note « projet retiré » seule → None", pilot.class_of(dict(simple, notes=["Contient un projet retiré (NEXUS ou n8n)"])) is None)


def _cmds(n):
    return [f"cd /mnt/user/appdata/p{i} && docker compose pull app && docker compose up -d app" for i in range(n)]


_cinq = un(maj("nas:cinq", priority="haute", cmds=_cmds(5)))
check("maj : 5 commandes → maj_images", pilot.class_of(_cinq) == "maj_images")
_six = un(maj("nas:six", priority="haute", cmds=_cmds(6)))
check("maj : 6 commandes → None", pilot.class_of(_six) is None)
check("item_steps : 6 commandes lues, 18 étapes (la limite est celle de la classe)", len(pilot.item_steps(_six) or []) == 18)

# identité : ensemble trié des identifiants d'actions
_l1 = construire(maj("nas:a1", priority="basse"), maj("nas:a2", priority="basse"))["lot:nas:app:1"]
k1 = pilot.item_key(_l1)
check("item_key : forme maj: + 16 hexadécimaux", re.fullmatch(r"maj:[0-9a-f]{16}", k1) is not None)
check("item_key : même clé pour deux lots de numéros différents et de mêmes actions", pilot.item_key(dict(_l1, id="lot:nas:app:2")) == k1)
check("item_key : ordre des actions indifférent", pilot.item_key(dict(_l1, actions=list(reversed(_l1["actions"])))) == k1)
_l3 = construire(maj("nas:a1", priority="basse"), maj("nas:a3", priority="basse"))["lot:nas:app:1"]
check("item_key : clé différente si une action change", pilot.item_key(_l3) not in ("", k1))
check("item_key : nas-compose simple → maj:", pilot.item_key(simple).startswith("maj:"))
check("item_key : illisible → chaîne vide", pilot.item_key(None) == "" and pilot.item_key(dict(_l1, actions=[])) == ""
      and pilot.item_key(dict(_l1, actions=["a", 3])) == "" and pilot.item_key({"kind": "restart"}) == "")

# redemarrage inchangé
_r = elt(id="restart:nas:x", actions=["restart:nas:x"], title="Redémarrer le conteneur x (unhealthy)")
ACTS[:] = []
check("redemarrage : restart:nas:x reste « redemarrage » (actions non lues)", pilot.class_of(_r) == "redemarrage"
      and pilot.class_of(_r, []) == "redemarrage")
check("redemarrage : clé = identifiant de l'élément", pilot.item_key(_r) == "restart:nas:x")

# ------------------------------------------------------------------------------------------------ classe maj_maison : appartenance (§ 5.2)
# Reconstruction pure d'une image maison du NAS : `cd`, `build --pull` et `up -d` de services nommés, rien d'autre. Mêmes éléments
# construits par maint.build_items, même témoin de remedy.all_actions que pour maj_images.
check("maj_maison : réglages de la classe",
      pilot.MAJ_CLASSES == ("maj_images", "maj_maison") and pilot.MAISON_STEP_KINDS == ("cd", "build", "up")
      and pilot.CLASSES["maj_maison"]["label"] == "Reconstruction d'images maison"
      and pilot.CLASSES["maj_maison"]["kinds"] == ("nas-custom", "lot") and pilot.CLASSES["maj_maison"]["hosts"] == ("nas",)
      and pilot.CLASSES["maj_maison"]["audit_kinds"] == ("cd", "build", "up")
      and pilot.CLASSES["maj_maison"]["preavis_s"] == 10800 and pilot.CLASSES["maj_maison"]["oppose_s"] == 604800)
check("maj_maison : réglages propres à chaque classe de mise à jour",
      [(pilot.CLASSES[c]["step_kinds"], pilot.CLASSES[c]["action_kind"], pilot.CLASSES[c]["lot_what"], pilot.CLASSES[c]["key_prefix"],
        pilot.CLASSES[c]["remote_ok"]) for c in pilot.MAJ_CLASSES]
      == [(("cd", "pull", "up"), "nas-compose", "app", "maj:", True), (("cd", "build", "up"), "nas-custom", "build", "maison:", False)])
check("maj_maison : réglages de maj_images inchangés",
      {k: pilot.CLASSES["maj_images"][k] for k in ("label", "kinds", "hosts", "audit_kinds", "preavis_s", "oppose_s")}
      == {"label": "Mise à jour d'images hors base de données", "kinds": ("nas-compose", "lot"), "hosts": ("nas",),
          "audit_kinds": ("cd", "pull", "up"), "preavis_s": 10800, "oppose_s": 604800})


def mai(aid, cmds=None, priority="moyenne", **kw):
    """Action de reconstruction d'image maison écrite à la main (forme de vulns._ct_commands)."""
    p = kw.pop("projet", None) or aid.split(":")[-1]
    return maj(aid, title=kw.pop("title", f"Reconstruire {p}"), priority=priority, kind="nas-custom", projet=p,
               cmds=cmds if cmds is not None else
               [f"cd /mnt/user/appdata/{p} && docker compose build --pull app && docker compose up -d app"], **kw)


def bu(build, up, d="/mnt/user/appdata/m1", d_up=None):
    return f"cd {d} && docker compose build --pull {build}".rstrip() + (f" && cd {d_up}" if d_up else "") \
        + f" && docker compose up -d {up}".rstrip()


msimple = un(mai("nas:m1"))
check("maj_maison : nas-custom simple, construit par maint (remote_ok faux en priorité moyenne)",
      msimple is not None and msimple["kind"] == "nas-custom" and msimple["id"] == "nas:m1" and msimple["remote_ok"] is False)
check("maj_maison : nas-custom simple → maj_maison", pilot.class_of(msimple) == "maj_maison")
check("maj_maison : actions passées en argument → maj_maison", pilot.class_of(msimple, ACTS) == "maj_maison")
check("maj_maison : étapes lues cd, build, up", [s["kind"] for s in pilot.item_steps(msimple) or []] == ["cd", "build", "up"])
check("maison_images : un couple (dossier, service) par service reconstruit, par commande",
      pilot.maison_images(pilot.item_steps(msimple)) == [[("/mnt/user/appdata/m1", "app")]])
check("maison_images : illisible → None, sans lever", pilot.maison_images(None) is None and pilot.maison_images([]) is None
      and pilot.maison_images([{"x": 1}]) is None and pilot.maison_images("cd") is None)
_mlots = construire(mai("nas:m1", priority="basse"), mai("nas:m2", priority="basse"))
mlot = _mlots.get("lot:nas:build:1")
check("maj_maison : lot:nas:build:1 de 2 actions construit par maint", mlot is not None and mlot["kind"] == "lot" and len(mlot["actions"]) == 2)
check("maj_maison : lot:nas:build:1 → maj_maison", pilot.class_of(mlot) == "maj_maison")
check("maison_images : lot de deux actions → deux commandes",
      pilot.maison_images(pilot.item_steps(mlot)) == [[("/mnt/user/appdata/m1", "app")], [("/mnt/user/appdata/m2", "app")]])
_m1b = un(mai("nas:m1", priority="basse"))
check("maj_maison : lot d'une seule action rendu sous l'identifiant de l'action, genre nas-custom → maj_maison",
      _m1b is not None and _m1b["id"] == "nas:m1" and _m1b["kind"] == "nas-custom" and pilot.class_of(_m1b) == "maj_maison")

# remote_ok non exigé ; auto exigé ; NAS seulement
construire(mai("nas:m1"))
_ms = dict(msimple)
del _ms["remote_ok"]
check("maj_maison : remote_ok absent → maj_maison", pilot.class_of(_ms) == "maj_maison")
check("maj_maison : remote_ok faux → maj_maison", pilot.class_of(dict(msimple, remote_ok=False)) == "maj_maison")
_mh = un(mai("nas:m1", priority="haute"))
check("maj_maison : priorité haute (remote_ok vrai) → maj_maison", _mh["remote_ok"] is True and pilot.class_of(_mh) == "maj_maison")
ACTS[:] = [mai("nas:m1")]
_mna = maint.build_items(ACTS, {})[0]
check("maj_maison : auto faux (construit par maint) → None", _mna["auto"] is False and pilot.class_of(_mna) is None)
check("maj_maison : auto non booléen (1) → None", pilot.class_of(dict(msimple, auto=1)) is None)
check("maj_maison : même élément sur homelab → None", pilot.class_of(dict(msimple, host="homelab")) is None)
_mhl = un(mai("homelab:m1", host="homelab",
              cmds=["cd /opt/homelab/m1 && sudo docker compose build --pull app && sudo docker compose up -d app"]))
check("maj_maison : reconstruction réelle du homelab → None", _mhl is not None and pilot.class_of(_mhl) is None)
construire(mai("nas:m1"))
check("maj_maison : identifiant d'élément différent de celui de l'action → None", pilot.class_of(dict(msimple, id="nas:autre")) is None)
check("maj_maison : identifiant en lot: pour un nas-custom → None", pilot.class_of(dict(msimple, id="lot:nas:build:1")) is None)
check("maj_maison : nas-custom à deux actions → None", pilot.class_of(dict(msimple, actions=["nas:m1", "nas:m2"])) is None)
ACTS[0] = dict(ACTS[0], kind="nas-compose")
check("maj_maison : nas-custom dont l'action du plan est nas-compose → None", pilot.class_of(msimple) is None)

# commandes : cd, build --pull, up -d de services nommés, rien d'autre
_M = "/mnt/user/appdata/m1"
for _nom, _c in (("sed", f"cd {_M} && sed -i.bak -E 's#FROM base:1#FROM base:2#' docker-compose.yml && docker compose build --pull app "
                         "&& docker compose up -d app"),
                 ("compose pull", f"cd {_M} && docker compose pull app && docker compose build --pull app && docker compose up -d app"),
                 ("docker pull", f"docker pull base:2 && cd {_M} && docker compose build --pull app && docker compose up -d app"),
                 ("rm -f", f"docker rm -f m1 && cd {_M} && docker compose build --pull app && docker compose up -d app"),
                 ("tar", f"tar -czf /mnt/user/backups/m1.tar.gz -C /mnt/user/appdata m1 && cd {_M} && docker compose build --pull app "
                         "&& docker compose up -d app"),
                 ("sans build (cd + up)", f"cd {_M} && docker compose up -d app"),
                 ("build --pull sans service", bu("", "app")),
                 ("up -d sans service", bu("app", "")),
                 ("build a puis up a b (service relancé sans être reconstruit)", bu("a", "a b")),
                 ("build a b puis up a (service reconstruit non relancé)", bu("a b", "a")),
                 ("build sans up", f"cd {_M} && docker compose build --pull app"),
                 ("up avant build", f"cd {_M} && docker compose up -d app && docker compose build --pull app"),
                 ("build dans un dossier, up dans un autre", bu("app", "app", d_up="/mnt/user/appdata/m2")),
                 ("deux build avant le up", f"cd {_M} && docker compose build --pull app && docker compose build --pull app "
                                            "&& docker compose up -d app"),
                 ("service en double", bu("app app", "app app")),
                 ("refusée par parse", f"cd {_M} && docker compose down")):
    _e = un(mai("nas:m1", cmds=[_c]))
    check(f"maj_maison : commande avec {_nom} → None", _e is not None and pilot.class_of(_e) is None)
check("maj_maison : la commande docker pull est bien admise par parse (le refus vient de la classe)",
      [s["kind"] for s in remedy.parse("nas", f"docker pull base:2 && cd {_M} && docker compose up -d app")][0] == "dpull")
_e = un(mai("nas:m1", cmds=[bu("a b", "b a")]))
check("maj_maison : build a b puis up b a (mêmes services, ordre indifférent) → maj_maison", pilot.class_of(_e) == "maj_maison")
check("maison_images : build a b → deux couples", sorted(pilot.maison_images(pilot.item_steps(_e))[0]) == [(_M, "a"), (_M, "b")])
_e = un(mai("nas:m1", cmds=[f"cd {_M} && docker compose build --pull a && docker compose up -d a && docker compose build --pull b "
                            "&& docker compose up -d b"]))
check("maj_maison : deux paires build/up dans une commande → maj_maison", pilot.class_of(_e) == "maj_maison")
_e = un(mai("nas:m1", cmds=[bu("app", "app", d_up=_M)]))
check("maj_maison : cd répété dans le même dossier entre build et up → maj_maison", pilot.class_of(_e) == "maj_maison")

# base de données, projet retiré, nombre de commandes
_e = un(mai("nas:m1", title="Reconstruire stock-db"))
check("maj_maison : titre en -db → None", _e is not None and pilot.class_of(_e) is None)
_e = un(mai("nas:m1", image="postgres:16"))
check("maj_maison : image postgres → None", _e is not None and pilot.class_of(_e) is None)
_e = un(mai("nas:m1", cmds=[bu("app postgres", "app postgres")]))
check("maj_maison : base visible seulement dans une commande → None", _e is not None and pilot.class_of(_e) is None)
_ctm = mai("nas:m1")
_ctm["containers"] = ["m1", "m1-redis"]
check("maj_maison : conteneur de base parmi les conteneurs de l'action → None", pilot.class_of(un(_ctm)) is None)
construire(mai("nas:m1"))
check("maj_maison : image de base sur l'élément lui-même → None", pilot.class_of(dict(msimple, image="mariadb:11")) is None)
_e = un(mai("nas:n8n"))
check("maj_maison : projet retiré (n8n) → None", _e is not None and any("retiré" in n for n in _e["notes"]) and pilot.class_of(_e) is None)
_e = un(mai("nas:m1", cmds=[bu("nexus-web", "nexus-web")]))
check("maj_maison : service retiré (config.is_retired) → None", _e is not None and pilot.class_of(_e) is None)
construire(mai("nas:m1"))
check("maj_maison : note « projet retiré » seule → None", pilot.class_of(dict(msimple, notes=["Contient un projet retiré (NEXUS ou n8n)"])) is None)


def _bcmds(n):
    return [bu("app", "app", d=f"/mnt/user/appdata/p{i}") for i in range(n)]


_e = un(mai("nas:cinq", cmds=_bcmds(5)))
check("maj_maison : 5 commandes → maj_maison", pilot.class_of(_e) == "maj_maison")
_e = un(mai("nas:six", cmds=_bcmds(6)))
check("maj_maison : 6 commandes → None", _e is not None and pilot.class_of(_e) is None)

# deux commandes d'un même élément ne reconstruisent pas la même image
_e = un(mai("nas:m1", cmds=[bu("app", "app"), bu("app", "app")]))
check("maj_maison : même (dossier, service) dans deux commandes d'une action → None", _e is not None and pilot.class_of(_e) is None)
_e = un(mai("nas:m1", cmds=[bu("app", "app"), bu("app", "app", d=_M + "/")]))
check("maj_maison : même dossier écrit avec une barre finale → None", _e is not None and pilot.class_of(_e) is None)
# F3 (relecture finale) : /mnt/cache/appdata et /mnt/user/appdata sont le même dossier sur le NAS (_dossier)
_MC = "/mnt/cache/appdata/m1"
_e = un(mai("nas:m1", cmds=[bu("app", "app"), bu("app", "app", d=_MC)]))
check("maj_maison : même service sous /mnt/user/appdata et /mnt/cache/appdata dans une action → None",
      _e is not None and pilot.class_of(_e) is None)
_ml = construire(mai("nas:m1", priority="basse"), mai("nas:m2", priority="basse", cmds=[bu("app", "app", d=_MC)])).get("lot:nas:build:1")
check("maj_maison : lot reconstruisant le même service sous les deux écritures du chemin → None",
      _ml is not None and len(_ml["actions"]) == 2 and pilot.class_of(_ml) is None)
check("maison_images : dossier /mnt/cache/appdata rendu sous /mnt/user/appdata",
      pilot.maison_images(pilot.item_steps(un(mai("nas:m1", cmds=[bu("app", "app", d=_MC)])))) == [[(_M, "app")]])
_ml = construire(mai("nas:m1", priority="basse"), mai("nas:m2", priority="basse", projet="m1")).get("lot:nas:build:1")
check("maj_maison : lot dont deux commandes reconstruisent le même (dossier, service) → None",
      _ml is not None and len(_ml["actions"]) == 2 and pilot.class_of(_ml) is None)
_ml = construire(mai("nas:m1", priority="basse"), mai("nas:m2", priority="basse", projet="m1",
                                                        cmds=[bu("worker", "worker")])).get("lot:nas:build:1")
check("maj_maison : lot, même dossier mais services différents → maj_maison", _ml is not None and pilot.class_of(_ml) == "maj_maison")

# genres des lots : un lot build n'est jamais maj_images, un lot app jamais maj_maison
construire(mai("nas:m1", priority="basse"), mai("nas:m2", priority="basse"))
check("maj_maison : lot build intact → maj_maison (le contrôle suivant n'est pas vide)", pilot.class_of(mlot) == "maj_maison")
ACTS[1] = dict(ACTS[1], kind="nas-compose")
check("maj_maison : lot build dont un membre du plan est nas-compose → None", pilot.class_of(mlot) is None)
ACTS[1] = {k: v for k, v in ACTS[1].items() if k != "kind"}
check("maj_maison : lot build dont un membre du plan n'a pas de genre → None", pilot.class_of(mlot) is None)
construire(mai("nas:m1", priority="basse"), mai("nas:m2", priority="basse"))
check("maj_maison : lot build renommé lot:nas:app:1 → None", pilot.class_of(dict(mlot, id="lot:nas:app:1")) is None)
check("maj_maison : lot build renommé lot:nas:db:1 → None", pilot.class_of(dict(mlot, id="lot:nas:db:1")) is None)
check("maj_maison : lot build renommé lot:homelab:build:1 → None", pilot.class_of(dict(mlot, id="lot:homelab:build:1")) is None)
check("maj_maison : lot build de numéro illisible → None", pilot.class_of(dict(mlot, id="lot:nas:build:0")) is None
      and pilot.class_of(dict(mlot, id="lot:nas:build:x")) is None)
_la = construire(maj("nas:a1", priority="basse", cmds=[bu("app", "app", d="/mnt/user/appdata/a1")]),
                 maj("nas:a2", priority="basse", cmds=[bu("app", "app", d="/mnt/user/appdata/a2")])).get("lot:nas:app:1")
check("maj_maison : lot app (actions nas-compose) dont les commandes reconstruisent → None pour les deux classes",
      _la is not None and pilot.class_of(_la) is None and pilot.class_of(dict(_la, id="lot:nas:build:1")) is None)
construire(maj("nas:a1", priority="basse"), maj("nas:a2", priority="basse"))
check("maj_maison : lot app intact reste maj_images", pilot.class_of(lot_app) == "maj_images")
ACTS[:] = [dict(a, kind="nas-custom") for a in ACTS]
check("maj_maison : lot app aux actions nas-custom (commandes pull/up) → None", pilot.class_of(lot_app) is None)

# identité : « maison: » + même empreinte que maj:
construire(mai("nas:m1", priority="basse"), mai("nas:m2", priority="basse"))
km = pilot.item_key(mlot)
check("item_key : lot build → maison: + 16 hexadécimaux", re.fullmatch(r"maison:[0-9a-f]{16}", km) is not None)
check("item_key : même clé pour deux lots build de numéros différents et de mêmes actions", pilot.item_key(dict(mlot, id="lot:nas:build:2")) == km)
check("item_key : nas-custom simple → maison:", re.fullmatch(r"maison:[0-9a-f]{16}", pilot.item_key(msimple)) is not None)
check("item_key : même empreinte que maj: pour les mêmes actions", km[len("maison:"):] == pilot.item_key(dict(mlot, id="lot:nas:app:1"))[len("maj:"):])
check("item_key : un lot app et un lot build n'ont jamais la même clé", pilot.item_key(dict(mlot, id="lot:nas:app:1")) != km
      and pilot.item_key(dict(lot_app, id="lot:nas:build:1")) != pilot.item_key(lot_app))
check("item_key : nas-compose et nas-custom de mêmes actions → clés différentes",
      pilot.item_key(dict(msimple, kind="nas-compose")) not in ("", pilot.item_key(msimple)))
check("item_key : lot sans identifiant → maj: (clé des entrées d'agenda inchangée)",
      pilot.item_key({"kind": "lot", "actions": ["nas:a1", "nas:a2"]}).startswith("maj:"))
check("item_key : nas-custom illisible → chaîne vide", pilot.item_key(dict(msimple, actions=[])) == "")

# maj_images inchangée (non-régression des cas déjà couverts plus haut, relus après l'ajout de la classe)
construire(maj("nas:outil"))
check("non-régression : nas-compose simple reste maj_images", pilot.class_of(simple) == "maj_images" and pilot.item_key(simple).startswith("maj:"))
_e = un(maj("nas:outil", priority="haute", cmds=[f"cd {_D} && docker compose build --pull app && docker compose up -d app"]))
check("non-régression : nas-compose qui reconstruit → None (ni maj_images ni maj_maison)", _e is not None and pilot.class_of(_e) is None)
ACTS[:] = []
T0 = 1_000_000.0


def evs(noms, debut, pas, host="nas"):
    return [{"t": debut + i * pas, "level": "warn", "host": host, "title": f"{n} : unhealthy", "detail": "", "kind": "container"}
            for i, n in enumerate(noms)]


check("mass_episode : 5 conteneurs en 4 min", pilot.mass_episode(evs("abcde", T0 - 600, 60), "nas", T0) is True)
check("mass_episode : 4 conteneurs seulement", pilot.mass_episode(evs("abcd", T0 - 600, 60), "nas", T0) is False)
check("mass_episode : 5 conteneurs espacés de plus de 5 min, tous dans la fenêtre", pilot.mass_episode(evs("abcde", T0 - 1700, 401), "nas", T0) is False)
check("mass_episode : écart d'exactement MASS_GAP_S, un seul épisode", pilot.mass_episode(evs("abcde", T0 - 1500, pilot.MASS_GAP_S), "nas", T0) is True)
check("mass_episode : écart de MASS_GAP_S + 1, deux épisodes", pilot.mass_episode(evs("abcde", T0 - 1500, pilot.MASS_GAP_S + 1), "nas", T0) is False)
sans_nom = evs("abcde", T0 - 600, 60)
for e in sans_nom:
    e["title"] = ""
check("mass_episode : noms illisibles comptés chacun à part", pilot.mass_episode(sans_nom, "nas", T0) is True)
mal = evs("abcd", T0 - 600, 60) + [{"t": None, "host": "nas", "kind": "container", "title": "z : x"}, {"host": "nas", "kind": "container", "title": "y"}, "zz"]
check("mass_episode : événement sans date ou mal formé, sans exception", pilot.mass_episode(mal, "nas", T0) is False)
check("mass_episode : 5 événements du même conteneur", pilot.mass_episode(evs(["a"] * 5, T0 - 600, 60), "nas", T0) is False)
check("mass_episode : épisode vieux de 31 min", pilot.mass_episode(evs("abcde", T0 - 1860 - 240, 60), "nas", T0) is False)
check("mass_episode : épisode sur l'autre machine", pilot.mass_episode(evs("abcde", T0 - 600, 60, host="homelab"), "nas", T0) is False)
autres = evs("abcde", T0 - 600, 60)
for e in autres:
    e["kind"] = "alert"
check("mass_episode : événements d'un autre genre ignorés", pilot.mass_episode(autres, "nas", T0) is False)
check("mass_episode : liste vide", pilot.mass_episode([], "nas", T0) is False)


# un test par forme de titre réellement émise avec kind « container » (homelab.py, nas.py)
FORMES = {"recréé": "Conteneur recréé : {}", "arrêté": "Conteneur arrêté : {}", "supprimé": "Conteneur supprimé : {}",
          "nouveau": "Nouveau conteneur : {}", "changement d'état": "{} : running → exited", "redémarré": "{} a redémarré"}
for forme, modele in FORMES.items():
    dist = [dict(e, title=modele.format(n)) for e, n in zip(evs("abcde", T0 - 600, 60), ["web-1", "db.x", "app_2", "n4", "z5"])]
    meme = [dict(e, title=modele.format("web-1")) for e in evs("abcde", T0 - 600, 60)]
    check(f"mass_episode : 5 conteneurs distincts, forme « {forme} »", pilot.mass_episode(dist, "nas", T0) is True)
    # « Nouveau conteneur : x » n'est pas gérée par l'extracteur de forecast : par prudence, un événement = un conteneur (vrai attendu)
    check(f"mass_episode : 5 événements du même conteneur, forme « {forme} »", pilot.mass_episode(meme, "nas", T0) is (forme == "nouveau"))


def ctx(**kw):
    c = {"now": T0, "classe": "redemarrage", "stopped": False, "mode": "autonome", "tripped": False, "retired": False, "active_entry": False, "host_fresh": True,
         "mass": False, "job_now": None, "acted": [], "name": "forgejo", "skip_until": 0, "tries_24h": 0, "parity": "aucun",
         "backup_age_h": 3.0, "unhealthy_now": True, "maj_recent": False}
    c.update(kw)
    return c


def verdict(item=None, **kw):
    return pilot.decide(item or elt(), ctx(**kw))


v, why = verdict()
check("decide : contexte de base, lancer", v == "lancer" and bool(why))
construire(maj("nas:outil"))
check("decide : un élément maj_images (classe reconnue) n'est jamais lancé, même avec un contexte complet",
      pilot.class_of(simple) == "maj_images" and verdict(simple, name="outil")[0] == "écarter")
ACTS[:] = []
check("decide : lancer aussi en ombre (la boucle tranche)", verdict(mode="ombre")[0] == "lancer")
check("decide : stopped, écarter", verdict(stopped=True)[0] == "écarter")
check("decide : tripped, écarter", verdict(tripped=True)[0] == "écarter")
check("decide : item non auto, écarter", verdict(elt(auto=False))[0] == "écarter")
check("decide : retired, écarter", verdict(retired=True)[0] == "écarter")
check("decide : créneau actif, écarter", verdict(active_entry=True)[0] == "écarter")
check("decide : skip_until futur, attendre", verdict(skip_until=T0 + 60)[0] == "attendre")
check("decide : skip_until échu, lancer", verdict(skip_until=T0 - 1)[0] == "lancer")
check("decide : tries_24h au maximum, écarter", verdict(tries_24h=pilot.MAX_TRIES)[0] == "écarter")
check("decide : tries_24h sous le maximum, lancer", verdict(tries_24h=pilot.MAX_TRIES - 1)[0] == "lancer")
check("decide : relevé périmé, attendre", verdict(host_fresh=False)[0] == "attendre")
check("decide : panne de masse, attendre", verdict(mass=True)[0] == "attendre")
check("decide : conteneur plus relevé unhealthy, attendre (I3)", verdict(unhealthy_now=False)[0] == "attendre")
check("decide : tâche planifiée en cours, attendre", verdict(job_now="Sauvegarde nocturne")[0] == "attendre")
v, why = verdict(acted=[{"t": T0 - 3600, "host": "nas", "name": "forgejo"}])
check("decide : déjà redémarré il y a moins de 24 h, écarter", v == "écarter" and "moins de 24 h" in why)
check("decide : même nom sur l'autre machine, lancer", verdict(acted=[{"t": T0 - 3600, "host": "homelab", "name": "forgejo"}])[0] == "lancer")
check("decide : même nom il y a plus de 24 h, lancer", verdict(acted=[{"t": T0 - 90000, "host": "nas", "name": "forgejo"}])[0] == "lancer")
deux = [{"t": T0 - 3600, "host": "nas", "name": "a"}, {"t": T0 - 7200, "host": "nas", "name": "b"}]
check("decide : budget 24 h atteint, écarter", verdict(acted=deux)[0] == "écarter")
check("decide : budget d'une autre machine ignoré",
      verdict(acted=[dict(e, host="homelab") for e in deux])[0] == "lancer")
check("decide : un seul lancement, sous le budget", verdict(acted=deux[:1])[0] == "lancer")
check("decide : NAS, parité en cours, attendre", verdict(parity="en_cours")[0] == "attendre")
check("decide : NAS, parité inconnue, attendre", verdict(parity="inconnu")[0] == "attendre")
check("decide : NAS, sauvegarde absente, attendre", verdict(backup_age_h=None)[0] == "attendre")
check("decide : NAS, sauvegarde trop vieille, attendre", verdict(backup_age_h=pilot.BACKUP_MAX_H + 0.1)[0] == "attendre")
check("decide : NAS, sauvegarde à la limite, lancer", verdict(backup_age_h=pilot.BACKUP_MAX_H)[0] == "lancer")
for _iid in ("restart:nas:nextcloud-cache", "restart:nas:paperless-broker"):
    _v = pilot.decide(_vrais[_iid], ctx(name=_iid.split(":")[2]))
    check(f"C1 : decide n'est jamais « lancer » pour {_iid}", _v[0] == "écarter")
check("C1 : decide lance le conteneur ordinaire réel", pilot.decide(_vrais["restart:nas:forgejo"], ctx())[0] == "lancer")
check("decide : remote_ok faux, écarter", verdict(elt(remote_ok=False))[0] == "écarter")
check("decide : homelab ignore parité et sauvegarde",
      verdict(elt(host="homelab"), parity="en_cours", backup_age_h=None)[0] == "lancer")

# ordre des refus (§ 5.5)
v, why = verdict(stopped=True, tripped=True, retired=True, mass=True, host_fresh=False, job_now="x", tries_24h=9, skip_until=T0 + 9)
check("ordre : stopped l'emporte sur tout", v == "écarter" and why == verdict(stopped=True)[1])
v, why = verdict(tripped=True, mass=True)
check("ordre : tripped l'emporte sur mass", v == "écarter" and why == verdict(tripped=True)[1])
v, why = verdict(acted=[{"t": T0 - 3600, "host": "nas", "name": "forgejo"}, {"t": T0 - 7200, "host": "nas", "name": "b"}])
check("ordre : anti-acharnement l'emporte sur le budget", v == "écarter" and "moins de 24 h" in why)
check("ordre : écarter (retired) l'emporte sur attendre (skip_until)", verdict(retired=True, skip_until=T0 + 60)[0] == "écarter")
check("ordre : attendre (skip_until) l'emporte sur écarter (tries)", verdict(skip_until=T0 + 60, tries_24h=9)[0] == "attendre")
check("ordre : mass l'emporte sur job_now", verdict(mass=True, job_now="x")[1] == verdict(mass=True)[1])

# entrées douteuses : jamais « lancer »
for cle in ("now", "stopped", "tripped", "retired", "active_entry", "host_fresh", "mass", "acted", "name", "skip_until", "tries_24h", "unhealthy_now"):
    c = ctx()
    del c[cle]
    v, why = pilot.decide(elt(), c)
    check(f"decide : clé {cle} absente, écarter sans exception", v == "écarter" and cle in why)
for cle, val in (("stopped", None), ("mass", 0), ("tripped", "non"), ("now", float("nan")), ("acted", None), ("name", ""), ("tries_24h", None),
                 ("skip_until", "0"), ("unhealthy_now", None), ("unhealthy_now", 1), ("unhealthy_now", "oui")):
    v, why = pilot.decide(elt(), ctx(**{cle: val}))
    check(f"decide : clé {cle} mal formée, écarter", v == "écarter" and "contexte incomplet" in why)
check("decide : ctx non dict, écarter", pilot.decide(elt(), None)[0] == "écarter")
check("decide : machine inconnue, écarter", pilot.decide(elt(host="clawhost"), ctx())[0] == "écarter")
check("decide : machine absente, écarter", pilot.decide({"auto": True}, ctx())[0] == "écarter")
c = ctx()
del c["parity"]
check("decide : NAS, parity absente, attendre", pilot.decide(elt(), c)[0] == "attendre")
check("decide : NAS, parity None, attendre", verdict(parity=None)[0] == "attendre")
check("decide : NAS, parity en pause, attendre", verdict(parity="en_pause")[0] == "attendre")
check("decide : NAS, parity inconnue (chaîne étrangère), attendre", verdict(parity="ok")[0] == "attendre")
check("decide : NAS, backup_age_h non numérique, attendre", verdict(backup_age_h="3")[0] == "attendre")
check("decide : acted sans t, anti-acharnement", verdict(acted=[{"host": "nas", "name": "autre"}])[0] == "écarter")
check("decide : acted sans host, anti-acharnement", verdict(acted=[{"t": T0 - 60, "name": "autre"}])[0] == "écarter")
check("decide : acted non dict, écarter", verdict(acted=["x"])[0] == "écarter")
check("decide : acted illisible compte pour le budget", verdict(acted=[{"t": T0 - 60, "host": "nas", "name": "a"}, {"name": "?"}])[0] == "écarter")
c = ctx()
del c["classe"]
check("decide : clé classe absente, écarter (redemarrage)", pilot.decide(elt(), c) == ("écarter", "contexte incomplet : classe"))
check("decide : élément redemarrage avec classe maj_images, écarter", verdict(classe="maj_images", hour=21)[0] == "écarter")
check("decide : classe inconnue, écarter", verdict(classe="turbo")[0] == "écarter")
check("decide : classe non hachable, écarter sans lever", verdict(classe=["redemarrage"])[0] == "écarter")

# ------------------------------------------------------------------------------------------------ décision de la classe maj_images (tâche 4)
from datetime import datetime, timedelta  # noqa: E402

MAJ_ACTS = [maj("nas:outil")]
ITM = un(*MAJ_ACTS)
check("maj decide : élément de départ dans la classe", pilot.class_of(ITM, MAJ_ACTS) == "maj_images")


def ctx_maj(**kw):
    c = {"now": T0, "classe": "maj_images", "mode": "autonome", "stopped": False, "tripped": False, "retired": False, "active_entry": False,
         "skip_until": 0, "host_fresh": True, "mass": False, "parity": "aucun", "backup_age_h": 3.0, "hour": 21, "slot": T0 + 5 * 3600,
         "held": False, "night_taken": False, "host_busy_night": False, "db_project": False, "targets_ok": True, "nights_failed": 0}
    c.update(kw)
    return c


def vmaj(item=None, **kw):
    return pilot.decide(item or ITM, ctx_maj(**kw))


v, why = vmaj()
check("maj decide : contexte complet, lancer", v == "lancer" and bool(why))
check("maj decide : 19 h, attendre", vmaj(hour=19)[0] == "attendre")
check("maj decide : 20 h, lancer", vmaj(hour=20)[0] == "lancer")
check("maj decide : 22 h, lancer", vmaj(hour=22)[0] == "lancer")
check("maj decide : 23 h, attendre", vmaj(hour=23)[0] == "attendre")
check("maj decide : 3 h du matin, attendre", vmaj(hour=3)[0] == "attendre")
v, why = vmaj(held=True)
check("maj decide : élément retenu, écarter (à traiter à la main)", v == "écarter" and "main" in why)
check("maj decide : pas de créneau cette nuit, attendre", vmaj(slot=None)[0] == "attendre")
check("maj decide : créneau déjà passé, attendre", vmaj(slot=T0 - 60)[0] == "attendre")
check("maj decide : nuit déjà prise, attendre", vmaj(night_taken=True)[0] == "attendre")
check("maj decide : NAS déjà occupé cette nuit, attendre", vmaj(host_busy_night=True)[0] == "attendre")
v, why = vmaj(backup_age_h=27.0)
check("maj decide : sauvegarde de 27 h, attendre", v == "attendre" and "sauvegarde" in why)
check("maj decide : sauvegarde à 26 h, lancer", vmaj(backup_age_h=26.0)[0] == "lancer")
check("maj decide : sauvegarde absente (None), attendre", vmaj(backup_age_h=None)[0] == "attendre")
check("maj decide : sauvegarde non numérique, écarter (contexte incomplet)", vmaj(backup_age_h="3") == ("écarter", "contexte incomplet : backup_age_h"))
check("maj decide : sauvegarde booléenne, écarter", vmaj(backup_age_h=True)[0] == "écarter")
for _p in ("en_cours", "en_pause", "inconnu"):
    check(f"maj decide : parité {_p}, attendre", vmaj(parity=_p)[0] == "attendre")
check("maj decide : parité None, écarter", vmaj(parity=None)[0] == "écarter")
check("maj decide : panne de masse, attendre", vmaj(mass=True)[0] == "attendre")
check("maj decide : conteneurs concernés pas sains ou introuvables, attendre", vmaj(targets_ok=False)[0] == "attendre")
v, why = vmaj(db_project=True)
check("maj decide : projet avec base de données, écarter", v == "écarter" and "base de données" in why)
check("maj decide : projet introuvable (db_project None), écarter", vmaj(db_project=None)[0] == "écarter")
check("maj decide : db_project 0 (pas exactement False), écarter", vmaj(db_project=0)[0] == "écarter")
v, why = vmaj(nights_failed=pilot.MAJ_MAX_NIGHTS)
check("maj decide : 3 nuits sans lancement, écarter (à traiter à la main)", v == "écarter" and "main" in why)
check("maj decide : 2 nuits sans lancement, lancer", vmaj(nights_failed=pilot.MAJ_MAX_NIGHTS - 1)[0] == "lancer")
# tronc commun
check("maj decide : arrêt d'urgence, écarter", vmaj(stopped=True)[0] == "écarter")
check("maj decide : disjoncteur de la classe, écarter", vmaj(tripped=True)[0] == "écarter")
check("maj decide : élément non auto, écarter", vmaj(dict(ITM, auto=False))[0] == "écarter")
check("maj decide : projet retiré, écarter", vmaj(retired=True)[0] == "écarter")
check("maj decide : créneau déjà actif, écarter", vmaj(active_entry=True)[0] == "écarter")
check("maj decide : opposition en cours, attendre", vmaj(skip_until=T0 + 60)[0] == "attendre")
check("maj decide : relevé du NAS trop ancien, attendre", vmaj(host_fresh=False)[0] == "attendre")
# forme de l'élément : ce que decide peut voir sans le plan
check("maj decide : même élément sur le homelab, écarter", vmaj(dict(ITM, host="homelab"))[0] == "écarter")
check("maj decide : titre avec postgres, écarter", vmaj(dict(ITM, title="Mettre à jour postgres", titles=["Mettre à jour postgres"]))[0] == "écarter")
check("maj decide : remote_ok faux, écarter", vmaj(dict(ITM, remote_ok=False))[0] == "écarter")
check("maj decide : lot:nas:db:1, écarter", vmaj(dict(ITM, kind="lot", id="lot:nas:db:1"))[0] == "écarter")
check("maj decide : élément de redémarrage avec classe maj_images, écarter", vmaj(elt())[0] == "écarter")
check("maj decide : élément maj_images avec classe redemarrage, écarter",
      pilot.decide(ITM, ctx_maj(classe="redemarrage", name="outil", acted=[], tries_24h=0, unhealthy_now=True))[0] == "écarter")
check("maj decide : élément non dict, écarter", pilot.decide(None, ctx_maj())[0] == "écarter")
check("maj decide : note « projet retiré » sur l'élément, écarter", vmaj(dict(ITM, notes=["projet retiré"]))[0] == "écarter")
# ordre des règles
v, why = vmaj(backup_age_h=27.0, hour=19)
check("maj ordre : plage fermée l'emporte sur la sauvegarde trop vieille", v == "attendre" and why == vmaj(hour=19)[1])
check("maj ordre : base de données l'emporte sur la plage", vmaj(db_project=True, hour=19) == vmaj(db_project=True))
check("maj ordre : retenue l'emporte sur pas de créneau", vmaj(held=True, slot=None) == vmaj(held=True))
check("maj ordre : 3 nuits l'emportent sur pas de créneau", vmaj(nights_failed=3, slot=None) == vmaj(nights_failed=3))
check("maj ordre : retenue l'emporte sur 3 nuits", vmaj(held=True, nights_failed=3) == vmaj(held=True))
check("maj ordre : pas de créneau l'emporte sur nuit prise", vmaj(slot=None, night_taken=True) == vmaj(slot=None))
check("maj ordre : nuit prise l'emporte sur NAS occupé", vmaj(night_taken=True, host_busy_night=True) == vmaj(night_taken=True))
check("maj ordre : NAS occupé l'emporte sur la sauvegarde", vmaj(host_busy_night=True, backup_age_h=None) == vmaj(host_busy_night=True))
check("maj ordre : sauvegarde l'emporte sur la parité", vmaj(backup_age_h=None, parity="en_cours") == vmaj(backup_age_h=None))
check("maj ordre : parité l'emporte sur la masse", vmaj(parity="en_cours", mass=True) == vmaj(parity="en_cours"))
check("maj ordre : masse l'emporte sur les conteneurs", vmaj(mass=True, targets_ok=False) == vmaj(mass=True))
check("maj ordre : arrêt d'urgence l'emporte sur tout", vmaj(stopped=True, db_project=None, hour=3, held=True) == vmaj(stopped=True))
check("maj ordre : relevé ancien (tronc) l'emporte sur la base", vmaj(host_fresh=False, db_project=True) == vmaj(host_fresh=False))
# entrées douteuses : jamais « lancer »
for cle in ctx_maj():
    if cle == "mode":
        continue
    c = ctx_maj()
    del c[cle]
    v, why = pilot.decide(ITM, c)
    check(f"maj decide : clé {cle} absente, écarter sans exception", v == "écarter" and cle in why)
for cle, val in (("hour", True), ("hour", "20"), ("hour", 24), ("hour", -1), ("hour", 20.5), ("hour", None), ("slot", "x"), ("slot", float("nan")),
                 ("slot", True), ("held", None), ("held", 1), ("night_taken", "non"), ("host_busy_night", 0), ("targets_ok", 1),
                 ("db_project", "non"), ("nights_failed", -1), ("nights_failed", True), ("nights_failed", 1.5), ("nights_failed", None),
                 ("parity", 3), ("backup_age_h", float("inf")), ("stopped", None), ("now", float("nan")), ("skip_until", "0")):
    v, why = pilot.decide(ITM, ctx_maj(**{cle: val}))
    check(f"maj decide : {cle} = {val!r}, écarter", v == "écarter" and "contexte incomplet" in why)
check("maj decide : ctx non dict, écarter", pilot.decide(ITM, "x")[0] == "écarter")

# night_slot : créneau de la nuit qui vient seulement
TZ = maint.TZ


def ts(*a):
    return datetime(*a, tzinfo=TZ).timestamp()


SOIR = datetime(2026, 12, 3, 21, 0, tzinfo=TZ)


def avec_creneaux(slots, confidence="normale"):
    return dict(ITM, slots=slots, confidence=confidence)


_c = {"start": ts(2026, 12, 4, 3, 10), "end": ts(2026, 12, 4, 3, 25), "score": 0.1, "label": "x", "reasons": []}
check("night_slot : 03 h 10 cette nuit → son heure", pilot.night_slot(avec_creneaux([_c]), SOIR) == _c["start"])
check("night_slot : 00 h 00 cette nuit → son heure", pilot.night_slot(avec_creneaux([dict(_c, start=ts(2026, 12, 4, 0, 0))]), SOIR)
      == ts(2026, 12, 4, 0, 0))
check("night_slot : 06 h 00 (hors NIGHT) → None", pilot.night_slot(avec_creneaux([dict(_c, start=ts(2026, 12, 4, 6, 0))]), SOIR) is None)
check("night_slot : 23 h 30 ce soir → None", pilot.night_slot(avec_creneaux([dict(_c, start=ts(2026, 12, 3, 23, 30))]), SOIR) is None)
check("night_slot : 03 h 10 dans deux nuits → None", pilot.night_slot(avec_creneaux([dict(_c, start=ts(2026, 12, 5, 3, 10))]), SOIR) is None)
check("night_slot : créneau passé → None", pilot.night_slot(avec_creneaux([dict(_c, start=ts(2026, 12, 3, 3, 10))]), SOIR) is None)
check("night_slot : seul slots[0] compte (le 2e de cette nuit ignoré)",
      pilot.night_slot(avec_creneaux([dict(_c, start=ts(2026, 12, 5, 3, 10)), _c]), SOIR) is None)
_sans = dict(ITM, confidence="normale")
check("night_slot : slots absent → None", pilot.night_slot(_sans, SOIR) is None)
check("night_slot : slots vide → None", pilot.night_slot(avec_creneaux([]), SOIR) is None)
for _mal in ("x", ["x"], [{}], [{"start": "x"}], [{"start": True}], [{"start": float("nan")}], [None], {"start": 1}):
    check(f"night_slot : slots mal formé {_mal!r} → None", pilot.night_slot(avec_creneaux(_mal), SOIR) is None)
check("night_slot : confiance faible → None", pilot.night_slot(avec_creneaux([_c], "faible"), SOIR) is None)
_sans = avec_creneaux([_c])
del _sans["confidence"]
check("night_slot : confiance absente → None", pilot.night_slot(_sans, SOIR) is None)
check("night_slot : date sans fuseau → None", pilot.night_slot(avec_creneaux([_c]), datetime(2026, 12, 3, 21, 0)) is None)
check("night_slot : élément non dict, date non datetime → None", pilot.night_slot(None, SOIR) is None
      and pilot.night_slot(avec_creneaux([_c]), "ce soir") is None)
try:   # nuit du passage à l'heure d'été (28 mars 2027, 2 h → 3 h) et à l'heure d'hiver (31 octobre 2027, 3 h → 2 h)
    _ete = pilot.night_slot(avec_creneaux([dict(_c, start=ts(2027, 3, 28, 3, 10))]), datetime(2027, 3, 27, 21, 0, tzinfo=TZ))
    _hiver = pilot.night_slot(avec_creneaux([dict(_c, start=ts(2027, 10, 31, 2, 30))]), datetime(2027, 10, 30, 21, 0, tzinfo=TZ))
    _ok = True
except Exception:  # noqa
    _ok = False
check("night_slot : nuits du changement d'heure, sans exception, créneau gardé", _ok and _ete == ts(2027, 3, 28, 3, 10)
      and _hiver == ts(2027, 10, 31, 2, 30))
check("night_slot : 7 h 59 le lendemain (hors NIGHT) → None",
      pilot.night_slot(avec_creneaux([dict(_c, start=ts(2026, 12, 4, 7, 59))]), SOIR) is None)

# maj_targets et db_project : relevés du NAS écrits à la main
STEPS = pilot.item_steps(ITM, MAJ_ACTS)


def ct(nom, projet, service, image="ghcr.io/x/app:1", workdir=None, **kw):
    c = {"name": nom, "image": image, "state": "running", "health": "", "project": projet, "service": service}
    if workdir is not None:
        c["workdir"] = workdir
    c.update(kw)
    return c


R_OK = [ct("outil-app-1", "outil", "app", workdir="/mnt/user/appdata/outil"),
        ct("autre-app-1", "autre", "app", workdir="/mnt/user/appdata/autre"),
        ct("autre-db-1", "autre", "db", image="postgres:16", workdir="/mnt/user/appdata/autre")]
check("maj_targets : service retrouvé par le dossier du projet", [c["name"] for c in pilot.maj_targets(STEPS, R_OK) or []] == ["outil-app-1"])
check("db_project : projet sans base (la base d'un autre projet ne compte pas)", pilot.db_project(STEPS, R_OK) is False)
_r = R_OK + [ct("outil-postgres", "outil", "pg", image="postgres:16", workdir="/mnt/user/appdata/outil")]
check("db_project : projet avec postgres → True", pilot.db_project(STEPS, _r) is True)
_r = R_OK + [ct("outil-cache", "outil", "cache", image="docker.io/library/valkey:8", workdir="/mnt/user/appdata/outil")]
check("db_project : projet avec valkey (image) → True", pilot.db_project(STEPS, _r) is True)
_r = R_OK + [ct("outil-db", "outil", "base", image="ghcr.io/x/y:1", workdir="/mnt/user/appdata/outil")]
check("db_project : conteneur nommé « outil-db » → True", pilot.db_project(STEPS, _r) is True)
_r = [ct("outil-app-1", "outil", "app", workdir="/mnt/cache/appdata/outil")] + R_OK[1:]
check("maj_targets : /mnt/cache/appdata et /mnt/user/appdata désignent le même dossier",
      [c["name"] for c in pilot.maj_targets(STEPS, _r) or []] == ["outil-app-1"])
_r = R_OK[1:]
check("maj_targets : service introuvable → None", pilot.maj_targets(STEPS, _r) is None)
check("db_project : service introuvable → None", pilot.db_project(STEPS, _r) is None)
check("maj_targets : relevé non-liste → None", pilot.maj_targets(STEPS, {"outil-app-1": R_OK[0]}) is None
      and pilot.maj_targets(STEPS, None) is None)
check("db_project : relevé non-liste → None", pilot.db_project(STEPS, "x") is None)
check("maj_targets : étapes illisibles → None", pilot.maj_targets(None, R_OK) is None and pilot.maj_targets([{"kind": "up"}], R_OK) is None
      and pilot.db_project(None, R_OK) is None and pilot.maj_targets([], R_OK) is None)
check("maj_targets : entrée du relevé non dict → None", pilot.maj_targets(STEPS, R_OK + ["x"]) is None)
_r = [ct("outil-app-1", "outil", "app"), ct("autre-x", "autre", "x")]
check("maj_targets : sans dossier dans le relevé, nom de service unique → retrouvé",
      [c["name"] for c in pilot.maj_targets(STEPS, _r) or []] == ["outil-app-1"])
_r = [ct("outil-app-1", "outil", "app"), ct("autre-app-1", "autre", "app")]
check("maj_targets : sans dossier, nom de service en double → None", pilot.maj_targets(STEPS, _r) is None and pilot.db_project(STEPS, _r) is None)
_r = [ct("autre-app-1", "autre", "app", workdir="/mnt/user/appdata/autre")]
check("maj_targets : seul conteneur du service, mais dans un autre dossier → None", pilot.maj_targets(STEPS, _r) is None)
_r = [ct("outil-app-1", "outil", "app", workdir="/mnt/user/appdata/outil"), ct("outil-app-2", "outil", "app", workdir="/mnt/user/appdata/outil")]
check("maj_targets : deux conteneurs pour un service (réplicas) → None", pilot.maj_targets(STEPS, _r) is None)
_r = [ct("outil-app-1", "", "app", workdir="/mnt/user/appdata/outil")]
check("maj_targets : conteneur sans projet compose → None", pilot.maj_targets(STEPS, _r) is None)
_r = [ct("outil-app-1", "outil", "app"), ct("outil-web-1", "autre", "web", workdir="/mnt/user/appdata/outil")]
check("maj_targets : le relevé rattache le dossier à un autre projet → None", pilot.maj_targets(STEPS, _r) is None)
_r = R_OK + [ct("outil-x", "outil", "x", image=None, workdir="/mnt/user/appdata/outil")]
check("db_project : image illisible dans le projet → None", pilot.db_project(STEPS, _r) is None)
_lot_acts = [maj("nas:a1", priority="basse"), maj("nas:a2", priority="basse")]
_lot = construire(*_lot_acts)["lot:nas:app:1"]
_ls = pilot.item_steps(_lot, _lot_acts)
_r = [ct("a1-app-1", "a1", "app", workdir="/mnt/user/appdata/a1"), ct("a2-app-1", "a2", "app", workdir="/mnt/user/appdata/a2")]
check("maj_targets : lot de deux projets, deux conteneurs", sorted(c["name"] for c in pilot.maj_targets(_ls, _r) or []) == ["a1-app-1", "a2-app-1"])
check("db_project : lot sans base → False", pilot.db_project(_ls, _r) is False)
check("db_project : lot dont un projet a une base → True",
      pilot.db_project(_ls, _r + [ct("a2-mariadb", "a2", "base", image="mariadb:11", workdir="/mnt/user/appdata/a2")]) is True)
check("db_project : lot dont un service est introuvable → None", pilot.db_project(_ls, _r[:1]) is None)
ACTS[:] = []

# ------------------------------------------------------------------------------------------------ décision de la classe maj_maison (projet 3a, § 5.5)
# Mêmes règles, même ordre et mêmes textes que maj_images, puis deux règles propres : espace Docker du NAS et durée au pire.
G = 2 ** 30
check("maj_maison decide : constantes", pilot.MAISON_DOCKER_MIN == 10 * G and pilot.MAISON_DOCKER_AGE_S == 900
      and pilot.MAISON_WORST_CMD_S == 3000)
MAI_ACTS = [mai("nas:m1")]
ITM_M = un(*MAI_ACTS)
check("maj_maison decide : élément de départ dans la classe", pilot.class_of(ITM_M, MAI_ACTS) == "maj_maison")
ACTS[:] = []   # decide ne lit pas le plan : plan vide pour la suite
DOCKER_TXT = "espace Docker du NAS insuffisant ou non relevé"
FIN_TXT = "le créneau ne finirait pas avant 8 h au pire"


def ctx_mai(**kw):
    c = ctx_maj(classe="maj_maison", docker_free=20 * G, docker_age_s=60, worst_end_ok=True)
    c.update(kw)
    return c


def vmai(item=None, **kw):
    return pilot.decide(item or ITM_M, ctx_mai(**kw))


v, why = vmai()
check("maj_maison decide : contexte complet, lancer", v == "lancer" and why == vmaj()[1])
# espace Docker : seuil exact, âge du relevé exact
check("maj_maison decide : 10 Gio pile, lancer", vmai(docker_free=10 * G)[0] == "lancer")
check("maj_maison decide : 10 Gio moins un octet, attendre", vmai(docker_free=10 * G - 1) == ("attendre", DOCKER_TXT))
check("maj_maison decide : disque plein (0), attendre", vmai(docker_free=0) == ("attendre", DOCKER_TXT))
check("maj_maison decide : relevé de 900 s, lancer", vmai(docker_age_s=900)[0] == "lancer")
check("maj_maison decide : relevé de 900.0 s, lancer", vmai(docker_age_s=900.0)[0] == "lancer")
check("maj_maison decide : relevé de 0 s, lancer", vmai(docker_age_s=0)[0] == "lancer")
check("maj_maison decide : relevé de 901 s, attendre", vmai(docker_age_s=901) == ("attendre", DOCKER_TXT))
check("maj_maison decide : relevé de 900.5 s, attendre", vmai(docker_age_s=900.5) == ("attendre", DOCKER_TXT))
check("maj_maison decide : relevé de 16 min, attendre", vmai(docker_age_s=960) == ("attendre", DOCKER_TXT))
v, why = vmai(worst_end_ok=False)
check("maj_maison decide : fin au pire après 8 h, attendre", (v, why) == ("attendre", FIN_TXT))
# valeurs douteuses des clés nouvelles : jamais « lancer »
for _cle, _val in (("docker_free", None), ("docker_free", True), ("docker_free", False), ("docker_free", float("nan")),
                   ("docker_free", float("inf")), ("docker_free", float("-inf")), ("docker_free", -1), ("docker_free", 20.0 * G),
                   ("docker_free", "21474836480"), ("docker_free", [20 * G]),
                   ("docker_age_s", None), ("docker_age_s", True), ("docker_age_s", False), ("docker_age_s", float("nan")),
                   ("docker_age_s", float("inf")), ("docker_age_s", float("-inf")), ("docker_age_s", -1), ("docker_age_s", -0.5),
                   ("docker_age_s", "60")):
    check(f"maj_maison decide : {_cle} = {_val!r}, attendre", vmai(**{_cle: _val}) == ("attendre", DOCKER_TXT))
for _val in (None, 1, 0, "oui", float("nan"), float("inf")):
    _v = vmai(worst_end_ok=_val)
    check(f"maj_maison decide : worst_end_ok = {_val!r}, écarter (contexte incomplet)", _v == ("écarter", "contexte incomplet : worst_end_ok"))
for _cle in ("docker_free", "docker_age_s", "worst_end_ok"):
    _c = ctx_mai()
    del _c[_cle]
    _v = pilot.decide(ITM_M, _c)
    check(f"maj_maison decide : clé {_cle} absente, écarter sans exception", _v == ("écarter", f"contexte incomplet : {_cle}"))
# toutes les clés de maj_images restent obligatoires
for _cle in ctx_maj():
    if _cle == "mode":
        continue
    _c = ctx_mai()
    del _c[_cle]
    _v = pilot.decide(ITM_M, _c)
    check(f"maj_maison decide : clé commune {_cle} absente, écarter sans exception", _v[0] == "écarter" and _cle in _v[1])
check("maj_maison decide : ctx d'une autre forme, jamais lancer", pilot.decide(ITM_M, None)[0] == "écarter"
      and pilot.decide(ITM_M, ctx_mai(now=float("nan")))[0] == "écarter")
# mêmes règles, même ordre, mêmes textes que maj_images
_CAS = ({"hour": 19}, {"hour": 23}, {"hour": 3}, {"held": True}, {"slot": None}, {"slot": T0 - 60}, {"night_taken": True},
        {"host_busy_night": True}, {"backup_age_h": 27.0}, {"backup_age_h": None}, {"parity": "en_cours"}, {"parity": "inconnu"},
        {"mass": True}, {"targets_ok": False}, {"db_project": True}, {"db_project": None}, {"nights_failed": 3}, {"stopped": True},
        {"tripped": True}, {"retired": True}, {"active_entry": True}, {"skip_until": T0 + 60}, {"host_fresh": False},
        {"backup_age_h": 26.0}, {"nights_failed": 2}, {"hour": 20}, {"hour": 22},
        {"backup_age_h": 27.0, "hour": 19}, {"db_project": True, "hour": 19}, {"held": True, "slot": None},
        {"nights_failed": 3, "slot": None}, {"held": True, "nights_failed": 3}, {"slot": None, "night_taken": True},
        {"night_taken": True, "host_busy_night": True}, {"host_busy_night": True, "backup_age_h": None},
        {"backup_age_h": None, "parity": "en_cours"}, {"parity": "en_cours", "mass": True}, {"mass": True, "targets_ok": False},
        {"stopped": True, "db_project": None, "hour": 3, "held": True}, {"host_fresh": False, "db_project": True},
        {"backup_age_h": "3"}, {"hour": 24}, {"slot": True}, {"held": 1}, {"nights_failed": -1}, {"parity": None})
HELD_MAJ = ("écarter", "mise à jour déjà tentée et défaite : à traiter à la main")      # texte de maj_images, inchangé
HELD_MAI = ("écarter", "reconstruction déjà tentée et défaite : à traiter à la main")    # F4 : la retenue d'une reconstruction le dit
for _kw in _CAS:
    _att = vmaj(**_kw)
    _att = HELD_MAI if _att == HELD_MAJ else _att   # seule différence de texte : la retenue nomme la reconstruction
    check(f"maj_maison decide : même verdict et même texte que maj_images pour {_kw!r}", vmai(**_kw) == _att)
check("retenue : texte de maj_images inchangé, texte de maj_maison « reconstruction »", vmaj(held=True) == HELD_MAJ and vmai(held=True) == HELD_MAI)
check("maj_maison decide : base dans le projet, écarter", vmai(db_project=True)[0] == "écarter" and "base de données" in vmai(db_project=True)[1])
check("maj_maison decide : projet introuvable (db_project None), écarter", vmai(db_project=None)[0] == "écarter")
check("maj_maison decide : élément non auto, écarter", vmai(dict(ITM_M, auto=False)) == vmaj(dict(ITM, auto=False)))
check("maj_maison decide : même élément sur le homelab, écarter", vmai(dict(ITM_M, host="homelab"))[0] == "écarter")
check("maj_maison decide : titre avec postgres, écarter",
      vmai(dict(ITM_M, title="Reconstruire postgres", titles=["Reconstruire postgres"]))[0] == "écarter")
check("maj_maison decide : note « projet retiré », écarter", vmai(dict(ITM_M, notes=["projet retiré"]))[0] == "écarter")
check("maj_maison decide : remote_ok faux, pas exigé → lancer", ITM_M.get("remote_ok") is False and vmai()[0] == "lancer")
check("maj_maison decide : lot:nas:build:1 de forme correcte, lancer",
      vmai(dict(ITM_M, kind="lot", id="lot:nas:build:1", actions=["nas:m1", "nas:m2"]))[0] == "lancer")
check("maj_maison decide : lot:nas:app:1 annoncé maj_maison, écarter", vmai(dict(ITM_M, kind="lot", id="lot:nas:app:1"))[0] == "écarter")
check("maj_maison decide : élément maj_images annoncé maj_maison, écarter", vmai(ITM)[0] == "écarter")
check("maj_maison decide : élément maj_maison annoncé maj_images, écarter", vmaj(ITM_M)[0] == "écarter")
check("maj_maison decide : élément de redémarrage annoncé maj_maison, écarter", vmai(elt())[0] == "écarter")
check("maj_maison decide : élément non dict, écarter", pilot.decide(None, ctx_mai())[0] == "écarter")
# place des règles nouvelles : après toutes les règles communes, l'espace Docker avant la durée au pire
check("maj_maison ordre : arrêt d'urgence l'emporte sur l'espace Docker", vmai(stopped=True, docker_free=None) == vmaj(stopped=True))
check("maj_maison ordre : base de données l'emporte sur l'espace Docker", vmai(db_project=True, docker_free=None) == vmaj(db_project=True))
check("maj_maison ordre : retenue l'emporte sur la durée au pire", vmai(held=True, worst_end_ok=False) == HELD_MAI)
check("maj_maison ordre : plage fermée l'emporte sur l'espace Docker", vmai(hour=19, docker_free=None) == vmaj(hour=19))
check("maj_maison ordre : conteneurs concernés l'emportent sur l'espace Docker", vmai(targets_ok=False, docker_age_s=None) == vmaj(targets_ok=False))
check("maj_maison ordre : espace Docker l'emporte sur la durée au pire", vmai(docker_free=0, worst_end_ok=False) == ("attendre", DOCKER_TXT))
check("maj_maison ordre : clé nouvelle mal formée l'emporte sur tout (contexte incomplet)",
      vmai(stopped=True, worst_end_ok=None) == ("écarter", "contexte incomplet : worst_end_ok"))
# maj_images et redemarrage inchangés, avec ou sans les clés nouvelles
for _kw in ({}, {"docker_free": None, "docker_age_s": None, "worst_end_ok": False}, {"docker_free": 0, "docker_age_s": 99999, "worst_end_ok": None},
            {"docker_free": "x", "docker_age_s": float("nan"), "worst_end_ok": "non"}):
    for _base in ({}, {"hour": 19}, {"db_project": None}, {"targets_ok": False}):
        check(f"maj_images inchangée avec {_kw!r} et {_base!r}", vmaj(**_base, **_kw) == vmaj(**_base))
    check(f"redemarrage inchangé avec {_kw!r}", verdict(**_kw) == verdict() and verdict(mass=True, **_kw) == verdict(mass=True))
check("maj_images inchangée : contexte complet sans clé nouvelle, lancer", vmaj()[0] == "lancer")

# worst_end_ok : fonction pure, mêmes conventions que night_slot (slot : epoch ; now_local : datetime avec fuseau)
from datetime import timezone  # noqa: E402
_w = pilot.worst_end_ok
check("worst_end_ok : 1 commande à 07 h 09 → vrai", _w(ts(2026, 12, 4, 7, 9), 1, SOIR) is True)
check("worst_end_ok : 1 commande à 07 h 10 (fin à 8 h pile) → faux", _w(ts(2026, 12, 4, 7, 10), 1, SOIR) is False)
check("worst_end_ok : 1 commande à 07 h 11 → faux", _w(ts(2026, 12, 4, 7, 11), 1, SOIR) is False)
check("worst_end_ok : 5 commandes à 03 h 49 → vrai", _w(ts(2026, 12, 4, 3, 49), 5, SOIR) is True)
check("worst_end_ok : 5 commandes à 03 h 50 (fin à 8 h pile) → faux", _w(ts(2026, 12, 4, 3, 50), 5, SOIR) is False)
check("worst_end_ok : 5 commandes à 03 h 51 → faux", _w(ts(2026, 12, 4, 3, 51), 5, SOIR) is False)
check("worst_end_ok : 2 commandes à 00 h 00 → vrai", _w(ts(2026, 12, 4, 0, 0), 2, SOIR) is True)
check("worst_end_ok : créneau à 23 h 30, fin avant le lendemain 8 h → vrai", _w(ts(2026, 12, 3, 23, 30), 5, SOIR) is True)
check("worst_end_ok : décidé à 2 h du matin, créneau à 3 h → vrai",
      _w(ts(2026, 12, 4, 3, 0), 1, datetime(2026, 12, 4, 2, 0, tzinfo=TZ)) is True)
check("worst_end_ok : créneau à 8 h 00, après le matin de la nuit visée → faux",
      _w(ts(2026, 12, 4, 8, 0), 1, SOIR) is False)
check("worst_end_ok : créneau déjà passé → faux", _w(ts(2026, 12, 3, 20, 0), 1, SOIR) is False)
check("worst_end_ok : 2 étapes build à 06 h 19 (fin à 07 h 59) → vrai", _w(ts(2026, 12, 4, 6, 19), 2, SOIR) is True)
check("worst_end_ok : 2 étapes build à 06 h 21 → faux", _w(ts(2026, 12, 4, 6, 21), 2, SOIR) is False)
check("worst_end_ok : now_local dans un autre fuseau, même instant → même réponse",
      _w(ts(2026, 12, 4, 3, 49), 5, SOIR.astimezone(timezone.utc)) is True
      and _w(ts(2026, 12, 4, 3, 51), 5, SOIR.astimezone(timezone.utc)) is False)
try:   # nuits du changement d'heure : été (28 mars 2027, 2 h → 3 h) et hiver (31 octobre 2027, 3 h → 2 h)
    _ete_s, _hiv_s = datetime(2027, 3, 27, 21, 0, tzinfo=TZ), datetime(2027, 10, 30, 21, 0, tzinfo=TZ)
    _dst = [_w(ts(2027, 3, 28, 3, 49), 5, _ete_s), _w(ts(2027, 3, 28, 3, 51), 5, _ete_s),
            _w(ts(2027, 3, 28, 1, 0), 5, _ete_s), _w(ts(2027, 3, 28, 7, 9), 1, _ete_s), _w(ts(2027, 3, 28, 7, 11), 1, _ete_s),
            _w(ts(2027, 10, 31, 3, 49), 5, _hiv_s), _w(ts(2027, 10, 31, 3, 51), 5, _hiv_s),
            _w(ts(2027, 10, 31, 2, 30), 5, _hiv_s), _w(ts(2027, 10, 31, 7, 9), 1, _hiv_s), _w(ts(2027, 10, 31, 7, 11), 1, _hiv_s)]
    _ok = True
except Exception:  # noqa
    _ok, _dst = False, []
check("worst_end_ok : nuits du changement d'heure, sans exception, durées réelles",
      _ok and _dst == [True, False, True, True, False, True, False, True, True, False])
for _nom, _args in (("slot None", (None, 1, SOIR)), ("slot NaN", (float("nan"), 1, SOIR)), ("slot infini", (float("inf"), 1, SOIR)),
                    ("slot booléen", (True, 1, SOIR)), ("slot texte", ("x", 1, SOIR)), ("slot démesuré", (1e300, 1, SOIR)),
                    ("0 commande", (ts(2026, 12, 4, 3, 0), 0, SOIR)), ("commandes négatives", (ts(2026, 12, 4, 3, 0), -1, SOIR)),
                    ("commandes booléennes", (ts(2026, 12, 4, 3, 0), True, SOIR)), ("commandes None", (ts(2026, 12, 4, 3, 0), None, SOIR)),
                    ("commandes non entières", (ts(2026, 12, 4, 3, 0), 1.0, SOIR)),
                    ("now_local sans fuseau", (ts(2026, 12, 4, 3, 0), 1, datetime(2026, 12, 3, 21, 0))),
                    ("now_local texte", (ts(2026, 12, 4, 3, 0), 1, "ce soir")), ("now_local None", (ts(2026, 12, 4, 3, 0), 1, None))):
    try:
        _res = _w(*_args)
    except Exception:  # noqa
        _res = "exception"
    check(f"worst_end_ok : {_nom} → faux, sans exception", _res is False)

# maj_targets et db_project lisent les étapes build et up de la reconstruction
STEPS_M = pilot.item_steps(ITM_M, MAI_ACTS)
check("maj_maison : étapes de départ cd, build, up", [s["kind"] for s in STEPS_M or []] == ["cd", "build", "up"])
R_M = [ct("m1-app-1", "m1", "app", workdir="/mnt/user/appdata/m1"), ct("autre-db-1", "autre", "db", image="postgres:16",
                                                                         workdir="/mnt/user/appdata/autre")]
check("maj_targets : reconstruction, service retrouvé", [c["name"] for c in pilot.maj_targets(STEPS_M, R_M) or []] == ["m1-app-1"])
check("db_project : reconstruction, projet sans base → False", pilot.db_project(STEPS_M, R_M) is False)
check("db_project : reconstruction, base dans le projet → True",
      pilot.db_project(STEPS_M, R_M + [ct("m1-redis", "m1", "cache", image="redis:7", workdir="/mnt/user/appdata/m1")]) is True)
check("db_project : reconstruction, service introuvable → None", pilot.db_project(STEPS_M, R_M[1:]) is None)
_sb = [s for s in STEPS_M if s["kind"] != "up"]
check("maj_targets : étape build seule lue comme pull (service retrouvé)", [c["name"] for c in pilot.maj_targets(_sb, R_M) or []] == ["m1-app-1"])
_sb = [dict(s, cwd="/mnt/user/appdata/zz") if s["kind"] == "build" else s for s in STEPS_M]
check("maj_targets : build dans un dossier sans conteneur → None", pilot.maj_targets(_sb, R_M) is None and pilot.db_project(_sb, R_M) is None)
_sb = [dict(s, services=[]) if s["kind"] == "build" else s for s in STEPS_M]
check("maj_targets : build sans service nommé → None", pilot.maj_targets(_sb, R_M) is None)
_sb = [dict(s, services=["autre"]) if s["kind"] == "build" else s for s in STEPS_M]
check("maj_targets : build d'un service sans conteneur → None", pilot.maj_targets(_sb, R_M) is None)
check("maj_targets : étapes de maj_images inchangées", [c["name"] for c in pilot.maj_targets(STEPS, R_OK) or []] == ["outil-app-1"]
      and pilot.db_project(STEPS, R_OK) is False)

# ------------------------------------------------------------------------------------------------------- boucle (tâche 4)
class Temoin:
    """Agenda remplacé : `approve` note ses appels et pose un créneau actif, `public` rend des créneaux écrits à la main."""

    def __init__(self):
        self.appels, self.entries, self.annul, self.annul_classes = [], [], [], []

    def approve(self, item_id, slot=None, start=None, now=False, pin=None, ip="", via=None, proposed=False):
        self.appels.append({"item_id": item_id, "start": start, "via": via})
        e = {"id": f"e{len(self.appels)}", "item_id": item_id, "host": item_id.split(":")[1], "title": item_id, "origin": "pilote",
             "status": "planifié", "mandate": {"id": (pilot.class_state("redemarrage")["mandate"] or {}).get("id"), "classe": "redemarrage"}}
        self.entries.append(e)
        return {"ok": True, "entry": dict(e)}

    def public(self):
        return {"entries": [dict(e) if isinstance(e, dict) else e for e in self.entries]}

    def all_entries(self):
        got = self.public().get("entries")   # passe par public() : un test qui remplace public() remplace aussi celle-ci
        if not isinstance(got, list):
            raise ValueError("agenda de forme inattendue")
        return got

    def cancel_pilot(self, reason, classe=None):
        def vise(e):   # même filtre que l'agenda : classe illisible → annulée aussi
            c = (e.get("mandate") or {}).get("classe") if isinstance(e.get("mandate"), dict) else None
            return classe is None or c not in pilot.CLASSES or c == classe
        hit = [e for e in self.entries if e.get("origin") == "pilote" and e.get("status") == "planifié" and vise(e)]
        for e in hit:
            e["status"] = "annulé"
        self.annul.append(reason)
        self.annul_classes.append(classe)
        return len(hit)

    def finir(self, status, launched=None):
        """Le dernier créneau déposé passe dans un état final, avec ou sans `result`."""
        e = self.entries[-1]
        e["status"] = status
        if launched is not None:
            e["result"] = {"launched": launched, "done": 1 if launched else 0, "total": 1, "finished": H[0]}


AG = Temoin()
pilot._agenda = lambda: AG
H = [time.time()]
pilot._now = lambda: H[0]
pilot._fetch_logs = lambda n: []   # jamais de Loki réel dans les tests


def item(nom="forgejo", host="nas"):
    return {"id": f"restart:{host}:{nom}", "kind": "restart", "host": host, "title": f"Redémarrer le conteneur {nom} (unhealthy)",
            "auto": True, "remote_ok": True, "actions": [f"restart:{host}:{nom}"], "duration_min": 2, "notes": []}


_DEFAUT = object()


def monde(items, jobs=None, cts=None, cts_t=_DEFAUT):
    """Remplit STATE à la main : machines fraîches, sauvegarde Appdata de 3 h, pas de parité, éléments de maintenance. `cts` : relevé
    des conteneurs par machine ; par défaut, chaque conteneur des éléments est relevé en marche et « unhealthy ». `cts_t` : heure du
    relevé de santé (par défaut : à l'instant)."""
    for h in ("nas", "homelab"):
        STATE.set("live", h, {"t": H[0], "array": {"mdResyncPos": 0, "mdResyncAction": ""}} if h == "nas" else {"t": H[0]})
        liste = (cts or {}).get(h) if cts is not None else [
            {"name": i["id"].split(":", 2)[2], "state": "running", "health": "unhealthy"}
            for i in items if isinstance(i, dict) and isinstance(i.get("id"), str) and i["id"].startswith(f"restart:{h}:")]
        STATE.set("live", f"{h}_containers", liste)
        STATE.set("live", f"{h}_containers_t", H[0] if cts_t is _DEFAUT else cts_t)
    STATE.set("derived", "backups", {"chains": [{"id": "appdata", "last_time": H[0] - 3 * 3600}]})
    STATE.set("slow", "maint", {"items": items, "jobs": jobs or {}, "t": H[0]})


def a_neuf(mode, bot=True):
    """État du pilote remis à zéro, classe dans `mode` avec un mandat scellé valide."""
    global AG
    AG = Temoin()
    for f in (pilot.FILE, pilot.JOURNAL, pilot.STOP_FILE):
        if os.path.exists(f):
            os.remove(f)
    recharger()
    pilot.take_messages()
    STATE.events.clear()
    if mode == "ombre":
        poser(mode="ombre", mandate=None, tripped_at=None, mode_since=H[0] - J, shadow_since=H[0] - J)
    else:
        m = {"id": "m" + mode[:3], "classe": "redemarrage", "mode": mode, "signed": H[0], "expires": H[0] + 90 * J}
        m["mac"] = pilot.mandate_seal(m, pilot.mandate_key())
        poser(mode=mode, mandate=m, tripped_at=None, mode_since=H[0] - J, shadow_since=H[0] - 30 * J)
    if bot:
        with open(tgbot.CFG_FILE, "w") as f:
            json.dump({"enabled": True, "token": "x", "chat_id": 1}, f)
        os.chmod(tgbot.CFG_FILE, 0o600)
    elif os.path.exists(tgbot.CFG_FILE):
        os.remove(tgbot.CFG_FILE)


def lignes():
    try:
        with open(pilot.JOURNAL) as f:
            return [json.loads(x) for x in f if x.strip()]
    except OSError:
        return []


def evenements(mot):
    return [e for e in STATE.recent_events(3000) if mot in e.get("title", "")]


def passe(n=1, pas=60):
    for _ in range(n):
        pilot.run()
        H[0] += pas
        monde(STATE.get("slow", "maint")["items"], STATE.get("slow", "maint").get("jobs"))


# ombre : journal seulement
a_neuf("ombre")
monde([item()])
pilot.run()
L = lignes()
check("boucle ombre : aucun appel à approve", AG.appels == [])
check("boucle ombre : une ligne « aurait lancé »", len(L) == 1 and L[0]["verdict"] == "lancer" and "aurait lancé" in L[0]["raison"]
      and L[0]["mode"] == "ombre")
check("journal : champs de la ligne", set(L[0]) == {"id", "t", "classe", "item_id", "host", "name", "title", "mode", "verdict", "raison", "enquete"}
      and isinstance(L[0]["enquete"], dict) and L[0]["name"] == "forgejo" and L[0]["host"] == "nas")
check("journal : fichier en mode 600", stat.S_IMODE(os.stat(pilot.JOURNAL).st_mode) == 0o600)
passe(2)
check("boucle ombre : passages identiques, pas de nouvelle ligne", len(lignes()) == 1)
check("decisions : la ligne est relue", pilot.decisions()[0]["id"] == L[0]["id"])
check("public : état publié dans STATE", STATE.get("derived", "pilot")["classes"][0]["id"] == "redemarrage")
P = pilot.public()
check("public : clés attendues", {"stopped", "staging", "classes", "decisions", "enquetes", "notices", "runs"} <= set(P) and P["enquetes"] == [])
check("public : aucun créneau du pilote en ombre", P["runs"] == [])
c0 = P["classes"][0]
check("public : classe complète", {"id", "label", "mode", "effective", "mandate_expires", "tripped_at", "shadow_since", "mode_since", "can",
                                    "manual_ok", "budget"} <= set(c0) and set(c0["can"]) == {"préavis", "autonome"})

# pas d'accord sur une décision d'ombre
check("disagree : décision inconnue refusée", pilot.disagree("inconnue")["ok"] is False)
check("disagree : décision d'ombre « lancer » marquée", pilot.disagree(L[0]["id"])["ok"] is True and L[0]["id"] in pilot._P["disagree"])
recharger()
pilot._load()
check("disagree : conservé dans pilot.json", L[0]["id"] in pilot._P["disagree"])
check("disagree : retiré avec undo", pilot.disagree(L[0]["id"], undo=True)["ok"] is True and L[0]["id"] not in pilot._P["disagree"])

# changement de raison : nouvelle ligne
monde([item()], jobs={"nas": [{"start": H[0] - 60, "end": H[0] + 600, "title": "Mover Unraid"}]})
pilot.run()
check("journal : raison changée (tâche planifiée), nouvelle ligne", len(lignes()) == 2 and lignes()[-1]["verdict"] == "attendre")
monde([item()], jobs={"nas": [{"start": H[0] + 600, "end": H[0] + 1200, "title": "Mover Unraid"}]})
pilot.run()
check("decide : tâche dans moins de 15 min (marge), attendre", lignes()[-1]["verdict"] == "attendre")

# autonome : un dépôt
a_neuf("autonome")
monde([item()])
pilot.run()
check("autonome : un appel à approve, via pilote", len(AG.appels) == 1 and AG.appels[0]["via"] == "pilote"
      and AG.appels[0]["item_id"] == "restart:nas:forgejo" and AG.appels[0]["start"] == H[0])
passe(3)
check("autonome : créneau actif, pas de second dépôt", len(AG.appels) == 1)
check("autonome : journal en écarter (créneau actif)", lignes()[-1]["verdict"] == "écarter")
R = pilot.public()["runs"]
check("public : le créneau déposé est exposé, planifié, non lancé (I1)", len(R) == 1 and R[0]["status"] == "planifié" and R[0]["launched"] is False
      and set(R[0]) == {"id", "item_id", "title", "host", "start", "status", "launched", "finished", "classe", "done", "total", "undo"})
AG.finir("fait", launched=True)
R = pilot.public()["runs"]
check("public : créneau fait, launched vrai", R[0]["status"] == "fait" and R[0]["launched"] is True and R[0]["finished"] == H[0])
AG.entries.append({"id": "hm", "item_id": "a1", "title": "manuel", "host": "nas", "origin": "choisi", "status": "fait"})
check("public : un créneau validé à la main n'est pas une action du pilote", [r["id"] for r in pilot.public()["runs"]] == ["e1"])
# T1 : _runs() transmet tels quels classe, done, total et undo (night et la carte les valident)
AG.entries.append({"id": "t1m", "item_id": "lot:nas:app:1", "title": "Lot", "host": "nas", "origin": "pilote", "status": "échec", "start": H[0],
                   "mandate": {"id": "m", "classe": "maj_images"}, "result": {"launched": True, "done": 1, "total": 2, "undo": "fait", "finished": H[0]}})
AG.entries.append({"id": "t1s", "item_id": "x", "title": "Sans résultat", "host": "nas", "origin": "pilote", "status": "planifié", "start": H[0],
                   "mandate": {"id": "m", "classe": "redemarrage"}})
_RT = {r["id"]: r for r in pilot._runs()}
check("T1 : _runs() transmet classe, done, total et undo d'un créneau maj_images",
      (_RT["t1m"]["classe"], _RT["t1m"]["done"], _RT["t1m"]["total"], _RT["t1m"]["undo"], _RT["t1m"]["launched"]) == ("maj_images", 1, 2, "fait", True))
check("T1 : _runs() sans résultat : done, total, undo None ; classe redemarrage", (_RT["t1s"]["classe"], _RT["t1s"]["done"], _RT["t1s"]["total"],
      _RT["t1s"]["undo"], _RT["t1s"]["launched"]) == ("redemarrage", None, None, None, False))
from infradash import night as _night  # noqa: E402
check("I4 : night et pilote : même heure de début des décisions maj_images", _night.MAJ_FROM_H == pilot.MAJ_FROM_H)
AG.entries[:] = [e for e in AG.entries if e["id"] not in ("t1m", "t1s")]
_pub0 = AG.public
AG.public = lambda: (_ for _ in ()).throw(RuntimeError("agenda illisible"))
check("public : agenda illisible → runs None (à confirmer), jamais une liste vide", pilot.public()["runs"] is None)
AG.public = _pub0

# M7 : une enquête lente (Loki) ne fait pas déposer à une heure déjà passée : l'heure est relue au moment du dépôt
a_neuf("autonome")
monde([item()])
_fl = pilot._fetch_logs
pilot._fetch_logs = lambda n: (H.__setitem__(0, H[0] + 100), [])[1]   # Loki répond en 100 s
_h0 = H[0]
pilot.run()
pilot._fetch_logs = _fl
check("M7 : dépôt à l'heure du dépôt, pas à celle du début du passage", len(AG.appels) == 1 and AG.appels[0]["start"] == H[0] and H[0] > _h0)

# instance de test : jamais d'approve, même si effective_mode était changé
a_neuf("autonome")
monde([item()])
os.environ["INFRADASH_STAGING"] = "1"
_eff = pilot.effective_mode
pilot.effective_mode = lambda c, now=None: "autonome"
pilot.run()
pilot.effective_mode = _eff
check("instance de test : aucun appel à approve même en autonome", AG.appels == [])
check("instance de test : take_messages vide", pilot.take_messages() == [])
check("instance de test : public dit staging", pilot.public()["staging"] is True)
os.environ.pop("INFRADASH_STAGING")

# préavis : annonce, délai compté depuis l'envoi
a_neuf("préavis")
monde([item()])
pilot.run()
N1 = pilot.pending_notices()
check("préavis : un préavis à envoyer, aucun dépôt", len(N1) == 1 and AG.appels == [] and set(N1[0]) == {"item_id", "tok", "title", "host", "at"})
check("préavis : jeton de 8 chiffres hexadécimaux", len(N1[0]["tok"]) == 8 and all(ch in "0123456789abcdef" for ch in N1[0]["tok"]))
passe(20)
check("préavis : jamais déposé tant qu'il n'est pas envoyé", AG.appels == [] and len(pilot.pending_notices()) == 1)
pilot.notice_sent("restart:nas:forgejo", H[0])
check("préavis : envoyé, plus à envoyer", pilot.pending_notices() == [])
T_ENVOI = H[0]
passe(14)
check("préavis : rien avant 900 s", AG.appels == [] and H[0] - T_ENVOI < pilot.PREAVIS_S)
recharger()   # redémarrage du dashboard pendant le préavis : préavis conservé
H[0] = T_ENVOI + pilot.PREAVIS_S - 1
pilot.run()
check("préavis : à 899 s, toujours rien", AG.appels == [])
H[0] = T_ENVOI + pilot.PREAVIS_S
pilot.run()
check("préavis : déposé à 900 s après un redémarrage", len(AG.appels) == 1 and AG.appels[0]["via"] == "pilote")
check("préavis : retiré après dépôt", pilot.public()["notices"] == [])

# opposition
a_neuf("préavis")
monde([item()])
pilot.run()
tok = pilot.pending_notices()[0]["tok"]
pilot.notice_sent("restart:nas:forgejo", H[0])
check("public : le jeton d'un préavis n'est jamais exposé (il ne sert qu'au bouton Telegram)",
      len(pilot.public()["notices"]) == 1 and "tok" not in pilot.public()["notices"][0] and tok not in json.dumps(pilot.public()))
check("opposition : jeton inconnu refusé", pilot.oppose("00000000")["ok"] is False)
check("opposition : jeton non ASCII ou mal formé refusé sans exception", pilot.oppose("é" * 8)["ok"] is False and pilot.oppose(None)["ok"] is False)
r = pilot.oppose(tok)
check("opposition : acceptée, titre rendu", r["ok"] is True and "forgejo" in r["title"])
check("opposition : seconde fois refusée (préavis retiré)", pilot.oppose(tok)["ok"] is False)
recharger()
H[0] += pilot.PREAVIS_S + 60
pilot.run()
check("opposition : aucun dépôt à l'échéance", AG.appels == [] and pilot.pending_notices() == [])
check("opposition : élément en attente (journal)", lignes()[-1]["verdict"] == "attendre")
H[0] += pilot.OPPOSE_S - pilot.PREAVIS_S - 3600
pilot.run()
check("opposition : toujours ignoré avant 24 h", AG.appels == [] and pilot.pending_notices() == [])
H[0] += 3600
monde([item()])
pilot.run()
check("opposition : repris après 24 h, nouveau préavis (pas de dépôt direct)", AG.appels == [] and len(pilot.pending_notices()) == 1
      and pilot.pending_notices()[0]["tok"] != tok)

# vigilance 2 : conteneur redevenu sain pendant le préavis
a_neuf("préavis")
monde([item()])
pilot.run()
pilot.notice_sent("restart:nas:forgejo", H[0])
H[0] += 300
monde([])
pilot.run()
check("vigilance 2 : élément disparu, préavis retiré", pilot.public()["notices"] == [])
H[0] += pilot.PREAVIS_S
monde([item()])
pilot.run()
check("vigilance 2 : rien déposé, nouveau préavis à envoyer", AG.appels == [] and len(pilot.pending_notices()) == 1)
# verdict changé (relevé trop ancien) pendant le préavis
pilot.notice_sent("restart:nas:forgejo", H[0])
H[0] += 120
STATE.set("live", "nas", {"t": H[0] - 600, "array": {"mdResyncPos": 0}})
pilot.run()
check("vigilance 2 : verdict devenu « attendre », préavis retiré", pilot.public()["notices"] == [])
H[0] += pilot.PREAVIS_S
monde([item()])
pilot.run()
check("vigilance 2 : rien déposé après le changement de verdict", AG.appels == [])

# décision impossible pendant le préavis (erreur dans le contexte) : préavis retiré, un seul événement
a_neuf("préavis")
monde([item()])
pilot.run()
pilot.notice_sent("restart:nas:forgejo", H[0])
_mass = pilot.mass_episode
pilot.mass_episode = lambda *a: (_ for _ in ()).throw(RuntimeError("panne"))
H[0] += pilot.PREAVIS_S
monde([item()])
pilot.run()
pilot.run()
pilot.mass_episode = _mass
check("erreur de décision : préavis retiré, rien déposé", AG.appels == [] and pilot.public()["notices"] == [])
check("erreur de décision : un seul événement", len(evenements("illisible")) == 1)

# vigilance 3 : reprise 46 min après l'échéance
a_neuf("préavis")
monde([item()])
pilot.run()
pilot.notice_sent("restart:nas:forgejo", H[0])
recharger()
H[0] += pilot.PREAVIS_S + 46 * 60
monde([item()])
pilot.run()
check("vigilance 3 : préavis trop tardif retiré, pas d'appel", AG.appels == [] and pilot.public()["notices"] == [])
pilot.run()
check("vigilance 3 : la décision reprend de zéro (nouveau préavis, pas encore envoyé)", AG.appels == [] and len(pilot.pending_notices()) == 1)

# disjoncteur : échec avec commande lancée
a_neuf("autonome")
monde([item()])
pilot.run()
AG.finir("échec", launched=True)
H[0] += 60
pilot.run()
s = pilot.class_state("redemarrage")
msgs = pilot.take_messages()
check("disjonction : classe en ombre, mandat effacé, tripped_at posé", s["mode"] == "ombre" and s["mandate"] is None and s["tripped_at"] == H[0])
check("disjonction : un message", len(msgs) == 1 and "disjonct" in msgs[0].lower())
check("disjonction : événement crit", any(e["level"] == "crit" for e in evenements("Pilote")))
check("disjonction : mandat invalide pour l'agenda", not pilot.mandate_ok("redemarrage")[0])
recharger()
check("disjonction : écrite dans pilot.json", pilot.class_state("redemarrage")["tripped_at"] is not None
      and pilot.class_state("redemarrage")["mandate"] is None)
passe(3)
check("disjonction : créneau traité une seule fois (pas de second message)", pilot.take_messages() == [])
check("disjonction : conteneur dans acted", any(a["name"] == "forgejo" for a in pilot._P["acted"]))
check("disjonction : décisions suivantes écartées", lignes()[-1]["verdict"] == "écarter" and "disjoncteur" in lignes()[-1]["raison"])
check("disjonction : réarmement refusé avant 24 h", pilot.sign("redemarrage", "préavis", "phrase de test")["ok"] is False)

# disjonction alors que pilot.json ne peut pas être écrit : la mémoire reste disjonctée
a_neuf("autonome")
monde([item()])
pilot.run()
AG.finir("à confirmer", launched=True)
_save0 = pilot._save
pilot._save = lambda: False
pilot.run()
pilot._save = _save0
s = pilot.class_state("redemarrage")
check("disjonction sans écriture : ombre en mémoire, mandat effacé", s["mode"] == "ombre" and s["mandate"] is None and s["tripped_at"])
check("disjonction sans écriture : un événement le dit", len(evenements("pilot.json")) >= 1)
check("disjonction sans écriture : mandat refusé", not pilot.mandate_ok("redemarrage")[0])

# échec sans commande lancée : pas de disjonction, report d'une heure
a_neuf("autonome")
monde([item()])
pilot.run()
AG.finir("échec", launched=False)
H[0] += 60
pilot.run()
s = pilot.class_state("redemarrage")
it_st = pilot._P["items"]["restart:nas:forgejo"]
check("échec sans lancement : pas de disjonction", s["mode"] == "autonome" and s["tripped_at"] is None and s["mandate"])
check("échec sans lancement : skip_until à +1 h", it_st["skip_until"] == H[0] + pilot.RETRY_S)
check("échec sans lancement : ni budget ni anti-acharnement consommés", pilot._P["acted"] == [])
check("échec sans lancement : aucun message", pilot.take_messages() == [])
check("échec sans lancement : pas de nouveau dépôt avant 1 h", len(AG.appels) == 1)

# trois reports : un seul message d'abandon
a_neuf("autonome")
monde([item()])
for k in range(3):
    pilot.run()
    check(f"report {k + 1} : dépôt", len(AG.appels) == k + 1)
    AG.finir("reporté" if k != 1 else "périmé")   # pas de `result` : rien de lancé
    H[0] += 60
    pilot.run()
    H[0] += pilot.RETRY_S
    monde([item()])
msgs = pilot.take_messages()
check("trois reports : un seul message d'abandon", len(msgs) == 1 and "n'a pas pu être traité" in msgs[0])
check("trois reports : événement warn", any(e["level"] == "warn" for e in evenements("n'a pas pu être traité")))
passe(5, pilot.RETRY_S)
check("trois reports : plus de dépôt, plus de message", len(AG.appels) == 3 and pilot.take_messages() == [])
check("trois reports : pas de disjonction", pilot.class_state("redemarrage")["tripped_at"] is None)

# fait : acted, puis récidive
a_neuf("autonome")
monde([item()])
pilot.run()
AG.finir("fait", launched=True)
H[0] += 60
pilot.run()
check("fait : conteneur dans acted", [a["name"] for a in pilot._P["acted"]] == ["forgejo"])
check("fait : pas de message", pilot.take_messages() == [])
H[0] += 3600
monde([item()])
passe(3)
recharger()
passe(2)
L = lignes()
msgs = pilot.take_messages()
check("récidive : écarter « de nouveau en panne »", L[-1]["verdict"] == "écarter" and "de nouveau en panne" in L[-1]["raison"])
check("récidive : un seul message, même après un redémarrage", len(msgs) == 1 and "forgejo" in msgs[0])
check("récidive : un seul dépôt", len(AG.appels) == 1)

# budget : deux actions sur le NAS, la troisième écartée
a_neuf("autonome")
for nom in ("alpha", "beta"):
    monde([item(nom)])
    pilot.run()
    AG.finir("fait", launched=True)
    H[0] += 60
    pilot.run()
monde([item("gamma")])
pilot.run()
check("budget : deux dépôts seulement", len(AG.appels) == 2)
check("budget : troisième écartée", lignes()[-1]["verdict"] == "écarter" and "budget" in lignes()[-1]["raison"])
check("public : budget du NAS = 2", pilot.public()["classes"][0]["budget"].get("nas") == 2)
a_neuf("autonome")
monde([item("p1"), item("p2"), item("p3")])
pilot.run()
check("budget : trois pannes au même passage, deux dépôts seulement", len(AG.appels) == 2)
H[0] += 60
monde([item("p1"), item("p2"), item("p3")])
pilot.run()
check("budget : créneaux encore actifs comptés au passage suivant", len(AG.appels) == 2
      and "budget" in [x for x in lignes() if x["item_id"] == "restart:nas:p3"][-1]["raison"])
monde([item("delta", "homelab")])
pilot.run()
check("budget : le homelab garde le sien", len(AG.appels) == 3 and AG.appels[-1]["item_id"] == "restart:homelab:delta")

# arrêt d'urgence
a_neuf("autonome")
AG.entries.append({"id": "x1", "item_id": "restart:nas:zeta", "host": "nas", "title": "z", "origin": "pilote", "status": "planifié"})
r = pilot.stop("test")
check("stop : ok, un créneau annulé", r["ok"] is True and r["cancelled"] == 1 and AG.annul)
check("stop : stopped() vrai", pilot.stopped() is True)
check("stop : fichier en mode 600", stat.S_IMODE(os.stat(pilot.STOP_FILE).st_mode) == 0o600)
monde([item()])
passe(3)
check("stop : aucun dépôt", AG.appels == [])
check("stop : journal « arrêt d'urgence »", "arrêt d'urgence" in lignes()[-1]["raison"])
r = pilot.resume("mauvaise phrase")
check("resume : mauvaise phrase refusée, fichier gardé", r["ok"] is False and pilot.stopped())
r = pilot.resume("phrase de test")
check("resume : phrase correcte, fichier supprimé", r["ok"] is True and not pilot.stopped())
pilot.run()
check("resume : le pilote reprend", len(AG.appels) == 1)
STOP0 = pilot.STOP_FILE
pilot.STOP_FILE = os.path.join(TMP, "pas-un-dossier", "x", "pilot.stop")
open(os.path.join(TMP, "pas-un-dossier"), "w").close()   # un fichier à la place du dossier : création impossible
AG.annul = []
r = pilot.stop("test")
check("stop : création impossible → ok False, créneaux annulés quand même", r["ok"] is False and AG.annul and r.get("error"))
check("stop : création impossible → le pilote reste arrêté en mémoire (I2)", pilot.stopped() is True)
check("stop : création impossible → la réponse ne prétend pas que rien n'est suspendu", "n'est pas suspendu" not in r["error"]
      and "Repasser en ombre" in r["error"])
AG.appels = []
monde([item("omega")])
passe(3)
check("stop non écrit : aucun dépôt aux passages suivants", AG.appels == [] and "arrêt d'urgence" in lignes()[-1]["raison"])
r = pilot.resume("phrase de test")
check("stop non écrit : resume impossible (chemin cassé) → toujours arrêté", r["ok"] is False and pilot.stopped() is True)
pilot.STOP_FILE = STOP0
check("resume : mauvaise phrase, l'arrêt en mémoire tient", pilot.resume("mauvaise phrase")["ok"] is False and pilot.stopped() is True)
check("resume : phrase correcte, l'arrêt en mémoire est levé", pilot.resume("phrase de test")["ok"] is True and pilot.stopped() is False)
# l'arrêt posé par l'app tient en mémoire même si le fichier disparaît, jusqu'au « Relancer »
check("stop : ok", pilot.stop("test")["ok"] is True)
os.remove(pilot.STOP_FILE)
check("stop : fichier supprimé à la main, toujours arrêté jusqu'au resume", pilot.stopped() is True)
check("resume : fichier déjà absent, arrêt levé", pilot.resume("phrase de test")["ok"] is True and pilot.stopped() is False)
# M3 : fichier d'arrêt illisible (un composant du chemin n'est pas un dossier) → arrêté, jamais « pas d'arrêt »
pilot.STOP_FILE = os.path.join(TMP, "pas-un-dossier", "pilot.stop")
check("stopped : chemin illisible → arrêté", pilot.stopped() is True)
pilot.STOP_FILE = STOP0
check("stopped : chemin lisible, fichier absent → pas d'arrêt", pilot.stopped() is False)
# M4 : arrêt posé en ligne de commande (touch) → les créneaux du pilote planifiés sont annulés au passage suivant
a_neuf("préavis")
monde([item()])
pilot.run()
check("touch : un préavis en cours avant l'arrêt", len(pilot.pending_notices()) == 1)
AG.entries.append({"id": "x2", "item_id": "restart:nas:zeta", "host": "nas", "title": "z", "origin": "pilote", "status": "planifié"})
open(pilot.STOP_FILE, "w").close()
pilot.run()
check("touch : créneau du pilote annulé et préavis retiré au passage suivant", AG.entries[-1]["status"] == "annulé"
      and pilot.public()["notices"] == [] and pilot.pending_notices() == [])
os.remove(pilot.STOP_FILE)

# I3 : l'élément est encore dans le plan, mais le relevé frais ne montre plus le conteneur « unhealthy » → jamais de dépôt
for cas, rel in (("redevenu sain", {"nas": [{"name": "forgejo", "state": "running", "health": "healthy"}]}),
                 ("absent du relevé", {"nas": [{"name": "autre", "state": "running", "health": "unhealthy"}]}),
                 ("arrêté", {"nas": [{"name": "forgejo", "state": "exited", "health": "unhealthy"}]}),
                 ("nom approché seulement", {"nas": [{"name": "forgejo-2", "state": "running", "health": "unhealthy"}]}),
                 ("relevé illisible", {"nas": "pas une liste"}),
                 ("relevé absent", {"nas": None})):
    a_neuf("autonome")
    monde([item()], cts=rel)
    pilot.run()
    H[0] += 60   # relevé toujours frais (< 90 s), toujours sans conteneur « unhealthy »
    pilot.run()
    check(f"I3 : conteneur {cas} → aucun dépôt, attendre", AG.appels == [] and lignes()[-1]["verdict"] == "attendre")
a_neuf("autonome")
monde([item()])
STATE.set("live", "nas", {"t": H[0] - 600, "array": {"mdResyncPos": 0}})   # relevé périmé, même si la liste dit unhealthy
c3 = pilot._ctx(item(), "redemarrage", "forgejo", "autonome", H[0], [], [], {})
check("I3 : relevé périmé → unhealthy_now faux", c3["unhealthy_now"] is False)
monde([item()])
c3 = pilot._ctx(item(), "redemarrage", "forgejo", "autonome", H[0], [], [], {})
check("I3 : relevé frais, conteneur en marche et unhealthy → unhealthy_now vrai", c3["unhealthy_now"] is True)
# Le relevé de santé a sa propre date : la machine peut être relue à l'instant alors que la santé des conteneurs est figée
for cas, tt in (("de 10 min (relevé lent en panne)", lambda: H[0] - 600), ("sans date", lambda: None), ("à date illisible", lambda: "hier"),
                ("à date booléenne", lambda: True), ("daté du futur", lambda: H[0] + 3600), ("à date infinie", lambda: float("inf")),
                ("à date NaN", lambda: float("nan")), ("juste à la limite", lambda: H[0] - pilot.HEALTH_FRESH_S)):
    a_neuf("autonome")
    monde([item()], cts_t=tt())
    c3 = pilot._ctx(item(), "redemarrage", "forgejo", "autonome", H[0], [], [], {})
    check(f"santé : relevé {cas} → unhealthy_now faux, machine fraîche", c3["unhealthy_now"] is False and c3["host_fresh"] is True)
    pilot.run()
    check(f"santé : relevé {cas} → aucun dépôt, attendre", AG.appels == [] and lignes()[-1]["verdict"] == "attendre")
a_neuf("autonome")
monde([item()], cts_t=H[0] - pilot.HEALTH_FRESH_S + 1)
c3 = pilot._ctx(item(), "redemarrage", "forgejo", "autonome", H[0], [], [], {})
check("santé : relevé juste sous la limite → unhealthy_now vrai", c3["unhealthy_now"] is True)
pilot.run()
check("I3 : conteneur toujours unhealthy → déposé", len(AG.appels) == 1)

# vigilance 4 : phrase secrète changée
a_neuf("autonome")
monde([item()])
ecrire_phrase("phrase changée")
passe(3)
check("vigilance 4 : aucun dépôt avec un mandat invalide", AG.appels == [])
check("vigilance 4 : un seul événement en trois passages", len(evenements("mandat")) == 1)
check("vigilance 4 : un seul message", len(pilot.take_messages()) == 1)
recharger()
passe(2)
check("vigilance 4 : toujours un seul après un redémarrage", len(evenements("mandat")) == 1 and pilot.take_messages() == [])
ecrire_phrase("phrase de test")
passe(1)
check("vigilance 4 : situation finie, alerte réarmée", "mandat:redemarrage" not in pilot._P["alerts"])

# état malformé : la boucle ne lève pas, les autres éléments sont traités
a_neuf("autonome")
AG.entries += [{"id": "y1", "origin": "pilote", "status": "échec"}, {"origin": "pilote", "status": "fait"}, "zz",
               {"id": "y2", "origin": "pilote", "status": "fait", "item_id": None, "result": "illisible"}]
monde([{"kind": "restart"}, "pas un dict", dict(item("mal"), id=None), item()])
try:
    pilot.run()
    leve = False
except Exception:  # noqa
    leve = True
check("malformé : run ne lève pas", not leve)
check("malformé : l'élément valide est déposé", [a["item_id"] for a in AG.appels] == ["restart:nas:forgejo"])
check("malformé : pas de disjonction sur un créneau sans launched", pilot.class_state("redemarrage")["mode"] == "autonome")

# plan de maintenance absent, agenda illisible : aucune décision, aucun dépôt (alors que l'élément serait déposé)
a_neuf("autonome")
monde([item()])
STATE.set("slow", "maint", None)
pilot.run()
check("maint absent : aucun dépôt, aucune ligne de journal", AG.appels == [] and lignes() == [])
monde([item()])
_pub = AG.public
AG.public = lambda: (_ for _ in ()).throw(RuntimeError("agenda illisible"))
pilot.run()
check("agenda illisible : aucun dépôt, aucune ligne de journal", AG.appels == [] and lignes() == [])
AG.public = lambda: {"entries": "pas une liste"}
pilot.run()
check("agenda de forme inattendue : aucun dépôt, aucune ligne", AG.appels == [] and lignes() == [])
AG.public = _pub
pilot.run()
check("agenda relu : l'élément est déposé (le monde était bien prêt)", len(AG.appels) == 1 and len(lignes()) == 1)

# à confirmer (avec ou sans result) : une commande a pu partir → acted, disjonction, aucun essai compté
for avec in (False, True):
    a_neuf("autonome")
    monde([item()])
    pilot.run()
    AG.finir("à confirmer", launched=False if avec else None)
    H[0] += 60
    pilot.run()
    s = pilot.class_state("redemarrage")
    msgs = pilot.take_messages()
    nom = "avec result.launched faux" if avec else "sans result"
    check(f"à confirmer {nom} : ombre, mandat effacé, tripped_at posé", s["mode"] == "ombre" and s["mandate"] is None and s["tripped_at"] == H[0])
    check(f"à confirmer {nom} : un message, sans « redémarré »", len(msgs) == 1 and "redémarr" not in msgs[0] and "interrompue" in msgs[0])
    check(f"à confirmer {nom} : dans acted (marqué incertain), pas compté comme essai",
          [(a["name"], a["uncertain"]) for a in pilot._P["acted"]] == [("forgejo", True)]
          and not (pilot._P["items"].get("restart:nas:forgejo") or {}).get("tries"))
recharger()
check("acted incertain relu de pilot.json", pilot.class_state("redemarrage") and pilot._P["acted"][0]["uncertain"] is True)
# récidive après un « à confirmer » (ici d'un ancien mandat, classe déjà en ombre donc sans disjonction) : le message ne dit pas « redémarré »
a_neuf("ombre")
AG.entries.append({"id": "c1", "item_id": "restart:nas:forgejo", "host": "nas", "origin": "pilote", "status": "à confirmer",
                   "mandate": {"id": "ancien", "classe": "redemarrage"}})
monde([])
pilot.run()
H[0] += 3600
monde([item()])
pilot.run()
msgs = pilot.take_messages()
check("récidive après « à confirmer » : un message sans « redémarré »", len(msgs) == 1 and "redémarr" not in msgs[0]
      and "sans confirmation" in msgs[0])
check("récidive après « à confirmer » : écarté, aucun dépôt", AG.appels == [] and "de nouveau en panne" in lignes()[-1]["raison"])

# pilot.json perdu : créneaux finis d'un ancien mandat sans effet (sauf mémoire d'un redémarrage de moins de 24 h)
a_neuf("autonome")
ancien = {"id": "ancien", "classe": "redemarrage"}
AG.entries += [{"id": "v1", "item_id": "restart:nas:vieux", "host": "nas", "origin": "pilote", "status": "échec", "mandate": ancien,
                "result": {"launched": True, "finished": H[0] - 3 * J}},
               {"id": "v2", "item_id": "restart:nas:vieux2", "host": "nas", "origin": "pilote", "status": "reporté", "mandate": ancien},
               {"id": "v3", "item_id": "restart:nas:recent", "host": "nas", "origin": "pilote", "status": "fait", "mandate": ancien,
                "result": {"launched": True, "finished": H[0] - 3600}},
               {"id": "v4", "item_id": "restart:nas:vieuxfait", "host": "nas", "origin": "pilote", "status": "fait", "mandate": ancien,
                "result": {"launched": True, "finished": H[0] - 2 * J}}]
monde([])
pilot.run()
s = pilot.class_state("redemarrage")
check("ancien mandat : pas de disjonction", s["mode"] == "autonome" and s["tripped_at"] is None)
check("ancien mandat : aucun message, aucun essai", pilot.take_messages() == [] and pilot._P["items"] == {})
check("ancien mandat : seul le « fait » de moins de 24 h entre dans acted", [a["name"] for a in pilot._P["acted"]] == ["recent"])
check("ancien mandat : tous marqués traités", {"v1", "v2", "v3", "v4"} <= set(pilot._P["seen"]))


# durcissement du disjoncteur : un créneau possiblement lancé de moins de 24 h fait disjoncter une classe hors ombre, quel que soit son mandat
def lance(eid, nom="forgejo", mandat="absent", status="échec", age=3600, launched=True):
    e = {"id": eid, "item_id": f"restart:nas:{nom}", "host": "nas", "origin": "pilote", "status": status}
    if mandat != "absent":
        e["mandate"] = mandat
    if launched is not None:
        e["result"] = {"launched": launched, "finished": H[0] - age}
    return e


AUTRE = {"id": "autre", "classe": "redemarrage"}
for libelle, mandat in (("mandat d'un autre identifiant (re-signé en cours de route)", AUTRE), ("mandat absent", "absent"), ("mandat sans identifiant", {"classe": "redemarrage"}),
                        ("mandat None", None)):
    a_neuf("préavis")
    AG.entries.append(lance("d1", mandat=mandat))
    monde([])
    pilot.run()
    s = pilot.class_state("redemarrage")
    msgs = pilot.take_messages()
    check(f"durcissement, {libelle} : échec lancé < 24 h fait disjoncter", s["mode"] == "ombre" and s["mandate"] is None and s["tripped_at"] == H[0])
    check(f"durcissement, {libelle} : un message, dans acted", len(msgs) == 1 and [a["name"] for a in pilot._P["acted"]] == ["forgejo"])
a_neuf("préavis")
AG.entries.append(lance("d2", mandat=AUTRE, status="à confirmer", launched=None))
monde([])
pilot.run()
check("durcissement : « à confirmer » d'un autre mandat fait aussi disjoncter", pilot.class_state("redemarrage")["tripped_at"] == H[0])

a_neuf("ombre")
AG.entries.append(lance("d3", mandat=AUTRE))
AG.entries.append(lance("d4", nom="autre", mandat="absent"))
monde([])
pilot.run()
s = pilot.class_state("redemarrage")
check("durcissement : classe déjà en ombre, pas de disjonction", s["tripped_at"] is None and s["mode"] == "ombre")
check("durcissement : classe déjà en ombre, aucun message ni événement crit", pilot.take_messages() == [] and not any(e["level"] == "crit" for e in STATE.recent_events(3000)))
check("durcissement : classe en ombre, la mémoire du redémarrage reste dans acted", sorted(a["name"] for a in pilot._P["acted"]) == ["autre", "forgejo"])

a_neuf("préavis")
AG.entries.append(lance("d5", mandat=AUTRE, age=2 * J))
AG.entries.append(lance("d6", nom="b", mandat="absent", age=25 * 3600))
monde([])
pilot.run()
s = pilot.class_state("redemarrage")
check("durcissement : créneaux de plus de 24 h, pas de disjonction", s["mode"] == "préavis" and s["tripped_at"] is None and pilot.take_messages() == [])
check("durcissement : créneaux de plus de 24 h, ni acted ni essai", pilot._P["acted"] == [] and pilot._P["items"] == {})

for status, launched in (("reporté", None), ("périmé", None), ("échec", False), ("échec", None), ("fait", True)):
    a_neuf("préavis")
    AG.entries.append(lance("d7", mandat=AUTRE, status=status, launched=launched))
    monde([])
    pilot.run()
    check(f"durcissement : {status} (lancé={launched}) d'un autre mandat, pas de disjonction",
          pilot.class_state("redemarrage")["tripped_at"] is None and pilot.take_messages() == [])

a_neuf("autonome")
AG.entries.append(lance("d8", nom="x", mandat=AUTRE))
AG.entries.append(lance("d9", nom="y", mandat="absent"))
monde([])
pilot.run()
msgs = pilot.take_messages()
check("durcissement : deux échecs lancés dans le même passage, une seule disjonction et un seul message", len(msgs) == 1
      and pilot.class_state("redemarrage")["tripped_at"] == H[0] and len([e for e in evenements("disjoncté")]) == 1)
check("durcissement : les deux dans acted", sorted(a["name"] for a in pilot._P["acted"]) == ["x", "y"])

# notice_sent : l'heure de l'appelant est ignorée
a_neuf("préavis")
monde([item()])
pilot.run()
pilot.notice_sent("restart:nas:forgejo", H[0] - 10000)
T_ENVOI = H[0]
H[0] += 60
monde([item()])
pilot.run()
check("notice_sent : une heure ancienne ne raccourcit pas le délai", AG.appels == [])
H[0] = T_ENVOI + pilot.PREAVIS_S
monde([item()])
pilot.run()
check("notice_sent : dépôt 900 s après l'appel réel", len(AG.appels) == 1)

# créneau fini qui ne peut pas être traité : un événement, une seule fois
a_neuf("autonome")
monde([item()])
pilot.run()
AG.finir("reporté")
_tf = pilot._try_failed
pilot._try_failed = lambda *a: (_ for _ in ()).throw(RuntimeError("panne"))
H[0] += 60
pilot.run()
pilot.run()
pilot._try_failed = _tf
check("créneau non traité : un seul événement warn", len([e for e in evenements("non traité") if e["level"] == "warn"]) == 1)

# pilot.json : l'état de la boucle mal formé est ignoré, jamais cru
with open(pilot.FILE) as f:
    d = json.load(f)
d.update(items={"a": "x", "b": {"tries": ["x"], "skip_until": "y"}}, acted=[{"t": "x"}, 3], seen=[1], notices={"n": {"tok": 5}}, alerts={"k": "v"},
         last={"z": 1})
with open(pilot.FILE, "w") as f:
    json.dump(d, f)
recharger()
pilot._load()
check("pilot.json mal formé : tout le mal formé est écarté", pilot._P["items"] == {} and pilot._P["acted"] == [] and pilot._P["seen"] == {}
      and pilot._P["notices"] == {} and pilot._P["alerts"] == {} and pilot._P["last"] == {})

# M5, M11 : file des alertes Telegram gardée dans pilot.json, retirée seulement une fois l'envoi accepté, bornée
a_neuf("autonome")
pilot._say("Pilote : alerte de test sur 10.0.0.7")
pilot._persist()
PM = pilot.pending_messages()
check("file : une alerte en attente, adresse retirée", len(PM) == 1 and set(PM[0]) == {"id", "text"} and "10.0.0.7" not in PM[0]["text"])
recharger()
check("file : l'alerte survit à un redémarrage du dashboard", [m["text"] for m in pilot.pending_messages()] == [PM[0]["text"]])
check("file : pilot.json toujours en mode 600", stat.S_IMODE(os.stat(pilot.FILE).st_mode) == 0o600)
check("file : rien n'est retiré par la simple lecture", len(pilot.pending_messages()) == 1)
pilot.message_sent("000000000000")
check("file : identifiant inconnu, rien retiré", len(pilot.pending_messages()) == 1)
pilot.message_sent(PM[0]["id"])
check("file : retirée une fois l'envoi accepté", pilot.pending_messages() == [])
recharger()
check("file : le retrait est écrit dans pilot.json (pas de renvoi après redémarrage)", pilot.pending_messages() == [])
for i in range(pilot.MSGS_MAX + 5):
    pilot._say(f"alerte {i}")
check("file : bornée (M11), les plus récentes gardées", len(pilot.pending_messages()) == pilot.MSGS_MAX
      and pilot.pending_messages()[-1]["text"] == f"alerte {pilot.MSGS_MAX + 4}")
os.environ["INFRADASH_STAGING"] = "1"
check("file : instance de test, rien à envoyer", pilot.pending_messages() == [])
os.environ.pop("INFRADASH_STAGING")
pilot.take_messages()
with open(pilot.FILE) as f:
    d = json.load(f)
d["msgs"] = [{"id": "zz", "text": "x", "t": 1.0}, "pas un dict", {"id": "0123456789ab", "text": 5, "t": 1.0},
             {"id": "0123456789ab", "text": "bonne", "t": H[0]}]
with open(pilot.FILE, "w") as f:
    json.dump(d, f)
recharger()
check("file : entrées mal formées de pilot.json écartées", [m["text"] for m in pilot.pending_messages()] == ["bonne"])
pilot.take_messages()

# messages : ni adresse IP, ni commande, ni ligne de log
a_neuf("autonome")
monde([item()])
pilot.run()
AG.entries[-1]["title"] = "Redémarrer 192.168.2.3 docker restart forgejo"
AG.entries[-1]["detail"] = "erreur ssh root@192.168.2.3 : docker restart forgejo"
AG.finir("échec", launched=True)
H[0] += 60
pilot.run()
msgs = pilot.take_messages()
check("messages : un message de disjonction", len(msgs) == 1)
check("messages : sans adresse IP ni commande", not any(re.search(r"\d+\.\d+\.\d+\.\d+|docker|ssh|sudo", m) for m in msgs))


# ------------------------------------------------------------------------------------------------------- enquête (tâche 5)
CTS = [{"name": "forgejo", "state": "running", "health": "unhealthy", "image": "codeberg.org/forgejo/forgejo:9", "restarts": 4,
        "started": "2026-12-03T01:02:03Z"}, {"name": "sain", "state": "running", "health": "healthy", "image": "x"}]
DOUZE = [f"ligne {i} error" for i in range(12)]
r = pilot_enquete.enquete("nas", "forgejo", T0, CTS, {}, fetch_logs=lambda n: list(DOUZE))
check("enquête : champs du relevé", set(r) == {"t", "host", "name", "state", "health", "restarts", "image", "since", "logs", "contexte"}
      and r["state"] == "running" and r["health"] == "unhealthy" and r["restarts"] == 4 and r["since"] == "2026-12-03T01:02:03Z"
      and r["image"].endswith("forgejo:9") and r["t"] == T0 and r["host"] == "nas" and r["name"] == "forgejo")
check("enquête : 12 lignes, 8 gardées", r["logs"] == DOUZE[:pilot.ENQUETE_LINES] and len(r["logs"]) == 8)
r = pilot_enquete.enquete("nas", "forgejo", T0, CTS, {}, fetch_logs=lambda n: ["login password=secret ok", "x" * 500])
check("enquête : secret expurgé", "secret" not in r["logs"][0] and "password" in r["logs"][0])
check("enquête : ligne coupée à 300 caractères", len(r["logs"][1]) == 300)
r = pilot_enquete.enquete("nas", "forgejo", T0, CTS, {}, fetch_logs=lambda n: [3, None, "a"])
check("enquête : ligne non texte gardée comme donnée (chaîne)", all(isinstance(x, str) for x in r["logs"]))


def _boum(n):
    raise OSError("Loki muet")


r = pilot_enquete.enquete("nas", "forgejo", T0, CTS, {}, fetch_logs=_boum)
check("enquête : Loki en erreur, logs vides et « Logs indisponibles »", r["logs"] == [] and "Logs indisponibles" in r["contexte"])
r = pilot_enquete.enquete("nas", "forgejo", T0, CTS, {}, fetch_logs=lambda n: "pas une liste")
check("enquête : retour de forme inattendue, logs vides et « Logs indisponibles »", r["logs"] == [] and "Logs indisponibles" in r["contexte"])
r = pilot_enquete.enquete("nas", "fantome", T0, CTS, {}, fetch_logs=lambda n: [])
check("enquête : conteneur absent, état « inconnu » et clés à None", r["state"] == "inconnu" and r["health"] is None and r["restarts"] is None
      and r["image"] is None and r["since"] is None)
r = pilot_enquete.enquete("nas", "forgejo", T0, None, None, fetch_logs=lambda n: [])
check("enquête : relevé et contexte absents, sans exception", r["state"] == "inconnu")
r = pilot_enquete.enquete("nas", "sain", T0, CTS, {}, fetch_logs=lambda n: [])
check("enquête : clés manquantes (restarts, started) à None", r["restarts"] is None and r["since"] is None and r["health"] == "healthy")
r = pilot_enquete.enquete("nas", "forgejo", T0, CTS, {"job_now": "Mover Unraid", "parity": "en cours", "mass": True}, fetch_logs=lambda n: ["a"])
check("enquête : contexte repris (tâche, parité, épisode collectif)", any("Mover Unraid" in x for x in r["contexte"])
      and any("parité" in x.lower() and "en cours" in x for x in r["contexte"]) and any("collectif" in x for x in r["contexte"]))
r = pilot_enquete.enquete("homelab", "forgejo", T0, CTS, {"job_now": None, "parity": "inconnu", "mass": False}, fetch_logs=lambda n: ["a"])
check("enquête : rien à dire, contexte vide", r["contexte"] == [])

# journal : l'enquête est jointe à chaque nouvelle ligne, sans appel à Loki sous le verrou
APPELS_LOGS = []


def _logs_temoin(nom):
    APPELS_LOGS.append((nom, pilot._mx._is_owned()))
    return ["erreur A", "token=abcdef12345 refusé"]


pilot._fetch_logs = _logs_temoin
a_neuf("ombre")
monde([item()])
STATE.set("live", "nas_containers", CTS)
pilot.run()
L = lignes()
check("journal : enquête jointe à la nouvelle ligne", len(L) == 1 and L[0]["enquete"]["name"] == "forgejo" and L[0]["enquete"]["state"] == "running"
      and L[0]["enquete"]["logs"][0] == "erreur A")
check("journal : enquête expurgée", "abcdef12345" not in json.dumps(L[0]["enquete"]))
check("enquête : Loki appelé hors du verrou du pilote", len(APPELS_LOGS) == 1 and APPELS_LOGS[0][1] is False)
passe(2)
check("journal : pas de nouvelle ligne, pas de nouvel appel Loki", len(lignes()) == 1 and len(APPELS_LOGS) == 1)
check("enquête : jamais dans les messages Telegram", pilot.take_messages() == [])
pilot._fetch_logs = _boum
monde([item("autre")], jobs={"nas": [{"start": H[0] - 60, "end": H[0] + 600, "title": "Mover Unraid"}]}, cts={})
pilot.run()
L = lignes()
check("journal : Loki muet, ligne écrite quand même avec « Logs indisponibles »",
      L[-1]["name"] == "autre" and L[-1]["enquete"]["logs"] == [] and "Logs indisponibles" in L[-1]["enquete"]["contexte"]
      and L[-1]["enquete"]["state"] == "inconnu" and any("Mover Unraid" in x for x in L[-1]["enquete"]["contexte"]))
pilot._fetch_logs = _logs_temoin
_enq0 = pilot_enquete.enquete
pilot_enquete.enquete = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("bug"))
a_neuf("ombre")
monde([item()])
pilot.run()
pilot_enquete.enquete = _enq0
check("journal : enquête qui lève, ligne écrite avec enquete à None", len(lignes()) == 1 and lignes()[0]["enquete"] is None)

# Loki muet pendant un passage : un seul appel raté, les suivants sautés
a_neuf("ombre")
muet = []
pilot._fetch_logs = lambda n: (muet.append(n), _boum(n))
monde([item("a1"), item("a2"), item("a3")])
pilot.run()
check("Loki muet : une seule tentative par passage", muet == ["a1"] and len(lignes()) == 3
      and all("Logs indisponibles" in x["enquete"]["contexte"] for x in lignes()))
pilot._fetch_logs = _logs_temoin


# boucles de redémarrage : une enquête seule, pas de décision, pas de dépôt
def boucle(nom, fin, host="nas", n=4):
    for i in range(n):
        STATE.events.append({"t": fin - (n - 1 - i) * 120, "level": "warn", "host": host, "title": f"{nom} a redémarré", "detail": "", "kind": "container"})


a_neuf("autonome")
APPELS_LOGS.clear()
monde([])
STATE.set("live", "nas_containers", CTS)
boucle("forgejo", H[0] - 60)
pilot.run()
EQ = pilot.public()["enquetes"]
check("boucle : une enquête rangée et exposée", len(EQ) == 1 and EQ[0]["name"] == "forgejo" and EQ[0]["host"] == "nas" and EQ[0]["state"] == "running")
check("boucle : la boucle est dite dans le contexte", any("redémarrages" in x for x in EQ[0]["contexte"]))
check("boucle : aucun appel à approve, aucune ligne de journal, aucun message", AG.appels == [] and lignes() == [] and pilot.take_messages() == [])
passe(1, pas=600)
check("boucle : 10 minutes plus tard, pas de doublon", len(pilot.public()["enquetes"]) == 1 and len(APPELS_LOGS) == 1)
H[0] += pilot.ENQUETE_GAP_S - 600 + 1
monde([])
boucle("forgejo", H[0] - 60)
pilot.run()
check("boucle : 6 h 01 plus tard, une nouvelle enquête", len(pilot.public()["enquetes"]) == 2 and len(APPELS_LOGS) == 2)
check("boucle : toujours aucun dépôt", AG.appels == [] and pilot.take_messages() == [])
recharger()
pilot._load()
check("boucle : enquêtes relues de pilot.json", len(pilot._P["enquetes"]) == 2 and pilot._P["enquetes"][0]["logs"][0] == "erreur A")
check("boucle : STATE publié avec les enquêtes", len(STATE.get("derived", "pilot")["enquetes"]) == 2)

# deux boucles distinctes, homelab ignoré, borne de 30
a_neuf("ombre")
STATE.events.clear()
monde([])
boucle("a", H[0] - 60)
boucle("b", H[0] - 60)
boucle("c", H[0] - 60, host="homelab")
pilot.run()
check("boucles : une enquête par conteneur du NAS, homelab ignoré", sorted(e["name"] for e in pilot.public()["enquetes"]) == ["a", "b"])
with pilot._mx:
    pilot._P["enquetes"] = [{"t": H[0] - 1e6 + i, "host": "nas", "name": f"n{i}", "state": "x", "health": None, "restarts": None, "image": None,
                             "since": None, "logs": [], "contexte": []} for i in range(40)]
STATE.events.clear()
monde([])
boucle("nouveau", H[0] - 60)
pilot.run()
check("enquêtes : bornées à 30, la plus récente gardée", len(pilot._P["enquetes"]) == 30 and pilot._P["enquetes"][-1]["name"] == "nouveau")

# enquêtes mal formées dans pilot.json : écartées
with open(pilot.FILE) as f:
    d = json.load(f)
d["enquetes"] = [{"t": "x"}, 3, {"t": 5.0, "host": "nas", "name": "ok", "logs": ["a", 2], "contexte": []},
                 {"t": 6.0, "host": "nas", "name": "ok2", "state": "running", "health": None, "restarts": None, "image": None, "since": None,
                  "logs": ["a"], "contexte": ["b"]}]
with open(pilot.FILE, "w") as f:
    json.dump(d, f)
recharger()
pilot._load()
check("pilot.json : enquêtes mal formées écartées, bien formée gardée", [e["name"] for e in pilot._P["enquetes"]] == ["ok2"])
with open(pilot.FILE) as f:
    d = json.load(f)
d["enquetes"] = "pas une liste"
with open(pilot.FILE, "w") as f:
    json.dump(d, f)
recharger()
pilot._load()
check("pilot.json : enquetes de forme inattendue, liste vide", pilot._P["enquetes"] == [])
STATE.events.clear()

# ------------------------------------------------------------------------------------------------ maj_images ignorée par la boucle (tâche 1)
# Depuis la tâche 5, la classe décide de 20 h à 23 h : ce passage est fait l'après-midi (heure locale fixée), hors plage.
H[0] = ts(2026, 12, 3, 15, 0)
a_neuf("autonome")
_mm = {"id": "mmaj", "classe": "maj_images", "mode": "autonome", "signed": H[0], "expires": H[0] + 90 * J}
_mm["mac"] = pilot.mandate_seal(_mm, pilot.mandate_key())
pilot.class_state("maj_images")
with pilot._mx:
    pilot._P["classes"]["maj_images"].update(mode="autonome", mandate=_mm, tripped_at=None, mode_since=H[0] - J, shadow_since=H[0] - 30 * J)
    pilot._save()
_maj_el = un(maj("nas:outil"))
check("boucle maj_images : élément de la classe, mandat autonome valide (le test n'est pas vide)",
      pilot.class_of(_maj_el) == "maj_images" and pilot.mandate_ok("maj_images", "mmaj", H[0])[0])
monde([_maj_el])
pilot.run()
check("boucle maj_images : aucun appel à l'agenda", AG.appels == [])
check("boucle maj_images : aucune ligne de journal", lignes() == [])
check("boucle maj_images : aucun préavis", pilot._P["notices"] == {})
monde([_maj_el, item()])
pilot.run()
check("boucle maj_images : le redémarrage du même passage reste déposé, la mise à jour jamais",
      [a["item_id"] for a in AG.appels] == ["restart:nas:forgejo"] and [x["item_id"] for x in lignes()] == ["restart:nas:forgejo"])

# ------------------------------------------------------------------------------------------------ maj_maison ignorée par la boucle (projet 3a, tâche 1)
# Hors de la plage du soir, un élément de la classe maj_maison n'est ni journalisé ni déposé, même mandat autonome valide. Depuis la
# tâche 4, le soir (21 h), il est décidé : projet absent du relevé, pas de créneau proposé, jamais « lancer », toujours aucun dépôt.
for _h in (15, 21):
    H[0] = ts(2026, 12, 3, _h, 0)
    a_neuf("autonome")
    _mmm = {"id": "mmai", "classe": "maj_maison", "mode": "autonome", "signed": H[0], "expires": H[0] + 90 * J}
    _mmm["mac"] = pilot.mandate_seal(_mmm, pilot.mandate_key())
    pilot.class_state("maj_maison")
    with pilot._mx:
        pilot._P["classes"]["maj_maison"].update(mode="autonome", mandate=_mmm, tripped_at=None, mode_since=H[0] - J,
                                                 shadow_since=H[0] - 30 * J)
        pilot._save()
    _mai_el = un(mai("nas:m1"))
    check(f"boucle maj_maison ({_h} h) : élément de la classe, mandat autonome valide (le test n'est pas vide)",
          pilot.class_of(_mai_el) == "maj_maison" and pilot.mandate_ok("maj_maison", "mmai", H[0])[0])
    monde([_mai_el])
    pilot.run()
    _lm = [(x["item_id"], x["verdict"]) for x in lignes() if x.get("classe") == "maj_maison"]
    check(f"boucle maj_maison ({_h} h) : aucun appel à l'agenda, aucun préavis, journal "
          + ("vide (hors plage)" if _h == 15 else "d'une ligne sans « lancer » (projet absent du relevé, pas de créneau)"),
          AG.appels == [] and pilot._P["notices"] == {} and len(lignes()) == len(_lm)
          and (_lm == [] if _h == 15 else (len(_lm) == 1 and _lm[0][0] == "nas:m1" and _lm[0][1] != "lancer")))
    monde([_mai_el, item()])
    pilot.run()
    check(f"boucle maj_maison ({_h} h) : le redémarrage du même passage reste déposé, la reconstruction jamais",
          [a["item_id"] for a in AG.appels] == ["restart:nas:forgejo"]
          and ([x["item_id"] for x in lignes()] == ["restart:nas:forgejo"] if _h == 15   # hors plage : toute ligne est le redémarrage
               else [x["item_id"] for x in lignes() if x.get("classe") == "redemarrage"] == ["restart:nas:forgejo"]))


# ------------------------------------------------------------------------------------------------ boucle du soir de maj_images (tâche 5)
# Horloge du test réglée sur des heures locales (fuseau de maint) ; plan de correction, relevé du NAS et agenda écrits à la main.
class TemoinMaj(Temoin):
    """Agenda remplacé pour les mises à jour : créneau sur le NAS à l'heure demandée, classe maj_images, actions exposées.
    `refus` : rend ok False ; `leve` : lève ; `pendant` : appelé pendant approve (témoin de l'écriture d'intention)."""

    def __init__(self):
        super().__init__()
        self.refus = self.leve = False
        self.pendant = None
        self.actions_vues = []

    def approve(self, item_id, slot=None, start=None, now=False, pin=None, ip="", via=None, proposed=False, actions=None):
        self.appels.append({"item_id": item_id, "start": start, "via": via, "proposed": proposed, "slot": slot, "now": now})
        self.actions_vues.append(actions)
        if self.pendant:
            self.pendant()
        if self.leve:
            raise RuntimeError("agenda en panne")
        if self.refus:
            return {"ok": False, "error": "refusé"}
        it = next(i for i in STATE.get("slow", "maint")["items"] if i["id"] == item_id)
        if actions is not None and sorted(set(actions)) != sorted(set(it["actions"])):   # comme l'agenda (I1) : élément relu changé
            return {"ok": False, "error": "contenu changé"}
        # classe du créneau : celle de l'élément (projet 3a : nas-custom et lot build → maj_maison), comme l'agenda la relit
        classe = "maj_maison" if it.get("kind") == "nas-custom" or str(it["id"]).startswith("lot:nas:build:") else "maj_images"
        e = {"id": f"e{len(self.appels)}", "item_id": item_id, "host": "nas", "title": it["title"], "origin": "pilote", "status": "planifié",
             "start": start, "created": H[0], "actions": list(it["actions"]),
             "mandate": {"id": (pilot.class_state(classe)["mandate"] or {}).get("id"), "classe": classe}}
        self.entries.append(e)
        return {"ok": True, "entry": dict(e)}


def mandat_maj(mode, bot=True):
    """État remis à zéro (redemarrage en ombre) ; maj_images dans `mode`, avec un mandat scellé valide hors ombre."""
    global AG
    a_neuf("ombre", bot=bot)
    AG = TemoinMaj()
    pilot.class_state("maj_images")
    with pilot._mx:
        if mode == "ombre":
            pilot._P["classes"]["maj_images"].update(mode="ombre", mandate=None, tripped_at=None)
        else:
            m = {"id": "mm" + mode[:3], "classe": "maj_images", "mode": mode, "signed": H[0], "expires": H[0] + 90 * J}
            m["mac"] = pilot.mandate_seal(m, pilot.mandate_key())
            pilot._P["classes"]["maj_images"].update(mode=mode, mandate=m, tripped_at=None, mode_since=H[0] - J, shadow_since=H[0] - 30 * J)
        pilot._save()


def soir(h, m=0, jour=3):
    H[0] = ts(2026, 12, jour, h, m)


def creneau(*a):
    s = ts(*a)
    return {"start": s, "end": s + 900, "score": 0.1, "label": "x", "reasons": []}


def avec(it, *slots):
    """Élément avec ses créneaux proposés (par défaut 03 h 10 la nuit du 3 au 4) et une confiance normale."""
    return dict(it, slots=list(slots) or [creneau(2026, 12, 4, 3, 10)], confidence="normale")


def releve(*projets):
    return [ct(f"{p}-app-1", p, "app", workdir=f"/mnt/user/appdata/{p}") for p in projets]


def monde_maj(items, projets=("outil",), cts=None):
    monde(items, cts={"nas": cts if cts is not None else releve(*projets), "homelab": []})


def lmaj():
    return [x for x in lignes() if x.get("classe") == "maj_images"]


def nuit(d="2026-12-03"):
    return pilot._P["nights"].get(d)


def ombre(d="2026-12-03", c="maj_images"):
    """Élément d'ombre de la soirée pour la classe `c` (projet 3a, tâche 4 : une classe en ombre ne prend jamais la nuit commune)."""
    return (pilot._P["ombres"].get(d) or {}).get(c)


def tourne(items, projets=("outil",), cts=None):
    monde_maj(items, projets, cts)
    pilot.run()


T310 = ts(2026, 12, 4, 3, 10)
MA = [maj("nas:outil")]
E1 = avec(un(*MA))
K1 = pilot.item_key(E1)
check("soir : réglages par classe (préavis, opposition) et marge minimale",
      (pilot.CLASSES["redemarrage"]["preavis_s"], pilot.CLASSES["redemarrage"]["oppose_s"]) == (900, 86400)
      and (pilot.CLASSES["maj_images"]["preavis_s"], pilot.CLASSES["maj_images"]["oppose_s"]) == (10800, 604800) and pilot.MAJ_MIN_LEAD_S == 1800)
soir(20, 5)
check("soir : élément de départ dans la classe, créneau de cette nuit",
      pilot.class_of(E1, MA) == "maj_images" and pilot.night_slot(E1, datetime.fromtimestamp(H[0], TZ)) == T310 and K1.startswith("maj:"))

# ombre à 20 h 05
mandat_maj("ombre")
tourne([E1])
L = lmaj()
check("soir ombre : une ligne « aurait lancé » avec le créneau", len(L) == 1 and L[0]["verdict"] == "lancer" and "aurait lancé" in L[0]["raison"]
      and "03 h 10" in L[0]["raison"] and L[0]["mode"] == "ombre" and L[0]["item_id"] == E1["id"] and L[0]["key"] == K1)
check("soir ombre : aucun appel à l'agenda, aucun préavis", AG.appels == [] and pilot._P["notices"] == {} and pilot.pending_notices() == [])
_n = ombre()
check("soir ombre : élément retenu pour la soirée (clé, actions, créneau), non déposé",
      _n is not None and _n["key"] == K1 and _n["actions"] == ["nas:outil"] and _n["slot"] == T310 and _n["deposited"] is False)
check("soir ombre : la nuit commune n'est pas prise (projet 3a, tâche 4)", nuit() is None)
soir(20, 6)
tourne([E1])
check("soir ombre : pas de seconde ligne au passage suivant", len(lmaj()) == 1)
_P5 = {c["id"]: c for c in pilot.public()["classes"]}
check("public : tonight de maj_images (titre, créneau, non déposé), pas de tonight pour redemarrage",
      _P5["maj_images"]["tonight"] == {"title": E1["title"], "slot": T310, "deposited": False} and "tonight" not in _P5["redemarrage"])
soir(14, 0, jour=4)
tourne([E1])
check("public : tonight vide le lendemain après-midi", {c["id"]: c for c in pilot.public()["classes"]}["maj_images"]["tonight"] is None)

# 19 h 59 et 23 h 00 : aucune décision, dans tous les modes
for _mode in ("ombre", "préavis", "autonome"):
    for _h, _m in ((19, 59), (23, 0)):
        soir(_h, _m)
        mandat_maj(_mode)
        tourne([E1])
        tourne([E1])
        check(f"soir {_mode} : {_h} h {_m:02d}, aucune ligne, aucun préavis, aucun dépôt, rien retenu",
              lmaj() == [] and AG.appels == [] and pilot._P["notices"] == {} and pilot._P["nights"] == {})

# deux éléments éligibles : un seul retenu, choix stable
soir(20, 5)
mandat_maj("ombre")
_deux = construire(maj("nas:outil"), maj("nas:autre"))
EA, EB = avec(_deux["nas:outil"]), avec(_deux["nas:autre"], creneau(2026, 12, 4, 4, 10))
tourne([EA, EB], ("outil", "autre"))
L = lmaj()
check("deux éligibles : le premier du plan retenu, l'autre attend", [(x["item_id"], x["verdict"]) for x in L]
      == [("nas:outil", "lancer"), ("nas:autre", "attendre")] and "déjà retenu" in L[1]["raison"] and ombre()["key"] == pilot.item_key(EA))
for _i in range(10):
    H[0] += 60
    tourne([EA, EB] if _i < 5 else [EB, EA], ("outil", "autre"))   # ordre du plan inversé à mi-parcours : le choix de la soirée tient
check("deux éligibles : choix stable sur 10 passages (ordre du plan changé compris)", len(lmaj()) == 2 and ombre()["key"] == pilot.item_key(EA))

# autonome : un dépôt à l'heure annoncée
soir(20, 5)
mandat_maj("autonome")
tourne([E1])
check("autonome : un appel à approve, à l'heure du créneau, proposed, via pilote",
      len(AG.appels) == 1 and AG.appels[0] == {"item_id": E1["id"], "start": T310, "via": "pilote", "proposed": True, "slot": None, "now": False})
check("autonome : soirée marquée déposée", nuit()["deposited"] is True and nuit()["key"] == K1)
check("I1 : le pilote passe à l'agenda les actions de l'élément décidé", AG.actions_vues == [list(E1["actions"])])
check("autonome : journal « lancer » avec le créneau", lmaj()[-1]["verdict"] == "lancer" and "03 h 10" in lmaj()[-1]["raison"])
for _i in range(3):
    H[0] += 60
    tourne([E1])
check("autonome : second passage, pas de second dépôt", len(AG.appels) == 1)
AG.entries[-1]["status"] = "annulé"   # annulé dans l'app : la nuit reste prise
soir(21, 0)
tourne([E1])
check("autonome : créneau annulé, pas de nouveau dépôt la même nuit", len(AG.appels) == 1)
with pilot._mx:
    pilot._P["nights"] = {}   # mémoire de la soirée perdue : l'agenda montre encore le dépôt de la classe cette nuit
soir(21, 10)
tourne([E1])
check("autonome : mémoire de soirée perdue, le créneau annulé de cette nuit suffit à ne pas redéposer", len(AG.appels) == 1)
_E2 = [maj("nas:autre")]
soir(21, 30)
_EB = avec(un(*_E2), creneau(2026, 12, 4, 4, 10))
tourne([_EB], ("autre",))
check("autonome : un autre élément n'est pas déposé la même nuit", len(AG.appels) == 1)
un(*MA)
soir(20, 5, jour=4)
tourne([avec(E1, creneau(2026, 12, 5, 3, 10))])
check("autonome : le lendemain soir, nouveau dépôt possible", len(AG.appels) == 2 and AG.appels[1]["start"] == ts(2026, 12, 5, 3, 10)
      and nuit("2026-12-04")["deposited"] is True)

# I1 : même identifiant, contenu recalculé entre la décision (instantané du pilote) et le dépôt (relecture de l'agenda)
mandat_maj("autonome")
soir(20, 5)
monde_maj([dict(E1, actions=["nas:autre"], titles=["Mettre à jour autre"])])
with pilot._mx:
    pilot._P["nights"] = {"2026-12-03": {"key": K1, "actions": list(E1["actions"]), "slot": T310, "deposited": False, "title": E1["title"]}}
    pilot._save()
pilot._deposit_maj(E1, K1, "2026-12-03", H[0], "autonome")
check("I1 : plan changé entre la décision et le dépôt : pas de dépôt, soirée non marquée déposée",
      AG.actions_vues == [list(E1["actions"])] and AG.entries == [] and nuit()["deposited"] is False)

# écriture d'intention : nights sur disque avant approve
soir(20, 5)
mandat_maj("autonome")
_vu = []


def _relire():
    with open(pilot.FILE) as f:
        _vu.append(json.load(f).get("nights", {}).get("2026-12-03"))


AG.pendant = _relire
tourne([E1])
check("intention : nights écrit sur disque avant l'appel à approve (clé, actions, créneau)",
      len(_vu) == 1 and _vu[0] is not None and _vu[0]["key"] == K1 and _vu[0]["actions"] == ["nas:outil"] and _vu[0]["slot"] == T310)
mandat_maj("autonome")
_sv = pilot._save
pilot._save = lambda: False
try:
    tourne([E1])
finally:
    pilot._save = _sv
check("intention : écriture impossible, aucun appel à approve", AG.appels == [])

# approve qui refuse ou qui lève : pas de boucle de dépôts, essai compté
for _quoi in ("refus", "leve"):
    soir(20, 5)
    mandat_maj("autonome")
    setattr(AG, _quoi, True)
    tourne([E1])
    for _i in range(10):
        H[0] += 60
        tourne([E1])
    _it = pilot._P["items"].get(K1) or {}
    check(f"approve {_quoi} : un seul appel en 10 passages, essai compté sous la clé, report", len(AG.appels) == 1
          and len(_it.get("tries") or []) == 1 and _it.get("skip_until", 0) > H[0] and E1["id"] not in pilot._P["items"])
    pilot.take_messages()

# préavis : 3 h après l'envoi réel
soir(20, 0)
mandat_maj("préavis")
tourne([E1])
N1 = pilot.pending_notices()
check("préavis : un préavis à envoyer, aucun dépôt", len(N1) == 1 and AG.appels == [])
check("préavis : forme (item_id = clé, classe, slot, at = maintenant + 3 h)",
      set(N1[0]) == {"item_id", "tok", "title", "host", "classe", "at", "slot"} and N1[0]["item_id"] == K1 and N1[0]["classe"] == "maj_images"
      and N1[0]["slot"] == T310 and N1[0]["at"] == H[0] + 10800 and N1[0]["host"] == "nas")
for _i in range(4):
    H[0] += 60
    tourne([E1])
check("préavis : rien avant l'envoi", AG.appels == [] and len(pilot.pending_notices()) == 1)
pilot.notice_sent(K1, H[0])
T_ENV = H[0]
check("préavis : envoyé, plus à envoyer", pilot.pending_notices() == [])
_nl = len(lmaj())
H[0] = T_ENV + 3600
tourne([E1])
H[0] = T_ENV + 3 * 3600 - 60
tourne([E1])
check("préavis : rien à 2 h 59 après l'envoi", AG.appels == [])
recharger()   # redémarrage du dashboard pendant le préavis
H[0] = T_ENV + 3 * 3600 + 60
tourne([E1])
check("préavis : déposé à 3 h 01 (après 23 h), à l'heure annoncée", len(AG.appels) == 1
      and AG.appels[0]["start"] == T310 and AG.appels[0]["proposed"] is True and AG.appels[0]["via"] == "pilote")
check("préavis : retiré après dépôt, soirée déposée", pilot._P["notices"] == {} and nuit()["deposited"] is True)
check("préavis : aucune ligne de journal après 23 h", len(lmaj()) == _nl)

# public : échéance d'un préavis envoyé, avec le délai de sa classe
soir(20, 0)
mandat_maj("préavis")
tourne([E1])
pilot.notice_sent(K1, H[0])
_pn = pilot.public()["notices"]
check("public : échéance du préavis = envoi + 3 h", len(_pn) == 1 and _pn[0]["at"] == H[0] + 10800 and _pn[0]["item_id"] == K1)

# opposition : 7 jours
soir(20, 0)
mandat_maj("préavis")
tourne([E1])
_tok = pilot.pending_notices()[0]["tok"]
pilot.notice_sent(K1, H[0])
STATE.events.clear()
r = pilot.oppose(_tok)
check("opposition : acceptée", r["ok"] is True and pilot._P["notices"] == {})
check("opposition : bloque la clé 7 jours", abs(pilot._P["items"][K1]["skip_until"] - (H[0] + 7 * J)) < 1)
check("opposition : événement « 7 jours »", any("7 jours" in e.get("detail", "") for e in evenements("opposition")))
H[0] += 3 * 3600 + 60
tourne([E1])
check("opposition : rien à l'échéance", AG.appels == [])
soir(20, 5, jour=9)
tourne([avec(E1, creneau(2026, 12, 10, 3, 10))])
check("opposition : rien pendant 7 jours", AG.appels == [] and pilot.pending_notices() == [])
soir(20, 5, jour=10)
tourne([avec(E1, creneau(2026, 12, 11, 3, 10))])
check("opposition : de nouveau candidat après 7 jours (nouveau préavis)", AG.appels == [] and len(pilot.pending_notices()) == 1
      and pilot.pending_notices()[0]["tok"] != _tok)

# contenu du lot changé avant le dépôt
_lot2 = [maj("nas:a1", priority="basse"), maj("nas:a2", priority="basse")]
LOT = avec(construire(*_lot2)["lot:nas:app:1"])
soir(20, 5)
mandat_maj("préavis")
tourne([LOT], ("a1", "a2"))
check("lot : préavis créé pour le lot", len(pilot.pending_notices()) == 1 and pilot.pending_notices()[0]["item_id"] == pilot.item_key(LOT))
pilot.notice_sent(pilot.item_key(LOT), H[0])
_lot3 = _lot2 + [maj("nas:a3", priority="basse")]
LOT3 = avec(construire(*_lot3)["lot:nas:app:1"])
check("lot : même identifiant, autre contenu, autre clé", LOT3["id"] == LOT["id"] and pilot.item_key(LOT3) != pilot.item_key(LOT))
H[0] += 3 * 3600 + 60
tourne([LOT3], ("a1", "a2", "a3"))
check("lot : contenu changé, pas de dépôt, préavis retiré", AG.appels == [] and pilot._P["notices"] == {} and pilot.pending_notices() == [])
check("lot : soirée libérée", nuit() is None)

# créneau disparu des propositions avant le dépôt
un(*MA)
soir(20, 5)
mandat_maj("préavis")
tourne([E1])
pilot.notice_sent(K1, H[0])
_nl = len(lmaj())
H[0] += 3 * 3600 + 60
tourne([avec(E1, creneau(2026, 12, 4, 4, 10))])
check("créneau disparu : pas de dépôt, préavis retiré", AG.appels == [] and pilot._P["notices"] == {})
check("créneau disparu : aucune ligne de journal après 23 h (verdict pourtant changé)", len(lmaj()) == _nl)

# marge de 30 min au moment du dépôt
soir(20, 30)
mandat_maj("préavis")
E010 = avec(E1, creneau(2026, 12, 4, 0, 10))
tourne([E010])
check("marge : préavis créé à 20 h 30 pour 00 h 10", len(pilot.pending_notices()) == 1)
soir(22, 50)
pilot.notice_sent(K1, H[0])   # envoi tardif (bot muet jusque-là), sans passage entre les deux
soir(22, 51)
tourne([E010])
H[0] = ts(2026, 12, 4, 1, 51)
tourne([E010])
check("marge : préavis envoyé à 22 h 50 pour 00 h 10, abandonné", AG.appels == [] and pilot._P["notices"] == {})
soir(20, 30)
mandat_maj("préavis")
E020 = avec(E1, creneau(2026, 12, 4, 0, 20))
tourne([E020])
soir(21, 0)
pilot.notice_sent(K1, H[0])
H[0] = ts(2026, 12, 4, 0, 0)
tourne([E020])
check("marge : dépôt possible 20 min seulement avant le créneau, abandonné", AG.appels == [] and pilot._P["notices"] == {} and nuit() is None)
soir(20, 30)
mandat_maj("préavis")
tourne([E020])
soir(20, 31)
pilot.notice_sent(K1, H[0])
H[0] += 3 * 3600 + 30
tourne([E020])
check("marge : 48 min avant le créneau, déposé", len(AG.appels) == 1 and AG.appels[0]["start"] == ts(2026, 12, 4, 0, 20))
soir(20, 30)
mandat_maj("préavis")
tourne([E010])
soir(21, 0)
tourne([E010])
check("marge : préavis pas encore envoyé et déjà trop tard (21 h + 3 h 30 > 00 h 10) : retiré avant l'envoi",
      pilot.pending_notices() == [] and pilot._P["notices"] == {})
soir(21, 0)
mandat_maj("préavis")
tourne([E010])
check("marge : pas de préavis créé quand il ne peut plus aboutir", pilot.pending_notices() == [] and AG.appels == [])
check("marge : en préavis, créneau trop proche pour un préavis de 3 h → « attendre » au journal, rien retenu",
      lmaj()[-1]["verdict"] == "attendre" and nuit() is None)
soir(22, 45)
mandat_maj("autonome")
tourne([avec(E1, creneau(2026, 12, 4, 0, 10))])
check("marge : en autonome, 1 h 25 avant le créneau → déposé", len(AG.appels) == 1)
# heure annoncée qui n'est plus slots[0] mais reste proposée : déposée à l'heure annoncée, avec sa propre marge de 30 min
soir(20, 30)
mandat_maj("préavis")
E_DEUX = avec(E1, creneau(2026, 12, 4, 0, 20), creneau(2026, 12, 4, 3, 10))
tourne([E_DEUX])
check("heure annoncée : préavis pour 00 h 20 (slots[0])", len(pilot.pending_notices()) == 1 and pilot.pending_notices()[0]["slot"] == ts(2026, 12, 4, 0, 20))
soir(21, 0)
pilot.notice_sent(K1, H[0])
H[0] = ts(2026, 12, 4, 0, 0)
tourne([avec(E1, creneau(2026, 12, 4, 3, 10), creneau(2026, 12, 4, 0, 20))])   # plan réordonné : 03 h 10 en tête, 00 h 20 toujours proposé
check("heure annoncée : 20 min avant elle, abandonnée même si slots[0] (03 h 10) serait possible", AG.appels == [] and pilot._P["notices"] == {})
soir(20, 5)
mandat_maj("préavis")
tourne([E1])
pilot.notice_sent(K1, H[0])
soir(21, 0)
tourne([avec(E1, creneau(2026, 12, 4, 4, 10), creneau(2026, 12, 4, 3, 10))])   # slots[0] change, l'heure annoncée reste proposée
check("heure annoncée : retenue inchangée quand slots[0] change", nuit()["slot"] == T310 and len(pilot._P["notices"]) == 1)
H[0] = ts(2026, 12, 3, 23, 6)
tourne([avec(E1, creneau(2026, 12, 4, 4, 10), creneau(2026, 12, 4, 3, 10))])
check("heure annoncée : dépôt à 03 h 10 (annoncée), pas à 04 h 10 (nouveau slots[0])", len(AG.appels) == 1 and AG.appels[0]["start"] == T310)

# arrêt d'urgence à 21 h
soir(20, 5)
mandat_maj("préavis")
tourne([E1])
pilot.notice_sent(K1, H[0])
soir(21, 0)
pilot.stop("test")
tourne([E1])
check("arrêt d'urgence à 21 h : préavis retiré", pilot._P["notices"] == {} and pilot.pending_notices() == [])
H[0] = ts(2026, 12, 3, 23, 6)
tourne([E1])
check("arrêt d'urgence : rien déposé", AG.appels == [])
pilot._STOP["mem"] = False
os.remove(pilot.STOP_FILE)
STATE.events.clear()


def _tonight():
    return next(c for c in pilot.public()["classes"] if c["id"] == "maj_images").get("tonight")


def _abandons():
    return [m["text"] for m in pilot._P["msgs"] if "n'aura pas lieu" in m["text"]]


# M5 : une opposition hors plage libère la soirée (jamais une soirée déjà déposée) ; l'arrêt d'urgence aussi
soir(20, 5)
mandat_maj("préavis")
tourne([E1])
_tok = pilot.pending_notices()[0]["tok"]
pilot.notice_sent(K1, H[0])
H[0] = ts(2026, 12, 3, 23, 30)
check("M5 : préparation, soirée retenue affichée", nuit() is not None and _tonight() is not None)
check("M5 : opposition à 23 h 30 acceptée", pilot.oppose(_tok)["ok"] is True)
check("M5 : opposition hors plage : soirée libérée, plus de « cette nuit »", nuit() is None and _tonight() is None)
check("M6 : opposition (décision de l'utilisateur) : aucun message d'abandon", _abandons() == [])
soir(20, 5)
mandat_maj("préavis")
with pilot._mx:
    pilot._P["nights"]["2026-12-03"] = {"key": K1, "actions": ["nas:outil"], "slot": T310, "deposited": True, "title": "x"}
    pilot._P["notices"][K1] = {"tok": "abcdef01", "created": H[0], "sent_t": H[0], "classe": "maj_images", "host": "nas", "name": "",
                               "title": "x", "slot": T310}
check("M5 : opposition sur une soirée déjà déposée : soirée gardée", pilot.oppose("abcdef01")["ok"] is True and nuit()["deposited"] is True)
soir(20, 5)
mandat_maj("préavis")
tourne([E1])
check("M5 : préparation arrêt, soirée retenue non déposée", nuit() is not None and nuit()["deposited"] is False)
pilot.stop("test")
check("M5 : arrêt d'urgence : soirée non déposée libérée", nuit() is None and _tonight() is None)
pilot._STOP["mem"] = False
os.remove(pilot.STOP_FILE)
soir(20, 5)
mandat_maj("autonome")
tourne([E1])
check("M5 : préparation, soirée déposée", nuit()["deposited"] is True)
pilot.stop("test")
check("M5 : arrêt d'urgence : soirée déposée gardée (écriture d'intention)", nuit() is not None and nuit()["deposited"] is True)
pilot._STOP["mem"] = False
os.remove(pilot.STOP_FILE)
STATE.events.clear()

# M6 : un préavis parti puis abandonné donne un message fixe, une seule fois ; rien pour un préavis jamais parti, rien en instance de test
soir(20, 30)
mandat_maj("préavis")
tourne([E020])
soir(21, 0)
pilot.notice_sent(K1, H[0])
H[0] = ts(2026, 12, 4, 0, 0)
tourne([E020])
check("M6 : préavis parti, abandonné faute de marge : un message", len(_abandons()) == 1 and AG.appels == [])
check("M6 : message fixe, sans titre, version, commande ni adresse",
      _abandons()[0] == pilot.MAJ_ABANDON_TXT and not re.search(r"outil|\d|docker|192", _abandons()[0]))
for _i in range(3):
    H[0] += 60
    tourne([E020])
check("M6 : une seule fois par préavis", len(_abandons()) == 1)
soir(20, 5)
mandat_maj("préavis")
construire(*_lot2)
tourne([LOT], ("a1", "a2"))
check("M6 : préparation, préavis du lot", len(pilot.pending_notices()) == 1)
pilot.notice_sent(pilot.item_key(LOT), H[0])
H[0] += 3 * 3600 + 60
construire(*_lot3)
tourne([LOT3], ("a1", "a2", "a3"))
check("M6 : préavis parti, lot changé (élément disparu) : un message", len(_abandons()) == 1 and AG.appels == [])
un(*MA)
soir(20, 5)
mandat_maj("préavis")
tourne([E1])
pilot.notice_sent(K1, H[0])
H[0] += 3 * 3600 + 60
AG.refus = True
tourne([E1])
check("M6 : préavis parti, dépôt refusé par l'agenda : un message", len(AG.appels) == 1 and len(_abandons()) == 1)
AG.refus = False
soir(20, 5)
mandat_maj("préavis")
tourne([E1])
pilot.notice_sent(K1, H[0])
soir(21, 0)
tourne([avec(E1, creneau(2026, 12, 4, 4, 10))])
check("M6 : préavis parti, heure annoncée plus proposée : un message", len(_abandons()) == 1 and pilot._P["notices"] == {})
soir(20, 5)
mandat_maj("préavis")
tourne([E1])
pilot.notice_sent(K1, H[0])
H[0] += 3 * 3600 + 60
tourne([E1])
check("M6 : préavis parti puis déposé : aucun message d'abandon", len(AG.appels) == 1 and _abandons() == [])
soir(20, 30)
mandat_maj("préavis")
tourne([E010])
soir(21, 0)
tourne([E010])
check("M6 : préavis jamais parti, retiré : aucun message", pilot._P["notices"] == {} and _abandons() == [])
soir(20, 30)
mandat_maj("préavis")
tourne([E020])
soir(21, 0)
pilot.notice_sent(K1, H[0])
os.environ["INFRADASH_STAGING"] = "1"
try:
    H[0] = ts(2026, 12, 4, 0, 0)
    tourne([E020])
finally:
    os.environ.pop("INFRADASH_STAGING")
check("M6 : instance de test : aucun message", _abandons() == [])

# instance de test : rien n'est déposé ni envoyé
for _mode in ("autonome", "préavis"):
    soir(20, 5)
    mandat_maj(_mode)
    os.environ["INFRADASH_STAGING"] = "1"
    _eff = pilot.effective_mode
    pilot.effective_mode = lambda c, now=None, _m=_mode: _m
    try:
        tourne([E1])
        H[0] = ts(2026, 12, 3, 23, 30)
        tourne([E1])
        _pend = pilot.pending_notices()
    finally:
        pilot.effective_mode = _eff
        os.environ.pop("INFRADASH_STAGING")
    check(f"instance de test ({_mode}) : aucun appel, aucun préavis", AG.appels == [] and _pend == [] and pilot._P["notices"] == {})

# préavis maj_images non envoyé à 23 h : retiré, jamais envoyé hors plage
soir(22, 30)
mandat_maj("préavis")
E_TARD = avec(E1, creneau(2026, 12, 4, 4, 10))
tourne([E_TARD])
check("hors plage : préavis créé à 22 h 30", len(pilot.pending_notices()) == 1)
H[0] = ts(2026, 12, 3, 23, 0)
check("hors plage : pending_notices ne rend rien à 23 h", pilot.pending_notices() == [])
tourne([E_TARD])
check("hors plage : préavis non envoyé retiré à 23 h, soirée libérée", pilot._P["notices"] == {} and nuit() is None)

# mémoire des soirées : entrées de plus de 7 jours purgées
soir(20, 5)
mandat_maj("ombre")
with pilot._mx:
    pilot._P["nights"] = {"2026-11-25": {"key": "maj:x", "actions": [], "slot": 1.0, "deposited": True},
                          "2026-11-27": {"key": "maj:y", "actions": [], "slot": 1.0, "deposited": False}}
tourne([E1])
check("nights : entrées de plus de 7 jours purgées, les autres gardées", sorted(pilot._P["nights"]) == ["2026-11-27"]
      and sorted(pilot._P["ombres"]) == ["2026-12-03"])

# relevé de santé : conteneur concerné unhealthy ou relevé de santé de plus de 150 s → attendre
soir(20, 5)
mandat_maj("autonome")
tourne([E1], cts=[ct("outil-app-1", "outil", "app", workdir="/mnt/user/appdata/outil", health="unhealthy")])
check("santé : conteneur concerné unhealthy, attendre, aucun dépôt", AG.appels == [] and lmaj()[-1]["verdict"] == "attendre")
mandat_maj("autonome")
monde_maj([E1])
STATE.set("live", "nas_containers_t", H[0] - 151)
pilot.run()
check("santé : relevé de santé de 151 s, attendre", AG.appels == [] and lmaj()[-1]["verdict"] == "attendre")
mandat_maj("autonome")
tourne([E1], cts=[ct("outil-app-1", "outil", "app", workdir="/mnt/user/appdata/outil"),
                  ct("outil-pg", "outil", "base", image="postgres:16", workdir="/mnt/user/appdata/outil")])
check("projet avec base dans le relevé : écarter, aucun dépôt", AG.appels == [] and lmaj()[-1]["verdict"] == "écarter")
# NAS déjà occupé cette nuit par un autre créneau (validé à la main) ; un créneau de demain après-midi ne compte pas
mandat_maj("autonome")
AG.entries.append({"id": "u1", "item_id": "nas:autre", "host": "nas", "title": "autre", "origin": "choisi", "status": "planifié",
                   "start": ts(2026, 12, 4, 2, 0), "created": H[0] - J, "actions": ["nas:autre"]})
tourne([E1])
check("NAS occupé cette nuit (créneau de l'utilisateur à 02 h) : attendre, aucun dépôt", AG.appels == [] and lmaj()[-1]["verdict"] == "attendre"
      and "NAS" in lmaj()[-1]["raison"])
AG.entries[-1]["start"] = ts(2026, 12, 4, 14, 0)
H[0] += 60
tourne([E1])
check("créneau de demain après-midi : la nuit reste libre, déposé", len(AG.appels) == 1)
# action retenue après un échec (30 jours)
mandat_maj("autonome")
with pilot._mx:
    pilot._P["holds"] = {"nas:outil": {"t": H[0] - 29 * J, "titre": "x"}}
tourne([E1])
check("retenue de 29 jours : écarter, aucun dépôt", AG.appels == [] and lmaj()[-1]["verdict"] == "écarter")
mandat_maj("autonome")
with pilot._mx:
    pilot._P["holds"] = {"nas:outil": {"t": H[0] - 31 * J, "titre": "x"}}
tourne([E1])
check("retenue de 31 jours : expirée, déposé", len(AG.appels) == 1)
# un élément que class_of refuse avec le plan (action absente du plan) n'est pas décidé
mandat_maj("autonome")
ACTS[:] = []
tourne([E1])
check("plan sans l'action : élément hors classe, ni ligne ni dépôt", AG.appels == [] and lmaj() == [])
un(*MA)

# redemarrage inchangé dans le même passage que maj_images
soir(20, 5)
mandat_maj("autonome")
tourne([E1, item()], cts=releve("outil") + [{"name": "forgejo", "state": "running", "health": "unhealthy"}])
check("même passage : redemarrage (en ombre) journalisé comme avant, la mise à jour déposée à l'heure annoncée",
      [(a["item_id"], a["proposed"]) for a in AG.appels] == [(E1["id"], True)]
      and [(x["item_id"], x["verdict"], x["mode"]) for x in lignes() if x.get("classe") == "redemarrage"]
      == [("restart:nas:forgejo", "lancer", "ombre")])
H[0] = time.time()
STATE.events.clear()
pilot.take_messages()

# ------------------------------------------------------------------------------------------------ correctif tour 1 de la tâche 5
un(*MA)
_deux = construire(maj("nas:outil"), maj("nas:autre"))
EA, EB = avec(_deux["nas:outil"]), avec(_deux["nas:autre"], creneau(2026, 12, 4, 4, 10))
KA = pilot.item_key(EA)


def tourne_vieux(items, projets):
    """Un passage où le relevé de santé du NAS a 151 s : « attendre » passager, sans rapport avec l'identité de l'élément."""
    monde_maj(items, projets)
    STATE.set("live", "nas_containers_t", H[0] - 151)
    pilot.run()


# 2. un « attendre » passager pendant le préavis ne change ni l'élément retenu ni le préavis
soir(20, 5)
mandat_maj("préavis")
tourne([EA, EB], ("outil", "autre"))
_tokA = pilot.pending_notices()[0]["tok"]
pilot.notice_sent(KA, H[0])
soir(20, 30)
tourne_vieux([EA, EB], ("outil", "autre"))
check("constat 2 : relevé de santé ancien pendant le préavis → « attendre » au journal",
      [x["verdict"] for x in lmaj() if x["key"] == KA][-1] == "attendre")
check("constat 2 : soirée et préavis gardés", nuit()["key"] == KA and KA in pilot._P["notices"] and pilot._P["notices"][KA]["tok"] == _tokA)
soir(20, 31)
tourne([EA, EB], ("outil", "autre"))
check("constat 2 : passage suivant, pas de deuxième préavis, pas de changement d'élément",
      pilot.pending_notices() == [] and list(pilot._P["notices"]) == [KA] and pilot._P["notices"][KA]["tok"] == _tokA
      and nuit()["key"] == KA and AG.appels == [])
H[0] = ts(2026, 12, 3, 23, 6)
tourne([EA, EB], ("outil", "autre"))
check("constat 2 : dépôt à l'échéance, pour l'élément retenu", [a["item_id"] for a in AG.appels] == [EA["id"]])
# à l'échéance, un « attendre » fait abandonner (pas de dépôt différé)
soir(20, 5)
mandat_maj("préavis")
tourne([EA, EB], ("outil", "autre"))
pilot.notice_sent(KA, H[0])
H[0] = ts(2026, 12, 3, 23, 6)
tourne_vieux([EA, EB], ("outil", "autre"))
check("constat 2 : « attendre » à l'échéance → abandon, préavis retiré, soirée libérée", AG.appels == [] and pilot._P["notices"] == {}
      and nuit() is None)
H[0] += 60
tourne([EA, EB], ("outil", "autre"))
check("constat 2 : après 23 h, rien ne repart", AG.appels == [] and pilot._P["notices"] == {})
# autonome : un « attendre » passager garde la soirée, le dépôt se fait au passage suivant ; jamais d'autre élément
soir(20, 5)
mandat_maj("autonome")
tourne_vieux([EA, EB], ("outil", "autre"))
check("constat 2 (autonome) : rien retenu sur un premier « attendre »", nuit() is None and AG.appels == [])
mandat_maj("autonome")
AG.refus = True
tourne([EA, EB], ("outil", "autre"))
H[0] += 60
tourne([EA, EB], ("outil", "autre"))
check("constat 2 : report après un approve refusé → soirée libérée (la nuit n'est pas bloquée)",
      AG.appels[0]["item_id"] == EA["id"] and (nuit() is None or nuit()["key"] != KA))
# ombre : soirée gardée sur un « attendre » passager ; « écarter » la libère
soir(20, 5)
mandat_maj("ombre")
tourne([EA, EB], ("outil", "autre"))
soir(20, 6)
tourne_vieux([EA, EB], ("outil", "autre"))
check("constat 2 (ombre) : « attendre » passager, soirée gardée", ombre()["key"] == KA)
soir(20, 7)
tourne([EA, EB], ("outil", "autre"), cts=releve("outil", "autre") + [ct("outil-pg", "outil", "base", image="postgres:16",
                                                                         workdir="/mnt/user/appdata/outil")])
check("constat 2 : « écarter » (base de données) libère la soirée, l'autre élément est retenu", ombre()["key"] == pilot.item_key(EB))
# élément retenu qui reste « attendre » jusqu'à la fin de la plage : rien déposé
soir(20, 5)
mandat_maj("préavis")
tourne([EA], ("outil",))
pilot.notice_sent(KA, H[0])
for _h in (21, 22, 23):
    H[0] = ts(2026, 12, 3, _h, 10)
    tourne_vieux([EA], ("outil",))
check("constat 2 : resté « attendre » jusqu'après l'échéance, rien déposé", AG.appels == [] and pilot._P["notices"] == {})

# 3. ligne d'ombre avec les faits (extrait du contexte, sans Loki)
soir(20, 5)
mandat_maj("ombre")
_appels_loki = []
_fl = pilot._fetch_logs
pilot._fetch_logs = lambda n: (_appels_loki.append(n), [])[1]
tourne([E1])
pilot._fetch_logs = _fl
_l = lmaj()[-1]
check("constat 3 : la ligne « aurait lancé » porte les faits", isinstance(_l.get("faits"), dict)
      and set(_l["faits"]) == {"slot", "backup_age_h", "parity", "targets_ok", "host_busy_night", "night_taken", "db_project"}
      and _l["faits"]["slot"] == T310 and _l["faits"]["parity"] == "aucun" and _l["faits"]["targets_ok"] is True
      and _l["faits"]["db_project"] is False and abs(_l["faits"]["backup_age_h"] - 3.0) < 0.01)
check("constat 3 : aucun appel à Loki pour une ligne maj_images", _appels_loki == [])

# 4. la raison affiche le créneau retenu, pas slots[0] du moment
soir(20, 5)
mandat_maj("ombre")
tourne([E1])
soir(20, 6)
tourne([avec(E1, creneau(2026, 12, 4, 4, 10), creneau(2026, 12, 4, 3, 10))])
check("constat 4 : slots[0] passé à 04 h 10, la raison garde le créneau retenu (03 h 10)", len(lmaj()) == 1
      and "03 h 10" in lmaj()[-1]["raison"] and ombre()["slot"] == T310)

# 5. envoi d'un préavis du soir enregistré hors de la plage : refusé et signalé
soir(22, 50)
mandat_maj("préavis")
tourne([E_TARD])
STATE.events.clear()
H[0] = ts(2026, 12, 3, 23, 0, 30)
pilot.notice_sent(K1, H[0])
check("constat 5 : envoi à 23 h 00 refusé, préavis retiré", pilot._P["notices"] == {})
check("constat 5 : un événement le signale", len(evenements("préavis")) == 1)
_msgs = pilot.take_messages()
check("constat 5 : message Telegram sans adresse ni commande", len(_msgs) == 1 and "trop tard" in _msgs[0]
      and not re.search(r"\d+\.\d+\.\d+\.\d+|docker|compose", _msgs[0]))
H[0] += 3 * 3600
tourne([E_TARD])
check("constat 5 : rien déposé", AG.appels == [])
soir(20, 5)
mandat_maj("préavis")
tourne([E1])
pilot.notice_sent(K1, H[0])
check("constat 5 : envoi dans la plage enregistré", pilot._P["notices"][K1]["sent_t"] == H[0])

# 6. accord du message d'abandon
soir(20, 5)
mandat_maj("autonome")
AG.refus = True
for _i in range(3):
    tourne([E1])
    H[0] += 3601
_ab = [m for m in pilot.take_messages() if "pas pu être" in m]
check("constat 6 : « une mise à jour d'images du NAS n'a pas pu être traitée »", len(_ab) == 1 and "traitée" in _ab[0]
      and "mise à jour d'images du NAS" in _ab[0])
check("constat 6 : événement accordé aussi", any("traitée" in e["title"] for e in evenements("pas pu être")))

# 7. une erreur avant la boucle des éléments ne saute pas le nettoyage final des préavis et du journal
soir(20, 5)
mandat_maj("préavis")
tourne([E1])
with pilot._mx:
    pilot._P["notices"]["maj:fantome"] = {"tok": "abcdef01", "created": H[0], "sent_t": None, "classe": "maj_images", "host": "nas",
                                          "name": "", "title": "x", "slot": T310}
    pilot._P["last"]["maj:fantome"] = ["attendre", "x"]
_eff = pilot.effective_mode
pilot.effective_mode = lambda c, now=None: (_ for _ in ()).throw(RuntimeError("panne")) if c == "maj_images" else _eff(c, now)
STATE.events.clear()
try:
    tourne([E1])
    _ok = True
finally:
    pilot.effective_mode = _eff
check("constat 7 : passage terminé sans « passage interrompu »", _ok and evenements("passage interrompu") == [])
check("constat 7 : préavis et journal d'un élément absent nettoyés", "maj:fantome" not in pilot._P["notices"]
      and "maj:fantome" not in pilot._P["last"])
check("constat 7 : préavis de l'élément présent retiré (jamais déposé à l'aveugle)", K1 not in pilot._P["notices"])
H[0] = time.time()
STATE.events.clear()
pilot.take_messages()

# mineurs de la relecture de la tâche 4
check("maj_targets : repli sans dossier, projet différent du dossier de l'étape → None",
      pilot.maj_targets(STEPS, [ct("outil-app-1", "autre", "app")]) is None and pilot.db_project(STEPS, [ct("outil-app-1", "autre", "app")]) is None)
_st_maj = [{"kind": "pull", "cwd": "/mnt/user/appdata/Mon.Outil", "services": ["app"]}]
check("maj_targets : repli sans dossier, nom du projet normalisé comme compose (minuscules, [a-z0-9_-])",
      [c["name"] for c in pilot.maj_targets(_st_maj, [ct("x-app-1", "monoutil", "app")]) or []] == ["x-app-1"]
      and pilot.maj_targets(_st_maj, [ct("x-app-1", "mon.outil", "app")]) is None
      and pilot.maj_targets(_st_maj, [ct("x-app-1", "Mon.Outil", "app")]) is None)
check("maj decide : sauvegarde datée dans le futur (âge négatif), écarter", vmaj(backup_age_h=-0.5) == ("écarter", "contexte incomplet : backup_age_h"))
check("decide redemarrage : âge de sauvegarde négatif, verdict inchangé", verdict(backup_age_h=-0.5) == verdict())
remedy.all_actions = _ALL_ACTIONS
STATE.events.clear()

# ------------------------------------------------------------------------------------------------ état par classe (projet 2, tâche 2)
# pilot.json au format du projet 1 : seule la classe redemarrage, mandat scellé en préavis, acted sans classe, « pas d'accord » numérique,
# ni holds ni nights. Il doit se relire sans rien perdre ni réécrire de redemarrage.
a_neuf("ombre")
for f in (pilot.FILE, pilot.JOURNAL):
    if os.path.exists(f):
        os.remove(f)
_t = time.time()
_mp1 = {"id": "mp1", "classe": "redemarrage", "mode": "préavis", "signed": _t - 5 * J, "expires": _t + 85 * J}
_mp1["mac"] = pilot.mandate_seal(_mp1, pilot.mandate_key())
_red1 = {"mode": "préavis", "shadow_since": _t - 40 * J, "mode_since": _t - 5 * J, "tripped_at": _t - 60 * J, "mandate": _mp1}
_p1 = {"classes": {"redemarrage": _red1}, "disagree": {"dp1": _t - 2 * J},
       "items": {}, "acted": [{"t": H[0] - 3600, "host": "nas", "name": "forgejo", "entry": "e-old", "uncertain": False}],
       "seen": {"e-old": H[0] - 3600}, "notices": {}, "alerts": {}, "last": {}, "enquetes": [], "msgs": []}
with open(pilot.FILE, "w") as f:
    json.dump(_p1, f)
recharger()
_s = pilot.class_state("redemarrage")
check("migration : mode, shadow_since, mode_since, tripped_at et mandat de redemarrage inchangés",
      _s == _red1 and _s["mandate"] == _mp1)
check("migration : mandat redemarrage valide après chargement", pilot.mandate_ok("redemarrage", "mp1")[0])
check("migration : acted sans classe → redemarrage", [(a["name"], a["classe"]) for a in pilot._P["acted"]] == [("forgejo", "redemarrage")])
check("migration : « pas d'accord » numérique → {t, classe: redemarrage}",
      pilot._P["disagree"] == {"dp1": {"t": _t - 2 * J, "classe": "redemarrage"}})
check("migration : holds et nights absents → vides", pilot._P["holds"] == {} and pilot._P["nights"] == {})
_sm = pilot.class_state("maj_images")
check("migration : maj_images créée en ombre, shadow_since récent, sans mandat ni disjonction",
      _sm["mode"] == "ombre" and abs(time.time() - _sm["shadow_since"]) < 60 and _sm["mandate"] is None and _sm["tripped_at"] is None)
with open(pilot.FILE) as f:
    _d2 = json.load(f)
check("migration : redemarrage écrit à l'identique dans pilot.json après sauvegarde", _d2["classes"]["redemarrage"] == _red1)
check("migration : maj_images écrite dans pilot.json", _d2["classes"]["maj_images"]["mode"] == "ombre")
check("migration : pilot.json réécrit au nouveau format (classe des acted, pas d'accord, holds, nights)",
      _d2["acted"][0]["classe"] == "redemarrage" and _d2["disagree"]["dp1"] == {"t": _t - 2 * J, "classe": "redemarrage"}
      and _d2["holds"] == {} and _d2["nights"] == {})
recharger()
check("migration : après relecture du fichier réécrit, mandat redemarrage toujours valide (sceau intact)",
      pilot.mandate_ok("redemarrage", "mp1")[0] and pilot.class_state("redemarrage") == _red1)
check("migration : après relecture, shadow_since de maj_images conservé", pilot.class_state("maj_images")["shadow_since"] == _sm["shadow_since"])
check("migration : _disagreements par classe", pilot._disagreements(time.time(), "redemarrage") == 1
      and pilot._disagreements(time.time(), "maj_images") == 0)

# « pas d'accord » : bloque la signature de redemarrage, pas celle de maj_images
pilot.revoke("redemarrage")
poser(mode="ombre", mandate=None, shadow_since=_t - 20 * J, mode_since=_t - 20 * J, tripped_at=None)
with pilot._mx:
    pilot._P["classes"]["maj_images"].update(shadow_since=_t - 20 * J, mode_since=_t - 20 * J)
    pilot._save()
with open(remedy.AUDIT_FILE, "w") as f:
    f.write("\n".join([ligne(), ligne(), ligne(steps=[{"kind": "cd"}, {"kind": "pull"}, {"kind": "up"}]),
                       ligne(steps=[{"kind": "cd"}, {"kind": "pull"}, {"kind": "up"}])]) + "\n")
_P2 = {c["id"]: c for c in pilot.public()["classes"]}
check("public : redemarrage ne peut pas signer (son « pas d'accord »)", _P2["redemarrage"]["can"]["préavis"][0] is False
      and any("pas d'accord" in x for x in _P2["redemarrage"]["can"]["préavis"][1]))
check("public : maj_images peut signer (« pas d'accord » d'une autre classe ignoré)", _P2["maj_images"]["can"]["préavis"] == [True, []])
r = pilot.sign("redemarrage", "préavis", "phrase de test")
check("pas d'accord de redemarrage : signature de redemarrage refusée", r["ok"] is False and any("pas d'accord" in x for x in r["reasons"]))
r = pilot.sign("maj_images", "préavis", "phrase de test")
check("pas d'accord de redemarrage : signature de maj_images acceptée", r["ok"] is True and r["mandate"]["classe"] == "maj_images")
check("signature de maj_images : redemarrage reste en ombre sans mandat", pilot.class_state("redemarrage")["mandate"] is None)
pilot.revoke("maj_images")

# disagree() relève la classe de la décision dans le journal
with open(pilot.JOURNAL, "w") as f:
    for _l in ({"id": "dmaj", "classe": "maj_images", "mode": "ombre", "verdict": "lancer"},
               {"id": "dsans", "mode": "ombre", "verdict": "lancer"},
               {"id": "dred", "classe": "redemarrage", "mode": "ombre", "verdict": "lancer"}):
        f.write(json.dumps(_l) + "\n")
with pilot._mx:
    pilot._P["disagree"] = {}
check("disagree : décision maj_images notée avec sa classe",
      pilot.disagree("dmaj")["ok"] is True and pilot._P["disagree"]["dmaj"]["classe"] == "maj_images")
check("disagree : compte pour maj_images, pas pour redemarrage", pilot._disagreements(time.time(), "maj_images") == 1
      and pilot._disagreements(time.time(), "redemarrage") == 0)
check("disagree : décision redemarrage notée avec sa classe",
      pilot.disagree("dred")["ok"] is True and pilot._P["disagree"]["dred"]["classe"] == "redemarrage")
check("disagree : décision inconnue toujours refusée", pilot.disagree("absente")["ok"] is False and "absente" not in pilot._P["disagree"])
pilot.disagree("dmaj", undo=True)
pilot.disagree("dred", undo=True)
check("disagree : décision sans classe lisible → compte pour toutes les classes (comme avant : globale)",
      pilot.disagree("dsans")["ok"] is True and pilot._disagreements(time.time(), "maj_images") == 1
      and pilot._disagreements(time.time(), "redemarrage") == 1)
recharger()
pilot._load()
check("disagree : classe inconnue conservée au rechargement", pilot._disagreements(time.time(), "redemarrage") == 1
      and pilot._disagreements(time.time(), "maj_images") == 1)
with pilot._mx:
    pilot._P["disagree"] = {"x1": {"t": "pas un nombre", "classe": "redemarrage"}, "x2": [1], "x3": {"t": time.time() - J, "classe": ["l"]},
                            "x4": {"t": time.time() - 20 * J, "classe": "redemarrage"}, "x5": {"t": time.time() - J}}
    pilot._save()
recharger()
pilot._load()
check("disagree : forme illisible écartée au chargement, classe illisible ou absente (forme nouvelle) comptée partout",
      set(pilot._P["disagree"]) == {"x3", "x4", "x5"} and pilot._disagreements(time.time(), "maj_images") == 2
      and pilot._disagreements(time.time(), "redemarrage") == 2)

# disjonction de maj_images : redemarrage garde son préavis et son mandat
a_neuf("préavis")
_mm2 = {"id": "mmaj2", "classe": "maj_images", "mode": "préavis", "signed": H[0], "expires": H[0] + 90 * J}
_mm2["mac"] = pilot.mandate_seal(_mm2, pilot.mandate_key())
pilot.class_state("maj_images")
with pilot._mx:
    pilot._P["classes"]["maj_images"].update(mode="préavis", mandate=_mm2, tripped_at=None, mode_since=H[0] - J, shadow_since=H[0] - 30 * J)
    pilot._P["notices"]["restart:nas:forgejo"] = {"tok": "0123abcd", "created": H[0], "sent_t": None, "classe": "redemarrage", "host": "nas",
                                                  "name": "forgejo", "title": "t"}
    pilot._save()
_red_avant = pilot.class_state("redemarrage")
AG.entries.append({"id": "mx1", "item_id": "lot:nas:app:1", "host": "nas", "title": "lot", "origin": "pilote", "status": "échec",
                   "mandate": {"id": "mmaj2", "classe": "maj_images"}, "result": {"launched": True, "finished": H[0] - 60}})
pilot._finished(AG.all_entries(), H[0])
_annul_maj = list(AG.annul_classes)
_sm = pilot.class_state("maj_images")
check("disjonction maj_images : maj_images en ombre, mandat effacé, tripped_at posé",
      _sm["mode"] == "ombre" and _sm["mandate"] is None and _sm["tripped_at"] == H[0])
check("disjonction maj_images : redemarrage en préavis avec son mandat, rien changé",
      pilot.class_state("redemarrage") == _red_avant and pilot.mandate_ok("redemarrage", "mpré")[0])
check("disjonction maj_images : le préavis de redemarrage reste", "restart:nas:forgejo" in pilot._P["notices"])
check("disjonction maj_images : l'entrée acted porte la classe maj_images", [a["classe"] for a in pilot._P["acted"]] == ["maj_images"])
recharger()
check("disjonction maj_images : relue de pilot.json, redemarrage toujours en préavis valide",
      pilot.class_state("redemarrage")["mode"] == "préavis" and pilot.mandate_ok("redemarrage", "mpré")[0]
      and pilot.class_state("maj_images")["tripped_at"] == H[0])
pilot.take_messages()

# disjonction de redemarrage : maj_images garde son mandat
a_neuf("préavis")
pilot.class_state("maj_images")
with pilot._mx:
    pilot._P["classes"]["maj_images"].update(mode="préavis", mandate=_mm2, tripped_at=None, mode_since=H[0] - J, shadow_since=H[0] - 30 * J)
    pilot._save()
_maj_avant = pilot.class_state("maj_images")
pilot._trip("redemarrage", "nas", "forgejo", "échec", H[0])
check("disjonction : l'agenda n'annule que les créneaux de la classe disjonctée (maj_images, puis redemarrage)",
      _annul_maj == ["maj_images"] and AG.annul_classes == ["redemarrage"])
check("disjonction redemarrage : maj_images inchangée", pilot.class_state("maj_images") == _maj_avant
      and pilot.mandate_ok("maj_images", "mmaj2")[0])
pilot.take_messages()

# budget : une entrée acted de maj_images ne consomme pas celui de redemarrage
_deux_maj = [{"t": T0 - 60, "host": "nas", "name": "forgejo", "classe": "maj_images"}, {"t": T0 - 120, "host": "nas", "name": "b", "classe": "maj_images"}]
check("decide : deux entrées maj_images récentes (même conteneur) → lancer", verdict(acted=_deux_maj)[0] == "lancer")
check("decide : les mêmes sans classe (ancien format) → écarter", verdict(acted=[{k: v for k, v in a.items() if k != "classe"} for a in _deux_maj])[0] == "écarter")
check("decide : les mêmes de classe redemarrage → écarter", verdict(acted=[dict(a, classe="redemarrage") for a in _deux_maj])[0] == "écarter")
check("decide : classe inconnue → comptée (le pire)", verdict(acted=[dict(_deux_maj[0], classe="zzz")])[0] == "écarter")
check("decide : classe non hachable → comptée, sans lever", verdict(acted=[dict(_deux_maj[0], classe=["x"])])[0] == "écarter")
check("decide : entrée maj_images illisible (sans host) → le pire", verdict(acted=[{"t": T0 - 60, "name": "b", "classe": "maj_images"}])[0] == "écarter")
a_neuf("autonome")
with pilot._mx:
    pilot._P["acted"] = [{"t": H[0] - 60, "host": "nas", "name": "forgejo", "entry": "m1", "uncertain": False, "classe": "maj_images"},
                         {"t": H[0] - 90, "host": "nas", "name": "?", "entry": "m2", "uncertain": False, "classe": "maj_images"}]
monde([item()])
pilot.run()
check("boucle : deux mises à jour récentes sur le NAS, le redémarrage est quand même déposé", [a["item_id"] for a in AG.appels] == ["restart:nas:forgejo"])
_P2 = {c["id"]: c for c in pilot.public()["classes"]}
# Projet 3a : la classe maj_maison s'ajoute à CLASSES (avant : deux classes, redemarrage et maj_images)
check("public : trois classes, dans l'ordre de CLASSES",
      [c["id"] for c in pilot.public()["classes"]] == ["redemarrage", "maj_images", "maj_maison"])
check("public : budget propre à chaque classe (les mises à jour ne comptent pas pour redemarrage)",
      _P2["redemarrage"]["budget"] == {"nas": 0, "homelab": 0} and _P2["maj_images"]["budget"] == {"nas": 2})
check("public : forme des classes inchangée", all({"id", "label", "mode", "effective", "mandate_expires", "tripped_at", "shadow_since",
                                                   "mode_since", "can", "manual_ok", "budget"} <= set(c) for c in _P2.values()))
AG.finir("fait", launched=True)
H[0] += 60
pilot.run()
check("fait : l'entrée acted du redémarrage porte la classe redemarrage",
      [a["classe"] for a in pilot._P["acted"] if a["entry"] == "e1"] == ["redemarrage"])
_P2 = {c["id"]: c for c in pilot.public()["classes"]}
check("public : après le redémarrage, budget redemarrage du NAS = 1, maj_images toujours 2",
      _P2["redemarrage"]["budget"] == {"nas": 1, "homelab": 0} and _P2["maj_images"]["budget"] == {"nas": 2})

# fichier tronqué, holds et nights mal formés ou trop grands
a_neuf("préavis")
with open(pilot.FILE) as f:
    _bon = f.read()
with open(pilot.FILE, "w") as f:
    f.write(_bon[: len(_bon) // 2])
recharger()
try:
    _s = pilot.class_state("redemarrage")
    _ok = True
except Exception:  # noqa
    _ok = False
check("pilot.json tronqué : chargé sans lever, ombre, retenues vides", _ok and _s["mode"] == "ombre" and pilot._P["holds"] == {}
      and pilot._P["nights"] == {})
_d = json.loads(_bon)
_d["holds"] = [1, 2]
_d["nights"] = "x"
with open(pilot.FILE, "w") as f:
    json.dump(_d, f)
recharger()
check("holds non-dictionnaire : retenues vides, mandat redemarrage gardé", pilot._P["holds"] == {} and pilot._P["nights"] == {}
      and pilot.class_state("redemarrage")["mode"] == "préavis" and pilot.mandate_ok("redemarrage", "mpré")[0])
_d["disagree"] = [1]
_d["acted"] = "x"
with open(pilot.FILE, "w") as f:
    json.dump(_d, f)
recharger()
check("disagree et acted de forme inattendue : vides, mandat redemarrage gardé", pilot._P["disagree"] == {} and pilot._P["acted"] == []
      and pilot.mandate_ok("redemarrage", "mpré")[0])
_d["holds"] = {f"nas:a{i}": {"t": H[0] - i, "titre": "x" * 500} for i in range(500)}
_d["holds"].update({"mauvais1": 3, "mauvais2": {"t": "x", "titre": "y"}, "mauvais3": {"t": 1.0, "titre": 5}})
_d["nights"] = {f"2026-11-{i:03d}": {"choix": i} for i in range(100)}
_d["nights"]["mauvaise"] = [1]
with open(pilot.FILE, "w") as f:
    json.dump(_d, f)
recharger()
pilot._load()
check("holds bornées : 200 au plus, les plus récentes", len(pilot._P["holds"]) == pilot.HOLDS_MAX == 200
      and "nas:a0" in pilot._P["holds"] and "nas:a199" in pilot._P["holds"] and "nas:a200" not in pilot._P["holds"])
check("holds : entrées mal formées écartées, titre borné", not any(k.startswith("mauvais") for k in pilot._P["holds"])
      and pilot._P["holds"]["nas:a0"] == {"t": H[0], "titre": "x" * 200})
check("nights bornées : 30 au plus, valeurs non dictionnaires écartées", len(pilot._P["nights"]) == pilot.NIGHTS_MAX == 30
      and "mauvaise" not in pilot._P["nights"] and all(isinstance(v, dict) for v in pilot._P["nights"].values()))
pilot._save()
recharger()
pilot._load()
check("holds et nights : relus après sauvegarde", len(pilot._P["holds"]) == 200 and len(pilot._P["nights"]) == 30)
STATE.events.clear()

# ------------------------------------------------------------------------------------------------ pilot.json illisible : jamais écrasé (tâche 4)
# Un fichier présent mais illisible ne doit jamais être remplacé par un état vide : le mandat et l'ancienneté de l'ombre seraient perdus.
BAD = pilot.FILE + ".bad"


def octets(p):
    with open(p, "rb") as f:
        return f.read()


def illisibles():
    return [e for e in STATE.recent_events(3000) if "illisible" in e.get("title", "") and e.get("level") == "warn"]


a_neuf("préavis")
for _f in (BAD,):
    if os.path.exists(_f):
        os.remove(_f)
_bon = octets(pilot.FILE)
check("lecture en échec : point de départ, mandat préavis valide", pilot.mandate_ok("redemarrage", "mpré")[0] and b"maj_images" not in _bon)


def _open_refuse(p, *a, **k):   # root lit tout : le refus de lecture est simulé, pour pilot.json seulement
    if os.path.abspath(str(p)) == os.path.abspath(pilot.FILE):
        raise PermissionError(13, "Permission non accordée")
    return open(p, *a, **k)


pilot.open = _open_refuse
try:
    recharger()
    STATE.events.clear()
    _sm = pilot.class_state("maj_images")   # crée une classe en mémoire : avant la correction, _save écrasait le fichier ici
    _pub = pilot.public()
    pilot.run()
    pilot.run()
    _flag = pilot._FLAGS["lecture_echouee"]
    _sg = pilot.sign("redemarrage", "préavis", "phrase de test")
    _rv = pilot.revoke("redemarrage")
    _rs = pilot.resume("phrase de test")
    _ds = pilot.disagree("x", undo=True)
    _modes = {c["id"]: (c["mode"], c["effective"]) for c in pilot.public()["classes"]}
finally:
    del pilot.open
check("lecture refusée : drapeau « lecture échouée » posé", _flag is True)
check("lecture refusée : pilot.json identique octet pour octet après class_state, public et deux passages", octets(pilot.FILE) == _bon)
check("lecture refusée : toutes les classes en ombre en mémoire", _modes == {"redemarrage": ("ombre", "ombre"), "maj_images": ("ombre", "ombre"),
                                                                           "maj_maison": ("ombre", "ombre")})   # projet 3a : 3e classe
check("lecture refusée : pas de copie .bad (rien n'a pu être lu)", not os.path.exists(BAD))
check("lecture refusée : un seul événement warn, nom du fichier sans chemin",
      len(illisibles()) == 1 and "pilot.json" in illisibles()[0]["title"] + illisibles()[0].get("text", "")
      and TMP not in json.dumps(illisibles()[0], ensure_ascii=False))
check("lecture refusée : sign refusé, erreur en clair", _sg["ok"] is False and "pilot.json" in _sg["error"] and _sg["pin"] is False)
check("lecture refusée : revoke refusé", _rv["ok"] is False and bool(_rv["error"]))
check("lecture refusée : resume refusé", _rs["ok"] is False and bool(_rs["error"]))
check("lecture refusée : disagree refusé", _ds["ok"] is False and bool(_ds["error"]))
check("lecture refusée : aucun .tmp laissé", not os.path.exists(pilot.FILE + ".tmp"))
pilot.run()   # lecture rétablie : nouvel essai au passage suivant
check("lecture rétablie au passage suivant : drapeau levé, mandat préavis relu",
      pilot._FLAGS["lecture_echouee"] is False and pilot.class_state("redemarrage")["mode"] == "préavis"
      and pilot.mandate_ok("redemarrage", "mpré")[0])
check("lecture rétablie : la classe maj_images est de nouveau écrite", "maj_images" in json.loads(octets(pilot.FILE))["classes"])
_bon = octets(pilot.FILE)

for _nom, _contenu in (("JSON tronqué", b'{"classes": {"redemarrage"'), ("forme inattendue (liste)", b"[1, 2]"),
                       ("octets non décodables", b"\xff\xfe\xfa{")):
    if os.path.exists(BAD):
        os.remove(BAD)
    with open(pilot.FILE, "wb") as f:   # nouvel épisode : d'abord une lecture réussie
        f.write(_bon)
    recharger()
    pilot._load()
    with open(pilot.FILE, "wb") as f:
        f.write(_contenu)
    os.chmod(pilot.FILE, 0o640)
    recharger()
    STATE.events.clear()
    pilot.class_state("maj_images")
    pilot.public()
    pilot.run()
    check(f"{_nom} : fichier d'origine intact", octets(pilot.FILE) == _contenu and pilot._FLAGS["lecture_echouee"] is True)
    check(f"{_nom} : copie .bad écrite, mêmes octets, mêmes droits", os.path.exists(BAD) and octets(BAD) == _contenu
          and stat.S_IMODE(os.stat(BAD).st_mode) == 0o640)
    check(f"{_nom} : sign refusé", pilot.sign("redemarrage", "préavis", "phrase de test")["ok"] is False)
    check(f"{_nom} : un seul événement", len(illisibles()) == 1)
_copie = octets(BAD)
with open(pilot.FILE, "wb") as f:
    f.write(b"{autre contenu illisible")
recharger()
pilot.run()
check("seconde panne : la copie .bad existante n'est jamais écrasée", octets(BAD) == _copie
      and octets(pilot.FILE) == b"{autre contenu illisible")
with open(pilot.FILE, "wb") as f:
    f.write(_bon)
pilot.run()
check("fichier réparé : relu au passage suivant, mandat préavis valide", pilot._FLAGS["lecture_echouee"] is False
      and pilot.mandate_ok("redemarrage", "mpré")[0])
r = pilot.revoke("redemarrage")
check("fichier réparé : écriture de nouveau permise (revoke écrit l'ombre)", r["ok"] is True
      and json.loads(octets(pilot.FILE))["classes"]["redemarrage"]["mode"] == "ombre")
with open(pilot.FILE, "wb") as f:
    f.write(b"{casse")
recharger()
pilot.class_state("redemarrage")
os.remove(pilot.FILE)
pilot.run()
check("fichier absent : état neuf, drapeau levé, fichier recréé comme avant", pilot._FLAGS["lecture_echouee"] is False
      and os.path.exists(pilot.FILE) and pilot.class_state("redemarrage")["mode"] == "ombre")
for _f in (BAD,):
    if os.path.exists(_f):
        os.remove(_f)
STATE.events.clear()

# ------------------------------------------------------------------------------------------------ suites d'une mise à jour (tâche 6)
# Disjoncteur par classe, retenue de 30 jours, nuits sans lancement, cohabitation avec redemarrage. Horloge, plan de correction,
# relevé du NAS et agenda écrits à la main, comme pour la boucle du soir ; aucune machine contactée, aucune commande lancée.
import io  # noqa: E402

import server  # noqa: E402

remedy.all_actions = lambda: list(ACTS)
E1 = avec(un(*MA))
K1 = pilot.item_key(E1)
NUIT_RX = re.compile(r"\d+\.\d+\.\d+\.\d+|outil|ghcr|docker|compose|ssh|:1\b|Mettre à jour")


def red_preavis():
    """redemarrage sous mandat préavis valide : une disjonction de maj_images ne doit pas la toucher."""
    m = {"id": "mred", "classe": "redemarrage", "mode": "préavis", "signed": H[0], "expires": H[0] + 90 * J}
    m["mac"] = pilot.mandate_seal(m, pilot.mandate_key())
    poser(mode="préavis", mandate=m, tripped_at=None, mode_since=H[0] - J, shadow_since=H[0] - 30 * J)
    return m


def rearmer(mode="autonome"):
    """Réarmement simulé de maj_images (nouveau mandat scellé, mode_since postérieur à la disjonction), sans rien d'autre."""
    pilot.class_state("maj_images")
    m = {"id": "mr" + uuid_court(), "classe": "maj_images", "mode": mode, "signed": H[0], "expires": H[0] + 90 * J}
    m["mac"] = pilot.mandate_seal(m, pilot.mandate_key())
    with pilot._mx:
        pilot._P["classes"]["maj_images"].update(mode=mode, mandate=m, mode_since=H[0])
        pilot._save()


_UID = [0]


def uuid_court():
    _UID[0] += 1
    return f"{_UID[0]:04d}"


def item_nuit(jour, it=None):
    return avec(it or E1, creneau(2026, 12, jour + 1, 3, 10))


def depot(jour=3, it=None, projets=("outil",)):
    """Passage de 20 h 05 du jour `jour` (maj_images en autonome) : dépôt pour 03 h 10 la nuit suivante ; rend la dernière entrée."""
    soir(20, 5, jour=jour)
    tourne([item_nuit(jour, it)], projets)
    return AG.entries[-1]


_SANS = object()


def fin(e, status, launched=None, undo=None, jour=3, items=None, projets=("outil",), done=_SANS):
    """L'entrée passe dans un état final (avec un `result` si `launched` n'est pas None), puis un passage à 03 h 40. `done` : commandes
    réussies (par défaut 0 : la seule commande est celle en échec) ; `None` : champ absent."""
    e["status"] = status
    if launched is not None:
        e["result"] = {"launched": launched, "done": 0 if done is _SANS else done, "total": 1, "finished": _num_start(e) + 20 * 60, "undo": undo}
        if done is None:
            del e["result"]["done"]
    H[0] = _num_start(e) + 30 * 60
    tourne(items if items is not None else [item_nuit(jour)], projets)


def _num_start(e):
    return e["start"] if isinstance(e.get("start"), (int, float)) else ts(2026, 12, 4, 3, 10)


# échec après lancement : maj_images disjonctée seule, actions retenues
mandat_maj("autonome")
MRED = red_preavis()
E = depot()
check("suites : dépôt de départ", len(AG.appels) == 1 and E["actions"] == ["nas:outil"] and E["status"] == "planifié")
fin(E, "échec", launched=True, undo="fait")
_sm, _sr = pilot.class_state("maj_images"), pilot.class_state("redemarrage")
check("suites : échec lancé → maj_images en ombre, mandat effacé, tripped_at posé",
      _sm["mode"] == "ombre" and _sm["mandate"] is None and _sm["tripped_at"] == H[0])
check("suites : redemarrage intacte (mode, mandat valide, pas de disjonction)", _sr["mode"] == "préavis" and _sr["mandate"] == MRED
      and _sr["tripped_at"] is None and pilot.mandate_ok("redemarrage", "mred")[0])
check("suites : actions de l'élément retenues", set(pilot._P["holds"]) == {"nas:outil"})
check("suites : seuls les créneaux de maj_images sont annulés", AG.annul_classes == ["maj_images"])
_m = pilot.take_messages()
check("suites : un message de disjonction, qui dit l'ancienne version remise (undo fait)", len(_m) == 1 and "disjonction" in _m[0]
      and "ancienne version a été remise" in _m[0] and "relue en marche" in _m[0])
check("suites : message sans adresse IP, sans nom d'image ni de projet, sans version ni commande", not NUIT_RX.search(_m[0]))
check("suites : jamais « corrigé »", "corrig" not in _m[0])
_ev = [e for e in evenements("disjoncté") if e["level"] == "crit"]
check("suites : un événement crit, sans nom d'image", len(_ev) == 1 and not NUIT_RX.search(json.dumps(_ev[0], ensure_ascii=False)))
_HT = E["result"]["finished"]
check("public : holds [{action, titre, until}] (30 jours après la fin du créneau)",
      pilot.public()["holds"] == [{"action": "nas:outil", "titre": E["title"], "until": _HT + 30 * J}])
passe_ = len(AG.appels)
tourne([item_nuit(3)])
check("suites : créneau traité une seule fois (pas de second message)", pilot.take_messages() == [] and len(AG.appels) == passe_)
recharger()
pilot._load()
check("suites : retenue toujours là après un redémarrage du serveur", set(pilot._P["holds"]) == {"nas:outil"}
      and pilot._P["holds"]["nas:outil"]["t"] == _HT)

# la nuit suivante, après réarmement : un lot de numéro différent qui contient l'action retenue est écarté en entier
_lot = construire(maj("nas:outil", priority="basse"), maj("nas:a2", priority="basse"))["lot:nas:app:1"]
LOTH = dict(_lot, id="lot:nas:app:7")
check("suites : lot de départ dans la classe", pilot.class_of(LOTH, ACTS) == "maj_images" and "nas:outil" in LOTH["actions"])
soir(20, 5, jour=4)
rearmer()
tourne([item_nuit(4, LOTH)], ("outil", "a2"))
_l = lmaj()[-1]
check("suites : lot renuméroté avec une action retenue → écarter, rien déposé", len(AG.appels) == 1 and _l["verdict"] == "écarter"
      and "déjà tentée" in _l["raison"] and _l["item_id"] == "lot:nas:app:7")
# levée de la retenue dans l'app
check("release_hold : identifiant inconnu refusé", pilot.release_hold("nas:inconnu")["ok"] is False)
check("release_hold : valeurs non textuelles refusées sans lever", pilot.release_hold(None)["ok"] is False and pilot.release_hold(["nas:outil"])["ok"] is False
      and pilot.release_hold({"a": 1})["ok"] is False)
_sv = pilot._save
pilot._save = lambda: False
try:
    _r = pilot.release_hold("nas:outil")
finally:
    pilot._save = _sv
check("release_hold : écriture impossible → ok False, retenue gardée", _r["ok"] is False and "nas:outil" in pilot._P["holds"])
pilot._FLAGS["lecture_echouee"] = True
try:
    _r = pilot.release_hold("nas:outil")
finally:
    pilot._FLAGS["lecture_echouee"] = False
check("release_hold : pilot.json illisible → ok False, retenue gardée", _r["ok"] is False and "nas:outil" in pilot._P["holds"])
_r = pilot.release_hold("nas:outil")
with open(pilot.FILE) as f:
    _d = json.load(f)
check("release_hold : retenue levée, écrite dans pilot.json", _r["ok"] is True and pilot._P["holds"] == {} and _d["holds"] == {}
      and pilot.public()["holds"] == [])
check("release_hold : ne réarme rien d'autre (mandat inchangé)", pilot.class_state("maj_images")["mode"] == "autonome")
H[0] += 60
tourne([item_nuit(4, LOTH)], ("outil", "a2"))
check("release_hold : le lot est de nouveau candidat (déposé)", len(AG.appels) == 2 and AG.appels[-1]["item_id"] == "lot:nas:app:7")
un(*MA)

# « à confirmer » sans result : disjonction, état à vérifier ; release_hold ne réarme pas
mandat_maj("autonome")
E = depot()
fin(E, "à confirmer")
_sm = pilot.class_state("maj_images")
_m = pilot.take_messages()
check("suites : « à confirmer » sans result → disjonction et retenue", _sm["mode"] == "ombre" and _sm["mandate"] is None
      and pilot._tripped(_sm) and set(pilot._P["holds"]) == {"nas:outil"})
check("suites : « à confirmer » → message « à vérifier dans l'app », jamais « remise »", len(_m) == 1 and "vérifier dans l'app" in _m[0]
      and "ancienne version" not in _m[0] and not NUIT_RX.search(_m[0]))
_r = pilot.release_hold("nas:outil")
_sm = pilot.class_state("maj_images")
check("release_hold : la classe disjonctée reste disjonctée (ombre, sans mandat)", _r["ok"] is True and _sm["mode"] == "ombre"
      and _sm["mandate"] is None and pilot._tripped(_sm))

# échec lancé, retour arrière en échec : « état à vérifier », jamais « remise »
for _undo in ("échec", "non", "à confirmer", None):
    mandat_maj("autonome")
    E = depot()
    fin(E, "échec", launched=True, undo=_undo)
    _m = pilot.take_messages()
    check(f"suites : échec lancé, undo={_undo!r} → disjonction, message sans « remise »", pilot.class_state("maj_images")["mode"] == "ombre"
          and len(_m) == 1 and "ancienne version" not in _m[0] and "vérifier dans l'app" in _m[0] and not NUIT_RX.search(_m[0]))

# entrée sans actions lisibles : actions de l'écriture d'intention de la soirée
mandat_maj("autonome")
E = depot()
del E["actions"]
fin(E, "échec", launched=True, undo="fait")
check("suites : entrée sans actions → actions prises dans nights", set(pilot._P["holds"]) == {"nas:outil"}
      and pilot.class_state("maj_images")["mode"] == "ombre")
mandat_maj("autonome")
E = depot()
E["actions"] = "pas une liste"
with pilot._mx:
    pilot._P["nights"] = {}
fin(E, "échec", launched=True)
check("suites : rien de lisible (ni actions, ni soirée) → la classe disjoncte quand même, rien retenu",
      pilot.class_state("maj_images")["mode"] == "ombre" and pilot._tripped(pilot.class_state("maj_images")) and pilot._P["holds"] == {})

# périmé après un premier lancement (lot) : une commande a pu partir → disjonction, comme un échec lancé
mandat_maj("autonome")
E = depot()
fin(E, "périmé", launched=True)
check("suites : périmé avec lancement → disjonction et retenue (le côté prudent)", pilot.class_state("maj_images")["mode"] == "ombre"
      and set(pilot._P["holds"]) == {"nas:outil"})

# annulé, simulé : rien
for _st in ("annulé", "simulé"):
    mandat_maj("autonome")
    E = depot()
    fin(E, _st)
    check(f"suites : {_st} → ni disjonction, ni retenue, ni nuit sans lancement, ni essai",
          pilot.class_state("maj_images")["mode"] == "autonome" and pilot._P["holds"] == {} and pilot._P["sans_lancement"] == {}
          and K1 not in pilot._P["items"] and pilot.take_messages() == [])

# trois nuits de suite sans lancement : une seule alerte, puis « à traiter à la main »
mandat_maj("autonome")
for _j, _st, _l in ((3, "reporté", None), (4, "reporté", None), (5, "reporté", None)):
    E = depot(jour=_j)
    check(f"nuits : dépôt du {_j}", E["status"] == "planifié" and len(AG.appels) == _j - 2)
    fin(E, _st, launched=_l, jour=_j)
    _n = pilot._P["sans_lancement"].get(K1) or {}
    check(f"nuits : {_st} du {_j} → {_j - 2} nuit(s) sans lancement, pas de disjonction", _n.get("n") == _j - 2
          and pilot.class_state("maj_images")["mode"] == "autonome" and pilot._P["holds"] == {})
    check(f"nuits : {_st} du {_j} → essai compté sous la clé de l'élément (pas sous son identifiant)", K1 in pilot._P["items"]
          and E1["id"] not in pilot._P["items"])
    if _j < 5:
        check(f"nuits : pas d'alerte après {_j - 2} nuit(s)", pilot.take_messages() == [])
_m = pilot.take_messages()
check("nuits : une seule alerte à la 3e nuit, « à traiter à la main », sans nom ni commande", len(_m) == 1 and "à la main" in _m[0]
      and "3 nuits" in _m[0] and not NUIT_RX.search(_m[0]))
check("nuits : un événement de l'app", len([e for e in evenements("nuits sans lancement")]) == 1)
check("nuits : détail de l'événement de maj_images inchangé", [e["detail"] for e in evenements("nuits sans lancement")]
      == ["Créneau reporté, périmé ou en échec avant lancement 3 nuits de suite : le pilote laisse cette mise à jour, à traiter à la main."])
E = depot(jour=6)
_l = lmaj()[-1]
check("nuits : la 4e soirée, écarter, rien déposé", len(AG.appels) == 3 and _l["verdict"] == "écarter" and "3 nuits" in _l["raison"])
for _i in range(3):
    H[0] += 60
    tourne([item_nuit(6)])
check("nuits : pas de seconde alerte", pilot.take_messages() == [] and len(AG.appels) == 3)
recharger()
pilot._load()
check("nuits : compteur relu de pilot.json", (pilot._P["sans_lancement"].get(K1) or {}).get("n") == 3)

# périmé et échec sans lancement comptent aussi ; un « fait » remet le compteur à zéro
mandat_maj("autonome")
E = depot(jour=3)
fin(E, "périmé", jour=3)
E = depot(jour=4)
fin(E, "échec", launched=False, jour=4)
check("nuits : périmé puis échec sans lancement → 2 nuits", (pilot._P["sans_lancement"].get(K1) or {}).get("n") == 2
      and pilot.class_state("maj_images")["mode"] == "autonome")
E = depot(jour=5)
fin(E, "fait", launched=True, jour=5)
check("nuits : un « fait » remet le compteur à zéro", K1 not in pilot._P["sans_lancement"] and pilot.take_messages() == [])
for _j in (6, 7):
    E = depot(jour=_j)
    fin(E, "reporté", jour=_j)
check("nuits : deux reports après le « fait » → 2, pas d'alerte", (pilot._P["sans_lancement"].get(K1) or {}).get("n") == 2
      and pilot.take_messages() == [])
E = depot(jour=8)
check("nuits : toujours candidat (déposé)", len(AG.appels) == 6 and E["status"] == "planifié")

# point 2 : entrée du pilote de classe illisible : comptée pour aucune classe connue, ne remet aucun compteur à zéro
mandat_maj("autonome")
for _j in (3, 4):
    E = depot(jour=_j)
    fin(E, "reporté", jour=_j)
AG.entries.append({"id": "ill1", "item_id": E1["id"], "host": "nas", "title": "x", "origin": "pilote", "status": "fait", "start": ts(2026, 12, 6, 3, 10),
                   "actions": ["nas:outil"], "mandate": {"id": "mmaut", "classe": "bizarre"},
                   "result": {"launched": True, "finished": ts(2026, 12, 6, 3, 20)}})
H[0] = ts(2026, 12, 6, 3, 40)
tourne([item_nuit(5)])
check("classe illisible : « fait » ne remet pas le compteur à zéro", (pilot._P["sans_lancement"].get(K1) or {}).get("n") == 2)
check("classe illisible : rangée sous « ? », jamais sous redemarrage", [a["classe"] for a in pilot._P["acted"] if a["entry"] == "ill1"] == ["?"])
mandat_maj("autonome")
MRED = red_preavis()
AG.entries.append({"id": "ill2", "item_id": E1["id"], "host": "nas", "title": "x", "origin": "pilote", "status": "échec",
                   "actions": ["nas:outil"], "mandate": {"id": "mmaut", "classe": 5}, "result": {"launched": True, "finished": H[0] - 60}})
H[0] += 60
tourne([E1])
check("classe illisible, échec lancé < 24 h : toutes les classes hors ombre disjonctent (le pire), actions retenues",
      pilot.class_state("maj_images")["mode"] == "ombre" and pilot.class_state("redemarrage")["mode"] == "ombre"
      and set(pilot._P["holds"]) == {"nas:outil"})
check("classe illisible : aucune classe fantôme créée", set(pilot._P["classes"]) <= set(pilot.CLASSES))

# point 1 : messages de disjonction de redemarrage inchangés, mot pour mot
for _st, _l, _att in (("échec", True, "Pilote : disjonction. Le redémarrage de le conteneur forgejo a fini « échec » après lancement. Classe "
                                        "« Redémarrage d'un conteneur unhealthy » remise en ombre, mandat effacé. Réarmement dans l'app, pas avant 24 h."),
                      ("à confirmer", None, "Pilote : disjonction. L'exécution d'une action du pilote sur le conteneur forgejo a été interrompue : "
                                            "état réel inconnu, à vérifier dans l'app. Classe « Redémarrage d'un conteneur unhealthy » remise en ombre, "
                                            "mandat effacé. Réarmement dans l'app, pas avant 24 h.")):
    a_neuf("autonome")
    monde([item()])
    pilot.run()
    AG.finir(_st, launched=_l)
    H[0] += 60
    pilot.run()
    _m = pilot.take_messages()
    check(f"redemarrage : message de disjonction « {_st} » inchangé", _m == [_att])

# point 5 : préavis pas encore parti qui ne peut plus aboutir, retiré pendant un « attendre »
un(*MA)
mandat_maj("préavis")
soir(20, 5)
_tot, _tard = creneau(2026, 12, 4, 0, 20), creneau(2026, 12, 4, 3, 10)
tourne([avec(E1, _tot, _tard)])
check("point 5 : préavis créé pour 00 h 20, pas envoyé", nuit()["key"] == K1 and nuit()["slot"] == _tot["start"]
      and K1 in pilot._P["notices"] and pilot._P["notices"][K1]["sent_t"] is None)
soir(21, 0)
monde_maj([avec(E1, _tard, _tot)])   # slots[0] devient 03 h 10 (encore utilisable), 00 h 20 toujours proposé
STATE.set("live", "nas_containers_t", H[0] - 151)   # « attendre » passager
pilot.run()
check("point 5 : « attendre », préavis qui ne peut plus aboutir retiré, soirée libérée", lmaj()[-1]["verdict"] == "attendre"
      and pilot._P["notices"] == {} and nuit() is None and AG.appels == [])

# point 6 : arrêt d'urgence, fichier impossible à écrire pendant un épisode « lecture échouée »
_stop0 = pilot.STOP_FILE
with open(os.path.join(TMP, "pas-un-dossier"), "w") as f:
    f.write("x")
pilot.STOP_FILE = os.path.join(TMP, "pas-un-dossier", "pilot.stop")
try:
    _r1 = pilot.stop("test")
    pilot._FLAGS["lecture_echouee"] = True
    _r2 = pilot.stop("test")
finally:
    pilot._FLAGS["lecture_echouee"] = False
    pilot.STOP_FILE = _stop0
    pilot._STOP["mem"] = False
check("stop : fichier impossible, lecture normale → conseille « Repasser en ombre » (inchangé)", _r1["ok"] is False and "Repasser en ombre" in _r1["error"])
check("stop : fichier impossible pendant « lecture échouée » → ne conseille pas un retour en ombre refusé", _r2["ok"] is False
      and "Repasser en ombre" not in _r2["error"] and "pilot.json" in _r2["error"])

# cohabitation : redemarrage attend 30 min après la fin d'une mise à jour sur les conteneurs de cet élément
mandat_maj("autonome")
E = depot()
check("cohabitation : conteneurs concernés notés dans l'écriture d'intention", nuit()["names"] == ["outil-app-1"])
CTS = [ct("outil-app-1", "outil", "app", workdir="/mnt/user/appdata/outil", health="unhealthy"),
       ct("autre-app-1", "autre", "app", workdir="/mnt/user/appdata/autre", health="unhealthy")]
RIT = [item("outil-app-1"), item("autre-app-1")]


def red_lignes():
    out = {}
    for x in lignes():
        if x.get("classe") == "redemarrage":
            out[x["item_id"]] = x
    return out


def cohab(apres_min, status="fait"):
    E["status"] = status
    E["result"] = {"launched": True, "done": 1, "total": 1, "finished": T310 + 20 * 60, "undo": None}
    if status == "en cours":
        del E["result"]
    H[0] = T310 + 20 * 60 + apres_min * 60
    with pilot._mx:
        pilot._P["last"] = {}
    monde([item_nuit(3)] + RIT, cts={"nas": CTS, "homelab": []})
    pilot.run()
    return red_lignes()


_r = cohab(10)
check("cohabitation : conteneur mis à jour il y a 10 min → attendre", _r["restart:nas:outil-app-1"]["verdict"] == "attendre"
      and "mise à jour" in _r["restart:nas:outil-app-1"]["raison"])
check("cohabitation : autre conteneur du NAS → règles normales", _r["restart:nas:autre-app-1"]["verdict"] == "lancer")
_r = cohab(40)
check("cohabitation : mis à jour il y a 40 min → règles normales", _r["restart:nas:outil-app-1"]["verdict"] == "lancer")
_r = cohab(0, status="en cours")
check("cohabitation : mise à jour en cours → attendre", _r["restart:nas:outil-app-1"]["verdict"] == "attendre")
with pilot._mx:
    pilot._P["nights"]["2026-12-03"].pop("names", None)
_r = cohab(10)
check("cohabitation : conteneurs concernés inconnus → tous les conteneurs du NAS attendent (le pire)",
      _r["restart:nas:outil-app-1"]["verdict"] == "attendre" and _r["restart:nas:autre-app-1"]["verdict"] == "attendre")
check("decide : maj_recent vrai → attendre", verdict(maj_recent=True)[0] == "attendre")
_c = ctx()
del _c["maj_recent"]
check("decide : maj_recent absent → écarter (contexte incomplet)", pilot.decide(elt(), _c) == ("écarter", "contexte incomplet : maj_recent"))
check("decide : maj_recent non booléen → écarter", verdict(maj_recent="non")[0] == "écarter" and verdict(maj_recent=0)[0] == "écarter")
check("constante : MAJ_COOL_S", pilot.MAJ_COOL_S == 1800)

# correctif tour 1, constat 1 : « remise » seulement si undo == "fait" ET aucune commande réussie avant (done == 0, entier strict)
for _done, _remise in ((0, True), (1, False), (None, False), (True, False), ("0", False), (0.0, False)):
    mandat_maj("autonome")
    E = depot()
    fin(E, "échec", launched=True, undo="fait", done=_done)
    _m = pilot.take_messages()
    check(f"remise : undo fait, done={_done!r} → « remise » {'dite' if _remise else 'non dite'}", len(_m) == 1
          and ("ancienne version a été remise" in _m[0]) is _remise and not NUIT_RX.search(_m[0]) and "corrig" not in _m[0])
    if not _remise:
        check(f"remise : done={_done!r} → retour arrière de la commande en échec seulement, le reste à vérifier dans l'app",
              "commande en échec" in _m[0] and "vérifier dans l'app" in _m[0])
    _ev = [e for e in evenements("disjoncté") if e["level"] == "crit"]
    check(f"remise : done={_done!r}, événement cohérent", len(_ev) == 1 and ("ancienne version remise" in _ev[0]["detail"]) is _remise)

# correctif tour 1, constat 3 : un start absurde (1e20) ne doit pas empêcher la disjonction
mandat_maj("autonome")
E = depot()
E["start"] = 1e20
E["status"] = "échec"
E["result"] = {"launched": True, "done": 0, "total": 1, "finished": H[0], "undo": "fait"}
H[0] += 60
tourne([item_nuit(3)])
check("start absurde : classe disjonctée quand même, actions de l'entrée retenues", pilot.class_state("maj_images")["mode"] == "ombre"
      and pilot._tripped(pilot.class_state("maj_images")) and set(pilot._P["holds"]) == {"nas:outil"}
      and not evenements("non traité"))
mandat_maj("autonome")
E = depot()
E.update(status="fait", start=1e20, result={"launched": True, "done": 1, "total": 1, "finished": 1e20})
H[0] += 60
monde([item_nuit(3)] + RIT, cts={"nas": CTS, "homelab": []})
pilot.run()
check("start et fin absurdes : maj_recent sans lever (le pire : attendre)", red_lignes()["restart:nas:outil-app-1"]["verdict"] == "attendre")

# correctif tour 1, constat 4 : retenues échues purgées par _prune et absentes de public()["holds"]
mandat_maj("autonome")
with pilot._mx:
    pilot._P["holds"] = {"nas:vieille": {"t": H[0] - 30 * J - 1, "titre": "v"}, "nas:jeune": {"t": H[0] - 29 * J, "titre": "j"},
                         "nas:recente": {"t": H[0] - J, "titre": "r"}}
check("public : retenue échue filtrée, les autres les plus récentes d'abord",
      [h["action"] for h in pilot.public()["holds"]] == ["nas:recente", "nas:jeune"]
      and pilot.public()["holds"][1] == {"action": "nas:jeune", "titre": "j", "until": H[0] + J})
pilot._prune(H[0])
check("_prune : retenue échue oubliée, les autres gardées", set(pilot._P["holds"]) == {"nas:jeune", "nas:recente"})
with pilot._mx:
    pilot._P["sans_lancement"] = {"maj:a": {"n": 2, "t": H[0] - 31 * J}, "maj:b": {"n": 1, "t": H[0] - J}}
pilot._prune(H[0])
check("_prune : compteur de nuits de plus de 30 jours oublié", set(pilot._P["sans_lancement"]) == {"maj:b"})

# instance de test : une disjonction ou une alerte de nuits n'envoie rien
mandat_maj("autonome")
E = depot()
os.environ["INFRADASH_STAGING"] = "1"
try:
    fin(E, "échec", launched=True)
    _m = pilot.take_messages()
finally:
    os.environ.pop("INFRADASH_STAGING")
check("instance de test : disjonction sans message envoyé", _m == [] and pilot.pending_messages() == [])


# route POST /api/pilot/release : en-tête X-InfraDash exigé, identifiant d'action seulement
class _Req(server.Handler):
    def __init__(self, headers, body):   # requête construite à la main : ni socket, ni serveur
        self.client_address, self.path = ("127.0.0.1", 50000), "/api/pilot/release"
        self.headers = dict(headers, **{"Host": "127.0.0.1:7070", "Content-Length": str(len(body))})
        self.rfile, self.reponses = io.BytesIO(body), []

    def _send(self, code, body, ctype=None, extra=None):
        self.reponses.append((code, body if isinstance(body, str) else body.decode()))


def poster(corps, entete=True):
    r = _Req({"X-InfraDash": "1"} if entete else {}, json.dumps(corps).encode())
    r.do_POST()
    return r.reponses[-1]


with pilot._mx:
    pilot._P["holds"] = {"nas:outil": {"t": H[0], "titre": "x"}}
_c, _b = poster({"action": "nas:outil"}, entete=False)
check("route release : sans en-tête X-InfraDash → 403, retenue gardée", _c == 403 and "nas:outil" in pilot._P["holds"])
_c, _b = poster({"action": "nas:inconnu"})
check("route release : identifiant inconnu → ok False", _c == 200 and json.loads(_b)["ok"] is False and "nas:outil" in pilot._P["holds"])
_c, _b = poster({"action": "nas:outil"})
check("route release : avec l'en-tête, retenue levée", _c == 200 and json.loads(_b)["ok"] is True and pilot._P["holds"] == {})
_SRC = open(server.__file__).read()
check("route release : reliée à release_hold, sans via ni exécution", "pilot.release_hold(" in _SRC and "via=" not in _SRC
      and "execute_approved" not in _SRC and "undo_approved" not in _SRC)
remedy.all_actions = _ALL_ACTIONS
STATE.events.clear()

# ------------------------------------------------------------------------------------------------ boucle du soir de maj_maison, nuit partagée
# Projet 3a, tâche 4 : les deux classes de mise à jour se partagent un seul dépôt par nuit. Horloge simulée, agenda témoin, plan de
# correction, relevé du NAS et relevé de l'espace Docker (nas_sched) écrits à la main ; aucune machine contactée.
remedy.all_actions = lambda: list(ACTS)
_DEUXC = construire(maj("nas:outil"), mai("nas:m1"))
EI = avec(_DEUXC["nas:outil"])                               # maj_images, 03 h 10
EM = avec(_DEUXC["nas:m1"], creneau(2026, 12, 4, 2, 10))     # maj_maison, 02 h 10
KI, KM = pilot.item_key(EI), pilot.item_key(EM)
T210 = ts(2026, 12, 4, 2, 10)
PROJ = ("outil", "m1")


def docker(libre=50 * G, age=60, cible="/var/lib/docker", sched=_DEFAUT):
    """Relevé lent du NAS (nas.py) écrit à la main : disques, et l'espace libre du disque Docker sur `cible`, daté d'il y a `age` s."""
    if sched is not _DEFAUT:
        STATE.set("slow", "nas_sched", sched)
        return
    STATE.set("slow", "nas_sched", {"df": [{"source": "/dev/md1p1", "size": 4000 * G, "used": 1000 * G, "avail": 3000 * G, "target": "/mnt/disk1"},
                                           {"source": "/dev/loop2", "size": 100 * G, "used": 10 * G, "avail": libre, "target": cible}],
                                    "t": H[0] - age})


def mandats(m_img, m_mai, bot=True):
    """État remis à zéro (redemarrage en ombre) ; maj_images dans `m_img`, maj_maison dans `m_mai`, mandats scellés hors ombre."""
    mandat_maj(m_img, bot=bot)
    pilot.class_state("maj_maison")
    with pilot._mx:
        if m_mai == "ombre":
            pilot._P["classes"]["maj_maison"].update(mode="ombre", mandate=None, tripped_at=None)
        else:
            m = {"id": "mi" + m_mai[:3], "classe": "maj_maison", "mode": m_mai, "signed": H[0], "expires": H[0] + 90 * J}
            m["mac"] = pilot.mandate_seal(m, pilot.mandate_key())
            pilot._P["classes"]["maj_maison"].update(mode=m_mai, mandate=m, tripped_at=None, mode_since=H[0] - J, shadow_since=H[0] - 30 * J)
        pilot._save()


def tourne2(items, projets=PROJ, cts=None, **dk):
    monde_maj(items, projets, cts)
    docker(**dk)
    pilot.run()


def lmai():
    return [x for x in lignes() if x.get("classe") == "maj_maison"]


def appels():
    return [a["item_id"] for a in AG.appels]


soir(20, 5)
check("nuit partagée : éléments de départ (une mise à jour, une reconstruction, chacune sa clé, créneau de cette nuit)",
      pilot.class_of(EI, ACTS) == "maj_images" and pilot.class_of(EM, ACTS) == "maj_maison" and KI.startswith("maj:")
      and KM.startswith("maison:") and pilot.night_slot(EM, datetime.fromtimestamp(H[0], TZ)) == T210)

# maj_maison autonome seule : un dépôt, à l'heure annoncée, par approve(via="pilote", proposed=True, actions=…)
soir(20, 5)
mandats("ombre", "autonome")
tourne2([EM])
check("maj_maison autonome seule : un appel à approve, à l'heure du créneau, proposed, via pilote",
      AG.appels == [{"item_id": EM["id"], "start": T210, "via": "pilote", "proposed": True, "slot": None, "now": False}])
check("maj_maison autonome seule : actions de l'élément décidé passées à l'agenda", AG.actions_vues == [list(EM["actions"])])
check("maj_maison autonome seule : créneau de la classe maj_maison", AG.entries[-1]["mandate"]["classe"] == "maj_maison")
check("maj_maison autonome seule : nuit prise, déposée, avec sa classe et sa clé « maison: »",
      nuit() is not None and nuit()["key"] == KM and nuit()["classe"] == "maj_maison" and nuit()["deposited"] is True
      and nuit()["slot"] == T210 and nuit()["actions"] == list(EM["actions"]))
_l = lmai()
check("maj_maison autonome seule : une ligne « lancer » avec le créneau et la clé", len(_l) == 1 and _l[0]["verdict"] == "lancer"
      and "02 h 10" in _l[0]["raison"] and _l[0]["key"] == KM and _l[0]["mode"] == "autonome")
check("maj_maison : faits du journal enrichis de l'espace Docker et de la durée au pire",
      _l[0]["faits"].get("docker_free") == 50 * G and _l[0]["faits"].get("worst_end_ok") is True
      and {"slot", "backup_age_h", "parity", "targets_ok", "host_busy_night", "night_taken", "db_project"} <= set(_l[0]["faits"]))
check("maj_images : faits du journal inchangés (pas de clés Docker)", all("docker_free" not in x.get("faits", {}) for x in lmaj()))
for _i in range(3):
    H[0] += 60
    tourne2([EM])
check("maj_maison autonome : pas de second dépôt aux passages suivants", len(AG.appels) == 1)
_tn = {c["id"]: c for c in pilot.public()["classes"]}
check("public : tonight de maj_maison (titre, créneau, déposé), maj_images sans soirée",
      _tn["maj_maison"]["tonight"] == {"title": EM["title"], "slot": T210, "deposited": True} and _tn["maj_images"]["tonight"] is None)

# les deux classes autonomes, un candidat chacune au même passage : un seul dépôt, celui de maj_images
for _ordre in ([EI, EM], [EM, EI]):
    soir(20, 5)
    mandats("autonome", "autonome")
    tourne2(_ordre)
    _o = "maj_images d'abord" if _ordre[0] is EI else "reconstruction d'abord dans le plan"
    check(f"deux classes autonomes ({_o}) : un seul dépôt, celui de maj_images", appels() == [EI["id"]]
          and nuit()["key"] == KI and nuit()["classe"] == "maj_images")
    check(f"deux classes autonomes ({_o}) : maj_maison « attendre », nuit déjà prise", [x["verdict"] for x in lmai()] == ["attendre"]
          and "déjà retenu pour cette nuit" in lmai()[-1]["raison"] and lmai()[-1]["faits"]["night_taken"] is True)
    for _i in range(5):
        H[0] += 60
        tourne2(_ordre)
    check(f"deux classes autonomes ({_o}) : toujours un seul dépôt après 5 passages", appels() == [EI["id"]])

# premier retenu, premier servi : maj_maison retient à 20 h 05 (préavis), un candidat maj_images apparaît à 21 h
soir(20, 5)
mandats("autonome", "préavis")
tourne2([EM])
_pn = pilot.pending_notices()
check("préavis maj_maison : un préavis du soir, avec sa classe, sa clé et l'heure annoncée",
      len(_pn) == 1 and _pn[0]["item_id"] == KM and _pn[0]["classe"] == "maj_maison" and _pn[0]["slot"] == T210
      and _pn[0]["at"] == H[0] + 10800 and set(_pn[0]) == {"item_id", "tok", "title", "host", "classe", "at", "slot"})
check("préavis maj_maison : soirée retenue par maj_maison, pas encore déposée", nuit()["key"] == KM and nuit()["classe"] == "maj_maison"
      and nuit()["deposited"] is False and AG.appels == [])
pilot.notice_sent(KM, H[0])
check("préavis maj_maison : envoi enregistré", pilot._P["notices"][KM]["sent_t"] == H[0])
soir(21, 0)
tourne2([EM, EI])
check("premier retenu : à 21 h, le candidat maj_images attend (nuit déjà prise), rien déposé", AG.appels == []
      and lmaj()[-1]["verdict"] == "attendre" and "déjà retenu" in lmaj()[-1]["raison"] and nuit()["key"] == KM)
H[0] = ts(2026, 12, 3, 23, 6)
tourne2([EM, EI])
check("premier retenu : maj_maison déposée à l'échéance de son préavis, maj_images jamais", appels() == [EM["id"]]
      and AG.appels[0]["start"] == T210 and nuit()["deposited"] is True and nuit()["key"] == KM)
soir(20, 5)
mandats("autonome", "autonome")
tourne2([EM])
soir(21, 0)
tourne2([EM, EI])
check("premier retenu (autonome) : maj_maison déposée à 20 h 05, maj_images apparue à 21 h n'est pas déposée", appels() == [EM["id"]])

# maj_images en ombre, maj_maison autonome : l'ombre journalise, la classe signée dépose
soir(20, 5)
mandats("ombre", "autonome")
tourne2([EI, EM])
check("ombre + autonome : maj_images journalise « aurait lancé »", len(lmaj()) == 1 and lmaj()[0]["verdict"] == "lancer"
      and "aurait lancé" in lmaj()[0]["raison"] and lmaj()[0]["mode"] == "ombre")
check("ombre + autonome : maj_maison dépose", appels() == [EM["id"]] and nuit()["key"] == KM and nuit()["deposited"] is True)
check("ombre + autonome : l'ombre garde son élément du soir à part, jamais déposé", ombre()["key"] == KI and ombre()["deposited"] is False
      and ombre(c="maj_maison") is None)
for _i in range(3):
    H[0] += 60
    tourne2([EI, EM])
check("ombre + autonome : passages suivants, un seul dépôt ; l'ombre garde sa ligne « aurait lancé » et son élément du soir",
      appels() == [EM["id"]] and lmaj()[0]["verdict"] == "lancer" and "aurait lancé" in lmaj()[0]["raison"] and ombre()["key"] == KI)
# comportement voulu : après le dépôt de l'autre classe, l'ombre voit la nuit prise comme tout élément (et le NAS occupé cette nuit) :
# une seconde et dernière ligne « attendre », sans « lancer » de plus ; son élément du soir n'est pas libéré par un « attendre »
check("ombre + autonome : dernière ligne de l'ombre « attendre » (nuit prise ou NAS occupé), deux lignes en tout",
      [x["verdict"] for x in lmaj()] == ["lancer", "attendre"] and lmaj()[-1]["mode"] == "ombre"
      and lmaj()[-1]["faits"]["night_taken"] is True and lmaj()[-1]["faits"]["host_busy_night"] is True)
_tn = {c["id"]: c for c in pilot.public()["classes"]}
check("public : tonight de chaque classe (ombre : son élément d'ombre)", _tn["maj_images"]["tonight"] == {"title": EI["title"], "slot": T310, "deposited": False}
      and _tn["maj_maison"]["tonight"] == {"title": EM["title"], "slot": T210, "deposited": True})
# et inversement : maj_maison en ombre ne bloque pas maj_images signée
soir(20, 5)
mandats("autonome", "ombre")
tourne2([EI, EM])
check("autonome + ombre : maj_images dépose", appels() == [EI["id"]] and nuit()["key"] == KI)
check("autonome + ombre : maj_maison « attendre » (nuit prise par la classe signée), rien déposé pour elle",
      [x["verdict"] for x in lmai()] == ["attendre"] and ombre(c="maj_maison") is None)
soir(20, 5)
mandats("autonome", "ombre")
tourne2([EM])
tourne2([EM, EI])
check("maj_maison en ombre retenue d'abord : maj_images signée dépose quand même", appels() == [EI["id"]]
      and ombre(c="maj_maison")["key"] == KM and nuit()["key"] == KI)

# les deux en ombre : une ligne chacune, aucun dépôt
soir(20, 5)
mandats("ombre", "ombre")
tourne2([EI, EM])
H[0] += 60
tourne2([EI, EM])
check("deux ombres : une ligne « aurait lancé » chacune", [(x["verdict"], "aurait lancé" in x["raison"]) for x in lmaj()] == [("lancer", True)]
      and [(x["verdict"], "aurait lancé" in x["raison"]) for x in lmai()] == [("lancer", True)])
check("deux ombres : aucun dépôt, aucun préavis, nuit commune libre", AG.appels == [] and pilot._P["notices"] == {} and nuit() is None)
check("deux ombres : chacune son élément d'ombre", ombre()["key"] == KI and ombre(c="maj_maison")["key"] == KM)

# nights perdu après un dépôt : le créneau vu dans l'agenda suffit, dans les deux sens
for _premier, _second in ((EM, EI), (EI, EM)):
    soir(20, 5)
    mandats("autonome", "autonome")
    tourne2([_premier])
    check(f"nights perdu ({_premier['id']} d'abord) : dépôt de départ", appels() == [_premier["id"]])
    with pilot._mx:
        pilot._P["nights"] = {}
    soir(20, 30)
    tourne2([_premier, _second])
    check(f"nights perdu ({_premier['id']} d'abord) : pas de dépôt de l'autre classe (créneau vu dans l'agenda)",
          appels() == [_premier["id"]])
# redémarrage du serveur entre l'intention et le dépôt : écriture d'intention sur disque, non marquée déposée
soir(20, 5)
mandats("autonome", "autonome")
tourne2([EM])
with pilot._mx:
    pilot._P["nights"]["2026-12-03"]["deposited"] = False
    pilot._save()
recharger()
soir(20, 30)
tourne2([EI])
check("redémarrage entre l'intention et le dépôt : pas de second dépôt pour l'autre classe", appels() == [EM["id"]])
soir(20, 5)
mandats("autonome", "autonome")
with pilot._mx:   # intention écrite, approve jamais appelé (arrêt du serveur juste avant)
    pilot._P["nights"]["2026-12-03"] = {"key": KM, "actions": list(EM["actions"]), "slot": T210, "deposited": False, "title": EM["title"],
                                        "classe": "maj_maison"}
    pilot._save()
recharger()
tourne2([EI, EM])
check("intention sans dépôt, après redémarrage : la classe qui a retenu dépose, l'autre attend", appels() == [EM["id"]]
      and lmaj()[-1]["verdict"] == "attendre")

# créneau de l'autre classe annulé dans la soirée : nuit toujours prise
for _premier, _second in ((EM, EI), (EI, EM)):
    soir(20, 5)
    mandats("autonome", "autonome")
    tourne2([_premier])
    AG.entries[-1]["status"] = "annulé"
    with pilot._mx:
        pilot._P["nights"] = {}
    soir(21, 0)
    tourne2([_second])
    check(f"créneau {_premier['id']} annulé dans la soirée (mémoire perdue) : pas de dépôt de l'autre classe", appels() == [_premier["id"]])
# créneau du pilote de classe illisible créé dans la soirée, même annulé : nuit prise (le doute)
for _cl in ("bizarre", None, 5):
    soir(20, 5)
    mandats("autonome", "autonome")
    AG.entries.append({"id": "zz", "item_id": "nas:zz", "host": "nas", "title": "zz", "origin": "pilote", "status": "annulé",
                       "start": ts(2026, 12, 4, 1, 0), "created": ts(2026, 12, 3, 20, 1), "actions": ["nas:zz"],
                       "mandate": {"id": "x", "classe": _cl}})
    tourne2([EM])
    check(f"créneau du pilote de classe illisible ({_cl!r}) annulé ce soir : nuit prise, maj_maison n'est pas déposée", AG.appels == []
          and lmai()[-1]["verdict"] == "attendre")
soir(20, 5)
mandats("autonome", "autonome")
AG.entries.append({"id": "zz", "item_id": "restart:nas:x", "host": "nas", "title": "zz", "origin": "pilote", "status": "fait",
                   "start": ts(2026, 12, 3, 20, 1), "created": ts(2026, 12, 3, 20, 1), "mandate": {"id": "x", "classe": "redemarrage"}})
tourne2([EM])
check("créneau du pilote de la classe redemarrage ce soir : la nuit des mises à jour reste libre", appels() == [EM["id"]])

# ancien pilot.json : nights sans classe (écrit par maj_images, en ombre ou non), sans ombres
soir(20, 5)
mandats("ombre", "autonome")
with open(pilot.FILE) as f:
    _d = json.load(f)
_vieille = {"key": KI, "actions": ["nas:outil"], "slot": T310, "deposited": False, "title": "Mettre à jour outil", "names": ["outil-app-1"]}
_d["nights"] = {"2026-12-01": {"key": "maj:aaaa", "actions": ["nas:a"], "slot": 1.0, "deposited": True, "title": "a"}, "2026-12-03": dict(_vieille)}
_d.pop("ombres", None)
with open(pilot.FILE, "w") as f:
    json.dump(_d, f)
recharger()
pilot._load()
check("ancien pilot.json : nights sans classe relu maj_images, rien perdu", pilot._P["nights"]["2026-12-03"] == dict(_vieille, classe="maj_images")
      and pilot._P["nights"]["2026-12-01"]["classe"] == "maj_images" and pilot._P["nights"]["2026-12-01"]["deposited"] is True)
check("ancien pilot.json : sans ombres, chargé (vide), mandat maj_maison valide", pilot._P["ombres"] == {}
      and pilot.mandate_ok("maj_maison", "miaut")[0])
pilot._save()
with open(pilot.FILE) as f:
    _o1 = f.read()
_n1 = json.loads(json.dumps(pilot._P["nights"]))
recharger()
pilot._load()
pilot._save()
with open(pilot.FILE) as f:
    _o2 = f.read()
check("ancien pilot.json : recharger() stable (mêmes nights, même fichier)", pilot._P["nights"] == _n1 and _o1 == _o2)
tourne2([EI, EM])
check("ancien pilot.json, soirée non déposée de maj_images (en ombre aujourd'hui) : ne prend pas la nuit, maj_maison dépose",
      appels() == [EM["id"]] and nuit()["key"] == KM and nuit()["classe"] == "maj_maison")
check("ancien pilot.json : maj_images en ombre journalise « aurait lancé »", lmaj()[-1]["verdict"] == "lancer" and "aurait lancé" in lmaj()[-1]["raison"])
soir(20, 5)
mandats("autonome", "autonome")
with pilot._mx:
    pilot._P["nights"] = {"2026-12-03": dict(_vieille, deposited=True)}   # déposée, sans classe, agenda oublié
    pilot._save()
recharger()
tourne2([EM])
check("ancien pilot.json, soirée déposée sans classe : nuit prise, maj_maison attend", AG.appels == [] and lmai()[-1]["verdict"] == "attendre")
soir(20, 5)
mandats("préavis", "autonome")
with pilot._mx:
    pilot._P["nights"] = {"2026-12-03": dict(_vieille)}   # non déposée, sans classe, maj_images en préavis : elle peut déposer
    pilot._save()
recharger()
tourne2([EM, EI])
check("ancien pilot.json, soirée non déposée de maj_images qui peut déposer : nuit prise, maj_maison attend", AG.appels == []
      and lmai()[-1]["verdict"] == "attendre" and nuit()["key"] == KI)
soir(20, 5)
mandats("autonome", "autonome")
with pilot._mx:
    pilot._P["nights"] = {"2026-12-03": dict(_vieille, classe="zzz")}   # classe illisible : prend la nuit (le doute)
    pilot._save()
recharger()
pilot._load()
check("nights de classe illisible : gardée, rangée sous « ? »", pilot._P["nights"]["2026-12-03"]["classe"] == "?")
tourne2([EM, EI])
check("nights de classe illisible : nuit prise, aucune classe ne dépose (maj_images comprise, même clé)", AG.appels == []
      and lmai()[-1]["verdict"] == "attendre" and lmaj()[-1]["verdict"] == "attendre")
# sens inverse : soirée non déposée de maj_maison dont le mandat a été retiré (classe revenue en ombre) → ne prend pas la nuit
soir(20, 5)
mandats("autonome", "ombre")
with pilot._mx:
    pilot._P["nights"] = {"2026-12-03": {"key": KM, "actions": list(EM["actions"]), "slot": T210, "deposited": False,
                                         "title": EM["title"], "classe": "maj_maison"}}
    pilot._save()
recharger()
tourne2([EI, EM])
check("soirée non déposée de maj_maison revenue en ombre : ne prend pas la nuit, maj_images dépose", appels() == [EI["id"]]
      and nuit()["key"] == KI and nuit()["classe"] == "maj_images")
check("soirée de maj_maison revenue en ombre : maj_maison n'a rien déposé", all(a["item_id"] != EM["id"] for a in AG.appels))
# ombres relues de pilot.json : forme stricte, bornées, purgées comme nights
with pilot._mx:
    pilot._P["ombres"] = {"2026-11-20": {"maj_images": dict(_vieille)}, "2026-12-03": {"maj_maison": dict(_vieille), "zzz": {"a": 1},
                                                                                      "maj_images": "x"}, "mauvaise": [1]}
    pilot._save()
recharger()
pilot._load()
check("ombres relues : classes connues et valeurs dictionnaires seulement, classe reposée",
      pilot._P["ombres"] == {"2026-11-20": {"maj_images": dict(_vieille, classe="maj_images")},
                             "2026-12-03": {"maj_maison": dict(_vieille, classe="maj_maison")}})
pilot._prune(H[0])
check("ombres : entrées de plus de 7 jours purgées", list(pilot._P["ombres"]) == ["2026-12-03"])

# opposition à un préavis maj_maison : soirée libérée pour les deux classes
soir(20, 5)
mandats("autonome", "préavis")
tourne2([EM])
_tok = pilot.pending_notices()[0]["tok"]
pilot.notice_sent(KM, H[0])
_r = pilot.oppose(_tok)
check("opposition maj_maison : acceptée, classe rendue, 7 jours", _r["ok"] is True and _r["classe"] == "maj_maison"
      and abs(pilot._P["items"][KM]["skip_until"] - (H[0] + 7 * J)) < 1 and pilot._P["notices"] == {})
check("opposition maj_maison : soirée libérée", nuit() is None)
soir(20, 10)
tourne2([EM, EI])
check("opposition maj_maison : maj_images peut prendre la nuit (déposée)", appels() == [EI["id"]] and nuit()["key"] == KI)

# arrêt d'urgence : rien déposé, préavis retirés
soir(20, 5)
mandats("préavis", "préavis")
tourne2([EM])
pilot.notice_sent(KM, H[0])
pilot.stop("test")
check("arrêt d'urgence : préavis maj_maison retiré, soirée libérée", pilot._P["notices"] == {} and pilot.pending_notices() == [] and nuit() is None)
soir(21, 0)
tourne2([EM, EI])
H[0] = ts(2026, 12, 3, 23, 6)
tourne2([EM, EI])
check("arrêt d'urgence : rien déposé, aucun préavis", AG.appels == [] and pilot._P["notices"] == {})
pilot._STOP["mem"] = False
os.remove(pilot.STOP_FILE)
soir(20, 5)
mandats("autonome", "autonome")
pilot.stop("test")
tourne2([EM])
check("arrêt d'urgence (autonome) : rien déposé", AG.appels == [])
pilot._STOP["mem"] = False
os.remove(pilot.STOP_FILE)
# arrêt d'urgence après 23 h : les éléments du soir des classes en ombre sont libérés (plus de « cette nuit »)
soir(20, 5)
mandats("ombre", "ombre")
tourne2([EI, EM])
_tn = {c["id"]: c for c in pilot.public()["classes"]}
check("arrêt d'urgence (ombres) : préparation, éléments du soir affichés", ombre()["key"] == KI and ombre(c="maj_maison")["key"] == KM
      and _tn["maj_images"]["tonight"] is not None and _tn["maj_maison"]["tonight"] is not None)
H[0] = ts(2026, 12, 3, 23, 30)
pilot.stop("test")
_tn = {c["id"]: c for c in pilot.public()["classes"]}
check("arrêt d'urgence (ombres) : tonight vide pour les deux classes en ombre", _tn["maj_images"]["tonight"] is None
      and _tn["maj_maison"]["tonight"] is None and pilot._P["ombres"] == {})
recharger()
pilot._load()
with open(pilot.FILE) as f:
    _d = json.load(f)
check("arrêt d'urgence (ombres) : ombres vides sur disque et après rechargement", _d.get("ombres") == {} and pilot._P["ombres"] == {})
pilot._STOP["mem"] = False
os.remove(pilot.STOP_FILE)

# instance de test : rien
for _mode in ("autonome", "préavis"):
    soir(20, 5)
    mandats("ombre", _mode)
    os.environ["INFRADASH_STAGING"] = "1"
    _eff = pilot.effective_mode
    pilot.effective_mode = lambda c, now=None, _m=_mode: _m
    try:
        tourne2([EM])
        H[0] = ts(2026, 12, 3, 23, 30)
        tourne2([EM])
        _pend = pilot.pending_notices()
    finally:
        pilot.effective_mode = _eff
        os.environ.pop("INFRADASH_STAGING")
    check(f"instance de test (maj_maison {_mode}) : aucun appel, aucun préavis", AG.appels == [] and _pend == [] and pilot._P["notices"] == {})

# relevé de l'espace Docker : entrée absente, trop vieux, valeur douteuse → « attendre » au journal, rien déposé
_DOCKER_TXT = "espace Docker du NAS insuffisant ou non relevé"
for _nom, _dk, _attendu in (("entrée /var/lib/docker absente (Docker en dossier)", {"cible": "/mnt/user/system/docker"}, "attendre"),
                            ("relevé de 16 min", {"age": 960}, "attendre"),
                            ("relevé de 15 min pile", {"age": 900}, "lancer"),
                            ("10 Gio moins un octet", {"libre": 10 * G - 1}, "attendre"),
                            ("10 Gio pile", {"libre": 10 * G}, "lancer"),
                            ("valeur non numérique", {"libre": "beaucoup"}, "attendre"),
                            ("valeur booléenne", {"libre": True}, "attendre"),
                            ("valeur négative", {"libre": -1}, "attendre"),
                            ("valeur réelle entière (50 Gio) : un réel, même entier, n'est pas un relevé", {"libre": float(50 * G)}, "attendre"),
                            ("valeur réelle non entière", {"libre": 50 * G + 0.5}, "attendre"),
                            ("valeur NaN", {"libre": float("nan")}, "attendre"),
                            ("relevé absent", {"sched": None}, "attendre"),
                            ("relevé sans date", {"sched": {"df": [{"source": "/dev/loop2", "size": 1, "used": 0, "avail": 50 * G,
                                                                   "target": "/var/lib/docker"}]}}, "attendre"),
                            ("df illisible", {"sched": {"df": "x", "t": 0.0}}, "attendre"),
                            ("deux entrées /var/lib/docker", {"sched": {"df": [{"avail": 50 * G, "target": "/var/lib/docker"},
                                                                               {"avail": 50 * G, "target": "/var/lib/docker"}], "t": 0.0}}, "attendre")):
    soir(20, 5)
    mandats("ombre", "autonome")
    if "sched" in _dk and isinstance(_dk["sched"], dict) and "t" in _dk["sched"]:
        _dk = {"sched": dict(_dk["sched"], t=H[0] - 60)}
    tourne2([EM], **_dk)
    _l = lmai()[-1]
    if _attendu == "attendre":
        check(f"espace Docker, {_nom} : « attendre » au journal, rien déposé", _l["verdict"] == "attendre" and _l["raison"] == _DOCKER_TXT
              and AG.appels == [] and nuit() is None)
    else:
        check(f"espace Docker, {_nom} : déposé", _l["verdict"] == "lancer" and appels() == [EM["id"]])
# contexte : les trois clés toujours posées ; docker_free entier exact
mandats("ombre", "autonome")
soir(20, 5)
for _libre, _vu in ((50 * G, 50 * G), (float(50 * G), None), (50 * G + 0.5, None), (True, None), ("1", None), (-5, None), (float("inf"), None)):
    monde_maj([EM], PROJ)
    docker(libre=_libre)
    _c = pilot._ctx_maj(EM, KM, pilot.item_steps(EM, ACTS), "autonome", H[0], 20, pilot.MAJ_MIN_LEAD_S, [], [], "2026-12-03", "maj_maison")
    check(f"contexte maj_maison : docker_free={_libre!r} → {_vu!r}", "docker_free" in _c and _c["docker_free"] == _vu
          and type(_c["docker_free"]) is (int if _vu is not None else type(None)) and "docker_age_s" in _c and isinstance(_c["worst_end_ok"], bool))
docker(sched=None)
_c = pilot._ctx_maj(EM, KM, pilot.item_steps(EM, ACTS), "autonome", H[0], 20, pilot.MAJ_MIN_LEAD_S, [], [], "2026-12-03", "maj_maison")
check("contexte maj_maison : sans relevé, docker_free et docker_age_s présents et None", _c["docker_free"] is None and _c["docker_age_s"] is None
      and _c["classe"] == "maj_maison" and pilot.decide(EM, _c)[0] == "attendre")
docker()
_c = pilot._ctx_maj(EI, KI, pilot.item_steps(EI, ACTS), "autonome", H[0], 20, pilot.MAJ_MIN_LEAD_S, [], [], "2026-12-03", "maj_images")
check("contexte maj_images : inchangé (classe maj_images, pas de clés Docker)", _c["classe"] == "maj_images" and "docker_free" not in _c
      and "worst_end_ok" not in _c)
# durée au pire : un lot de 3 reconstructions à 05 h 30 finirait à 08 h 00 → attendre ; à 05 h 00, déposé
_L3 = construire(mai("nas:m1", priority="basse"), mai("nas:m2", priority="basse"), mai("nas:m3", priority="basse"))["lot:nas:build:1"]
for _hm, _attendu in (((5, 30), "attendre"), ((5, 0), "lancer")):
    soir(20, 5)
    mandats("ombre", "autonome")
    tourne2([avec(_L3, creneau(2026, 12, 4, *_hm))], ("m1", "m2", "m3"))
    _l = lmai()[-1]
    check(f"durée au pire : lot de 3 à {_hm[0]:02d} h {_hm[1]:02d} → {_attendu}", _l["verdict"] == _attendu
          and (_l["raison"] == "le créneau ne finirait pas avant 8 h au pire" if _attendu == "attendre" else len(AG.appels) == 1)
          and _l["faits"]["worst_end_ok"] is (_attendu == "lancer"))
# F2 (relecture finale) : la durée au pire se compte par étape `build` (40 min de build + 10 min d'up chacune), pas par commande :
# une seule commande à deux paires build/up compte 100 min. Créneau forcé (night_slot remplacé) pour viser la borne de 8 h.
_DP_CMDS = [f"cd {_M} && docker compose build --pull a && docker compose up -d a && docker compose build --pull b && docker compose up -d b"]
_DP = construire(mai("nas:m1", cmds=_DP_CMDS))["nas:m1"]
_D1 = construire(mai("nas:m1"))["nas:m1"]
_NS = pilot.night_slot
for _it, _hm, _attendu, _quoi in ((_DP, (6, 19), True, "une commande, deux paires build/up, à 06 h 19"),
                                  (_DP, (6, 21), False, "une commande, deux paires build/up, à 06 h 21"),
                                  (_D1, (6, 21), True, "une commande, une paire, à 06 h 21 (témoin)")):
    construire(mai("nas:m1", cmds=_DP_CMDS if _it is _DP else None))   # plan de correction de l'élément essayé
    soir(20, 5)
    mandats("ombre", "autonome")
    monde_maj([_it], ("m1",))
    docker()
    pilot.night_slot = lambda item, now_local, _s=ts(2026, 12, 4, *_hm): _s
    try:
        _c = pilot._ctx_maj(_it, pilot.item_key(_it), pilot.item_steps(_it, ACTS), "autonome", H[0], 20, pilot.MAJ_MIN_LEAD_S, [], [],
                            "2026-12-03", "maj_maison")
    finally:
        pilot.night_slot = _NS
    check(f"durée au pire par étape build : {_quoi} → worst_end_ok {_attendu}", _c["worst_end_ok"] is _attendu)
construire(maj("nas:outil"), mai("nas:m1"))

# _cle_entree : clé d'un créneau de l'agenda selon sa classe (préfixe « maison: » pour maj_maison)
_eM = {"start": T210, "actions": list(EM["actions"]), "mandate": {"classe": "maj_maison"}}
_eI = {"start": T310, "actions": list(EI["actions"]), "mandate": {"classe": "maj_images"}}
check("_cle_entree : créneau maj_maison sans écriture d'intention → clé « maison: » de l'élément", pilot._cle_entree(_eM, None) == KM)
check("_cle_entree : créneau maj_images → clé « maj: » inchangée", pilot._cle_entree(_eI, None) == KI
      and pilot._cle_entree(dict(_eI, mandate={}), None) == KI)
check("_cle_entree : écriture d'intention de l'autre classe ignorée", pilot._cle_entree(_eM, {"key": KI, "classe": "maj_images"}) == KM
      and pilot._cle_entree(_eM, {"key": KM, "classe": "maj_maison"}) == KM)

# réussites manuelles de maj_maison : seule une exécution avec une étape build compte
with open(remedy.AUDIT_FILE, "w") as f:
    f.write("\n".join([ligne(steps=[{"kind": "cd"}, {"kind": "up"}]), ligne(steps=[{"kind": "cd"}, {"kind": "up"}]),
                       ligne(steps=[{"kind": "cd"}, {"kind": "pull"}, {"kind": "up"}])]) + "\n")
check("manual_ok_count(maj_maison) : cd + up non compté", pilot.manual_ok_count("maj_maison") == 0)
check("manual_ok_count(maj_images) : inchangé (cd + up et cd + pull + up comptés)", pilot.manual_ok_count("maj_images") == 3)
with open(remedy.AUDIT_FILE, "a") as f:
    f.write(ligne(steps=[{"kind": "cd"}, {"kind": "build"}, {"kind": "up"}]) + "\n")
check("manual_ok_count(maj_maison) : cd + build + up compté", pilot.manual_ok_count("maj_maison") == 1)
check("manual_ok_count(maj_images) : une reconstruction n'est pas une mise à jour d'images", pilot.manual_ok_count("maj_images") == 3)
os.remove(remedy.AUDIT_FILE)

# ------------------------------------------------------------------------------------------------ suites d'une reconstruction (tâche 5)
# Projet 3a, tâche 5 : disjoncteur par classe, retenue commune, nuits sans lancement, cohabitation avec redemarrage. Mêmes témoins que la
# boucle du soir ; aucune machine contactée, aucune commande lancée.
MAI_RX = re.compile(r"\d+\.\d+|\bm1\b|outil|ghcr|docker|compose|build|ssh|/mnt|Reconstruire|Mettre à jour|:1\b")
MAI_TRIP = ("Pilote : disjonction. Une reconstruction d'image maison lancée par le pilote a fini « échec ». {etat} Classe « Reconstruction "
            "d'images maison » remise en ombre, mandat effacé, actions concernées retenues 30 jours. Réarmement dans l'app, pas avant 24 h.")
IMG_TRIP = ("Pilote : disjonction. Une mise à jour d'images du NAS lancée par le pilote a fini « échec ». L'ancienne version a été remise et "
            "relue en marche. Classe « Mise à jour d'images hors base de données » remise en ombre, mandat effacé, actions concernées "
            "retenues 30 jours. Réarmement dans l'app, pas avant 24 h.")


def emj(jour=3):
    """Reconstruction EM avec son créneau de 02 h 10 la nuit du `jour` au lendemain."""
    return avec(EM, creneau(2026, 12, jour + 1, 2, 10))


def depot_mai(jour=3):
    """Passage de 20 h 05 du jour `jour` (maj_maison autonome) : dépôt de la reconstruction pour 02 h 10 ; rend la dernière entrée."""
    soir(20, 5, jour=jour)
    tourne2([emj(jour)])
    return AG.entries[-1]


def fin_mai(e, status, launched=None, undo=None, jour=3, done=_SANS):
    fin(e, status, launched=launched, undo=undo, jour=jour, items=[emj(jour)], projets=PROJ, done=done)


def compteurs():
    """Compteurs témoins des deux autres classes (nuits sans lancement, essais), posés à la main avant un résultat."""
    with pilot._mx:
        pilot._P["sans_lancement"].update({KI: {"n": 2, "t": H[0]}, KM: {"n": 1, "t": H[0]}})
        pilot._P["items"].update({KI: {"tries": [H[0]], "skip_until": H[0] + 3 * J}, KM: {"tries": [H[0]], "skip_until": H[0] + 3 * J},
                                  "restart:nas:forgejo": {"tries": [H[0]], "skip_until": H[0] + 3 * J}})
        return json.dumps([pilot._P["sans_lancement"], pilot._P["items"]], sort_keys=True)


def rearmer_c(classe, mode="autonome"):
    """Réarmement simulé de `classe` (nouveau mandat scellé, mode_since postérieur à la disjonction), sans rien d'autre."""
    pilot.class_state(classe)
    m = {"id": "mr" + uuid_court(), "classe": classe, "mode": mode, "signed": H[0], "expires": H[0] + 90 * J}
    m["mac"] = pilot.mandate_seal(m, pilot.mandate_key())
    with pilot._mx:
        pilot._P["classes"][classe].update(mode=mode, mandate=m, mode_since=H[0])
        pilot._save()


remedy.all_actions = lambda: list(ACTS)
construire(maj("nas:outil"), mai("nas:m1"))
check("suites maj_maison : constante MAISON_QUOI fixe, sans version ni nom", pilot.MAISON_QUOI == "une reconstruction d'image maison"
      and pilot.CLASSES["maj_maison"]["quoi"] == pilot.MAISON_QUOI and pilot.CLASSES["maj_images"]["quoi"] == pilot.MAJ_QUOI
      and pilot.MAJ_QUOI == "une mise à jour d'images du NAS")

# échec lancé d'une reconstruction : maj_maison seule disjonctée ; maj_images et redemarrage gardent mandat, mode et compteurs
soir(20, 5)
mandats("autonome", "autonome")
MRED = red_preavis()
_mi = dict(pilot.class_state("maj_images")["mandate"])
E = depot_mai()
check("suites maj_maison : dépôt de départ", appels() == [EM["id"]] and E["mandate"]["classe"] == "maj_maison" and E["actions"] == ["nas:m1"])
_cpt = compteurs()
fin_mai(E, "échec", launched=True, undo="fait", done=0)
_sk, _si, _sr = (pilot.class_state(c) for c in ("maj_maison", "maj_images", "redemarrage"))
check("suites maj_maison : échec lancé → maj_maison en ombre, mandat effacé, tripped_at posé",
      _sk["mode"] == "ombre" and _sk["mandate"] is None and _sk["tripped_at"] == H[0] and pilot._tripped(_sk))
check("suites maj_maison : maj_images intacte (mode, mandat valide, pas de disjonction)", _si["mode"] == "autonome" and _si["mandate"] == _mi
      and _si["tripped_at"] is None and pilot.mandate_ok("maj_images", _mi["id"])[0])
check("suites maj_maison : redemarrage intacte (mode, mandat valide, pas de disjonction)", _sr["mode"] == "préavis" and _sr["mandate"] == MRED
      and _sr["tripped_at"] is None and pilot.mandate_ok("redemarrage", "mred")[0])
_sl = dict(pilot._P["sans_lancement"])
check("suites maj_maison : compteurs de maj_images et de redemarrage intacts",
      _sl.get(KI) == {"n": 2, "t": json.loads(_cpt)[0][KI]["t"]} and pilot._P["items"].get(KI) == json.loads(_cpt)[1][KI]
      and pilot._P["items"].get("restart:nas:forgejo") == json.loads(_cpt)[1]["restart:nas:forgejo"])
check("suites maj_maison : actions de la reconstruction retenues", set(pilot._P["holds"]) == {"nas:m1"})
check("suites maj_maison : seuls les créneaux de maj_maison sont annulés", AG.annul_classes == ["maj_maison"])
check("suites maj_maison : acted rangé sous maj_maison, marqué incertain", [(a["classe"], a["uncertain"]) for a in pilot._P["acted"]
                                                                            if a["entry"] == E["id"]] == [("maj_maison", True)])
_m = pilot.take_messages()
check("suites maj_maison : message de disjonction fixe, « ancienne image remise » (undo fait, done 0)",
      _m == [MAI_TRIP.format(etat="L'ancienne image a été remise et relue en marche.")])
check("suites maj_maison : message sans adresse, nom d'image, projet, version ni commande ; jamais « corrigé »",
      not MAI_RX.search(_m[0]) and "corrig" not in _m[0] and "mise à jour d'images" not in _m[0])
_ev = [e for e in evenements("disjoncté") if e["level"] == "crit"]
check("suites maj_maison : un événement crit, fixe, sans nom", len(_ev) == 1 and _ev[0]["title"] == "Pilote disjoncté : Reconstruction d'images maison"
      and _ev[0]["detail"].startswith("Créneau du pilote « échec » pour une reconstruction d'image maison après lancement ; ancienne image "
                                      "remise et relue en marche ; actions retenues 30 jours : retour en ombre")
      and not MAI_RX.search(_ev[0]["title"] + _ev[0]["detail"]))
H[0] += 60
tourne2([emj(3)])
check("suites maj_maison : créneau traité une seule fois", pilot.take_messages() == [] and AG.annul_classes == ["maj_maison"])

# retenue commune : la reconstruction retenue est écartée la nuit suivante (classe réarmée), maj_images dépose son élément
soir(20, 5, jour=4)
rearmer_c("maj_maison")
with pilot._mx:   # essais témoins posés à la main par compteurs() : retirés, ils feraient « attendre » (report en cours)
    pilot._P["items"].pop(KI, None)
    pilot._P["items"].pop(KM, None)
tourne2([emj(4), item_nuit(4)])
_l = lmai()[-1]
check("retenue commune : reconstruction retenue → écarter (déjà tentée), jamais déposée", _l["verdict"] == "écarter" and "déjà tentée" in _l["raison"]
      and EM["id"] not in appels()[1:])
check("retenue commune : maj_images, qui ne contient pas l'action retenue, dépose", appels()[1:] == [E1["id"]])
with pilot._mx:
    pilot._P["holds"]["nas:outil"] = {"t": H[0], "titre": "posée par une reconstruction"}
for _e in AG.entries:   # créneaux témoins de la veille : passés, sans suite
    if _e["status"] == "planifié":
        _e["status"] = "simulé"
soir(20, 5, jour=5)
tourne2([emj(5), item_nuit(5)])
check("retenue commune : une retenue écarte l'élément qui la contient, quelle que soit la classe qui l'a posée",
      lmaj()[-1]["verdict"] == "écarter" and "déjà tentée" in lmaj()[-1]["raison"] and len(AG.appels) == 2)
check("retenue commune : levée dans l'app comme pour maj_images", pilot.release_hold("nas:m1")["ok"] is True and "nas:m1" not in pilot._P["holds"])

# échec lancé de maj_images : maj_maison garde mandat, mode et compteurs
soir(20, 5)
mandats("autonome", "autonome")
_mk = dict(pilot.class_state("maj_maison")["mandate"])
E = depot()
_cpt = compteurs()
fin(E, "échec", launched=True, undo="fait")
_sk, _si = pilot.class_state("maj_maison"), pilot.class_state("maj_images")
check("suites maj_images : maj_images disjonctée", _si["mode"] == "ombre" and _si["mandate"] is None and pilot._tripped(_si))
check("suites maj_images : maj_maison intacte (mode, mandat valide, pas de disjonction)", _sk["mode"] == "autonome" and _sk["mandate"] == _mk
      and _sk["tripped_at"] is None and pilot.mandate_ok("maj_maison", _mk["id"])[0])
check("suites maj_images : compteurs de maj_maison intacts", pilot._P["sans_lancement"].get(KM) == json.loads(_cpt)[0][KM]
      and pilot._P["items"].get(KM) == json.loads(_cpt)[1][KM])
check("suites maj_images : seules ses actions retenues, seuls ses créneaux annulés", set(pilot._P["holds"]) == {"nas:outil"}
      and AG.annul_classes == ["maj_images"])
check("suites maj_images : message de disjonction inchangé mot pour mot", pilot.take_messages() == [IMG_TRIP])

# « à confirmer » d'une reconstruction : disjonction, retenue, « état à vérifier », jamais « remise »
soir(20, 5)
mandats("autonome", "autonome")
E = depot_mai()
fin_mai(E, "à confirmer")
_sk = pilot.class_state("maj_maison")
_m = pilot.take_messages()
check("à confirmer maj_maison : disjonction et retenue", _sk["mode"] == "ombre" and _sk["mandate"] is None and pilot._tripped(_sk)
      and set(pilot._P["holds"]) == {"nas:m1"} and pilot.class_state("maj_images")["mode"] == "autonome")
check("à confirmer maj_maison : message fixe « à vérifier dans l'app »", _m == [
    "Pilote : disjonction. L'exécution d'une reconstruction d'image maison par le pilote a été interrompue : état réel inconnu. État à "
    "vérifier dans l'app. Classe « Reconstruction d'images maison » remise en ombre, mandat effacé, actions concernées retenues 30 jours. "
    "Réarmement dans l'app, pas avant 24 h."])
check("à confirmer maj_maison : ni « remise », ni nom, ni commande", "remise et relue" not in _m[0] and not MAI_RX.search(_m[0]))
soir(20, 5)
mandats("autonome", "autonome")
E = depot_mai()
fin_mai(E, "à confirmer", launched=True, undo="fait", done=0)
_m = pilot.take_messages()
check("à confirmer maj_maison, undo fait et done 0 : jamais « remise »", len(_m) == 1 and "ancienne image" not in _m[0]
      and "vérifier dans l'app" in _m[0] and pilot.class_state("maj_maison")["mode"] == "ombre")

# « remise » seulement si undo == "fait" ET done est exactement l'entier 0
for _undo, _done, _attendu in (("fait", 0, "remise"), ("fait", 1, "partiel"), ("fait", None, "partiel"), ("fait", True, "partiel"),
                               ("fait", False, "partiel"), ("fait", "0", "partiel"), ("fait", 0.0, "partiel"), ("échec", 0, "vérifier"),
                               ("non", 0, "vérifier"), (None, 0, "vérifier"), ("à confirmer", 0, "vérifier")):
    soir(20, 5)
    mandats("autonome", "autonome")
    E = depot_mai()
    fin_mai(E, "échec", launched=True, undo=_undo, done=_done)
    _m = pilot.take_messages()
    _etat = {"remise": "L'ancienne image a été remise et relue en marche.",
             "partiel": "Retour arrière fait pour la commande en échec seulement : le reste est à vérifier dans l'app.",
             "vérifier": "État à vérifier dans l'app."}[_attendu]
    check(f"remise maj_maison : undo={_undo!r}, done={_done!r} → {_attendu}", _m == [MAI_TRIP.format(etat=_etat)]
          and pilot.class_state("maj_maison")["mode"] == "ombre" and set(pilot._P["holds"]) == {"nas:m1"})
    _ev = [e for e in evenements("disjoncté") if e["level"] == "crit"]
    check(f"remise maj_maison : undo={_undo!r}, done={_done!r}, événement cohérent", len(_ev) == 1
          and ("ancienne image remise" in _ev[0]["detail"]) is (_attendu == "remise") and not MAI_RX.search(_ev[0]["detail"]))

# échec dès le build (launched vrai, done 0, undo absent) : disjonction, jamais « rien n'a changé »
soir(20, 5)
mandats("autonome", "autonome")
E = depot_mai()
fin_mai(E, "échec", launched=True, undo=None, done=0)
_m = pilot.take_messages()
check("échec au build : disjonction de maj_maison et retenue, état à vérifier", pilot.class_state("maj_maison")["mode"] == "ombre"
      and set(pilot._P["holds"]) == {"nas:m1"} and len(_m) == 1 and "État à vérifier dans l'app." in _m[0] and "rien" not in _m[0])

# créneau d'un autre mandat de maj_maison (re-signé, ou pilot.json perdu) : retenue ; disjonction seulement hors ombre
soir(20, 5)
mandats("autonome", "ombre")
_mi = dict(pilot.class_state("maj_images")["mandate"])
AG.entries.append({"id": "anc1", "item_id": EM["id"], "host": "nas", "title": "x", "origin": "pilote", "status": "échec", "start": T210,
                   "actions": ["nas:m1"], "mandate": {"id": "ancien", "classe": "maj_maison"},
                   "result": {"launched": True, "done": 0, "total": 1, "finished": T210 + 600, "undo": "fait"}})
H[0] = T210 + 1800
tourne2([emj(3)])
check("autre mandat, maj_maison en ombre : retenue, pas de disjonction ni de message, maj_images intacte",
      set(pilot._P["holds"]) == {"nas:m1"} and pilot.class_state("maj_maison")["tripped_at"] is None and pilot.take_messages() == []
      and pilot.class_state("maj_images")["mandate"] == _mi)
soir(20, 5)
mandats("autonome", "autonome")
AG.entries.append({"id": "anc2", "item_id": EM["id"], "host": "nas", "title": "x", "origin": "pilote", "status": "échec", "start": T210,
                   "actions": ["nas:m1"], "mandate": {"id": "ancien", "classe": "maj_maison"},
                   "result": {"launched": True, "done": 0, "total": 1, "finished": T210 + 600, "undo": "fait"}})
H[0] = T210 + 1800
tourne2([emj(3)])
check("autre mandat, maj_maison hors ombre : disjonction de maj_maison seule", pilot.class_state("maj_maison")["mode"] == "ombre"
      and pilot.class_state("maj_images")["mode"] == "autonome" and set(pilot._P["holds"]) == {"nas:m1"} and AG.annul_classes == ["maj_maison"])

# annulé, simulé : rien
for _st in ("annulé", "simulé"):
    soir(20, 5)
    mandats("autonome", "autonome")
    E = depot_mai()
    fin_mai(E, _st)
    check(f"suites maj_maison : {_st} → ni disjonction, ni retenue, ni nuit sans lancement, ni essai",
          pilot.class_state("maj_maison")["mode"] == "autonome" and pilot._P["holds"] == {} and pilot._P["sans_lancement"] == {}
          and KM not in pilot._P["items"] and pilot.take_messages() == [])

# trois nuits de suite sans lancement : une seule alerte, puis « écarter »
soir(20, 5)
mandats("autonome", "autonome")
for _j in (3, 4, 5):
    E = depot_mai(jour=_j)
    check(f"nuits maj_maison : dépôt du {_j}", E["status"] == "planifié" and len(AG.appels) == _j - 2 and E["item_id"] == EM["id"])
    fin_mai(E, "reporté", jour=_j)
    check(f"nuits maj_maison : reporté du {_j} → {_j - 2} nuit(s), compté sous la clé « maison: », pas de disjonction",
          (pilot._P["sans_lancement"].get(KM) or {}).get("n") == _j - 2 and KI not in pilot._P["sans_lancement"]
          and KM in pilot._P["items"] and pilot.class_state("maj_maison")["mode"] == "autonome" and pilot._P["holds"] == {})
    if _j < 5:
        check(f"nuits maj_maison : pas d'alerte après {_j - 2} nuit(s)", pilot.take_messages() == [])
_m = pilot.take_messages()
check("nuits maj_maison : une seule alerte fixe à la 3e nuit, « à traiter à la main »", _m == [
    "Pilote : une reconstruction d'image maison n'a pas pu être lancée 3 nuits de suite (créneau reporté, périmé ou en échec avant "
    "lancement). Le pilote la laisse : à traiter à la main dans l'app."])
check("nuits maj_maison : un événement de l'app, fixe", [e["title"] for e in evenements("nuits sans lancement")]
      == ["Pilote : 3 nuits sans lancement pour une reconstruction d'image maison"])
check("nuits maj_maison : le détail de l'événement parle de la reconstruction (F4)", [e["detail"] for e in evenements("nuits sans lancement")]
      == ["Créneau reporté, périmé ou en échec avant lancement 3 nuits de suite : le pilote laisse cette reconstruction, à traiter à la main."])
E = depot_mai(jour=6)
_l = lmai()[-1]
check("nuits maj_maison : la 4e soirée, écarter, rien déposé", len(AG.appels) == 3 and _l["verdict"] == "écarter" and "3 nuits" in _l["raison"])
soir(20, 5)
mandats("autonome", "autonome")
E = depot_mai(jour=3)
fin_mai(E, "périmé", jour=3)
E = depot_mai(jour=4)
fin_mai(E, "échec", launched=False, jour=4)
check("nuits maj_maison : périmé puis échec sans lancement → 2 nuits", (pilot._P["sans_lancement"].get(KM) or {}).get("n") == 2
      and pilot.class_state("maj_maison")["mode"] == "autonome")
E = depot_mai(jour=5)
fin_mai(E, "fait", launched=True, jour=5, done=1)
check("nuits maj_maison : un « fait » remet le compteur à zéro, compté sous maj_maison", KM not in pilot._P["sans_lancement"]
      and pilot.take_messages() == [] and [a["classe"] for a in pilot._P["acted"] if a["entry"] == E["id"]] == ["maj_maison"])

# essai manqué : trois dépôts refusés par l'agenda en 24 h → un message fixe, accordé au féminin
soir(20, 5)
mandats("ombre", "autonome")
AG.refus = True
for _i in range(3):
    tourne2([EM])
    H[0] += 3601
_ab = [m for m in pilot.take_messages() if "pas pu être" in m]
check("essai manqué maj_maison : message fixe", _ab == ["Pilote : une reconstruction d'image maison n'a pas pu être traitée : dépôt refusé "
                                                        "par l'agenda. Abandon pour 24 h, à traiter à la main dans l'app."])
check("essai manqué maj_maison : événement accordé aussi", [e["title"] for e in evenements("pas pu être")]
      == ["Pilote : une reconstruction d'image maison n'a pas pu être traitée"])
AG.refus = False

# préavis du soir parti puis abandonné : phrase fixe de la classe ; celle de maj_images inchangée
pilot.take_messages()
pilot._preavis_abandonne({"classe": "maj_maison", "sent_t": H[0]})
pilot._preavis_abandonne({"classe": "maj_images", "sent_t": H[0]})
check("préavis abandonné : phrases fixes par classe", pilot.take_messages() == [
    "Pilote : la reconstruction annoncée ce soir n'aura pas lieu cette nuit (conditions plus réunies au moment de la planifier). Rien n'a "
    "été planifié.",
    "Pilote : la mise à jour annoncée ce soir n'aura pas lieu cette nuit (conditions plus réunies au moment de la planifier). Rien n'a été "
    "planifié."] and pilot.MAJ_ABANDON_TXT == pilot.CLASSES["maj_images"]["abandon_txt"])

# cohabitation : redemarrage attend 30 min après une reconstruction sur ses conteneurs, et pendant qu'elle tourne
soir(20, 5)
mandats("ombre", "autonome")
E = depot_mai()
check("cohabitation maj_maison : conteneurs concernés notés dans l'écriture d'intention", nuit()["names"] == ["m1-app-1"]
      and nuit()["classe"] == "maj_maison")
CTS_M = [ct("m1-app-1", "m1", "app", workdir="/mnt/user/appdata/m1", health="unhealthy"),
         ct("autre-app-1", "autre", "app", workdir="/mnt/user/appdata/autre", health="unhealthy")]
RIT_M = [item("m1-app-1"), item("autre-app-1")]


def cohab_mai(apres_min, status="fait", mandat=_SANS):
    E["status"] = status
    E["result"] = {"launched": True, "done": 1, "total": 1, "finished": T210 + 20 * 60, "undo": None}
    if status == "en cours":
        del E["result"]
    if mandat is not _SANS:
        E["mandate"] = mandat
    H[0] = T210 + 20 * 60 + apres_min * 60
    with pilot._mx:
        pilot._P["last"] = {}
    monde([emj(3)] + RIT_M, cts={"nas": CTS_M, "homelab": []})
    pilot.run()
    return red_lignes()


_r = cohab_mai(10)
check("cohabitation maj_maison : reconstruit il y a 10 min → attendre (texte de redemarrage inchangé)",
      _r["restart:nas:m1-app-1"]["verdict"] == "attendre" and _r["restart:nas:m1-app-1"]["raison"] ==
      "mise à jour d'images en cours ou finie il y a moins de 30 min sur ce conteneur : le retour arrière éventuel passe d'abord")
check("cohabitation maj_maison : autre conteneur du NAS → règles normales", _r["restart:nas:autre-app-1"]["verdict"] == "lancer")
_r = cohab_mai(29)
check("cohabitation maj_maison : 29 min → attendre", _r["restart:nas:m1-app-1"]["verdict"] == "attendre")
_r = cohab_mai(40)
check("cohabitation maj_maison : reconstruit il y a 40 min → règles normales", _r["restart:nas:m1-app-1"]["verdict"] == "lancer")
_r = cohab_mai(0, status="en cours")
check("cohabitation maj_maison : reconstruction en cours → attendre", _r["restart:nas:m1-app-1"]["verdict"] == "attendre"
      and _r["restart:nas:autre-app-1"]["verdict"] == "lancer")
_r = cohab_mai(0, status="en cours", mandat={"id": "x", "classe": "bizarre"})
check("cohabitation, classe illisible : comportement existant inchangé (pas compté par maj_recent)",
      "mise à jour d'images" not in _r["restart:nas:m1-app-1"]["raison"])
_en = {"origin": "pilote", "host": "nas", "status": "en cours", "start": T210}
check("_maj_recent : maj_maison et maj_images comptées, classe illisible ou absente non comptée (inchangé)",
      [pilot._maj_recent("nas", "m1-app-1", [dict(_en, mandate=m)], T210 + 60) for m in
       ({"classe": "maj_maison"}, {"classe": "maj_images"}, {"classe": "bizarre"}, {"classe": 5}, {}, "x")]
      == [True, True, False, False, False, False])
with pilot._mx:
    pilot._P["nights"]["2026-12-03"].pop("names", None)
_r = cohab_mai(10, mandat={"id": E["mandate"].get("id") if isinstance(E.get("mandate"), dict) else None, "classe": "maj_maison"})
check("cohabitation maj_maison : conteneurs concernés inconnus → tous les conteneurs du NAS attendent (le pire)",
      _r["restart:nas:m1-app-1"]["verdict"] == "attendre" and _r["restart:nas:autre-app-1"]["verdict"] == "attendre")

# entrée de classe illisible : comportement existant (toutes les classes hors ombre disjonctent, maj_maison comprise)
soir(20, 5)
mandats("autonome", "autonome")
AG.entries.append({"id": "ill5", "item_id": EM["id"], "host": "nas", "title": "x", "origin": "pilote", "status": "échec", "start": T210,
                   "actions": ["nas:m1"], "mandate": {"id": "mi" + "aut", "classe": ["maj_maison"]},
                   "result": {"launched": True, "done": 0, "total": 1, "finished": H[0] - 60, "undo": "fait"}})
H[0] += 60
tourne2([EM])
check("classe illisible : traitée comme avant (rangée sous « ? », toutes classes hors ombre disjonctées, actions retenues)",
      [a["classe"] for a in pilot._P["acted"] if a["entry"] == "ill5"] == ["?"] and pilot.class_state("maj_maison")["mode"] == "ombre"
      and pilot.class_state("maj_images")["mode"] == "ombre" and set(pilot._P["holds"]) == {"nas:m1"}
      and pilot._P["sans_lancement"] == {})

# _runs() : un créneau maj_maison est rendu avec sa classe (rapport du matin, carte)
soir(20, 5)
mandats("ombre", "autonome")
E = depot_mai()
E.update(status="échec", result={"launched": True, "done": 0, "total": 1, "finished": T210 + 600, "undo": "fait"})
_rr = [r for r in pilot._runs() if r["id"] == E["id"]]
check("_runs() : créneau maj_maison rendu avec sa classe, done, total et undo", len(_rr) == 1 and _rr[0]["classe"] == "maj_maison"
      and (_rr[0]["done"], _rr[0]["total"], _rr[0]["undo"], _rr[0]["launched"]) == (0, 1, "fait", True))
# F4 (relecture finale) : préavis du soir parti trop tard et dépôt abandonné, textes lus dans CLASSES[classe] ; ceux de maj_images
# inchangés à l'octet ; aucun titre, image, version, commande ni adresse dans le message Telegram
for _cl, _mot in (("maj_images", "mise à jour"), ("maj_maison", "reconstruction")):
    STATE.events.clear()
    pilot.take_messages()
    soir(20, 5)
    mandats("autonome", "autonome")
    with pilot._mx:
        pilot._P["notices"]["k-tard"] = {"classe": _cl, "host": "nas", "title": "Reconstruire m1 (image:2)", "tok": "abcd1234", "sent_t": None}
    H[0] = ts(2026, 12, 3, 23, 0, 30)
    pilot.notice_sent("k-tard", H[0])
    _m = pilot.take_messages()
    check(f"préavis trop tard, {_cl} : message fixe « {_mot} »", _m == [
        f"Pilote : le préavis de {_mot} de ce soir est parti trop tard. Rien ne sera planifié cette nuit ; le pilote reprendra demain soir."]
        and not re.search(r"\d+\.\d+\.\d+\.\d+|docker|compose|image|m1", _m[0]))
    check(f"préavis trop tard, {_cl} : titre de l'événement fixe", [e["title"] for e in evenements("trop tard")]
          == [f"Pilote : préavis de {_mot} envoyé trop tard"])
    soir(20, 5)
    _it, _k = (EI, KI) if _cl == "maj_images" else (EM, KM)
    with pilot._mx:
        pilot._P["nights"]["2026-12-03"] = {"key": _k, "classe": _cl, "slot": _it["slots"][0]["start"] + 3600, "deposited": False}
    STATE.events.clear()
    check(f"dépôt abandonné, {_cl} : heure annoncée plus proposée, rien déposé",
          pilot._deposit_maj_(_it, _k, "2026-12-03", H[0], "autonome", _cl) is False and nuit() is None)
    check(f"dépôt abandonné, {_cl} : titre de l'événement « {_mot} non déposée »",
          [e["title"] for e in STATE.recent_events(50) if "non déposée" in e.get("title", "")] == [f"Pilote : {_mot} non déposée"])

STATE.events.clear()
pilot.take_messages()
H[0] = time.time()
remedy.all_actions = _ALL_ACTIONS
STATE.events.clear()
pilot.take_messages()

print(f"\n{N[0]} contrôles réussis")
