#!/usr/bin/env python3
"""Tests de l'agenda de maintenance (infradash/agenda.py) sur des exemples écrits à la main.

@author : Jeff Pomponne

Aucune machine contactée, aucune commande exécutée : le moteur d'exécution est remplacé par un témoin qui note s'il est appelé.
L'agenda et la phrase secrète de test vivent dans un dossier temporaire, jamais dans data/ ni ~/.config.

Lancer :  python3 -I tools/test-agenda.py
Sortie :  une ligne par test, code retour 1 au premier échec.
"""
import json
import os
import re
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TMP = tempfile.mkdtemp(prefix="infradash-test-agenda-")
os.environ["INFRADASH_EXEC_FILE"] = os.path.join(TMP, "exec.json")
from infradash import agenda, remedy  # noqa: E402
from infradash.state import STATE  # noqa: E402

agenda.FILE = os.path.join(TMP, "agenda.json")
SALT = "00" * 16
with open(remedy.CFG_FILE, "w") as f:
    json.dump({"enabled": True, "salt": SALT, "hash": remedy.hash_pin("phrase de test", bytes.fromhex(SALT))}, f)
os.chmod(remedy.CFG_FILE, 0o600)
N = [0]


def check(name, cond):
    N[0] += 1
    print(("ok    " if cond else "ÉCHEC ") + name)
    if not cond:
        sys.exit(1)


SSH = "ssh root@192.168.2.3"
C_IMMICH = "cd /mnt/user/appdata/immich && docker compose pull && docker compose up -d"
C_FORGEJO = "cd /mnt/user/appdata/forgejo && docker compose pull forgejo && docker compose up -d forgejo"
C_NEXUS = "cd /mnt/user/appdata/nexus && docker compose build --pull nexus && docker compose up -d nexus"
ACTIONS = [{"id": "a1", "host": "nas", "title": "Mettre à jour Immich", "commands": [SSH, C_IMMICH]},
           {"id": "a2", "host": "nas", "title": "Lot applis", "commands": [SSH, C_FORGEJO, C_NEXUS]},
           {"id": "a3", "host": "nas", "title": "Projet retiré seul", "commands": [SSH, C_NEXUS]},
           {"id": "a4", "host": "nas", "title": "Commande interdite", "commands": [SSH, "docker system prune -af"]},
           {"id": "a5", "host": "nas", "title": "Trop long", "commands": [SSH] + [f"cd /mnt/user/appdata/p{i} && docker compose pull && docker compose up -d" for i in range(7)]}]
RX = re.compile(r"/appdata/(nexus|n8n)\b", re.I)
NOW = time.time()
SLOT = NOW + 6 * 3600
ITEMS = [{"id": "a1", "title": "Mettre à jour Immich", "host": "nas", "auto": True, "duration_min": 15, "actions": ["a1"],
          "slots": [{"start": SLOT, "end": SLOT + 900}, {"start": SLOT + 86400, "end": SLOT + 87300}]},
         {"id": "k1", "title": "Redémarrer le homelab", "host": "homelab", "auto": False, "duration_min": 20, "actions": ["k1"], "slots": [{"start": SLOT, "end": SLOT + 1200}]},
         {"id": "a2", "title": "Lot applis", "host": "nas", "auto": True, "duration_min": 20, "actions": ["a2"], "slots": [{"start": SLOT + 7200, "end": SLOT + 8400}]}]
STATE.set("slow", "vulns", {"actions": ACTIONS})
STATE.set("slow", "maint", {"items": ITEMS, "jobs": {"nas": [{"start": NOW + 3600, "end": NOW + 7200, "title": "Mover Unraid"}]}})
KEY = remedy.approval_key()

