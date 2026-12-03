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
os.environ["INFRADASH_PILOT_STOP_FILE"] = os.path.join(TMP, "pilot.stop")
os.environ.pop("INFRADASH_STAGING", None)
from infradash import agenda, pilot, remedy, state  # noqa: E402
from infradash.state import STATE  # noqa: E402

state.EVENTS_FILE = os.path.join(TMP, "events.jsonl")   # les événements des tests ne vont pas dans data/
agenda.FILE = os.path.join(TMP, "agenda.json")
pilot.FILE = os.path.join(TMP, "pilot.json")
pilot.JOURNAL = os.path.join(TMP, "pilot.jsonl")
remedy.AUDIT_FILE = os.path.join(TMP, "remedy-audit.jsonl")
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
REAL_CTX = agenda._ctx   # gardé pour les tests du pilote (contrôle du mandat relu par le vrai _ctx)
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


def engine(fp_ok=True, preflight=True, launch=True, fail_at=None, sans_undo=(), why="projet avec base de données"):
    """`sans_undo` : rangs (à partir de 1) des préparations qui n'annoncent aucun retour arrière automatique, avec la raison `why`."""
    LOG.clear()

    def plan(aid, idx, ip=""):
        LOG.append(("plan", aid, idx))
        u = next(u for u in ENT["units"] if (u["aid"], u["idx"]) == (aid, idx))
        rang = len([x for x in LOG if x[0] == "plan"])
        return {"ok": True, "plan_id": f"p{len(LOG)}", "fingerprint": u["fp"] if fp_ok else "autre", "preflight_ok": preflight,
                "checks": [{"ok": preflight, "text": "Dossier présent"}], "before": [{"line": f"/svc-{aid}-{idx} image:1 sha256:abc"}],
                "rollback": [f"images actuelles : /svc-{aid}-{idx} image:1"],
                "undo": [] if rang in sans_undo else [f"remettre l'image d'avant de svc-{aid}-{idx}"],
                "undo_why": why if rang in sans_undo else None}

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

# ------------------------------------------------------------------------------------ dépôt par le pilote (mandat)
# Créneau fixe, scellé AVANT l'ajout du mandat dans le sceau : un créneau déjà dans data/agenda.json doit rester valide.
E_ANCIEN = {"id": "0a1b2c3d4e5f", "item_id": "a1", "host": "nas", "start": 1796000000.4, "title": "Mettre à jour Immich", "origin": "proposé",
            "units": [{"aid": "a1", "idx": 1, "command": C_IMMICH, "fp": "0123456789abcdef", "title": "Mettre à jour Immich"}]}
MAC_ATTENDU = "e9e0ee4ba0a570ed9c78df27689f604b2e005857d125abc61b5bf41834564dbb"
check("sceau inchangé pour un créneau sans mandat", agenda.seal(E_ANCIEN, KEY) == MAC_ATTENDU)
check("sceau : un mandat vide n'entre pas dans le sceau", agenda.seal(dict(E_ANCIEN, mandate=None), KEY) == MAC_ATTENDU)

J = 86400
R_CMD = "docker restart forgejo"
R_ACTION = {"id": "restart:nas:forgejo", "host": "nas", "kind": "restart", "title": "Redémarrer le conteneur forgejo (unhealthy)", "commands": [R_CMD]}
R_ITEM = {"id": "restart:nas:forgejo", "kind": "restart", "title": "Redémarrer le conteneur forgejo (unhealthy)", "host": "nas", "auto": True,
          "remote_ok": True, "duration_min": 3, "actions": ["restart:nas:forgejo"], "image": "codeberg.org/forgejo/forgejo:9", "slots": []}
ALL = ACTIONS + [R_ACTION]
STATE.set("live", "nas_containers", [{"name": "forgejo", "state": "running", "health": "unhealthy", "image": "codeberg.org/forgejo/forgejo:9"}])
STATE.set("derived", "ops_actions", [R_ACTION])
STATE.set("slow", "maint", {"items": ITEMS + [R_ITEM], "jobs": {}})
T = time.time() + 1800


def poser(**champs):
    """Écrit l'état de la classe dans le fichier du pilote, comme si les jours étaient passés."""
    pilot.class_state("redemarrage")
    with pilot._mx:
        pilot._P["classes"]["redemarrage"].update(champs)
        pilot._save()


def entree(entry_id):
    return next(x for x in agenda._A["entries"] if x["id"] == entry_id)


r = agenda.approve("restart:nas:forgejo", start=T, via="pilote")
check("via pilote sans mandat : refusé", not r["ok"] and "mandat" in r["error"].lower() and not any(x.get("origin") == "pilote" for x in agenda._A["entries"]))
# Mandat de test signé par le vrai chemin (phrase secrète, conditions) : 15 jours d'ombre et 2 réussites manuelles au journal d'audit.
with open(remedy.AUDIT_FILE, "w") as f:
    for _ in range(2):
        f.write(json.dumps({"t": time.time() - J, "ok": True, "origin": "depuis 192.168.2.50", "steps": [{"kind": "restart"}]}) + "\n")
poser(shadow_since=time.time() - 15 * J, mode_since=time.time() - 15 * J)
SIGNE = pilot.sign("redemarrage", "préavis", "phrase de test")
check("préparation : mandat de test signé (préavis)", SIGNE["ok"] and pilot.mandate_ok("redemarrage")[0])
M_ID = SIGNE["mandate"]["id"]
r = agenda.approve("restart:nas:forgejo", start=T, via="pilote")
check("via pilote avec mandat : planifié, origine pilote", r["ok"] and r["entry"]["origin"] == "pilote" and r["entry"]["mandate"]["classe"] == "redemarrage")
EP = entree(r["entry"]["id"])
check("via pilote : ip « pilote », identifiant du mandat courant, sans phrase secrète", EP["ip"] == "pilote" and EP["mandate"] == {"id": M_ID, "classe": "redemarrage"} and EP["status"] == "planifié")
check("via pilote : créneau scellé, commande relue dans le plan", agenda.seal_ok(EP, KEY) and [u["command"] for u in EP["units"]] == [R_CMD])
check("via pilote : la réponse expose le mandat, ni sceau ni commande", r["entry"]["mandate"]["id"] == M_ID and "mac" not in r["entry"] and "units" not in r["entry"])
r = agenda.approve("a1", start=T, via="pilote")
check("via pilote sur une mise à jour : refusé", not r["ok"] and "pilote" in r["error"])
check("via pilote sur une action manuelle : refusé", not agenda.approve("k1", start=T, via="pilote")["ok"])
agenda.cancel(EP["id"])
open(pilot.STOP_FILE, "w").close()
r = agenda.approve("restart:nas:forgejo", start=T, via="pilote")
check("via pilote, arrêt d'urgence posé : refusé", not r["ok"] and "arrêt d'urgence" in r["error"].lower())
os.remove(pilot.STOP_FILE)
os.environ["INFRADASH_STAGING"] = "1"   # M8 : l'agenda refuse lui-même un dépôt du pilote sur une instance de test
r = agenda.approve("restart:nas:forgejo", start=T, via="pilote")
os.environ.pop("INFRADASH_STAGING")
check("via pilote sur une instance de test : refusé par l'agenda, rien ajouté", not r["ok"] and "test" in r["error"]
      and not any(x.get("origin") == "pilote" and x["status"] == "planifié" for x in agenda._A["entries"]))
