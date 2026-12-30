#!/usr/bin/env python3
"""Tests du calcul des créneaux de maintenance (infradash/maint.py) sur des exemples écrits à la main. Aucune machine contactée.

@author : Jeff Pomponne

Lancer :  python3 -I tools/test-maint.py
Sortie :  une ligne par test, code retour 1 au premier échec (utilisable comme test de non-régression).
"""
import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from infradash import maint  # noqa: E402
from infradash.util import TZ  # noqa: E402

N = [0]


def check(name, cond):
    N[0] += 1
    print(("ok    " if cond else "ÉCHEC ") + name)
    if not cond:
        sys.exit(1)


def ts(y, mo, d, h=0, mi=0):
    return datetime(y, mo, d, h, mi, tzinfo=TZ).timestamp()


def hour(t):
    return datetime.fromtimestamp(t, TZ).hour


NOW = ts(2026, 11, 23, 12, 0)   # lundi 23 novembre 2026, midi
SIG = [("tx", "", 1.5e6, "débit sortant élevé"), ("cpu", "", 40.0, "CPU chargé")]


def history(busy):
    """4 semaines de mesures calmes, sauf les demi-heures pour lesquelles busy(datetime, n° de semaine) est vrai."""
    out, t = [], NOW - 28 * 86400
    while t < NOW:
        d = datetime.fromtimestamp(t, TZ)
        out.append((t + maint.CELL, 5e6 if busy(d, int((NOW - t) // (7 * 86400))) else 1e5))   # valeur lue en FIN de demi-heure
        t += maint.CELL
    return {"tx": out}


# Soirées occupées tous les jours de 20:00 à 23:00 ; le mardi à 02:00, occupé une semaine sur quatre.
PROF = maint.profile(history(lambda d, w: 20 <= d.hour < 23 or (d.weekday() == 1 and d.hour == 2 and w == 0)), SIG)
EMPTY = {"cells": {}, "hours": {}, "days": 0}

# ------------------------------------------------------------------------------------------------- plan de charge
check("cell_of : lundi midi = (0, 24)", maint.cell_of(NOW) == (0, 24))
check("profil : 28 jours couverts", PROF["days"] == 28)
check("profil : chaque case vue 4 fois", PROF["cells"][(2, 6)]["n"] == 4)
check("profil : soirée occupée 4 fois sur 4", PROF["cells"][(3, 41)]["busy"] == 4)
check("profil : la cause est notée", PROF["cells"][(3, 41)]["why"] == {"débit sortant élevé": 4})
check("profil : mardi 02:00 occupé 1 fois sur 4", PROF["cells"][(1, 4)]["busy"] == 1)
check("profil : la mesure lue à t est rangée dans la demi-heure qui se termine à t", PROF["cells"][(0, 39)]["busy"] == 0 and PROF["cells"][(0, 40)]["busy"] == 4)
check("occupation : case calme = 0", maint.occupancy(PROF, 2, 6) == 0)
check("occupation : soirée = 1", maint.occupancy(PROF, 3, 41) == 1)
occ = maint.occupancy(PROF, 1, 4)   # 60 % × 1/4 + 40 % × 1/28
check("occupation : mélange jour de la semaine et heure tous jours confondus", abs(occ - (0.6 * 0.25 + 0.4 / 28)) < 1e-9)
check("occupation : case jamais observée = inconnue", maint.occupancy(EMPTY, 0, 0) is None)
g = maint.grid(PROF)
check("grille : 7 jours × 24 heures", len(g) == 7 and all(len(r) == 24 for r in g))
check("grille : soirée à 1, matinée à 0", g[4][21] == 1 and g[4][9] == 0)
check("grille : sans historique, cases vides", maint.grid(EMPTY)[0][0] is None)
check("un signal sous son seuil n'occupe pas la case", maint.profile({"cpu": [(NOW, 39.9)]}, SIG)["cells"][maint.cell_of(NOW - 1800)]["busy"] == 0)
check("un signal au seuil occupe la case", maint.profile({"cpu": [(NOW, 40.0)]}, SIG)["cells"][maint.cell_of(NOW - 1800)]["busy"] == 1)

# --------------------------------------------------------------------------------------------- tâches planifiées
CRONS = [{"schedule": "0 4 * * *", "command": "/usr/local/sbin/mover start"},
         {"schedule": "*/5 * * * *", "command": "php -f /usr/local/emhttp/plugins/disklocation/pages/cronjob.php start status"},
         {"schedule": "47 * * * *", "command": "/usr/bin/run-parts /etc/cron.hourly"},
         {"schedule": "@reboot", "command": "/home/jeff/infra-dashboard/run.sh # infradash-watchdog"},
         {"schedule": "30 3 * * *", "command": "/usr/local/emhttp/plugins/user.scripts/startCustom.php /boot/config/plugins/user.scripts/scripts/db_dump_nightly/script"},
         {"schedule": "0 4 * * *", "command": "php /usr/local/emhttp/plugins/appdata.backup/scripts/backup.php scheduled"}]
J = maint.job_windows(CRONS, NOW, NOW + 2 * 86400)
titles = {j[2] for j in J}
check("tâches : le mover est retenu, avec 1 h de durée supposée", any(j[2] == "Mover Unraid" and j[1] - j[0] == 3600 for j in J))
check("tâches : la supervision et les tâches horaires sont ignorées", not any("Disk Location" in t or "cron.hourly" in t for t in titles))
check("tâches : @reboot ne fait pas planter", len(J) == 6)
check("tâches : un script utilisateur porte son nom", "Script utilisateur db_dump_nightly" in titles)
check("tâches : Appdata Backup est reconnu comme sauvegarde", any(j[2] == "Appdata Backup" and j[1] - j[0] == 3600 for j in J))
PAR = [{"schedule": "0 1 23 * *", "command": "/usr/local/sbin/mdcmd check"}]
P = maint.job_windows(PAR, NOW, NOW + 86400, parity_s=15 * 3600)
check("parité : commencée avant « maintenant », elle bloque encore", len(P) == 1 and P[0][0] < NOW < P[0][1])
check("parité : durée par défaut de 16 h sans historique", maint.job_windows(PAR, NOW, NOW + 86400)[0][1] - ts(2026, 11, 23, 1) == 16 * 3600)
check("parité : durée médiane des contrôles réussis", maint.parity_duration([{"duration": 100, "exit": 0}, {"duration": 900, "exit": 0}, {"duration": 500, "exit": 0}, {"duration": 5, "exit": 1}]) == 500)
check("parité : aucun contrôle connu", maint.parity_duration([]) is None)
T = maint.job_windows([], NOW, NOW + 86400, timers=[{"unit": "apt-daily-upgrade.timer", "activates": "apt-daily-upgrade.service", "next": NOW + 3600},
                                                    {"unit": "man-db.timer", "activates": "man-db.service", "next": NOW + 3600}])
check("timers systemd : seules les catégories lourdes comptent", [j[2] for j in T] == ["Mises à jour auto (install)"])
check("rapport du matin réservé chaque jour", len([j for j in maint.own_jobs(NOW, NOW + 3 * 86400) if j[0] > NOW]) == 3)

# -------------------------------------------------------------------------------------------------------- créneaux
JOBS = [(ts(2026, 11, 24, 4), ts(2026, 11, 24, 5), "Mover Unraid")]
C = maint.candidates(NOW, PROF, JOBS, 900)
check("créneaux : jamais avant 2 h de délai", min(c["start"] for c in C) >= NOW + maint.LEAD_S)
check("créneaux : aucun pendant une soirée occupée", not any(20 <= hour(c["start"]) < 23 for c in C))
check("créneaux : la demi-heure de garde écarte aussi 19:30", not any(datetime.fromtimestamp(c["start"], TZ).strftime("%H:%M") == "19:30" for c in C))
check("créneaux : aucun ne chevauche une tâche, marge comprise",
      not any(c["start"] < JOBS[0][1] + maint.MARGIN_S and c["end"] > JOBS[0][0] - maint.MARGIN_S for c in C))
check("créneaux : action automatique → la nuit d'abord", C[0]["night"] and C[0]["start"] == ts(2026, 11, 24, 0, 0))
M = maint.candidates(NOW, PROF, JOBS, 1200, manual=True)
check("créneaux : action manuelle → jamais la nuit", all(8 <= hour(c["start"]) and c["end"] <= c["start"] // 86400 * 86400 + 2 * 86400 for c in M) and not any(c["night"] for c in M))
check("créneaux : action manuelle → fin au plus tard à 23:00", all(datetime.fromtimestamp(c["end"], TZ).strftime("%H:%M") <= "23:00" for c in M))
check("créneaux : action manuelle → au plus tôt", M[0]["start"] == ts(2026, 11, 23, 14, 30))
TK = maint.candidates(NOW, PROF, JOBS, 900, taken=[(ts(2026, 11, 24, 0), ts(2026, 11, 24, 0, 15), "autre action")])
check("créneaux : un créneau déjà attribué est évité, marge comprise", TK[0]["start"] == ts(2026, 11, 24, 0, 30))
check("créneaux : sans historique, note neutre 60", {c["score"] for c in maint.candidates(NOW, EMPTY, [], 900)} == {60})
HALF = maint.profile(history(lambda d, w: w < 3), SIG)   # occupé 3 semaines sur 4, partout
check("créneaux : sous la note minimale, rien n'est proposé", maint.candidates(NOW, HALF, [], 900) == [])
tue2 = [c for c in C if c["start"] == ts(2026, 11, 24, 2, 0)][0]
check("créneaux : note = 100 × (1 − occupation de la pire demi-heure)", tue2["score"] == round(100 * (1 - occ)))
S = maint.pick(C)
check("choix : 3 propositions sur 3 jours différents", len(S) == 3 and len({datetime.fromtimestamp(c["start"], TZ).date() for c in S}) == 3)
check("libellé lisible", maint.slot_label(ts(2026, 11, 24, 2, 30), ts(2026, 11, 24, 2, 45)) == "mardi 24/11 de 02:30 à 02:45")

# --------------------------------------------------------------------------------------------------------- actions
SSH = "ssh root@192.168.2.3"


def act(i, kind, prio, cmds, title=None, host="nas"):
    return {"id": f"a{i}", "rank": i, "kind": kind, "priority": prio, "host": host, "title": title or f"Action {i}", "commands": cmds}


ACTIONS = [
    act(1, "nas-compose", "haute", [SSH, "cd /mnt/user/appdata/immich && docker compose pull && docker compose up -d"], "Mettre à jour Immich"),
    act(2, "kernel-homelab", "haute", ["sudo apt update && sudo apt full-upgrade", "sudo reboot"], host="homelab"),
    act(3, "exposition", "haute", []),
    act(4, "unraid-os", "moyenne", []),
    act(5, "nas-compose", "basse", [SSH, "cd /mnt/user/appdata/forgejo && docker compose pull forgejo && docker compose up -d forgejo"], "Mettre à jour Forgejo"),
    act(6, "nas-compose", "basse", [SSH, "cd /mnt/user/appdata/x && docker compose pull b && docker compose up -d b"], "Mettre à jour Browserless"),
    act(7, "nas-compose", "basse", [SSH, "cd /mnt/user/appdata/ile && docker compose pull db && docker compose up -d db"], "Mettre à jour PostgreSQL 16"),
    act(8, "nas-custom", "basse", [SSH, "cd /mnt/user/appdata/nexus && docker compose build --pull nexus && docker compose up -d nexus"], "Reconstruire nexus"),
    act(9, "nas-compose", "basse", [], "Attendre une image corrigée"),
    act(10, "nofix-distro", "basse", [], host="homelab"),
    act(11, "nas-compose", "basse", [SSH, "cd /mnt/user/appdata/y && docker compose pull y && docker compose up -d y"], "Mise à jour non exécutable"),
]
EXE = {"a1": True, "a5": True, "a6": True, "a7": True, "a8": True, "a11": False}
IT = maint.build_items(ACTIONS, EXE)
by = {i["id"]: i for i in IT}
check("actions : sans commande, pas de créneau", "a3" not in by and "a9" not in by and "a10" not in by)
check("actions : Unraid OS gardé même sans commande, manuel", by["a4"]["auto"] is False and by["a4"]["duration_min"] == 60)
check("actions : durée d'un compose = 10 min + 5 min par commande", by["a1"]["duration_min"] == 15)
check("actions : priorité haute jamais mise en lot", by["a1"]["actions"] == ["a1"])
check("actions : lot d'applications", by["lot:nas:app:1"]["actions"] == ["a5", "a6"] and by["lot:nas:app:1"]["title"] == "Lot de 2 mises à jour d'applications (nas)")
check("actions : durée d'un lot, part fixe comptée une fois", by["lot:nas:app:1"]["duration_min"] == 20)
check("actions : une base de données ne va pas dans le lot d'applications", by["a7"]["actions"] == ["a7"] and by["a7"]["kind"] == "nas-compose")
check("actions : un lot d'un seul élément redevient une action simple", by["a8"]["title"] == "Reconstruire nexus" and by["a8"]["kind"] == "nas-custom")
check("actions : projet retiré signalé", by["a8"]["notes"] and "retiré" in by["a8"]["notes"][0])
check("actions : non exécutable par InfraDash → manuelle, hors lot", by["a11"]["auto"] is False and by["a11"]["actions"] == ["a11"])
check("actions : la raison du refus suit l'élément manuel", all(i["blocked"] == "raison" for i in maint.build_items(ACTIONS, {}, {a["id"]: "raison" for a in ACTIONS})))
check("actions : sans catalogue d'exécution, tout est manuel", not any(i["auto"] for i in maint.build_items(ACTIONS, {})))
check("actions : ordre par priorité", [i["priority"] for i in IT] == sorted([i["priority"] for i in IT], key=["haute", "moyenne", "basse"].index))

MANY = [act(20 + k, "nas-compose", "basse", [SSH] + [f"cd /mnt/user/appdata/p{k} && docker compose pull s{j} && docker compose up -d s{j}" for j in range(2)]) for k in range(4)]
LOTS = [i for i in maint.build_items(MANY, {a["id"]: True for a in MANY}) if i["kind"] == "lot"]
check("lots : jamais plus de 5 commandes par lot", [len(i["actions"]) for i in LOTS] == [2, 2] and "lot 2" in LOTS[1]["title"])
RSV = maint.plan(NOW, [by["a1"]], {"nas": PROF}, {"nas": JOBS}, reserved={"nas": [(ts(2026, 11, 24, 0), ts(2026, 11, 24, 0, 15), "déjà validé")]})
check("plan : un créneau déjà validé dans l'agenda est réservé", RSV[0]["slots"][0]["label"] == "mardi 24/11 de 00:30 à 00:45")
PL = maint.plan(NOW, IT, {"nas": PROF}, {"nas": JOBS})
pb = {i["id"]: i for i in PL}
firsts = [(i["slots"][0]["start"], i["slots"][0]["end"]) for i in PL if i["host"] == "nas" and i["slots"]]
check("plan : deux actions de la même machine n'ont pas le même premier choix",
      all(a[1] + maint.MARGIN_S <= b[0] or b[1] + maint.MARGIN_S <= a[0] for k, a in enumerate(firsts) for b in firsts[k + 1:]))
check("plan : action automatique proposée de nuit", pb["a1"]["slots"][0]["label"] == "mardi 24/11 de 00:00 à 00:15")
check("plan : action manuelle proposée en journée", 8 <= hour(pb["a4"]["slots"][0]["start"]) < 23)
check("plan : la justification cite le recul", pb["a1"]["slots"][0]["reasons"][0] == "Calme les 4 derniers mardis observés sur ce créneau.")
check("plan : la justification cite la tâche suivante", any("Mover Unraid à 04:00" in r for r in pb["a1"]["slots"][0]["reasons"]))
check("plan : machine sans historique → confiance faible", pb["a2"]["confidence"] == "faible" and "Pas d'historique" in pb["a2"]["slots"][0]["reasons"][0])
check("plan : machine avec 4 semaines → confiance normale", pb["a1"]["confidence"] == "normale")
BUSY = maint.plan(NOW, [by["a1"]], {"nas": HALF}, {"nas": []})
check("plan : aucun créneau calme → dit clairement, sans en inventer", BUSY[0]["slots"] == [] and "Aucun créneau calme" in BUSY[0]["notes"][-1])
UNK = maint.plan(NOW, IT, {"nas": PROF}, {"nas": []}, unknown=["nas"])
check("plan : tâches planifiées inconnues → aucune proposition pour cette machine", all(not i["slots"] and "pas encore lues" in i["notes"][-1] for i in UNK if i["host"] == "nas"))
check("plan : … mais les autres machines gardent leurs créneaux", any(i["slots"] for i in UNK if i["host"] == "homelab"))
R = maint._reasons(PROF, ts(2026, 11, 24, 2, 0), ts(2026, 11, 24, 2, 15), JOBS, 4)
check("justification : créneau parfois occupé, avec la cause", R[0] == "Occupé 1 mardi sur 4 sur ce créneau (débit sortant élevé).")
check("justification : part tous jours confondus", "4 % du temps sur 28 jours" in R[1])

# Bases de données : le motif décide de ce qui n'est JAMAIS validable à distance ni confié au pilote. Un faux positif ne coûte
# qu'une validation dans l'app ; un oubli ferait redémarrer une base toute seule.
for txt in ("postgres:16", "tensorchord/pgvecto-rs:pg14-v0.2.0", "pgvector/pgvector:pg16", "valkey/valkey:8", "eqalpha/keydb",
            "docker.dragonflydb.io/dragonflydb/dragonfly", "mcr.microsoft.com/mssql/server:2022-latest", "sqlserver", "sql-server",
            "mariadb:11", "mysql:8", "percona:8", "mongo:7", "redis:7", "timescale/timescaledb", "influxdb:2", "couchdb:3",
            "cockroachdb/cockroach", "clickhouse/clickhouse-server", "cassandra:5", "scylladb/scylla", "neo4j:5", "arangodb",
            "elasticsearch:8", "opensearchproject/opensearch", "getmeili/meilisearch", "qdrant/qdrant", "quay.io/coreos/etcd",
            "victoriametrics/victoria-metrics", "prom/prometheus", "docker restart immich-db", "docker restart nextcloud_db",
            "Redémarrer le conteneur paperless-db-1", "docker restart db", "docker restart authentik-database", "app.db.2"):
    check(f"base de données reconnue : {txt}", bool(maint._DB_RX.search(txt)))
for txt in ("Redémarrer le conteneur forgejo", "docker restart sonarr", "lscr.io/linuxserver/radarr:latest", "jellyfin/jellyfin",
            "docker restart dbus-broker", "adguard/adguardhome", "ghcr.io/home-assistant/home-assistant:stable", "redbot", "dashboard", "adb-server"):
    check(f"pas une base de données : {txt}", not maint._DB_RX.search(txt))
print(f"{N[0]} tests passés.")
