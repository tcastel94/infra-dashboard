#!/usr/bin/env python3
"""Tests de la phase D : nouvelles commandes de remedy.py, retour arrière, redémarrages proposés, sur des exemples écrits à la main.

@author : Jeff Pomponne

Aucune machine contactée, aucune commande exécutée : on teste la grammaire (ce qui passe ET ce qui doit rester refusé), la
construction des étapes de retour arrière, et l'enchaînement de l'agenda sur un moteur factice.

Lancer :  python3 -I tools/test-remedy.py
Sortie :  une ligne par test, code retour 1 au premier échec.
"""
import json
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TMP = tempfile.mkdtemp(prefix="infradash-test-remedy-")
os.environ["INFRADASH_EXEC_FILE"] = os.path.join(TMP, "exec.json")
os.environ["INFRADASH_PILOT_STOP_FILE"] = os.path.join(TMP, "pilot.stop")
from infradash import agenda, maint, pilot, remedy, state  # noqa: E402
from infradash.state import STATE  # noqa: E402

state.EVENTS_FILE = os.path.join(TMP, "events.jsonl")   # les événements des tests ne vont pas dans data/
pilot.FILE = os.path.join(TMP, "pilot.json")
pilot.JOURNAL = os.path.join(TMP, "pilot.jsonl")
agenda.FILE = os.path.join(TMP, "agenda.json")
remedy.AUDIT_FILE = os.path.join(TMP, "audit.jsonl")
SALT = "00" * 16
with open(remedy.CFG_FILE, "w") as f:
    json.dump({"enabled": True, "salt": SALT, "hash": remedy.hash_pin("phrase de test", bytes.fromhex(SALT))}, f)
os.chmod(remedy.CFG_FILE, 0o600)
N = [0]
PLAN_REEL = remedy.plan   # la suite du fichier remplace remedy.plan par un moteur factice


def check(name, cond):
    N[0] += 1
    print(("ok    " if cond else "ÉCHEC ") + name)
    if not cond:
        sys.exit(1)


def refused(host, cmd):
    try:
        remedy.parse(host, cmd)
        return None
    except remedy.Refused as e:
        return str(e)


STATE.set("live", "nas_containers", [{"name": "jellyfin", "state": "running", "health": "unhealthy", "image": "jellyfin/jellyfin:10"},
                                     {"name": "immich_postgres", "state": "running", "health": "unhealthy", "image": "postgres:16"},
                                     {"name": "forgejo", "state": "running", "health": "healthy", "image": "forgejo:15"},
                                     {"name": "n8n", "state": "running", "health": "unhealthy", "image": "n8n:1"}])
STATE.set("live", "homelab_containers", [{"name": "adguard", "state": "running", "health": "unhealthy", "image": "adguard/adguardhome"}])

# ------------------------------------------------------------------------------------------ grammaire : redémarrage
S = remedy.parse("nas", "docker restart jellyfin")
check("restart : conteneur connu du NAS accepté", len(S) == 1 and S[0]["kind"] == "restart" and S[0]["argv"] == ["docker", "restart", "jellyfin"])
check("restart : conteneur inconnu refusé", "inconnu" in (refused("nas", "docker restart nimportequoi") or ""))
check("restart : un conteneur du homelab n'est pas connu du NAS", refused("nas", "docker restart adguard") is not None)
check("restart : sur le homelab, sudo obligatoire", refused("homelab", "docker restart adguard") is not None)
check("restart : sur le homelab avec sudo accepté", remedy.parse("homelab", "sudo docker restart adguard")[0]["sudo"] is True)
check("restart : un seul conteneur par commande", refused("nas", "docker restart jellyfin forgejo") is not None)
check("restart : aucune option admise", refused("nas", "docker restart -t 0 jellyfin") is not None)
check("restart : projet retiré refusé", "retiré" in (refused("nas", "docker restart n8n") or ""))
check("restart : pas d'injection par le nom", refused("nas", "docker restart jellyfin;reboot") is not None and refused("nas", "docker restart $(reboot)") is not None)
check("restart : clawhost reste en lecture seule", refused("clawhost", "docker restart jellyfin") is not None)