# ------------------------------------------------------------------------------------------------------ commandes
U, SK, ERR = agenda.units_for(ITEMS[0], ACTIONS, RX)
check("commandes : une unité par commande, avec son empreinte", ERR is None and len(U) == 1 and U[0]["command"] == C_IMMICH and len(U[0]["fp"]) == 16)
check("commandes : la connexion SSH n'est pas une commande", all(not u["command"].startswith("ssh ") for u in U))
U2, SK2, _ = agenda.units_for(ITEMS[2], ACTIONS, RX)
check("commandes : projet retiré (NEXUS) exclu, le reste gardé", [u["command"] for u in U2] == [C_FORGEJO] and SK2 == [C_NEXUS])
check("commandes : action à plusieurs commandes → le libellé nomme le projet", U2[0]["title"] == "Lot applis — forgejo" and U[0]["title"] == "Mettre à jour Immich")
check("commandes : rien que du retiré → refus", agenda.units_for({"actions": ["a3"]}, ACTIONS, RX)[2].startswith("Aucune commande"))
check("commandes : hors grammaire de remedy.py → refus", "non exécutable" in agenda.units_for({"actions": ["a4"]}, ACTIONS, RX)[2])
check("commandes : action disparue du plan → refus", "plus dans le plan" in agenda.units_for({"actions": ["zz"]}, ACTIONS, RX)[2])
check("commandes : au-delà de 6 par heure → refus", "limite" in agenda.units_for({"actions": ["a5"]}, ACTIONS, RX)[2])

# ---------------------------------------------------------------------------------------------------- validation
r = agenda.approve("a1", slot=0, pin="mauvaise")
check("validation : mauvaise phrase secrète → refus", r["ok"] is False and r.get("pin") and agenda.public()["entries"] == [])
check("validation : sans phrase secrète → refus", agenda.approve("a1", slot=0)["ok"] is False)
r = agenda.approve("a1", slot=0, pin="phrase de test", ip="192.168.2.50")
E1 = next(e for e in agenda._A["entries"] if e["id"] == r["entry"]["id"])
check("validation : créneau proposé accepté, état planifié", r["ok"] and r["entry"]["status"] == "planifié" and r["entry"]["start"] == SLOT)
check("validation : scellée", agenda.seal_ok(E1, KEY))
check("validation : la réponse ne contient ni sceau ni commande", "mac" not in r["entry"] and "units" not in r["entry"] and r["entry"]["n_units"] == 1)
check("validation : une action a un seul créneau à la fois", "déjà un créneau" in agenda.approve("a1", slot=1, pin="phrase de test")["error"])
check("validation : fichier agenda en 600", oct(os.stat(agenda.FILE).st_mode & 0o777) == "0o600")
r = agenda.approve("k1", slot=0)
check("validation : action manuelle → rappel, sans phrase secrète, sans commande", r["ok"] and r["entry"]["n_units"] == 0 and "Rappel" in r["entry"]["detail"])
check("validation : proposition inconnue", agenda.approve("zz", slot=0, pin="phrase de test")["ok"] is False)
check("validation : créneau proposé inexistant", agenda.approve("a2", slot=5, pin="phrase de test")["ok"] is False)
check("validation : heure choisie au-delà de 14 jours → refus", agenda.approve("a2", start=NOW + 15 * 86400, pin="phrase de test")["ok"] is False)
check("validation : heure passée → refus", agenda.approve("a2", start=NOW - 3600, pin="phrase de test")["ok"] is False)
r = agenda.approve("a2", start=NOW + 5400, pin="phrase de test")
check("validation : heure choisie sur une tâche planifiée → acceptée avec avertissement", r["ok"] and "Mover Unraid" in r["warnings"][0] and r["entry"]["origin"] == "choisi")
check("validation : commande NEXUS exclue du créneau", r["entry"]["n_units"] == 1 and r["entry"]["n_skipped"] == 1)
check("réservation : les créneaux validés du NAS sont rendus à maint.py", len(agenda.windows("nas")) == 2 and len(agenda.windows("homelab")) == 1)
check("annulation", agenda.cancel(r["entry"]["id"])["ok"] and len(agenda.windows("nas")) == 1)
check("annulation : impossible deux fois", agenda.cancel(r["entry"]["id"])["ok"] is False)
r = agenda.approve("a2", now=True, pin="phrase de test")
check("validation : « maintenant »", r["ok"] and r["entry"]["origin"] == "maintenant" and abs(r["entry"]["start"] - time.time()) < 5)
agenda.cancel(r["entry"]["id"])
agenda.refuse("a2")
check("refus : mémorisé 7 jours", 6.9 * 86400 < agenda.public()["refused"]["a2"] - time.time() <= 7 * 86400)
agenda.refuse("a2", undo=True)
check("refus : annulable", "a2" not in agenda.public()["refused"])

