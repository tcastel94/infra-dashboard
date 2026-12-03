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
from infradash import pilot, remedy, tgbot  # noqa: E402

pilot.FILE = os.path.join(TMP, "pilot.json")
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

print(f"\n{N[0]} contrôles réussis")