# ------------------------------------------------------------------------------------------------ grammaire : apt
APT = "sudo apt-get update && sudo apt-get -y --with-new-pkgs upgrade"
S = remedy.parse("homelab", APT)
check("apt : les deux formes exactes acceptées sur le homelab", [s["kind"] for s in S] == ["aptu", "apt"] and all(s["sudo"] for s in S))
check("apt : ce qui est lancé est fixé par le code (sans question, configuration conservée)",
      S[1]["run"][:3] == ["env", "DEBIAN_FRONTEND=noninteractive", "NEEDRESTART_MODE=l"] and "Dpkg::Options::=--force-confold" in S[1]["run"] and S[1]["run"][-1] == "upgrade")
check("apt : refusé sur le NAS", refused("nas", "apt-get update") is not None)
check("apt : refusé sans sudo", refused("homelab", "apt-get update") is not None)
for bad in ("sudo apt-get -y full-upgrade", "sudo apt-get -y dist-upgrade", "sudo apt-get -y install curl", "sudo apt-get -y remove docker-ce",
            "sudo apt-get -y autoremove", "sudo apt-get -y --with-new-pkgs upgrade curl", "sudo apt-get -y -o APT::Update::Pre-Invoke::=reboot update",
            "sudo apt update", "sudo apt full-upgrade", "sudo dpkg -i x.deb"):
    check(f"apt : « {bad[5:]} » refusé", refused("homelab", bad) is not None)

# -------------------------------------------------------------------------- ce qui était interdit le reste
for host, bad in (("homelab", "sudo reboot"), ("nas", "reboot"), ("nas", "docker system prune -f"), ("nas", "docker image tag a b"), ("nas", "cp a.bak a"),
                  ("nas", "docker stop jellyfin"), ("nas", "docker rm jellyfin"), ("nas", "rm -rf /mnt/user/appdata/x"), ("nas", "mdcmd stop"),
                  ("nas", "docker restart jellyfin | sh"), ("nas", "docker network rm x"), ("homelab", "sudo systemctl restart docker")):
    check(f"interdit : « {bad} » toujours refusé", refused(host, bad) is not None)
check("interdit : un dossier hors appdata reste refusé", refused("nas", "cd /etc && docker compose pull") is not None)