r = agenda.approve("restart:nas:forgejo", start=T, via="pilote")
EP = entree(r["entry"]["id"])
check("arrêt d'urgence levé : dépôt de nouveau possible", r["ok"])
check("validation à la main d'un élément du pilote : phrase secrète toujours exigée", agenda.approve("restart:nas:forgejo", start=T)["ok"] is False)

# sceau
check("identifiant de mandat modifié dans le créneau : sceau invalide", not agenda.seal_ok(dict(EP, mandate=dict(EP["mandate"], id="autre")), KEY))
check("classe du mandat modifiée dans le créneau : sceau invalide", not agenda.seal_ok(dict(EP, mandate=dict(EP["mandate"], classe="autre")), KEY))
check("mandat retiré du créneau : sceau invalide", not agenda.seal_ok({k: v for k, v in EP.items() if k != "mandate"}, KEY))
check("mandat illisible dans le créneau : sceau invalide, sans exception", not agenda.seal_ok(dict(EP, mandate="x"), KEY))

# contrôles avant
OK_M = {"mandate_ok": True, "mandate_text": "Mandat du pilote valide"}
V, CH = agenda.precheck(EP, ctx(actions=ALL, **OK_M))
check("créneau du pilote, mandat valide → go", V == "go" and any(c["ok"] and c["text"] == "Mandat du pilote valide" for c in CH))
check("mandat révoqué avant l'heure : périmé", agenda.precheck(EP, ctx(actions=ALL, mandate_ok=False, mandate_text="Mandat du pilote invalide : aucun mandat"))[0] == "périmé")
check("contexte sans information de mandat : périmé", agenda.precheck(EP, ctx(actions=ALL))[0] == "périmé")
check("créneau sans mandat : aucun contrôle de mandat ajouté", not any("Mandat" in c["text"] for c in agenda.precheck(E1, ctx())[1]))
check("créneau du pilote : visionnage en cours → attendre", agenda.precheck(EP, ctx(actions=ALL, lan_bps=3e6, **OK_M))[0] == "attendre")
check("créneau du pilote : GPU occupé → attendre", agenda.precheck(EP, ctx(actions=ALL, gpu_util=80.0, **OK_M))[0] == "attendre")

# le vrai _ctx relit le mandat (copie sur le homelab : pas de lecture GPU par SSH)
EH = dict(EP, host="homelab")
c = REAL_CTX(EH, time.time())
check("contexte réel : mandat valide, créneau du pilote non forcé", c["mandate_ok"] is True and c["mandate_text"] == "Mandat du pilote valide" and c["forced"] is False)
check("contexte réel : origine du pilote modifiée à la main, toujours non forcé", REAL_CTX(dict(EH, origin="maintenant"), time.time())["forced"] is False)
check("contexte réel : créneau « maintenant » sans mandat toujours forcé, « proposé » non",
      REAL_CTX(dict(E_ANCIEN, host="homelab", origin="maintenant"), time.time())["forced"] is True
      and REAL_CTX(dict(E_ANCIEN, host="homelab"), time.time())["forced"] is False)
check("contexte réel : créneau sans mandat, rien sur le mandat", REAL_CTX(dict(E_ANCIEN, host="homelab"), time.time()).get("mandate_ok") is None)
open(pilot.STOP_FILE, "w").close()
c = REAL_CTX(EH, time.time())
check("contexte réel : arrêt d'urgence posé → mandat refusé, périmé", c["mandate_ok"] is False and agenda.precheck(EP, ctx(actions=ALL, mandate_ok=c["mandate_ok"], mandate_text=c["mandate_text"]))[0] == "périmé")
os.remove(pilot.STOP_FILE)
c = REAL_CTX(EH, SIGNE["mandate"]["expires"] + 1)
check("contexte réel : mandat expiré → périmé", c["mandate_ok"] is False and "expiré" in c["mandate_text"]
      and agenda.precheck(EP, ctx(actions=ALL, mandate_ok=c["mandate_ok"], mandate_text=c["mandate_text"]))[0] == "périmé")
check("contexte réel : autre classe dans le créneau → refusé", REAL_CTX(dict(EH, mandate={"id": M_ID, "classe": "autre"}), time.time())["mandate_ok"] is False)
SIGNE2 = pilot.sign("redemarrage", "préavis", "phrase de test")   # renouvellement : nouvel identifiant
c = REAL_CTX(EH, time.time())
check("contexte réel : mandat remplacé par un autre → périmé", SIGNE2["ok"] and SIGNE2["mandate"]["id"] != M_ID and c["mandate_ok"] is False
      and agenda.precheck(EP, ctx(actions=ALL, mandate_ok=c["mandate_ok"], mandate_text=c["mandate_text"]))[0] == "périmé")
pilot.revoke("redemarrage")
c = REAL_CTX(dict(EH, mandate={"id": SIGNE2["mandate"]["id"], "classe": "redemarrage"}), time.time())
check("contexte réel : classe revenue en ombre → périmé", c["mandate_ok"] is False
      and agenda.precheck(EP, ctx(actions=ALL, mandate_ok=c["mandate_ok"], mandate_text=c["mandate_text"]))[0] == "périmé")
r = agenda.approve("restart:nas:forgejo", start=T + 60, via="pilote")   # le mandat est relu avant tout autre motif de refus
check("via pilote, classe revenue en ombre : refusé pour le mandat", not r["ok"] and r["error"].startswith("Mandat du pilote invalide"))

# ordonnanceur : le créneau du pilote dont le mandat ne tient plus finit périmé, rien d'exécuté
EP.update(start=time.time() - 60)
agenda._ctx = lambda e, now: ctx(now=now, actions=ALL, **{k: v for k, v in REAL_CTX(dict(e, host="homelab"), now).items() if k.startswith("mandate_")})
agenda._running["id"] = None
n_calls = len(CALLS)
agenda.tick()
check("ordonnanceur : mandat révoqué avant l'heure → créneau du pilote périmé, rien d'exécuté", EP["status"] == "périmé" and len(CALLS) == n_calls)

# résultat « lancé » : le vrai fil d'exécution, moteur factice
ENT = fresh_entry(); engine(preflight=False); REAL_EXECUTE(ENT)
check("échec avant la première commande : launched faux", ENT["result"]["launched"] is False)
ENT = fresh_entry(); engine(fp_ok=False); REAL_EXECUTE(ENT)
check("empreinte changée avant toute commande : launched faux", ENT["status"] == "périmé" and ENT["result"]["launched"] is False)
ENT = fresh_entry(); engine(launch=False); REAL_EXECUTE(ENT)
check("lancement refusé par le moteur : launched faux", ENT["result"]["launched"] is False)
ENT = fresh_entry(); engine(fail_at=1); REAL_EXECUTE(ENT)
check("échec après une commande lancée : launched vrai", ENT["status"] == "échec" and ENT["result"]["launched"] is True)
ENT = fresh_entry(); engine(); agenda._reading = reading("exited"); REAL_EXECUTE(ENT)
check("vérification en échec après lancement : launched vrai", ENT["status"] == "échec" and ENT["result"]["launched"] is True)
ENT = fresh_entry(); engine(); agenda._reading = reading(); REAL_EXECUTE(ENT)
check("exécution réussie : launched vrai", ENT["status"] == "fait" and ENT["result"]["launched"] is True)
ENT = fresh_entry(); engine()
remedy._public = lambda: (_ for _ in ()).throw(RuntimeError("panne"))
REAL_EXECUTE(ENT)
check("erreur interne après une commande lancée : à confirmer, launched vrai", ENT["status"] == "à confirmer" and ENT["result"]["launched"] is True)
ENT = fresh_entry(); engine()
remedy.plan = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("panne"))
REAL_EXECUTE(ENT)
check("erreur interne avant toute commande : launched faux", ENT["status"] == "à confirmer" and ENT["result"]["launched"] is False)
check("le résultat « lancé » est exposé", agenda._pub(ENT)["result"]["launched"] is False)