# ---------------------------------------------------------------------------------------------------------- sceau
check("sceau : une commande modifiée le casse", not agenda.seal_ok(dict(E1, units=[dict(E1["units"][0], command=C_FORGEJO)]), KEY))
check("sceau : une heure modifiée le casse", not agenda.seal_ok(dict(E1, start=E1["start"] + 3600), KEY))
check("sceau : sans clé (exécution désactivée) → invalide", not agenda.seal_ok(E1, None))
check("sceau : autre phrase secrète → invalide", not agenda.seal_ok(E1, b"x" * 32))


# ------------------------------------------------------------------------------------------------ contrôles avant
def fp(host, cmd):
    try:
        return remedy._fingerprint(host, remedy.parse(host, cmd))
    except remedy.Refused:
        return None


def ctx(**kw):
    c = {"now": NOW, "key": KEY, "enabled": True, "actions": ACTIONS, "fp": fp, "host_up": True, "backup_age_h": 5.0, "parity": "aucun",
         "lan_bps": 2e5, "gpu_util": 2.0, "remedy_busy": False, "runs_last_hour": 0, "max_runs_h": 6, "forced": False}
    c.update(kw)
    return c


def verdict(**kw):
    return agenda.precheck(E1, ctx(**kw))[0]


V, CH = agenda.precheck(E1, ctx())
check("contrôles : tout va bien → go", V == "go" and all(c["ok"] for c in CH))
check("contrôles : exécution désactivée → périmé", verdict(enabled=False) == "périmé")
check("contrôles : sceau cassé → périmé", agenda.precheck(dict(E1, mac="0" * 64), ctx())[0] == "périmé")
NEWER = [dict(ACTIONS[0], commands=[SSH, C_IMMICH.replace("immich", "immich2")])] + ACTIONS[1:]
check("contrôles : commande changée dans le plan → périmé", verdict(actions=NEWER) == "périmé")
check("contrôles : action disparue du plan → périmé", verdict(actions=ACTIONS[1:]) == "périmé")
check("contrôles : mêmes mots, étapes différentes → périmé", verdict(fp=lambda h, c: "autre") == "périmé")
check("contrôles : machine injoignable → reporter", verdict(host_up=False) == "reporter")
check("contrôles : sauvegarde de 30 h → reporter", verdict(backup_age_h=30.0) == "reporter")
check("contrôles : sauvegarde d'âge inconnu → reporter", verdict(backup_age_h=None) == "reporter")
check("contrôles : parité en cours → reporter", verdict(parity="en_cours") == "reporter")
check("contrôles : parité illisible → reporter", verdict(parity="inconnu") == "reporter")
check("contrôles : visionnage en cours → attendre", verdict(lan_bps=3e6) == "attendre")
check("contrôles : trafic inconnu → attendre", verdict(lan_bps=None) == "attendre")
check("contrôles : GPU occupé → attendre", verdict(gpu_util=80.0) == "attendre")
check("contrôles : « maintenant » passe outre le visionnage, pas la sauvegarde", verdict(lan_bps=3e6, forced=True) == "go" and verdict(backup_age_h=30.0, forced=True) == "reporter")
check("contrôles : autre exécution en cours → attendre", verdict(remedy_busy=True) == "attendre")
check("contrôles : limite horaire atteinte → attendre", verdict(runs_last_hour=6) == "attendre")
check("contrôles : le verdict le plus grave l'emporte", verdict(lan_bps=3e6, backup_age_h=None, enabled=False) == "périmé")
check("contrôles : le motif est lisible", any("Visionnage en cours (3.0 Mo/s" in c["text"] for c in agenda.precheck(E1, ctx(lan_bps=3e6))[1]))


# --------------------------------------------------------------------------------------------- vérification après
def rd(fresh=True, **cts):
    return {"fresh": fresh, "containers": [{"name": n, "state": s, "health": h, "restarts": r} for n, (s, h, r) in cts.items()]}