# ------------------------------------------------------------------------------------------- retour arrière : étapes
D = "/mnt/user/appdata/forgejo"
ID_OLD = "sha256:" + "a" * 64
PIN = remedy.parse("nas", f"cd {D} && sed -i.bak -E 's#forgejo:15.0.11#forgejo:15.0.12#' docker-compose.yml && docker compose pull forgejo && docker compose up -d forgejo")
BEFORE = [{"dir": D, "line": f"/forgejo codeberg.org/forgejo/forgejo:15.0.11 {ID_OLD}"}]
U, why = remedy.undo_steps("nas", PIN, BEFORE)
check("retour arrière : fichier remis, étiquette remise, conteneur recréé, dans cet ordre", why is None and [s["kind"] for s in U] == ["restore", "tag", "up"])
check("retour arrière : la copie .bak vise le fichier modifié", U[0]["argv"] == ["cp", "-p", "docker-compose.yml.bak", "docker-compose.yml"] and U[0]["cwd"] == D)
check("retour arrière : l'étiquette est remise sur l'identifiant relevé avant", U[1]["argv"] == ["docker", "image", "tag", ID_OLD, "codeberg.org/forgejo/forgejo:15.0.11"])
check("retour arrière : mêmes services qu'à l'aller", U[2]["argv"] == ["docker", "compose", "up", "-d", "forgejo"] and U[2]["cwd"] == D)
check("retour arrière : la restauration est liée à l'étape sed d'origine", PIN[U[0]["after"]]["kind"] == "sed")
U, why = remedy.undo_steps("nas", PIN, BEFORE, db_dirs=[D])
check("retour arrière : projet avec base de données → aucun, avec la raison", U == [] and "base de données" in why)
DA = "/mnt/user/appdata/aura_metrics"
BUILD = remedy.parse("nas", f"cd {DA} && docker compose build --pull aura-app && docker compose up -d aura-app aura-worker")
B_APP = [{"dir": DA, "line": f"/aura-app aura_metrics-aura-app {ID_OLD}"}, {"dir": DA, "line": f"/aura-worker aura_metrics-aura-worker {ID_OLD}"}]
U, why = remedy.undo_steps("nas", BUILD, B_APP, db_dirs=[DA])
check("retour arrière : image maison reconstruite dans un projet avec base → possible", why is None and [s["kind"] for s in U] == ["tag", "tag", "up"])
U, why = remedy.undo_steps("nas", BUILD, B_APP + [{"dir": DA, "line": f"/aura-db postgres:16 {ID_OLD}"}], db_dirs=[DA])
check("retour arrière : … sauf si la commande recrée la base elle-même", U == [] and "base de données elle-même" in why)
MIX = remedy.parse("nas", f"cd {DA} && docker compose pull && docker compose build --pull aura-app && docker compose up -d")
U, why = remedy.undo_steps("nas", MIX, B_APP, db_dirs=[DA])
check("retour arrière : reconstruction + téléchargement d'une nouvelle version, avec base → aucun", U == [] and "migration" in why)
SEDB = remedy.parse("nas", f"cd {DA} && sed -i.bak -E 's#python:3.12#python:3.13#' Dockerfile && docker compose build --pull aura-app && docker compose up -d aura-app")
U, why = remedy.undo_steps("nas", SEDB, B_APP, db_dirs=[DA])
check("retour arrière : fichier modifié avant reconstruction, avec base → aucun", U == [] and "migration" in why)
U, why = remedy.undo_steps("nas", remedy.parse("nas", "docker restart jellyfin"), [])
check("retour arrière : un simple redémarrage n'en a pas", U == [] and why)
U, why = remedy.undo_steps("homelab", remedy.parse("homelab", APT), [])
check("retour arrière : apt n'en a pas", U == [] and why)
U, why = remedy.undo_steps("nas", PIN, [{"dir": D, "line": "/forgejo codeberg.org/forgejo/forgejo:15.0.11 pas-un-identifiant"}])
check("retour arrière : identifiant d'image illisible → aucun", U == [] and "illisible" in why)
U, why = remedy.undo_steps("nas", PIN, [{"dir": D, "line": f"/forgejo forgejo:15;reboot {ID_OLD}"}])
check("retour arrière : référence d'image suspecte → aucune étiquette, donc aucun", U == [])
U, why = remedy.undo_steps("nas", PIN, [])
check("retour arrière : images d'avant non relevées → aucun", U == [] and "non relevées" in why)
U, why = remedy.undo_steps("nas", PIN, [{"dir": "/mnt/user/appdata/autre", "line": f"/autre autre:1 {ID_OLD}"}])
check("retour arrière : une image d'un autre projet n'est pas touchée", U == [])
TAR = remedy.parse("nas", f"tar -czf /mnt/user/backups/x.tar.gz -C /mnt/user/appdata forgejo && cd {D} && docker compose pull && docker compose up -d")
U, why = remedy.undo_steps("nas", TAR, BEFORE)
check("retour arrière : commande avec sauvegarde de données → à la main", U == [] and "archive" in why)
U, why = remedy.undo_steps("homelab", remedy.parse("homelab", "cd /opt/homelab && sudo docker compose pull && sudo docker compose up -d"),
                           [{"dir": "/opt/homelab", "line": f"/adguard adguard/adguardhome:latest {ID_OLD}"}])
check("retour arrière : sur le homelab, docker passe par sudo", why is None and all(s["sudo"] for s in U))

# ------------------------------------------------------- retour arrière : seulement ce qui a vraiment été fait
def keep(statuses):
    remedy._RUN.clear()
    remedy._RUN.update(run_id="r1", steps=[{"kind": s["kind"], "status": st} for s, st in zip(PIN, statuses)])
    u, _ = remedy.undo_steps("nas", PIN, BEFORE)
    remedy._keep_undo({"host": "nas", "_undo": u, "_undo_why": None, "title": "Forgejo", "action": "a2"})
    return remedy._UNDO["r1"]