# origine transmise au moteur pour un créneau du pilote
ORIGINES = []
ENT = fresh_entry(); engine(); agenda._reading = reading()
ENT.update(origin="pilote", mandate={"id": "m0123456789a", "classe": "redemarrage"})
_run = remedy.execute_approved
remedy.execute_approved = lambda plan_id, fingerprint, origin: ORIGINES.append(origin) or _run(plan_id, fingerprint, origin)
REAL_EXECUTE(ENT)
check("créneau du pilote : origine « pilote, mandat … » transmise au moteur", ORIGINES and all(o == "pilote, mandat m0123456789a" for o in ORIGINES))
ORIGINES.clear()
ENT = fresh_entry(); engine(); agenda._reading = reading()
remedy.execute_approved = lambda plan_id, fingerprint, origin: ORIGINES.append(origin) or _run(plan_id, fingerprint, origin)
REAL_EXECUTE(ENT)
check("créneau validé à la main : origine inchangée", ORIGINES and all(o.startswith("créneau validé le ") for o in ORIGINES))

# arrêt d'urgence : annulation des créneaux du pilote encore planifiés
for x in agenda._A["entries"]:   # repart d'un agenda sans créneau actif
    if x["status"] == "planifié":
        x["status"] = "annulé"
r = agenda.approve("a2", start=T, pin="phrase de test")
e_manuel = entree(r["entry"]["id"])
e_pilote = dict(EP, id="pilote000001", status="planifié", start=T)
e_pilote_cours = dict(EP, id="pilote000002", status="en cours", start=T)
e_pilote_fait = dict(EP, id="pilote000003", status="fait", start=T)
agenda._A["entries"] += [e_pilote, e_pilote_cours, e_pilote_fait]
check("cancel_pilot n'annule que les créneaux du pilote", agenda.cancel_pilot("arrêt d'urgence") == 1 and e_manuel["status"] == "planifié")
check("cancel_pilot : le créneau du pilote est annulé avec la raison", e_pilote["status"] == "annulé" and "arrêt d'urgence" in e_pilote["detail"])
check("cancel_pilot : exécution en cours et créneau terminé intacts", e_pilote_cours["status"] == "en cours" and e_pilote_fait["status"] == "fait")
check("cancel_pilot : rien à annuler → 0", agenda.cancel_pilot("arrêt d'urgence") == 0)

# annulation ou arrêt d'urgence arrivés pendant les contrôles (fenêtre hors verrou de tick) : rien n'est lancé
def tick_pendant(e, effet):
    """Rend `e` dû, puis lance tick avec un _ctx témoin qui joue `effet` pendant les contrôles (tout va bien par ailleurs)."""
    e.update(status="planifié", start=time.time() - 60)
    e.pop("retry_at", None)
    e["mac"] = agenda.seal(e, KEY)

    def ctx_temoin(x, now):
        effet()
        return ctx(now=now, actions=ALL, mandate_ok=True, mandate_text="Mandat du pilote valide")
    agenda._ctx = ctx_temoin
    agenda._running["id"] = None
    n = len(CALLS)
    agenda.tick()
    return len(CALLS) == n


e_course = dict(EP, id="pilote000010", history=[])
agenda._A["entries"].append(e_course)
pas_lance = tick_pendant(e_course, lambda: agenda.cancel_pilot("arrêt d'urgence"))
check("course : cancel_pilot pendant les contrôles → créneau du pilote annulé, rien d'exécuté", pas_lance and e_course["status"] == "annulé" and agenda._running["id"] is None)
pas_lance = tick_pendant(e_manuel, lambda: agenda.cancel(e_manuel["id"]))
check("course : annulation à la main pendant les contrôles → annulé, rien d'exécuté", pas_lance and e_manuel["status"] == "annulé" and agenda._running["id"] is None)
e_course2 = dict(EP, id="pilote000011", history=[])
agenda._A["entries"].append(e_course2)
pas_lance = tick_pendant(e_course2, lambda: open(pilot.STOP_FILE, "w").close())
check("course : arrêt d'urgence posé pendant les contrôles → créneau du pilote annulé, rien d'exécuté",
      pas_lance and e_course2["status"] == "annulé" and "Arrêt d'urgence" in e_course2["detail"] and agenda._running["id"] is None)
os.remove(pilot.STOP_FILE)
e_course3 = dict(EP, id="pilote000012", history=[])
agenda._A["entries"].append(e_course3)
_stopped = pilot.stopped
pilot.stopped = lambda: (_ for _ in ()).throw(OSError("illisible"))
pas_lance = tick_pendant(e_course3, lambda: None)
pilot.stopped = _stopped
check("course : état du pilote illisible juste avant le lancement → périmé, rien d'exécuté", pas_lance and e_course3["status"] == "périmé")
pas_lance = tick_pendant(e_course3, lambda: None)
check("témoin : sans incident, le même créneau du pilote est bien lancé", not pas_lance and e_course3["status"] == "en cours")
agenda._running["id"] = None

# arrêt d'urgence traité pendant la validation : pas de créneau ajouté après coup
SIGNE3 = pilot.sign("redemarrage", "préavis", "phrase de test")
_class_state = pilot.class_state


def class_state_puis_arret(classe):
    open(pilot.STOP_FILE, "w").close()   # l'arrêt arrive après le premier contrôle, avant l'ajout du créneau
    return _class_state(classe)


pilot.class_state = class_state_puis_arret
n_entrees = len(agenda._A["entries"])
r = agenda.approve("restart:nas:forgejo", start=T + 120, via="pilote")
pilot.class_state = _class_state
os.remove(pilot.STOP_FILE)
check("arrêt d'urgence pendant la validation : refusé, aucun créneau ajouté", SIGNE3["ok"] and not r["ok"] and len(agenda._A["entries"]) == n_entrees)

# M10 : le pilote lit tous les créneaux, pas seulement les 40 de public()
with agenda._mx:
    _sauve = list(agenda._A["entries"])
    agenda._A["entries"] += [dict(_sauve[0], id=f"m10-{i}", start=T + 86400 + i, status="planifié") for i in range(45)]
check("all_entries : tous les créneaux, sans la borne de 40", len(agenda.public()["entries"]) == 40
      and len(agenda.all_entries()) == len(agenda._A["entries"]) and agenda.all_entries()[0]["start"] >= agenda.all_entries()[-1]["start"])
with agenda._mx:
    agenda._A["entries"] = _sauve