OK2 = [rd(immich=("running", "healthy", 0)), rd(immich=("running", "healthy", 0))]
check("vérification : en marche aux deux relevés → fait", agenda.verify_after(["immich"], OK2)[0] == "fait")
check("vérification : arrêté → échec", agenda.verify_after(["immich"], [OK2[0], rd(immich=("exited", "", 0))])[0] == "échec")
check("vérification : unhealthy → échec", agenda.verify_after(["immich"], [OK2[0], rd(immich=("running", "unhealthy", 0))])[0] == "échec")
check("vérification : redémarre entre les deux relevés → échec", "en boucle" in agenda.verify_after(["immich"], [OK2[0], rd(immich=("running", "", 2))])[1])
check("vérification : conteneur disparu → échec", agenda.verify_after(["immich"], [rd(), rd()])[0] == "échec")
check("vérification : relevé périmé → à confirmer, jamais fait", agenda.verify_after(["immich"], [OK2[0], rd(False, immich=("running", "healthy", 0))])[0] == "à confirmer")
check("vérification : aucun relevé → à confirmer", agenda.verify_after(["immich"], [])[0] == "à confirmer")
check("vérification : conteneurs inconnus → à confirmer", agenda.verify_after([], OK2)[0] == "à confirmer")

# --------------------------------------------------------------------------------------------------- ordonnanceur
CALLS = []
REAL_EXECUTE = agenda._execute
agenda._execute = lambda e: CALLS.append(e["id"])   # témoin : note l'appel, n'exécute rien
remedy.plan = remedy.execute_approved = lambda *a, **k: (_ for _ in ()).throw(AssertionError("le moteur ne doit pas être appelé dans ces tests"))
E1["start"] = time.time() - 60
os.environ["INFRADASH_STAGING"] = "1"
agenda.tick()
check("instance de test : créneau « simulé », rien d'exécuté", E1["status"] == "simulé" and CALLS == [])
del os.environ["INFRADASH_STAGING"]
K1 = next(e for e in agenda._A["entries"] if e["item_id"] == "k1")
K1["start"] = time.time() - 60
agenda.tick()
check("action manuelle à l'heure : rappel envoyé, rien d'exécuté", K1["status"] == "rappel envoyé" and CALLS == [])


def plan_again(start_offset, **kw):
    """Remet E1 à « planifié » pour l'heure voulue, avec un contexte de contrôle imposé."""
    E1.update(status="planifié", start=time.time() + start_offset)
    E1.pop("retry_at", None)
    E1["mac"] = agenda.seal(E1, KEY)
    agenda._ctx = lambda e, now: ctx(now=now, **kw)
    agenda._running["id"] = None
    agenda.tick()


plan_again(3600)
check("ordonnanceur : rien avant l'heure", E1["status"] == "planifié" and CALLS == [])
plan_again(-60, lan_bps=3e6)
check("ordonnanceur : visionnage → en attente, nouvel essai dans 5 min", E1["status"] == "planifié" and E1["retry_at"] > time.time() + 200 and CALLS == [])
plan_again(-50 * 60, lan_bps=3e6)
check("ordonnanceur : toujours occupé après 45 min → reporté, rien d'exécuté", E1["status"] == "reporté" and CALLS == [])
plan_again(-60, backup_age_h=None)
check("ordonnanceur : sauvegarde inconnue → reporté", E1["status"] == "reporté" and CALLS == [])
plan_again(-60, actions=NEWER)
check("ordonnanceur : plan changé → périmé", E1["status"] == "périmé" and CALLS == [])
plan_again(-50 * 60)
check("ordonnanceur : dashboard resté arrêté 50 min → reporté, pas de rattrapage", E1["status"] == "reporté" and CALLS == [])
plan_again(-60)
time.sleep(0.2)
check("ordonnanceur : contrôles réussis → exécution lancée une seule fois", E1["status"] == "en cours" and CALLS == [E1["id"]])
agenda.tick()
check("ordonnanceur : une exécution à la fois", CALLS == [E1["id"]])
agenda._A["loaded"] = False
agenda._load()
E1b = next(e for e in agenda._A["entries"] if e["id"] == E1["id"])
check("redémarrage du dashboard en pleine exécution → à confirmer", E1b["status"] == "à confirmer")

# ------------------------------------------------------------------------------- enchaînement d'une exécution
# Le vrai fil d'exécution, branché sur un moteur factice : on vérifie l'ordre des appels et ce qui arrête tout.
agenda.VERIFY_WAIT_S = 0
LOG = []