K = keep(["ok", "ok", "ok", "erreur"])
check("gardé : échec au redémarrage → fichier, étiquette et conteneur à remettre", [s["kind"] for s in K["steps"]] == ["restore", "tag", "up"])
K = keep(["ok", "erreur", "annulé", "annulé"])
check("gardé : sed en échec → on ne restaure PAS un .bak plus ancien", "restore" not in [s["kind"] for s in K["steps"]] and K["nothing"])
K = keep(["ok", "ok", "erreur", "annulé"])
check("gardé : sed fait puis téléchargement en échec → le fichier est remis", [s["kind"] for s in K["steps"]][0] == "restore" and not K["nothing"])
remedy._UNDO.clear()
R = remedy.undo_approved("inconnu", "test")
check("moteur : pas de retour arrière sans exécution enregistrée", R["ok"] is False)
remedy._UNDO["r9"] = {"t": time.time() - remedy.UNDO_TTL - 1, "host": "nas", "steps": [{"kind": "up"}], "why": None, "title": "x", "action": "a"}
check("moteur : un retour arrière trop ancien est oublié", remedy.undo_approved("r9", "test")["ok"] is False and "r9" not in remedy._UNDO)
import server  # noqa: E402
SRC = open(server.__file__).read()
check("moteur : ni execute_approved ni undo_approved ne sont reliées à une route HTTP", "execute_approved" not in SRC and "undo_approved" not in SRC)

# ------------------------------------------------------------------------------------- redémarrages proposés
CT = {"nas": STATE.get("live", "nas_containers"), "homelab": STATE.get("live", "homelab_containers")}
SEEN, T0 = {}, 1_800_000_000
check("proposé : rien tant que le conteneur n'est pas unhealthy depuis 10 min", maint.restart_actions(CT, SEEN, T0) == [])
A = maint.restart_actions(CT, SEEN, T0 + 601)
check("proposé : après 10 min, un redémarrage par conteneur unhealthy", sorted(a["id"] for a in A) == ["restart:homelab:adguard", "restart:nas:immich_postgres", "restart:nas:jellyfin"])
check("proposé : jamais pour un projet retiré", not any("n8n" in a["id"] for a in A))
check("proposé : la commande du homelab passe par sudo", next(a for a in A if a["host"] == "homelab")["commands"] == ["sudo docker restart adguard"])
check("proposé : chaque commande passe la grammaire", all(refused(a["host"], a["commands"][0]) is None for a in A))
CT2 = {"nas": [dict(c, health="healthy") for c in CT["nas"]], "homelab": CT["homelab"]}
check("proposé : un conteneur redevenu sain sort de la liste et du suivi", [a["id"] for a in maint.restart_actions(CT2, SEEN, T0 + 700)] == ["restart:homelab:adguard"] and ("nas", "jellyfin") not in SEEN)
check("proposé : nom de conteneur suspect ignoré", maint.restart_actions({"nas": [{"name": "x;reboot", "state": "running", "health": "unhealthy"}]}, {("nas", "x;reboot"): 0}, T0) == [])
IT = {i["id"]: i for i in maint.build_items(A + [{"id": "apt1", "kind": "apt-homelab", "host": "homelab", "priority": "haute", "title": "Paquets Debian", "commands": [APT]}],
                                            {a["id"]: True for a in A} | {"apt1": True})}
check("Telegram : redémarrage hors base validable à distance", IT["restart:nas:jellyfin"]["remote_ok"] is True and IT["restart:nas:jellyfin"]["auto"] is True)
check("Telegram : redémarrage d'une base → dans l'app", IT["restart:nas:immich_postgres"]["remote_ok"] is False)
check("Telegram : apt jamais validable à distance, même en priorité haute", IT["apt1"]["auto"] is True and IT["apt1"]["remote_ok"] is False)
STATE.set("derived", "ops_actions", A)
check("moteur : les redémarrages proposés sont dans le catalogue, exécutables", remedy.catalog()["actions"]["restart:nas:jellyfin"][0]["executable"] is True)

# ------------------------------------------------------------------- préparation : champ `projet_base` (relecture finale, F1)
# Vrai remedy.plan, lectures de la machine remplacées par des sorties écrites à la main (aucune commande lancée, aucune machine
# contactée) : True si le projet reconstruit contient une base (motif large de maint), False seulement si tout a été relu sans en
# trouver, None si la préparation n'a pas pu l'établir. Jamais False sur un projet illisible.
from infradash import actions  # noqa: E402