# ----------------------------------------------- tâche 3 : dépôt d'une mise à jour d'images par le pilote, à l'heure proposée
C_OUTIL = "cd /mnt/user/appdata/outil && docker compose pull app && docker compose up -d app"
M_ACTION = {"id": "nas:outil", "host": "nas", "kind": "nas-compose", "title": "Mettre à jour outil", "priority": "moyenne",
            "ssh": SSH, "commands": [SSH, C_OUTIL]}
SLOT_M = time.time() + 3 * 3600
M_ITEM = {"id": "nas:outil", "kind": "nas-compose", "title": "Mettre à jour outil", "titles": ["Mettre à jour outil"], "host": "nas",
          "auto": True, "remote_ok": True, "duration_min": 10, "actions": ["nas:outil"], "notes": [],
          "slots": [{"start": SLOT_M, "end": SLOT_M + 600}, {"start": SLOT_M + 86400, "end": SLOT_M + 87000}]}
R_ITEM_P = dict(R_ITEM, slots=[{"start": SLOT_M + 7200, "end": SLOT_M + 7380}])
STATE.set("slow", "vulns", {"actions": ACTIONS + [M_ACTION]})


def plan_maint(*items):
    STATE.set("slow", "maint", {"items": ITEMS + list(items), "jobs": {}})


def pilotes_actifs():
    return [x for x in agenda._A["entries"] if x.get("origin") == "pilote" and x["status"] in agenda.ACTIVE]


for x in agenda._A["entries"]:   # repart d'un agenda sans créneau actif
    if x["status"] in agenda.ACTIVE:
        x["status"] = "annulé"
plan_maint(M_ITEM, R_ITEM_P)
check("préparation : élément de mise à jour d'images reconnu par le pilote", pilot.class_of(M_ITEM) == "maj_images")
check("préparation : seule la classe redemarrage a un mandat", pilot.mandate_ok("redemarrage")[0] and not pilot.mandate_ok("maj_images")[0])
r = agenda.approve("nas:outil", start=SLOT_M, via="pilote", proposed=True)
check("dépôt maj_images avec le seul mandat de redemarrage : refusé, rien ajouté", not r["ok"] and "mandat" in r["error"].lower() and not pilotes_actifs())
_mm = {"id": "mmaj0000001", "classe": "maj_images", "mode": "préavis", "signed": time.time(), "expires": time.time() + 90 * J}
_mm["mac"] = pilot.mandate_seal(_mm, pilot.mandate_key())
pilot.class_state("maj_images")
with pilot._mx:
    pilot._P["classes"]["maj_images"].update(mode="préavis", mandate=_mm, tripped_at=None, mode_since=time.time() - J, shadow_since=time.time() - 30 * J)
    pilot._save()
check("préparation : mandat maj_images valide", pilot.mandate_ok("maj_images", "mmaj0000001")[0])

r = agenda.approve("nas:outil", start=SLOT_M, via="pilote", proposed=True)
check("dépôt du pilote à l'heure de slots[0] : accepté, origine pilote, heure donnée",
      r["ok"] and r["entry"]["origin"] == "pilote" and r["entry"]["start"] == SLOT_M and r["entry"]["mandate"] == {"id": "mmaj0000001", "classe": "maj_images"})
EM = entree(r["entry"]["id"])
check("dépôt du pilote : l'entrée porte ses actions, exposées, hors sceau", EM["actions"] == ["nas:outil"] and r["entry"]["actions"] == ["nas:outil"]
      and agenda.seal_ok(EM, KEY) and agenda.seal_ok(dict(EM, actions=["autre"]), KEY))
agenda.cancel(EM["id"])
r = agenda.approve("nas:outil", start=SLOT_M + 86400, via="pilote", proposed=True)
check("dépôt du pilote à l'heure de slots[1] : accepté", r["ok"] and r["entry"]["start"] == SLOT_M + 86400)
agenda.cancel(r["entry"]["id"])
r = agenda.approve("nas:outil", start=SLOT_M + 0.5, via="pilote", proposed=True)
check("dépôt du pilote : à 1 s près, accepté", r["ok"])
agenda.cancel(r["entry"]["id"])
r = agenda.approve("nas:outil", start=SLOT_M + 600, via="pilote", proposed=True)
check("dépôt du pilote à une heure décalée de 10 min : refusé, rien ajouté", not r["ok"] and "créneaux proposés" in r["error"] and not pilotes_actifs())
r = agenda.approve("nas:outil", start=SLOT_M + 2, via="pilote", proposed=True)
check("dépôt du pilote décalé de 2 s : refusé", not r["ok"] and not pilotes_actifs())
r = agenda.approve("nas:outil", now=True, via="pilote", proposed=True)
check("dépôt du pilote « maintenant » annoncé comme proposé : refusé", not r["ok"] and not pilotes_actifs())
r = agenda.approve("nas:outil", slot=0, via="pilote", proposed=True)
check("dépôt du pilote par rang de créneau au lieu d'une heure : refusé", not r["ok"] and not pilotes_actifs())
for sl, quoi in (([], "vide"), (None, "absent"), ([{"start": "x"}], "illisible"), ([{"end": SLOT_M}], "sans début"), ("x", "pas une liste"),
                 ([{"start": SLOT_M}, 3], "un créneau mal formé parmi d'autres"), ([{"start": float("nan")}], "début non fini"),
                 ([{"start": True}], "début booléen")):
    mi = {k: v for k, v in M_ITEM.items() if k != "slots"}
    if sl is not None:
        mi["slots"] = sl
    plan_maint(mi, R_ITEM_P)
    r = agenda.approve("nas:outil", start=SLOT_M, via="pilote", proposed=True)
    check(f"dépôt du pilote, créneaux proposés {quoi} : refusé", not r["ok"] and not pilotes_actifs())
plan_maint(M_ITEM, R_ITEM_P)
r = agenda.approve("nas:outil", start=time.time(), via="pilote")
check("dépôt maj_images à l'instant sans proposed : refusé, rien ajouté", not r["ok"] and not pilotes_actifs())
r = agenda.approve("nas:outil", start=SLOT_M, via="pilote")
check("dépôt maj_images à l'heure proposée mais sans proposed : refusé", not r["ok"] and not pilotes_actifs())
r = agenda.approve("restart:nas:forgejo", start=SLOT_M + 600, via="pilote", proposed=True)
check("redemarrage annoncé comme proposé hors des créneaux proposés : refusé", not r["ok"] and not pilotes_actifs())
r = agenda.approve("restart:nas:forgejo", start=time.time(), via="pilote")
check("redemarrage déposé à l'instant sans proposed : inchangé, accepté", r["ok"] and r["entry"]["origin"] == "pilote"
      and r["entry"]["actions"] == ["restart:nas:forgejo"])
agenda.cancel(r["entry"]["id"])
r = agenda.approve("restart:nas:forgejo", start=SLOT_M + 600, via="telegram", proposed=True)
check("Telegram, heure annoncée comme proposée : comportement inchangé (origine proposé, pas de contrôle des créneaux)",
      r["ok"] and r["entry"]["origin"] == "proposé" and r["entry"]["start"] == SLOT_M + 600)
agenda.cancel(r["entry"]["id"])
r = agenda.approve("restart:nas:forgejo", start=SLOT_M + 600, via="telegram")
check("Telegram sans proposed : inchangé (origine choisi)", r["ok"] and r["entry"]["origin"] == "choisi")
agenda.cancel(r["entry"]["id"])