def engine(fp_ok=True, preflight=True, launch=True, fail_at=None):
    LOG.clear()

    def plan(aid, idx, ip=""):
        LOG.append(("plan", aid, idx))
        u = next(u for u in ENT["units"] if (u["aid"], u["idx"]) == (aid, idx))
        return {"ok": True, "plan_id": f"p{len(LOG)}", "fingerprint": u["fp"] if fp_ok else "autre", "preflight_ok": preflight,
                "checks": [{"ok": preflight, "text": "Dossier présent"}], "before": [{"line": f"/svc-{aid}-{idx} image:1 sha256:abc"}],
                "rollback": [f"images actuelles : /svc-{aid}-{idx} image:1"]}

    def execute_approved(plan_id, fingerprint, origin):
        LOG.append(("run", plan_id))
        return {"ok": True, "run": {"run_id": plan_id}} if launch else {"ok": False, "error": "Une exécution est déjà en cours."}

    def public():
        pid = LOG[-1][1]
        bad = fail_at is not None and len([x for x in LOG if x[0] == "run"]) == fail_at
        return {"run_id": pid, "status": "erreur" if bad else "ok", "steps": [{"text": "docker compose pull", "status": "erreur" if bad else "ok", "out": "manifest unknown"}]}
    remedy.plan, remedy.execute_approved, remedy._public = plan, execute_approved, public


def reading(state="running"):
    return lambda host: {"fresh": True, "containers": [{"name": f"svc-{u['aid']}-{u['idx']}", "state": state, "health": "", "restarts": 0} for u in ENT["units"]]}


def fresh_entry():
    e = {"id": "t1", "item_id": "a5x", "title": "Lot d'essai", "host": "nas", "start": time.time(), "created": time.time(), "status": "en cours",
         "units": [{"aid": "a2", "idx": 1, "command": C_FORGEJO, "fp": "f1", "title": "Forgejo"}, {"aid": "a1", "idx": 1, "command": C_IMMICH, "fp": "f2", "title": "Immich"}]}
    agenda._A["entries"].append(e)
    return e


ENT = fresh_entry(); engine(); agenda._reading = reading(); REAL_EXECUTE(ENT)
check("exécution : chaque commande est préparée puis lancée, dans l'ordre", [x[0] for x in LOG] == ["plan", "run", "plan", "run"] and LOG[0][1] == "a2")
check("exécution : tout en marche après → fait", ENT["status"] == "fait" and ENT["result"]["done"] == 2 and "2 conteneur(s)" in ENT["detail"])
ENT = fresh_entry(); engine(); agenda._reading = reading("exited"); REAL_EXECUTE(ENT)
check("exécution : un conteneur arrêté après → échec, avec les images d'avant", ENT["status"] == "échec" and "revenir en arrière" in ENT["detail"])
ENT = fresh_entry(); engine(fp_ok=False); REAL_EXECUTE(ENT)
check("exécution : empreinte différente au dernier moment → périmé, rien de lancé", ENT["status"] == "périmé" and not any(x[0] == "run" for x in LOG))
ENT = fresh_entry(); engine(preflight=False); REAL_EXECUTE(ENT)
check("exécution : vérifications préalables en échec → reporté, rien de lancé", ENT["status"] == "reporté" and not any(x[0] == "run" for x in LOG))
ENT = fresh_entry(); engine(launch=False); REAL_EXECUTE(ENT)
check("exécution : lancement refusé par le moteur → reporté", ENT["status"] == "reporté" and ENT["result"]["done"] == 0)
ENT = fresh_entry(); engine(fail_at=1); REAL_EXECUTE(ENT)
check("exécution : première commande en erreur → arrêt, la suivante n'est pas lancée", ENT["status"] == "échec" and len([x for x in LOG if x[0] == "run"]) == 1 and "manifest unknown" in ENT["detail"])
ENT = fresh_entry(); engine(fail_at=2); REAL_EXECUTE(ENT)
check("exécution : erreur à la deuxième → échec, une commande déjà faite", ENT["status"] == "échec" and ENT["result"]["done"] == 1)
ENT = fresh_entry(); engine(); agenda._reading = lambda host: {"fresh": False, "containers": []}; REAL_EXECUTE(ENT)
check("exécution : machine illisible après → à confirmer, jamais fait", ENT["status"] == "à confirmer")
check("exécution : le verrou « en cours » est toujours rendu", agenda._running["id"] is None)

print(f"{N[0]} tests passés.")