_C_PB = "cd /mnt/user/appdata/maison && docker compose build --pull app && docker compose up -d app"
STATE.set("slow", "vulns", {"actions": [{"id": "nas:maison", "host": "nas", "kind": "nas-custom", "title": "Reconstruire maison",
                                         "ssh": "ssh root@192.168.2.3", "commands": ["ssh root@192.168.2.3", _C_PB]}]})
_RO, _PARITE = remedy._ro, actions._parity_state
actions._parity_state = lambda md=None: ("aucun", None)
_IID = "sha256:" + "a" * 64


def lectures(services="app\n", images="maison-app:latest\n", rc_svc=0, rc_img=0, compose=True, joignable=True):
    """Sorties des lectures de la préparation, selon la commande (ordre des tests : le plus précis d'abord)."""
    def ro(host, cmd, t=25):
        if cmd == "true":
            return (0, "") if joignable else (255, "")
        if "config --services" in cmd:
            return rc_svc, services
        if "config --images" in cmd:
            return rc_img, images
        if "ps -q" in cmd:
            return 0, f"/maison-app-1 maison-app:latest {_IID}\n"
        if "test -d" in cmd:
            return (0, "docker-compose.yml\n") if compose else (1, "")
        if "/var/lib/docker" in cmd:
            return 0, f"{20 * 1048576}\n"
        return 1, ""
    return ro


def pb(**kw):
    remedy._ro = lectures(**kw)
    remedy._PLAN_T[0] = 0.0
    return remedy.plan("nas:maison", 1, "test")


_p = pb()
check("projet_base : projet relu, sans base → exactement False", _p.get("ok") is True and _p.get("projet_base") is False)
check("projet_base : … et le retour arrière reste annoncé", isinstance(_p.get("undo"), list) and bool(_p["undo"]))
_p = pb(services="app\ndb\n", images="maison-app:latest\npostgres:16\n")
check("projet_base : postgres dans le projet (dossier dans db_dirs) → True", _p.get("projet_base") is True)
check("projet_base : … alors que le retour arrière d'une reconstruction pure y reste annoncé (c'est pourquoi le champ existe)",
      isinstance(_p.get("undo"), list) and bool(_p["undo"]))
_p = pb(services="app\nredis\n", images="maison-app:latest\nredis:7\n")
check("projet_base : service et image redis (absents de _DB_IMG) → True", _p.get("projet_base") is True)
_p = pb(services="app\ncache\n", images="maison-app:latest\nvalkey/valkey:8\n")
check("projet_base : image valkey seule → True", _p.get("projet_base") is True)
_p = pb(services="app\nredis\n", images="maison-app:latest\nghcr.io/x/cache:1\n")
check("projet_base : nom de service redis seul → True", _p.get("projet_base") is True)
_p = pb(rc_img=1, images="erreur")
check("projet_base : images du projet illisibles → True (illisible = on suppose une base)", _p.get("projet_base") is True)
_p = pb(rc_svc=1, services="erreur")
check("projet_base : services du projet illisibles → None, jamais False", _p.get("projet_base") is None)
_p = pb(compose=False)
check("projet_base : fichier compose introuvable → None, jamais False", _p.get("projet_base") is None)
_p = pb(joignable=False)
check("projet_base : NAS injoignable → None, jamais False", _p.get("projet_base") is None)
remedy._ro, actions._parity_state = _RO, _PARITE
STATE.set("slow", "vulns", {})

# ------------------------------------------------------------------------------- agenda : enchaînement avec retour arrière
agenda.VERIFY_WAIT_S = 0
LOG = []