# I1 : `actions` (jamais passé par une route HTTP) — refus si l'élément relu n'a plus le même ensemble d'actions
r = agenda.approve("nas:outil", start=SLOT_M, via="pilote", proposed=True, actions=["nas:autre"])
check("I1 : dépôt du pilote, actions annoncées différentes de l'élément relu : refusé, rien ajouté",
      not r["ok"] and "contenu" in r["error"] and not pilotes_actifs())
for _quoi, _acts in (("vide", []), ("en trop", ["nas:outil", "nas:autre"]), ("pas une liste", "nas:outil"), ("non textuelle", [3])):
    r = agenda.approve("nas:outil", start=SLOT_M, via="pilote", proposed=True, actions=_acts)
    check(f"I1 : actions annoncées {_quoi} : refusé, rien ajouté", not r["ok"] and not pilotes_actifs())
r = agenda.approve("nas:outil", start=SLOT_M, via="pilote", proposed=True, actions=["nas:outil"])
check("I1 : dépôt du pilote, mêmes actions : accepté", r["ok"] and r["entry"]["actions"] == ["nas:outil"])
agenda.cancel(r["entry"]["id"])
r = agenda.approve("restart:nas:forgejo", start=time.time(), via="pilote")
check("I1 : redemarrage sans `actions` : comportement inchangé, accepté", r["ok"])
agenda.cancel(r["entry"]["id"])
r = agenda.approve("restart:nas:forgejo", start=time.time() + 600, pin="phrase de test")
check("I1 : créneau de l'utilisateur sans `actions` : comportement inchangé, accepté", r["ok"] and r["entry"]["origin"] == "choisi")
agenda.cancel(r["entry"]["id"])
r = agenda.approve("k1", slot=0, actions=["autre"])
check("I1 : rappel d'une action manuelle, actions différentes : refusé", not r["ok"])
_SRV = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "server.py")).read()
_appel = _SRV[_SRV.index("agenda.approve("):]
_appel = _appel[:_appel.index("ensure_ascii")]
check("I1 : la route HTTP de validation ne passe ni `actions` ni `via` à agenda.approve",
      "actions=" not in _appel and "via=" not in _appel and _SRV.count("agenda.approve(") == 1)


def _act_lot(n):
    return {"id": f"nas:{n}", "host": "nas", "kind": "nas-compose", "title": f"Mettre à jour {n}", "priority": "basse", "ssh": SSH,
            "commands": [SSH, f"cd /mnt/user/appdata/{n} && docker compose pull app && docker compose up -d app"]}


def _lot(ids):
    return {"id": "lot:nas:app:1", "kind": "lot", "title": "Lot de 2 mises à jour", "titles": [f"Mettre à jour {i}" for i in ids], "host": "nas",
            "auto": True, "remote_ok": True, "duration_min": 10, "actions": [f"nas:{i}" for i in ids], "notes": [], "confidence": "bonne",
            "slots": [{"start": SLOT_M, "end": SLOT_M + 600}]}


# I1, de bout en bout : le lot change de contenu entre l'instantané du pilote et la relecture de l'agenda (même identifiant, même heure)
STATE.set("slow", "vulns", {"actions": ACTIONS + [M_ACTION] + [_act_lot(n) for n in "abcd"]})
_vu, _reel = _lot("ab"), _lot("cd")
_ksoir = pilot._soiree(time.time())
_mav = {"id": "mmajauto001", "classe": "maj_images", "mode": "autonome", "signed": time.time(), "expires": time.time() + 90 * J}
_mav["mac"] = pilot.mandate_seal(_mav, pilot.mandate_key())
with pilot._mx:
    pilot._P["classes"]["maj_images"].update(mode="autonome", mandate=_mav, tripped_at=None, mode_since=time.time() - J, shadow_since=time.time() - 30 * J)
    pilot._P["nights"] = {_ksoir: {"key": pilot.item_key(_vu), "actions": list(_vu["actions"]), "slot": SLOT_M, "deposited": False, "title": _vu["title"]}}
    pilot._save()
plan_maint(_reel)   # le plan a été recalculé pendant le passage
pilot._deposit_maj(_vu, pilot.item_key(_vu), _ksoir, time.time(), "autonome")
check("I1 : lot recomposé entre décision et dépôt : aucun créneau déposé, soirée non marquée déposée",
      not pilotes_actifs() and pilot._P["nights"][_ksoir].get("deposited") is not True)
with pilot._mx:
    pilot._P["nights"] = {_ksoir: {"key": pilot.item_key(_reel), "actions": list(_reel["actions"]), "slot": SLOT_M, "deposited": False, "title": _reel["title"]}}
    pilot._save()
pilot._deposit_maj(_reel, pilot.item_key(_reel), _ksoir, time.time(), "autonome")
_dep = pilotes_actifs()
check("I1 : lot inchangé : déposé avec ses actions", len(_dep) == 1 and _dep[0]["actions"] == ["nas:c", "nas:d"]
      and pilot._P["nights"][_ksoir].get("deposited") is True)
agenda.cancel(_dep[0]["id"])
with pilot._mx:
    pilot._P["nights"], pilot._P["items"], pilot._P["sans_lancement"] = {}, {}, {}
    pilot._P["classes"]["maj_images"].update(mode="préavis", mandate=_mm)
    pilot._save()
STATE.set("slow", "vulns", {"actions": ACTIONS + [M_ACTION]})
plan_maint(M_ITEM, R_ITEM_P)

# actions exposées : identifiants triés, aussi pour un créneau validé à la main
L_ITEM = {"id": "lot:nas:app:9", "kind": "lot", "title": "Lot d'essai", "host": "nas", "auto": True, "duration_min": 20, "actions": ["a2", "a1"],
          "slots": [{"start": SLOT_M, "end": SLOT_M + 1200}]}
plan_maint(M_ITEM, R_ITEM_P, L_ITEM)
r = agenda.approve("lot:nas:app:9", start=time.time() + 13 * J, pin="phrase de test")
check("actions : all_entries()[0] porte les identifiants d'actions triés", r["ok"] and agenda.all_entries()[0]["id"] == r["entry"]["id"]
      and agenda.all_entries()[0]["actions"] == ["a1", "a2"] and agenda.public()["entries"][0]["actions"] == ["a1", "a2"])
EL = entree(r["entry"]["id"])
check("actions : n'entrent pas dans le sceau", agenda.seal_ok(EL, KEY) and agenda.seal(EL, KEY) == agenda.seal({k: v for k, v in EL.items() if k != "actions"}, KEY))
check("sceau figé toujours inchangé, actions comprises", agenda.seal(dict(E_ANCIEN, actions=["a1"]), KEY) == MAC_ATTENDU)
check("actions d'un ancien créneau (sans champ) : relues dans ses commandes", agenda._pub({k: v for k, v in EL.items() if k != "actions"})["actions"] == ["a1", "a2"])
check("actions : relues dans les unités scellées, pas dans le champ hors sceau (modifié à la main)",
      agenda._pub(dict(EL, actions=["zz"]))["actions"] == ["a1", "a2"] and agenda._pub(dict(EL, actions=[]))["actions"] == ["a1", "a2"])
check("actions : unités absentes ou vides → le champ stocké est gardé", agenda._pub(dict(EL, units=[], actions=["a9"]))["actions"] == ["a9"]
      and agenda._pub({k: v for k, v in EL.items() if k != "units"})["actions"] == ["a1", "a2"])
check("actions : unité mal formée → le champ stocké est gardé, sans lever",
      agenda._pub(dict(EL, units=[{"aid": "a1", "title": "x"}, {"title": "y"}], actions=["a1", "a3"]))["actions"] == ["a1", "a3"])
agenda.cancel(EL["id"])
r = agenda.approve("k1", slot=0)
check("actions : rappel d'une action manuelle → liste vide", r["ok"] and r["entry"]["actions"] == [])
agenda.cancel(r["entry"]["id"])

# exécution : pas de mise à jour d'images sans retour arrière automatique annoncé par la préparation de remedy
def entree_maj(classe="maj_images"):
    e = fresh_entry()
    if classe:
        e.update(origin="pilote", mandate={"id": "mmaj0000001", "classe": classe})
    return e


ENT = entree_maj(); engine(sans_undo=(1,)); agenda._reading = reading(); REAL_EXECUTE(ENT)
check("maj_images, pas de retour arrière à la 1re commande : reporté, rien de lancé, launched faux",
      ENT["status"] == "reporté" and not any(x[0] == "run" for x in LOG) and ENT["result"]["launched"] is False and ENT["result"]["done"] == 0)
check("maj_images, 1re commande : la raison de remedy est dite", "projet avec base de données" in ENT["detail"] and "Forgejo" in ENT["detail"])
check("maj_images, 1re commande : la commande est marquée non lancée", ENT["unit_status"][0]["status"] == "refusée" and ENT["unit_status"][1]["status"] == "attente")
ENT = entree_maj(); engine(sans_undo=(2,)); agenda._reading = reading(); REAL_EXECUTE(ENT)
check("maj_images, pas de retour arrière à la 2e : 1re lancée, 2e jamais lancée", [x[0] for x in LOG] == ["plan", "run", "plan"])
check("maj_images, 2e commande : la 1re est vérifiée, le détail dit ce qui n'a pas été lancé",
      ENT["status"] == "fait" and ENT["result"]["done"] == 1 and ENT["result"]["launched"] is True and "1 conteneur(s)" in ENT["detail"]
      and "svc-a1-1" not in ENT["detail"] and "« Immich » non lancée" in ENT["detail"] and "projet avec base de données" in ENT["detail"])
ENT = entree_maj(); engine(sans_undo=(2,)); agenda._reading = reading("exited"); REAL_EXECUTE(ENT)
check("maj_images, 2e non lancée et 1re en panne après : échec, retour arrière tenté pour la 1re seulement, 2e jamais lancée",
      ENT["status"] == "échec" and [x[0] for x in LOG] == ["plan", "run", "plan"] and "« Forgejo »" in ENT["detail"]
      and "« Immich » non lancée" in ENT["detail"] and ENT["result"]["launched"] is True)
ENT = entree_maj(); engine(); agenda._reading = reading(); REAL_EXECUTE(ENT)
check("maj_images avec retour arrière annoncé partout : lancé comme avant", ENT["status"] == "fait" and [x[0] for x in LOG] == ["plan", "run", "plan", "run"])
ENT = entree_maj(None); engine(sans_undo=(1, 2)); agenda._reading = reading(); REAL_EXECUTE(ENT)
check("créneau validé par l'utilisateur sans retour arrière : lancé comme avant", ENT["status"] == "fait" and [x[0] for x in LOG] == ["plan", "run", "plan", "run"])
ENT = entree_maj("redemarrage"); engine(sans_undo=(1, 2)); agenda._reading = reading(); REAL_EXECUTE(ENT)
check("créneau redemarrage du pilote sans retour arrière : lancé comme avant", ENT["status"] == "fait" and [x[0] for x in LOG] == ["plan", "run", "plan", "run"])
check("le verrou « en cours » est rendu après un refus faute de retour arrière", agenda._running["id"] is None)

# ----------------------------------- projet 3a, tâche 2 : contrôles du pilote étendus à la classe maj_maison (reconstruction maison)
C_MAISON = "cd /mnt/user/appdata/maison && docker compose build --pull app && docker compose up -d app"
MA_ACTION = {"id": "nas:maison", "host": "nas", "kind": "nas-custom", "title": "Reconstruire maison", "priority": "moyenne",
             "ssh": SSH, "commands": [SSH, C_MAISON]}
MA_ITEM = {"id": "nas:maison", "kind": "nas-custom", "title": "Reconstruire maison", "titles": ["Reconstruire maison"], "host": "nas",
           "auto": True, "remote_ok": False, "duration_min": 16, "actions": ["nas:maison"], "notes": [],
           "slots": [{"start": SLOT_M, "end": SLOT_M + 960}]}
STATE.set("slow", "vulns", {"actions": ACTIONS + [M_ACTION, MA_ACTION]})
plan_maint(M_ITEM, R_ITEM_P, MA_ITEM)
check("maj_maison, préparation : élément de reconstruction maison reconnu par le pilote", pilot.class_of(MA_ITEM) == "maj_maison")
check("maj_maison, préparation : mandat maj_images valide, aucun mandat maj_maison",
      pilot.mandate_ok("maj_images", "mmaj0000001")[0] and not pilot.mandate_ok("maj_maison")[0])
r = agenda.approve("nas:maison", start=SLOT_M, via="pilote", proposed=True, actions=["nas:maison"])
check("maj_maison, dépôt avec le seul mandat maj_images : refusé, rien ajouté", not r["ok"] and "mandat" in r["error"].lower() and not pilotes_actifs())
_mmai = {"id": "mmais000001", "classe": "maj_maison", "mode": "préavis", "signed": time.time(), "expires": time.time() + 90 * J}
_mmai["mac"] = pilot.mandate_seal(_mmai, pilot.mandate_key())
pilot.class_state("maj_maison")
with pilot._mx:
    pilot._P["classes"]["maj_maison"].update(mode="préavis", mandate=_mmai, tripped_at=None, mode_since=time.time() - J, shadow_since=time.time() - 30 * J)
    pilot._save()
check("maj_maison, préparation : mandat maj_maison valide", pilot.mandate_ok("maj_maison", "mmais000001")[0])
r = agenda.approve("nas:maison", start=time.time(), via="pilote")
check("maj_maison, dépôt à l'instant sans proposed : refusé, rien ajouté", not r["ok"] and not pilotes_actifs())
r = agenda.approve("nas:maison", start=time.time(), via="pilote", actions=["nas:maison"])
check("maj_maison, dépôt à l'instant sans proposed, mêmes actions : refusé, rien ajouté", not r["ok"] and not pilotes_actifs())
r = agenda.approve("nas:maison", start=SLOT_M, via="pilote")
check("maj_maison, dépôt à l'heure proposée mais sans proposed : refusé", not r["ok"] and not pilotes_actifs())
r = agenda.approve("nas:maison", now=True, via="pilote", proposed=True)
check("maj_maison, dépôt « maintenant » annoncé comme proposé : refusé", not r["ok"] and not pilotes_actifs())
r = agenda.approve("nas:maison", start=SLOT_M, via="pilote", proposed=True, actions=["nas:autre"])
check("maj_maison, actions annoncées différentes de l'élément relu : refusé, rien ajouté", not r["ok"] and "contenu" in r["error"] and not pilotes_actifs())
r = agenda.approve("nas:maison", start=SLOT_M, via="pilote", proposed=True, actions=["nas:maison"])
check("maj_maison, dépôt à l'heure proposée, mêmes actions, mandat de la classe : accepté, mandat maj_maison scellé",
      r["ok"] and r["entry"]["origin"] == "pilote" and r["entry"]["start"] == SLOT_M
      and r["entry"]["mandate"] == {"id": "mmais000001", "classe": "maj_maison"} and agenda.seal_ok(entree(r["entry"]["id"]), KEY))