def engine(fail_at=None, undo="ok", names=True):
    """Moteur factice. undo = "ok" | "erreur" | "non" (pas de retour arrière possible) | "rien" (rien n'avait été modifié)."""
    LOG.clear()

    def plan(aid, idx, ip=""):
        LOG.append(("plan", aid))
        return {"ok": True, "plan_id": f"p-{aid}", "fingerprint": "f", "preflight_ok": True, "checks": [], "before": [], "names": [f"svc-{aid}"] if names else [],
                "rollback": [f"images actuelles : svc-{aid}"], "whole_host": aid == "apt"}

    def execute_approved(plan_id, fingerprint, origin):
        LOG.append(("run", plan_id))
        return {"ok": True, "run": {"run_id": plan_id}}

    def undo_approved(run_id, origin):
        LOG.append(("undo", run_id))
        if undo == "non":
            return {"ok": False, "error": "le projet contient une base de données"}
        if undo == "rien":
            return {"ok": False, "error": "rien n'avait encore été modifié", "nothing": True}
        return {"ok": True, "run": {"run_id": "u-" + run_id}}

    def public():
        rid = LOG[-1][1] if LOG[-1][0] != "undo" else "u-" + LOG[-1][1]
        if LOG[-1][0] == "undo":
            return {"run_id": rid, "status": undo, "steps": [{"text": "docker compose up -d", "status": undo}]}
        bad = fail_at is not None and len([x for x in LOG if x[0] == "run"]) == fail_at
        return {"run_id": rid, "status": "erreur" if bad else "ok", "steps": [{"text": "docker compose up -d", "status": "erreur" if bad else "ok", "out": "boom"}]}
    remedy.plan, remedy.execute_approved, remedy.undo_approved, remedy._public = plan, execute_approved, undo_approved, public


def entry(aids=("a1", "a2")):
    e = {"id": "t1", "item_id": "x", "title": "Lot d'essai", "host": "nas", "start": time.time(), "created": time.time(), "status": "en cours",
         "units": [{"aid": a, "idx": 0, "command": "c", "fp": "f", "title": a.upper()} for a in aids]}
    agenda._A["entries"].append(e)
    return e


def readings(*seq):
    """Relevés successifs : chaque élément = {conteneur: état}. Le dernier est répété."""
    it = list(seq)

    def rd(host):
        cur = it.pop(0) if len(it) > 1 else it[0]
        return {"fresh": True, "containers": [{"name": n, "state": s, "health": "", "restarts": 0} for n, s in cur.items()]}
    return rd


UP = {"svc-a1": "running", "svc-a2": "running"}
E = entry(); engine(); agenda._reading = readings(UP); agenda._execute(E)
check("agenda : tout va bien → fait, aucun retour arrière", E["status"] == "fait" and not any(x[0] == "undo" for x in LOG) and E["result"]["undo"] is None)
E = entry(); engine(fail_at=2); agenda._reading = readings(UP); agenda._execute(E)
check("agenda : commande 2 en erreur → retour arrière de la 2 seulement", [x for x in LOG if x[0] == "undo"] == [("undo", "p-a2")])
check("agenda : … le créneau reste « échec », le détail dit que l'ancienne version tourne", E["status"] == "échec" and E["result"]["undo"] == "fait" and "Retour arrière fait" in E["detail"])
check("agenda : … et ne propose plus de revenir en arrière à la main", "Pour revenir en arrière" not in E["detail"])
E = entry(); engine(); agenda._reading = readings({"svc-a1": "running", "svc-a2": "exited"}, {"svc-a1": "running", "svc-a2": "exited"}, UP); agenda._execute(E)
check("agenda : conteneur en panne à la vérification → retour arrière de sa commande seule", [x for x in LOG if x[0] == "undo"] == [("undo", "p-a2")] and E["result"]["undo"] == "fait")
E = entry(); engine(); agenda._reading = readings({"svc-a1": "running", "svc-a2": "exited"}); agenda._execute(E)
check("agenda : retour arrière joué mais toujours en panne → dit clairement, jamais « fait »", E["status"] == "échec" and E["result"]["undo"] == "échec" and "ne tourne pas correctement" in E["detail"])
E = entry(); engine(fail_at=1, undo="erreur"); agenda._reading = readings(UP); agenda._execute(E)
check("agenda : retour arrière lui-même en erreur → à reprendre à la main, avec l'état d'avant", E["result"]["undo"] == "échec" and "à reprendre à la main" in E["detail"] and "Pour revenir en arrière" in E["detail"])
E = entry(); engine(fail_at=1, undo="non"); agenda._reading = readings(UP); agenda._execute(E)
check("agenda : base de données → pas de retour arrière, raison donnée", E["result"]["undo"] == "non" and "base de données" in E["detail"] and "Pour revenir en arrière" in E["detail"])
E = entry(); engine(fail_at=1, undo="rien"); agenda._reading = readings(UP); agenda._execute(E)
check("agenda : échec avant toute modification → rien à défaire, pas de bruit", E["result"]["undo"] == "non" and "Pas de retour arrière" not in E["detail"])
E = entry(); engine(fail_at=1); agenda._reading = lambda host: {"fresh": False, "containers": []}; agenda._execute(E)
check("agenda : retour arrière joué mais machine illisible → à confirmer, pas « fait »", E["result"]["undo"] == "à confirmer" and "non vérifié" in E["detail"])
ALL = {"adguard": "running", "victoria": "running"}
E = entry(("apt",)); E["host"] = "homelab"; engine(names=False); agenda._reading = readings(ALL); agenda._execute(E)
check("agenda : apt → tous les conteneurs en marche avant sont relus après", E["status"] == "fait" and "adguard" in E["detail"] and "victoria" in E["detail"])
E = entry(("apt",)); E["host"] = "homelab"; engine(names=False); agenda._reading = readings(ALL, {"adguard": "exited", "victoria": "running"}); agenda._execute(E)
check("agenda : apt, un conteneur ne revient pas → échec, sans retour arrière", E["status"] == "échec" and "adguard" in E["detail"] and not any(x[0] == "undo" for x in LOG))
check("agenda : cibles du retour arrière = commandes dont un conteneur est en panne",
      agenda.rollback_targets([{"a"}, {"b"}, set()], [{"fresh": True, "containers": [{"name": "a", "state": "running"}, {"name": "b", "state": "exited"}]}]) == [1])