agenda.cancel(r["entry"]["id"])
r = agenda.approve("nas:outil", start=time.time(), via="pilote")
check("maj_maison signée : maj_images à l'instant sans proposed toujours refusé", not r["ok"] and not pilotes_actifs())
with pilot._mx:
    pilot._P["classes"]["maj_maison"].update(mode="ombre", mandate=None)
    pilot._save()
STATE.set("slow", "vulns", {"actions": ACTIONS + [M_ACTION]})
plan_maint(M_ITEM, R_ITEM_P)

# remedy : le contrôle d'espace Docker de la préparation porte un identifiant stable (le libellé, lui, peut changer)
_ro = remedy._ro
for _libre, _quoi in ((1048576, "1 Go"), (20 * 1048576, "20 Go")):
    remedy._ro = lambda host, cmd, t=10, _l=_libre: (0, f"{_l}\n") if "/var/lib/docker" in cmd else (0, "")
    _chk, _okp, _w, _b = remedy.preflight("nas", [{"kind": "build", "services": ["app"], "text": "docker compose build --pull app"}])
    _esp = [c for c in _chk if c.get("id") == remedy.CHECK_DOCKER_SPACE]
    check(f"remedy, espace Docker {_quoi} : un seul contrôle identifié, seuil et niveau inchangés",
          len(_esp) == 1 and _esp[0]["ok"] is (_libre > 3 * 1048576) and _esp[0]["level"] == ("ok" if _libre > 3 * 1048576 else "warn") and _okp is True)
remedy._ro = lambda host, cmd, t=10: (1, "") if "/var/lib/docker" in cmd else (0, "")
_chk, _okp, _w, _b = remedy.preflight("nas", [{"kind": "build", "services": ["app"], "text": "docker compose build --pull app"}])
check("remedy, espace Docker illisible : aucun contrôle identifié (comme avant)", not any(c.get("id") == remedy.CHECK_DOCKER_SPACE for c in _chk))
remedy._ro = _ro


# exécution : pour maj_maison seulement, un espace Docker jugé insuffisant par la préparation empêche le lancement
ABSENT = object()


def engine_docker(espace=None, illisible=(), base=None, **kw):
    """Moteur factice d'`engine`, dont les préparations portent le contrôle d'espace Docker de remedy. `espace` : {rang: ok} ; rang
    absent → contrôle présent et bon. `illisible` : rangs dont la préparation n'a pas ce contrôle (relevé df illisible). `base` :
    {rang: valeur de `projet_base`} (ABSENT : champ retiré) ; rang absent → `projet_base` exactement False (projet relu, sans base)."""
    engine(**kw)
    _plan = remedy.plan

    def plan(aid, idx, ip=""):
        p = _plan(aid, idx, ip)
        rang = len([x for x in LOG if x[0] == "plan"])
        b = (base or {}).get(rang, False)
        if b is not ABSENT:
            p["projet_base"] = b
        if rang not in illisible:
            ok = (espace or {}).get(rang, True)
            p["checks"] = p["checks"] + [{"ok": ok, "text": f"Espace libre pour Docker : {20 if ok else 2} Go", "level": "ok" if ok else "warn",
                                          "id": remedy.CHECK_DOCKER_SPACE}]
        return p
    remedy.plan = plan


def engine_echec_build():
    """Première commande en erreur à l'étape `build` (étiquette peut-être déjà déplacée)."""
    engine_docker(fail_at=1)
    _pub = remedy._public

    def public():
        r = _pub()
        for s in r.get("steps") or []:
            s["text"] = "docker compose build --pull app"
        return r
    remedy._public = public


_NON_RELEVEES = "images d'avant non relevées (conteneur arrêté ou image épinglée par empreinte)"   # raison réelle de remedy.undo_steps
ENT = entree_maj("maj_maison"); engine_docker(sans_undo=(1,), why=_NON_RELEVEES); agenda._reading = reading(); REAL_EXECUTE(ENT)
check("maj_maison, pas de retour arrière à la 1re commande : reporté, rien de lancé, launched faux",
      ENT["status"] == "reporté" and not any(x[0] == "run" for x in LOG) and ENT["result"]["launched"] is False and _NON_RELEVEES in ENT["detail"])
# F1 (relecture finale) : projet avec base de données, contrôlé au lancement par le champ `projet_base` de la préparation
_BASE_TXT = "projet avec base de données, ou non relu par la préparation"
for _val, _quoi in ((True, "True"), (None, "None"), (ABSENT, "absent"), ("non", "non booléen"), (0, "0"), (1, "1")):
    ENT = entree_maj("maj_maison"); engine_docker(base={1: _val}); agenda._reading = reading(); REAL_EXECUTE(ENT)
    check(f"maj_maison, projet_base {_quoi} à la 1re : reporté, rien de lancé, launched faux, raison fixe",
          ENT["status"] == "reporté" and not any(x[0] == "run" for x in LOG) and ENT["result"]["launched"] is False and ENT["result"]["done"] == 0
          and _BASE_TXT in ENT["detail"] and "Rien n'a été lancé" in ENT["detail"] and ENT["unit_status"][0]["status"] == "refusée")
ENT = entree_maj("maj_maison"); engine_docker(base={1: True}); agenda._reading = reading(); REAL_EXECUTE(ENT)
check("maj_maison, projet_base True : ni image ni chemin dans la raison", "/mnt" not in ENT["detail"] and "image:1" not in ENT["detail"])
ENT = entree_maj("maj_maison"); engine_docker(base={1: False, 2: False}); agenda._reading = reading(); REAL_EXECUTE(ENT)
check("maj_maison, projet_base exactement False partout : lancé", ENT["status"] == "fait" and [x[0] for x in LOG] == ["plan", "run", "plan", "run"])
ENT = entree_maj("maj_maison"); engine_docker(base={2: True}); agenda._reading = reading(); REAL_EXECUTE(ENT)
check("maj_maison, projet_base True à la 2e : 1re lancée et vérifiée, 2e jamais lancée, décompte dit",
      [x[0] for x in LOG] == ["plan", "run", "plan"] and ENT["status"] == "fait" and ENT["result"]["done"] == 1 and ENT["result"]["launched"] is True
      and "1/2 commande(s) lancée(s)" in ENT["detail"] and "« Immich » non lancée" in ENT["detail"] and _BASE_TXT in ENT["detail"])