check("agenda : le verrou « en cours » est toujours rendu", agenda._running["id"] is None)


# ------------------------------------------------------------------------------------------ version majeure cachée derrière un tag
from infradash import vulns  # noqa: E402


def comp(**k):
    return dict({"id": "nas:immich", "name": "Immich (immich_server)", "version": "3.4.3", "image": "ghcr.io/immich-app/immich-server:release",
                 "tag": "release", "product": "immich", "gh": "immich-app/immich"}, **k)


REF = comp()["image"]
GH4 = {"immich-app/immich": {"tag": "v4.0.1", "published": "2026-12-21"}}
check("majeure : lue dans l'image publiée", vulns._majeures([comp()], {REF: {"version": "v4.0.1", "env": {}}}, {}) == [{"component": "Immich", "from": "3.4.3", "to": "4.0.1"}])
check("majeure : image muette, dernière version publiée sur GitHub", [m["to"] for m in vulns._majeures([comp()], {REF: {"version": "release", "env": {}}}, GH4)] == ["4.0.1"])
check("majeure : l'image publiée prime sur GitHub", vulns._majeures([comp()], {REF: {"version": "v3.4.4", "env": {}}}, GH4) == [])
check("majeure : même branche, rien", vulns._majeures([comp(version="4.0.0")], {}, GH4) == [])
check("majeure : tag figé sur une branche, un pull n'en sort pas", vulns._majeures([comp(tag="v3")], {}, GH4) == [])
check("majeure : version installée inconnue, rien d'affirmé", vulns._majeures([comp(version="inconnue")], {}, GH4) == [])
check("majeure : numéro d'année (2026 → 2027), pas une majeure", vulns._majeures([comp(version="2026.12.1", gh="x/y")], {}, {"x/y": {"tag": "2027.1.0"}}) == [])
check("majeure : runtime embarqué et image maison ignorés", vulns._majeures([comp(runtime_of="a"), comp(custom=True)], {}, GH4) == [])
check("majeure : dernière version GitHub absente, rien", vulns._majeures([comp()], {}, {"immich-app/immich": None}) == [])

MAJ = {"id": "immich", "host": "nas", "kind": "nas-compose", "priority": "basse", "title": "t",
       "commands": ["cd /mnt/user/appdata/immich && docker compose pull && docker compose up -d"]}