for _classe in ("maj_images", "redemarrage", None):
    ENT = entree_maj(_classe); engine_docker(base={1: True, 2: True}); agenda._reading = reading(); REAL_EXECUTE(ENT)
    check(f"{_classe or 'créneau de l’utilisateur'}, projet_base True : lancé comme aujourd'hui",
          ENT["status"] == "fait" and [x[0] for x in LOG] == ["plan", "run", "plan", "run"])
ENT = entree_maj("maj_maison"); engine_docker(espace={1: False}); agenda._reading = reading(); REAL_EXECUTE(ENT)
check("maj_maison, espace Docker insuffisant à la 1re préparation : reporté, rien de lancé, launched faux",
      ENT["status"] == "reporté" and not any(x[0] == "run" for x in LOG) and ENT["result"]["launched"] is False and ENT["result"]["done"] == 0
      and "espace" in ENT["detail"].lower() and "Rien n'a été lancé" in ENT["detail"])
check("maj_maison, espace insuffisant : la commande est marquée non lancée", ENT["unit_status"][0]["status"] == "refusée")
ENT = entree_maj("maj_maison"); engine_docker(illisible=(1,)); agenda._reading = reading(); REAL_EXECUTE(ENT)
check("maj_maison, contrôle d'espace Docker absent de la préparation (illisible) : reporté, rien de lancé",
      ENT["status"] == "reporté" and not any(x[0] == "run" for x in LOG) and ENT["result"]["launched"] is False)
for _forme, _quoi in (("x", "pas une liste"), (["x"], "contrôle pas un dictionnaire"), (None, "absente")):
    ENT = entree_maj("maj_maison"); engine_docker(); agenda._reading = reading()
    _plan_ok = remedy.plan
    remedy.plan = lambda aid, idx, ip="", _f=_forme: dict(_plan_ok(aid, idx, ip), checks=_f)
    REAL_EXECUTE(ENT)
    check(f"maj_maison, liste des contrôles {_quoi} : jamais lancé", not any(x[0] == "run" for x in LOG) and ENT["status"] != "fait"
          and ENT["result"]["launched"] is False)
ENT = entree_maj("maj_maison"); engine_docker(espace={1: "oui"}); agenda._reading = reading(); REAL_EXECUTE(ENT)
check("maj_maison, contrôle d'espace au résultat non booléen : reporté, rien de lancé", ENT["status"] == "reporté" and not any(x[0] == "run" for x in LOG))
ENT = entree_maj("maj_maison"); engine_docker(espace={2: False}); agenda._reading = reading(); REAL_EXECUTE(ENT)
check("maj_maison, espace insuffisant à la 2e : 1re lancée et vérifiée, 2e jamais lancée, décompte dit",
      [x[0] for x in LOG] == ["plan", "run", "plan"] and ENT["status"] == "fait" and ENT["result"]["done"] == 1 and ENT["result"]["launched"] is True
      and "1/2 commande(s) lancée(s)" in ENT["detail"] and "« Immich » non lancée" in ENT["detail"])
ENT = entree_maj("maj_maison"); engine_docker(); agenda._reading = reading(); REAL_EXECUTE(ENT)
check("maj_maison, retour arrière annoncé et espace suffisant partout : lancé", ENT["status"] == "fait" and [x[0] for x in LOG] == ["plan", "run", "plan", "run"])
ENT = entree_maj("maj_images"); engine_docker(espace={1: False, 2: False}); agenda._reading = reading(); REAL_EXECUTE(ENT)
check("maj_images, espace Docker insuffisant à la préparation : lancé comme aujourd'hui",
      ENT["status"] == "fait" and [x[0] for x in LOG] == ["plan", "run", "plan", "run"])
ENT = entree_maj("maj_images"); engine_docker(illisible=(1, 2)); agenda._reading = reading(); REAL_EXECUTE(ENT)
check("maj_images, contrôle d'espace Docker absent : lancé comme aujourd'hui", ENT["status"] == "fait" and [x[0] for x in LOG] == ["plan", "run", "plan", "run"])
ENT = entree_maj("redemarrage"); engine_docker(espace={1: False, 2: False}); agenda._reading = reading(); REAL_EXECUTE(ENT)
check("redemarrage du pilote, espace Docker insuffisant : lancé comme aujourd'hui", ENT["status"] == "fait" and [x[0] for x in LOG] == ["plan", "run", "plan", "run"])
ENT = entree_maj(None); engine_docker(espace={1: False, 2: False}); agenda._reading = reading(); REAL_EXECUTE(ENT)
check("créneau de l'utilisateur, espace Docker insuffisant : lancé comme aujourd'hui", ENT["status"] == "fait" and [x[0] for x in LOG] == ["plan", "run", "plan", "run"])
ENT = entree_maj("maj_maison"); engine_echec_build(); agenda._reading = reading(); REAL_EXECUTE(ENT)
check("maj_maison, échec à l'étape build : échec, launched vrai (compte comme un échec après lancement)",
      ENT["status"] == "échec" and ENT["result"]["launched"] is True and len([x for x in LOG if x[0] == "run"]) == 1
      and "build --pull" in ENT["detail"] and "Rien n'a été lancé" not in ENT["detail"])
check("le verrou « en cours » est rendu après les cas maj_maison", agenda._running["id"] is None)

# cancel_pilot par classe (disjonction) ; sans classe, tous (arrêt d'urgence)
def pose_pilotes():
    base = dict(EP, status="planifié", start=T, history=[])
    return {"red": dict(base, id="cp-red", mandate={"id": "m1", "classe": "redemarrage"}),
            "maj": dict(base, id="cp-maj", mandate={"id": "m2", "classe": "maj_images"}),
            "sans": dict(base, id="cp-sans", mandate={"id": "m3"}),
            "inconnue": dict(base, id="cp-inc", mandate={"id": "m4", "classe": "zzz"}),
            "illisible": dict(base, id="cp-ill", mandate="x")}


r = agenda.approve("a2", start=T, pin="phrase de test")
e_main = entree(r["entry"]["id"])
P1 = pose_pilotes()
agenda._A["entries"] += list(P1.values())
n = agenda.cancel_pilot("disjonction du pilote", classe="maj_images")
check("cancel_pilot(classe=maj_images) : annule maj_images et les classes illisibles, pas redemarrage ni l'utilisateur",
      n == 4 and P1["red"]["status"] == "planifié" and e_main["status"] == "planifié"
      and all(P1[k]["status"] == "annulé" for k in ("maj", "sans", "inconnue", "illisible")))
agenda.cancel_pilot("ménage")
P2 = pose_pilotes()
agenda._A["entries"] += list(P2.values())
n = agenda.cancel_pilot("disjonction du pilote", classe="redemarrage")
check("cancel_pilot(classe=redemarrage) : annule redemarrage et les classes illisibles, pas maj_images",
      n == 4 and P2["maj"]["status"] == "planifié" and e_main["status"] == "planifié"
      and all(P2[k]["status"] == "annulé" for k in ("red", "sans", "inconnue", "illisible")))
check("cancel_pilot sans classe : tous les créneaux du pilote, pas ceux de l'utilisateur",
      agenda.cancel_pilot("arrêt d'urgence") == 1 and P2["maj"]["status"] == "annulé" and e_main["status"] == "planifié")
agenda.cancel(e_main["id"])
STATE.set("slow", "vulns", {"actions": ACTIONS})

print(f"{N[0]} tests passés.")