check("majeure : sans signalement, la commande reste exécutable (témoin)", remedy._raison(MAJ) is None)
MAJ["major"] = [{"component": "Immich", "from": "3.4.3", "to": "4.0.1"}]
STATE.set("slow", "vulns", {"actions": [MAJ]})
cat = remedy.catalog()["actions"]["immich"]
check("majeure : jamais exécutable, raison donnée", not any(c["executable"] for c in cat) and "Immich 3.4.3 → 4.0.1" in cat[0]["reason"])
remedy._PLAN_T[0] = 0
p = PLAN_REEL("immich", 0)
check("majeure : refusée aussi à l'exécution, même pour un créneau déjà validé", p.get("refused") and "version majeure" in p["error"])
it = maint.build_items([MAJ], *maint._executable())[0]
check("majeure : ni bouton « Lancer », ni lot, ni validation à distance", not it["auto"] and it["kind"] != "lot" and not it["remote_ok"] and "version majeure" in it["blocked"])

# ------------------------------------------------------------------------------------------ apt : le titre dit ce que la commande fait
APTC = {"id": "homelab:deb:x", "name": "x", "host": "homelab", "version": "1", "rem": "apt-homelab", "action_key": "homelab:apt"}
STATE.set("slow", "homelab_apt", {"pending": 6, "security": 1, "packages": ["docker-ce", "tailscale", "x"]})
t, txt, cmds, _ = vulns._remediate("homelab:apt", [APTC], [{"component_id": APTC["id"], "component": "x", "version": "1", "fixed": "2", "score": 5, "id": "CVE-1", "cvss": 5}], [], {})
check("apt : le titre annonce tous les paquets, pas le seul paquet vulnérable", t == "Mettre à jour tous les paquets du homelab (6 en attente, 1 CVE corrigée)")
check("apt : le texte nomme les paquets en attente", "docker-ce" in txt and "tailscale" in txt)
check("apt : la commande n'a pas changé", cmds == ["sudo apt-get update && sudo apt-get -y --with-new-pkgs upgrade"])
check("apt : l'impact annonce la coupure possible du DNS", "DNS" in maint.KINDS["apt-homelab"][2])

# ------------------------------------------------------------------------------------------ Immich figé : pas de mise à jour qui n'apporte rien
BI = {"wd": "/mnt/user/appdata/immich", "service": "immich-server", "compose": "/mnt/user/appdata/immich/docker-compose.yml"}
IMM = comp(container="immich_server", host="nas", build=BI, rem="nas-compose", exposure="lan", exposure_detail="")
NODE = {"id": "nas:node", "name": "Node.js (immich_server)", "version": "24.22.1", "product": "nodejs", "runtime_of": IMM["id"], "container": "immich_server",
        "host": "nas", "image": REF, "rem": "nas-compose", "exposure": "lan", "exposure_detail": ""}
LAG = [{"component_id": "nas:node", "component": NODE["name"], "product": "nodejs", "version": "24.22.1", "latest": "24.24.0", "status": "en retard", "cycle": "24"}]


def plan_immich(tag, node):
    ref = "ghcr.io/immich-app/immich-server:" + tag
    info = {ref: {"version": "v3.4.3", "env": {"NODE_VERSION": node}}} if node else {}
    return vulns._remediate("k", [dict(IMM, tag=tag, image=ref), dict(NODE, image=ref)], [], LAG, {}, info)


t, _, cmds, _ = plan_immich("v3.4.3", "24.22.1")
check("Immich figé, image publiée identique : rien à lancer", cmds == [] and t.startswith("Attendre une image corrigée"))
t, txt, cmds, _ = plan_immich("v3.4.3", None)
check("Immich figé, registre muet : rien à lancer non plus, et la raison est dite", cmds == [] and "figée" in txt)
t, _, cmds, _ = plan_immich("release", "24.24.0")
check("Immich en étiquette flottante avec un vrai correctif : tout le projet, comme avant",
      any("docker compose pull && docker compose up -d" in c for c in cmds) and t.startswith("Mettre à jour"))
print(f"{N[0]} tests passés.")
