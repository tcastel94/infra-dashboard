"""Créneaux de maintenance : pour chaque action du plan de correction, 2 ou 3 fenêtres calmes proposées (phase A).

@author : Jeff Pomponne

Principe : ce module CALCULE et PROPOSE, il n'exécute rien. Aucune IA ici : un créneau est choisi par des règles fixes, à partir
de trois sources déjà collectées, et chaque proposition cite les mesures qui la justifient.

1. L'activité passée (VictoriaMetrics, 4 semaines) : pour chaque demi-heure de la semaine (ex. « mardi 03:00 »), on compte
   combien de fois elle a été « occupée ». Une demi-heure est occupée dès qu'UN signal dépasse son seuil (voir SIGNALS) :
   trafic entre la maison et le NAS (visionnage), Jellyfin, GPU, disques, CPU ; requêtes DNS pour le homelab. C'est
   l'équivalent d'un plan de charge.
2. Les tâches planifiées (crontab du NAS et du homelab, timers systemd) : aucune fenêtre ne chevauche une tâche, marge comprise.
   Les tâches très fréquentes (supervision, toutes les 5 min…) sont ignorées : elles tournent de toute façon.
3. Le plan de correction (`vulns.py`) : ce qu'il y a à faire, sur quelle machine, et si InfraDash sait l'exécuter (`remedy.py`).

Règles de choix (constantes ci-dessous, à ajuster ici et nulle part ailleurs) :
- note d'un créneau = 100 × (1 − occupation), l'occupation étant celle de la PIRE demi-heure couverte (prudence) ;
- à partir de 80, un créneau est « calme » : avec 4 semaines de recul, l'écart entre 85 et 95 n'est pas significatif, donc
  parmi les créneaux calmes on ne départage plus sur la note mais sur la plage horaire, puis sur la date la plus proche ;
- occupation d'une demi-heure = 60 % « ce jour de la semaine » + 40 % « cette heure, tous jours confondus » (4 semaines ne
  donnent que 4 mardis : la seconde part évite de conclure sur 4 points) ;
- une action qu'InfraDash sait exécuter est proposée de préférence la nuit ; une action MANUELLE (redémarrage de machine,
  clawhost) n'est proposée qu'entre 08:00 et 23:00, puisque c'est toi qui tapes les commandes ;
- les 3 propositions tombent sur 3 jours différents ; deux actions de la même machine ne reçoivent pas le même créneau ;
- les petites mises à jour de priorité basse sont regroupées en lots par machine : images à télécharger, images maison à
  reconstruire, bases de données (à part, parce qu'elles méritent une sauvegarde fraîche juste avant).

Ce module ne valide rien et ne planifie rien : la validation, l'ordonnanceur et les contrôles « juste avant » sont la phase B.
Publié dans STATE slow.maint, servi par GET /api/maint.
"""
import json
import math
import re
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

from .config import NIGHT_SNAPSHOT_AT, VM_URL, describe
from .state import STATE
from .util import TZ, Cron

# ------------------------------------------------------------------------------------------------------- réglages
WEEKS = 4                 # profondeur d'historique lue
CELL = 1800               # pas du plan de charge : 30 min
HORIZON_DAYS = 7          # on propose dans les 7 jours qui viennent
LEAD_S = 2 * 3600         # jamais avant 2 h : le temps de lire la proposition et de la valider
MARGIN_S = 15 * 60        # distance minimale à une tâche planifiée, avant comme après
N_SLOTS = 3
N_ALT = 3                 # créneaux de rechange, proposés quand on demande « un autre créneau » (Telegram)
MIN_SCORE = 50            # en dessous, le créneau n'est pas proposé (occupé une fois sur deux)
CALM_SCORE = 80           # à partir de là, le créneau est « calme » : on ne départage plus sur la note
MIN_WEEKS = 3             # moins de 3 semaines observées → confiance « faible »
AWAKE = (8, 23)           # plage des actions manuelles (heure de début ≥ 8, fin ≤ 23)
NIGHT = (0, 6)            # plage préférée des actions automatiques
W_DOW, W_HOUR = 0.6, 0.4
MAX_PER_DAY = 6           # une tâche planifiée plus fréquente n'est pas un obstacle
LOT_MAX_CMDS = 5          # un lot reste sous la limite de 6 commandes par heure de remedy.py (une de marge)
REFRESH_S = 1800
RETRY_S = 120             # si les tâches planifiées d'une machine manquent encore, nouveau calcul 2 min plus tard

# Signaux d'activité par machine : (clé, requête VictoriaMetrics, seuil, libellé). Moyennes sur 30 min.
SIGNALS = {
    "nas": [
        # Trafic entre les appareils de la maison et le NAS : au repos ~0,25 Mo/s (caméras, sondes), 2 Mo/s et plus pendant un film.
        # Le débit TOTAL du NAS n'est volontairement pas un signal : il compte aussi les échanges de fond avec Internet, jour et nuit.
        ("lan", 'avg_over_time(infradash_flow_bytes{src="lan",dst="nas"}[30m])', 0.8e6, "visionnage : appareils de la maison sur le NAS"),
        ("jellyfin", 'avg_over_time(infradash_container_cpu_percent{host="nas",container=~"(?i).*jellyfin.*"}[30m])', 60.0, "Jellyfin actif"),
        ("gpu", 'avg_over_time(infradash_gpu_util_percent{host="nas"}[30m])', 30.0, "GPU occupé"),
        ("iowait", 'avg_over_time(infradash_iowait_percent{host="nas"}[30m])', 10.0, "disques sollicités"),
        ("cpu", 'avg_over_time(infradash_cpu_percent{host="nas"}[30m])', 40.0, "CPU chargé"),
    ],
    "homelab": [
        # Le homelab porte le DNS (AdGuard) : beaucoup de requêtes = des gens devant un écran, donc une coupure qui se voit.
        ("dns", 'avg_over_time(infradash_flow_bytes{src="lan",dst="homelab",proto="dns"}[30m])', 1000.0, "maison active : requêtes DNS nombreuses"),
        ("cpu", 'avg_over_time(infradash_cpu_percent{host="homelab"}[30m])', 20.0, "CPU chargé"),
    ],
    "clawhost": [],   # aucune mesure d'activité historisée pour clawhost : seules les règles horaires s'appliquent
}

# Par type d'action : (minutes fixes, minutes par commande, ce qui est coupé). La durée est une ESTIMATION prudente de la fenêtre.
KINDS = {
    "nas-compose": (10, 5, "le ou les conteneurs concernés redémarrent (quelques minutes chacun)"),
    "nas-custom": (10, 6, "les images sont reconstruites puis les conteneurs redémarrent"),
    "apt-homelab": (15, 0, "tous les paquets en attente sont mis à jour ; si Docker ou Tailscale en font partie, DNS (AdGuard), supervision et accès distant coupés quelques minutes"),
    "restart": (5, 0, "le service est coupé le temps du redémarrage (moins d'une minute en général)"),
    "apt-docker": (20, 0, "Docker du homelab redémarre : AdGuard (DNS), supervision et ce dashboard coupés quelques minutes"),
    "kernel-homelab": (20, 0, "le homelab redémarre : DNS (AdGuard), supervision et ce dashboard coupés pendant le redémarrage"),
    "claw-openclaw": (15, 0, "le gateway OpenClaw redémarre"),
    "unraid-os": (60, 0, "le NAS redémarre : array, tous les conteneurs et les VM (Home Assistant) arrêtés"),
}
# Ce motif décide de ce qui n'est jamais validable à distance ni confié au pilote. Il est volontairement large : un faux positif
# ne coûte qu'une validation dans l'app, un oubli ferait redémarrer une base toute seule. La dernière branche attrape les noms
# du genre « immich-db », « nextcloud_db », « authentik-database » (mot « db » ou « database » isolé, pas « dbus » ni « adb »).
_DB_RX = re.compile(
    r"postgres|pgvect|pgsql|mysql|mariadb|percona|mongo|redis|valkey|keydb|dragonfly|mssql|sql-?server|timescale|influx|couchdb"
    r"|cockroach|clickhouse|cassandra|scylla|neo4j|arango|elasticsearch|opensearch|meilisearch|qdrant|etcd|victoria|prometheus"
    r"|(?<![a-z0-9])(?:db|database)(?![a-z])", re.I)
_RETIRED_RX = re.compile(r"/appdata/(nexus|n8n)\b", re.I)
_USER_SCRIPT_RX = re.compile(r"user\.scripts/scripts/([^/]+)/")
JOB_MIN = {"backup": 60, "stockage": 60, "media": 30, "maintenance": 20}   # durée supposée d'une tâche planifiée, par catégorie
JOB_MIN_DEFAULT = 20
PARITY_RX = re.compile(r"mdcmd check", re.I)
PARITY_DEFAULT_S = 16 * 3600

_LOT_TITLES = {"db": "mises à jour de bases de données", "build": "reconstructions d'images maison", "app": "mises à jour d'applications"}
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
_last = {"t": 0}
UNHEALTHY_MIN_S = 600     # un conteneur « unhealthy » depuis 10 min au moins : on propose de le redémarrer (phase D)
_unhealthy = {}           # (machine, conteneur) → première fois vu « unhealthy »


# ------------------------------------------------------------------------------------------------ plan de charge
def cell_of(ts):
    """Horodatage → (jour de la semaine 0 = lundi, demi-heure 0..47), en heure de Paris."""
    d = datetime.fromtimestamp(ts, TZ)
    return d.weekday(), d.hour * 2 + d.minute // 30


def profile(samples, signals):
    """Mesures → plan de charge. Fonction pure.

    samples = {clé: [(t_fin_de_demi_heure, valeur)]} ; signals = [(clé, requête, seuil, libellé)].
    Rend {"cells": {(jour, demi-heure): {"n": semaines observées, "busy": semaines occupées, "why": {libellé: nombre}}},
          "hours": {demi-heure: {"n", "busy"}}, "days": jours couverts}.
    """
    inst = {}   # une « instance » = une demi-heure précise du calendrier (ex. mardi 3 novembre 03:00)
    for key, _q, thr, label in signals:
        for t, v in samples.get(key) or []:
            start = int(t) - CELL   # la moyenne lue à t couvre la demi-heure qui se termine à t
            e = inst.setdefault(start, set())
            if v >= thr:
                e.add(label)
    cells, hours = {}, {}
    for start, labels in inst.items():
        dow, slot = cell_of(start)
        c = cells.setdefault((dow, slot), {"n": 0, "busy": 0, "why": {}})
        h = hours.setdefault(slot, {"n": 0, "busy": 0})
        c["n"] += 1
        h["n"] += 1
        if labels:
            c["busy"] += 1
            h["busy"] += 1
            for lab in labels:
                c["why"][lab] = c["why"].get(lab, 0) + 1
    return {"cells": cells, "hours": hours, "days": round(len(inst) * CELL / 86400)}   # durée réellement mesurée, pas le nombre de dates


def occupancy(prof, dow, slot):
    """Occupation estimée d'une demi-heure, entre 0 et 1 ; None si elle n'a jamais été observée."""
    c = prof["cells"].get((dow, slot))
    h = prof["hours"].get(slot)
    if not c or not c["n"]:
        return (h["busy"] / h["n"]) if h and h["n"] else None
    return W_DOW * c["busy"] / c["n"] + W_HOUR * h["busy"] / h["n"]


def grid(prof):
    """Plan de charge réduit pour l'affichage : 7 jours × 24 heures, occupation 0..1 (pire des deux demi-heures), None si inconnue."""
    out = []
    for dow in range(7):
        row = []
        for hr in range(24):
            v = [x for x in (occupancy(prof, dow, hr * 2), occupancy(prof, dow, hr * 2 + 1)) if x is not None]
            row.append(round(max(v), 2) if v else None)
        out.append(row)
    return out


# ---------------------------------------------------------------------------------------------- tâches planifiées
def job_title(command):
    title, _desc, cat = describe(command)
    m = _USER_SCRIPT_RX.search(command or "")
    if m and cat == "autre":
        title = "Script utilisateur " + m.group(1)
    return title, cat


def job_windows(crons, t0, t1, timers=None, parity_s=None, extra=None):
    """Tâches planifiées à éviter dans [t0, t1] → [(début, fin, titre)] triées. Fonction pure.

    Ignorées : la supervision et tout ce qui tourne plus de MAX_PER_DAY fois par jour. Un contrôle de parité dure `parity_s`.
    """
    out = list(extra or [])
    a, b = datetime.fromtimestamp(t0 - 86400, TZ), datetime.fromtimestamp(t1, TZ)   # −24 h : une tâche longue peut déborder
    for c in crons or []:
        cmd = c.get("command", "")
        title, cat = job_title(cmd)
        if cat == "supervision":
            continue
        try:
            cr = Cron(c["schedule"])
            if cr.per_day() > MAX_PER_DAY:
                continue
            runs = cr.runs_between(a, b)
        except (ValueError, KeyError):
            continue   # @reboot, ligne illisible
        dur = (parity_s or PARITY_DEFAULT_S) if PARITY_RX.search(cmd) else JOB_MIN.get(cat, JOB_MIN_DEFAULT) * 60
        out.extend((r.timestamp(), r.timestamp() + dur, title) for r in runs)
    for tm in timers or []:   # systemd ne donne que la prochaine échéance
        nxt = tm.get("next")
        if not nxt or not (t0 <= nxt <= t1):
            continue
        title, cat = job_title(tm.get("activates") or tm.get("unit") or "")
        if cat in JOB_MIN:
            out.append((nxt, nxt + JOB_MIN[cat] * 60, title))
    return sorted(x for x in out if x[1] > t0 and x[0] < t1)


def parity_duration(parity_log):
    """Durée médiane des derniers contrôles de parité réussis (secondes), None si aucun."""
    d = sorted(int(p["duration"]) for p in parity_log or [] if p.get("duration") and not p.get("exit"))
    return d[len(d) // 2] if d else None


def own_jobs(t0, t1):
    """Le rapport du matin d'InfraDash lui-même (il utilise le GPU du NAS) : 15 min réservées chaque jour."""
    try:
        hh, mm = (int(x) for x in NIGHT_SNAPSHOT_AT.split(":"))
    except ValueError:
        return []
    out, day = [], datetime.fromtimestamp(t0, TZ).replace(hour=hh, minute=mm, second=0, microsecond=0) - timedelta(days=1)
    while day.timestamp() < t1:
        out.append((day.timestamp(), day.timestamp() + 900, "Rapport du matin InfraDash"))
        day += timedelta(days=1)
    return out


# ------------------------------------------------------------------------------------------------------ créneaux
def _hm(ts):
    return datetime.fromtimestamp(ts, TZ).strftime("%H:%M")


def _dur_txt(s):
    m = int(round(s / 60))
    return f"{m} min" if m < 60 else (f"{m // 60} h" if m % 60 == 0 else f"{m // 60} h {m % 60:02d}")


def slot_label(start, end):
    d = datetime.fromtimestamp(start, TZ)
    return f"{JOURS[d.weekday()]} {d.day:02d}/{d.month:02d} de {_hm(start)} à {_hm(end)}"


def _reasons(prof, start, end, jobs, weeks_seen):
    """Les faits qui justifient un créneau, en phrases courtes. Tous les nombres viennent du plan de charge ou du calendrier."""
    out = []
    dow, slot = cell_of(start)
    n_cells = max(1, math.ceil((end - start) / CELL))
    cs = [prof["cells"].get(cell_of(start + i * CELL)) for i in range(n_cells)]
    cs = [c for c in cs if c and c["n"]]
    if cs:
        worst = max(cs, key=lambda c: c["busy"] / c["n"])
        if not worst["busy"]:
            out.append(f"Calme les {worst['n']} derniers {JOURS[dow]}s observés sur ce créneau.")
        else:
            why = max(worst["why"], key=worst["why"].get)
            out.append(f"Occupé {worst['busy']} {JOURS[dow]} sur {worst['n']} sur ce créneau ({why}).")
        h = prof["hours"].get(slot)
        if h and h["n"]:
            out.append(f"Tous jours confondus, cette demi-heure est occupée {round(100 * h['busy'] / h['n'])} % du temps sur {prof['days']} jours.")
    else:
        out.append("Pas d'historique d'activité pour cette machine : créneau choisi sur les seules tâches planifiées.")
    before = [j for j in jobs if j[1] <= start]
    after = [j for j in jobs if j[0] >= end]
    if after:
        j = min(after, key=lambda j: j[0])
        if j[0] - end <= 6 * 3600:
            out.append(f"Tâche planifiée suivante : {j[2]} à {_hm(j[0])}, {_dur_txt(j[0] - end)} après la fin.")
    if before:
        j = max(before, key=lambda j: j[1])
        if start - j[1] <= 3 * 3600:
            out.append(f"Tâche planifiée précédente : {j[2]} à {_hm(j[0])}, fin estimée {_dur_txt(start - j[1])} avant le début.")
    if weeks_seen < MIN_WEEKS:
        out.append(f"Confiance faible : {weeks_seen} semaine(s) d'historique seulement.")
    return out


def candidates(now, prof, jobs, duration_s, manual=False, taken=None):
    """Tous les créneaux possibles des HORIZON_DAYS prochains jours, du meilleur au moins bon. Fonction pure.

    Rend [{"start", "end", "score", "night"}] ; un créneau qui chevauche une tâche planifiée (marge comprise) ou un créneau déjà
    attribué (`taken`) est écarté, de même qu'un créneau sous MIN_SCORE.
    """
    blocks = list(jobs) + list(taken or [])
    first = (int(now + LEAD_S) // CELL + 1) * CELL
    out = []
    for start in range(first, int(now + HORIZON_DAYS * 86400), CELL):
        end = start + duration_s
        ds, de = datetime.fromtimestamp(start, TZ), datetime.fromtimestamp(end, TZ)
        if manual and not (ds.hour >= AWAKE[0] and (de.hour < AWAKE[1] or (de.hour == AWAKE[1] and de.minute == 0)) and de.date() == ds.date()):
            continue
        if any(b[0] - MARGIN_S < end and b[1] + MARGIN_S > start for b in blocks):
            continue
        occ = [occupancy(prof, *cell_of(start + i * CELL)) for i in range(math.ceil(duration_s / CELL) + 1)]   # + 1 demi-heure de garde
        occ = [o for o in occ if o is not None]
        score = round(100 * (1 - max(occ))) if occ else 60   # sans historique : note neutre, juste au-dessus du seuil
        if score < MIN_SCORE:
            continue
        out.append({"start": start, "end": end, "score": score, "night": NIGHT[0] <= ds.hour < NIGHT[1]})
    def rank(c):
        calm = c["score"] >= CALM_SCORE
        band = 0 if (manual or c["night"]) else 1   # action automatique : la nuit d'abord
        return (0, band, c["start"]) if calm else (1, -c["score"], band, c["start"])
    return sorted(out, key=rank)


def pick(cands, n=N_SLOTS):
    """Les n meilleurs créneaux, sur des jours différents (le choix doit être un vrai choix)."""
    out, days = [], set()
    for c in cands:
        d = datetime.fromtimestamp(c["start"], TZ).date()
        if d in days:
            continue
        out.append(c)
        days.add(d)
        if len(out) == n:
            break
    return out


# -------------------------------------------------------------------------------------------------------- actions
def _n_cmd(a):
    return max(1, len([c for c in a.get("commands") or [] if not str(c).startswith("ssh ")]))


def _n_live_cmd(a):
    """Commandes réellement à lancer : hors connexion SSH et hors projet retiré."""
    return len([c for c in a.get("commands") or [] if not str(c).startswith("ssh ") and not _RETIRED_RX.search(str(c))])


def duration_min(a):
    fixed, per, _ = KINDS[a["kind"]]
    return fixed + per * _n_cmd(a)


def build_items(actions, executable=None, raisons=None):
    """Plan de correction → éléments à planifier (actions seules et lots). Fonction pure.

    `executable` = {id d'action: True si remedy.py sait exécuter TOUTES ses commandes}. Sans commande (constat d'exposition,
    « attendre une image », « surveiller »), pas de créneau : il n'y a rien à lancer. Exception : la mise à jour d'Unraid OS.
    `raisons` = {id d'action: pourquoi InfraDash ne peut pas la lancer} : affichée dans « À faire », jamais utilisée pour décider.
    """
    executable = executable or {}
    solo, lots = [], {}
    for a in sorted(actions or [], key=lambda a: a.get("rank") or 999):
        kind = a.get("kind")
        if kind not in KINDS or (not a.get("commands") and kind != "unraid-os"):
            continue
        auto = bool(executable.get(a["id"]))
        text = " ".join([a.get("title") or "", a.get("image") or ""] + [str(c) for c in a.get("commands") or []])
        it = {"id": a["id"], "title": a.get("title") or a["id"], "host": a["host"], "priority": a.get("priority") or "basse",
              "kind": kind, "duration_min": duration_min(a), "impact": KINDS[kind][2], "auto": auto, "actions": [a["id"]],
              "titles": [a.get("title") or a["id"]], "exposure": a.get("exposure"), "notes": []}
        if not auto:
            it["blocked"] = (raisons or {}).get(a["id"]) or ""
        # Validable à distance (Telegram, sans phrase secrète) : les plus urgentes, et les simples téléchargements d'images
        # hors base de données. Jamais une reconstruction d'image maison de priorité moyenne ou basse (dépendances non épinglées),
        # jamais une base de données, jamais une action manuelle : celles-là se confirment dans l'app.
        # Phase D : un redémarrage de conteneur hors base de données est validable à distance ; apt ne l'est jamais.
        if kind == "restart":
            it["remote_ok"] = auto and not _DB_RX.search(text)
        elif kind in ("apt-homelab", "apt-docker"):
            it["remote_ok"] = False
        else:
            it["remote_ok"] = auto and (it["priority"] == "haute" or (kind == "nas-compose" and not _DB_RX.search(text)))
        if _RETIRED_RX.search(text):
            it["notes"].append("Contient un projet retiré (NEXUS ou n8n) : à exclure avant toute exécution.")
        if it["priority"] == "basse" and auto and kind in ("nas-compose", "nas-custom"):
            what = "db" if _DB_RX.search(text) else "build" if kind == "nas-custom" else "app"
            n_cmd, n = _n_live_cmd(a), 1
            while (a["host"], what, n) in lots and lots[(a["host"], what, n)]["n_cmd"] + n_cmd > LOT_MAX_CMDS:
                n += 1   # lot plein : on ouvre le suivant
            key = (a["host"], what, n)
            lot = lots.get(key)
            if lot is None:
                lot = lots[key] = dict(it, id=f"lot:{key[0]}:{key[1]}:{n}", kind="lot", actions=[], titles=[], duration_min=0, notes=[], n_cmd=0,
                                       impact="les conteneurs concernés redémarrent l'un après l'autre")
            lot["n_cmd"] += n_cmd
            lot["actions"].append(a["id"])
            lot["titles"].append(it["title"])
            lot["duration_min"] += it["duration_min"] - (KINDS[kind][0] if lot["actions"][1:] else 0)   # la part fixe n'est comptée qu'une fois
            lot["notes"] = sorted(set(lot["notes"] + it["notes"]))
            continue
        solo.append(it)
    for (host, what, num), lot in lots.items():
        n = len(lot["actions"])
        lot.pop("n_cmd", None)
        many = (host, what, 2) in lots
        if n == 1:
            lot["id"], lot["kind"] = lot["actions"][0], "nas-custom" if what == "build" else "nas-compose"
            lot["impact"] = KINDS[lot["kind"]][2]
            lot["title"] = lot["titles"][0]
        else:
            lot["title"] = f"Lot de {n} " + _LOT_TITLES[what] + f" ({host}" + (f", lot {num}" if many else "") + ")"
        solo.append(lot)
    order = {"haute": 0, "moyenne": 1, "basse": 2}
    return sorted(solo, key=lambda i: order.get(i["priority"], 3))


def restart_actions(containers, seen, now):
    """Conteneurs « unhealthy » depuis UNHEALTHY_MIN_S → actions « docker restart » (phase D). Fonction pure, hormis `seen`
    ({(machine, nom): première fois vu}), tenu à jour ici : un conteneur redevenu sain en sort.

    containers = {machine: [{name, state, health, image}]}. Le nom vient de la supervision, jamais d'un texte libre ; la
    commande est revalidée par la grammaire de remedy.py avant toute exécution. Un redémarrage ne répare pas une erreur de
    configuration : c'est une proposition, à valider comme les autres."""
    from .config import is_retired
    out, cur = [], set()
    for host in ("nas", "homelab"):
        for c in containers.get(host) or []:
            name = c.get("name") or ""
            if c.get("state") != "running" or c.get("health") != "unhealthy" or is_retired(name) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,62}", name):
                continue
            cur.add((host, name))
            if now - seen.setdefault((host, name), now) < UNHEALTHY_MIN_S:
                continue
            out.append({"id": f"restart:{host}:{name}", "kind": "restart", "host": host, "priority": "moyenne", "rank": 0, "exposure": None,
                        "title": f"Redémarrer le conteneur {name} (unhealthy)", "image": c.get("image") or "",
                        "commands": [("sudo " if host == "homelab" else "") + f"docker restart {name}"]})
    for k in [k for k in seen if k not in cur]:
        del seen[k]
    return out


def plan(now, items, profiles, jobs_by_host, unknown=(), reserved=None):
    """Attribue ses créneaux à chaque élément, dans l'ordre des priorités. Fonction pure.

    Deux éléments de la même machine ne reçoivent pas le même premier choix : le premier choix d'un élément devient une
    fenêtre occupée pour les suivants. `unknown` = machines dont les tâches planifiées n'ont pas pu être lues : on ne propose
    rien pour elles plutôt que de proposer à l'aveugle (un créneau pourrait tomber en pleine sauvegarde).
    `reserved` = {machine: [(début, fin, titre)]} : créneaux déjà validés dans l'agenda, sur lesquels on ne propose rien.
    """
    taken, out = {h: list(w) for h, w in (reserved or {}).items()}, []
    for it in items:
        host = it["host"]
        if host in unknown:
            out.append(dict(it, slots=[], alt=[], confidence="faible",
                            notes=it["notes"] + ["Tâches planifiées de cette machine pas encore lues : aucun créneau proposé pour l'instant."]))
            continue
        prof = profiles.get(host) or {"cells": {}, "hours": {}, "days": 0}
        jobs = jobs_by_host.get(host) or []
        weeks = max([c["n"] for c in prof["cells"].values()] or [0])
        dur = it["duration_min"] * 60
        cands = candidates(now, prof, jobs, dur, manual=not it["auto"], taken=taken.get(host))
        slots = []
        picks = pick(cands, N_SLOTS + N_ALT)
        for c in picks[:N_SLOTS]:
            slots.append({"start": c["start"], "end": c["end"], "score": c["score"], "label": slot_label(c["start"], c["end"]),
                          "reasons": _reasons(prof, c["start"], c["end"], jobs, weeks)})
        alt = [{"start": c["start"], "end": c["end"], "score": c["score"], "label": slot_label(c["start"], c["end"])} for c in picks[N_SLOTS:]]
        if slots:
            taken.setdefault(host, []).append((slots[0]["start"], slots[0]["end"], it["title"]))
        res = dict(it, slots=slots, alt=alt, confidence="faible" if weeks < MIN_WEEKS else "normale")
        if not slots:
            res["notes"] = it["notes"] + [f"Aucun créneau calme de {_dur_txt(dur)} trouvé dans les {HORIZON_DAYS} prochains jours."]
        out.append(res)
    return out


# ------------------------------------------------------------------------------------------------- collecte, boucle
def _query(q, t0, t1):
    url = f"{VM_URL}/api/v1/query_range?" + urllib.parse.urlencode({"query": q, "start": t0, "end": t1, "step": f"{CELL}s"})
    with urllib.request.urlopen(url, timeout=20) as r:
        res = json.loads(r.read()).get("data", {}).get("result", [])
    by_t = {}
    for s in res:   # plusieurs séries (ex. deux conteneurs Jellyfin) : on garde la plus haute à chaque instant
        for t, v in s.get("values") or []:
            by_t[float(t)] = max(by_t.get(float(t), 0.0), float(v))
    return sorted(by_t.items())


def load_profiles(now):
    """Lit 4 semaines de mesures par machine → ({machine: plan de charge}, [erreurs])."""
    t1 = int(now) // CELL * CELL   # aligné sur la demi-heure : chaque point lu couvre exactement une case
    t0 = t1 - WEEKS * 7 * 86400
    out, errors = {}, []
    for host, signals in SIGNALS.items():
        samples = {}
        for key, q, _thr, _lab in signals:
            try:
                samples[key] = _query(q, t0, t1)
            except (OSError, ValueError) as e:
                errors.append(f"{host}/{key} : {type(e).__name__}")
        out[host] = profile(samples, signals)
    return out, errors


def _executable():
    """({id d'action: True si toutes ses commandes passent la grammaire de remedy.py et que la machine est exécutable},
    {id d'action: première raison de refus})."""
    from . import remedy   # import tardif : remedy lit sa configuration au premier appel
    try:
        cat = remedy.catalog()
    except Exception:
        return {}, {}
    acts, caps = cat.get("actions") or {}, cat.get("caps") or {}
    if not caps.get("enabled"):
        return {}, {aid: "exécution depuis InfraDash " + (caps.get("reason") or "désactivée") for aid in acts}
    return ({aid: bool(cmds) and all(c.get("executable") for c in cmds) for aid, cmds in acts.items()},
            {aid: next((c["reason"].split(" : à copier")[0] for c in cmds if not c.get("executable") and c.get("reason")), "") for aid, cmds in acts.items()})


def compute(now=None):
    """Calcule les propositions à partir de l'état courant. Aucune écriture, aucune commande sur les machines."""
    now = now or time.time()
    t1 = now + (HORIZON_DAYS + 1) * 86400
    vul = STATE.get("slow", "vulns") or {}
    sched = STATE.get("slow", "nas_sched") or {}
    hl = STATE.get("slow", "homelab") or {}
    own = own_jobs(now, t1)
    jobs = {"nas": job_windows(sched.get("crons"), now, t1, parity_s=parity_duration(sched.get("parity_log")), extra=own),
            "homelab": job_windows(hl.get("crons"), now, t1, timers=hl.get("timers"), extra=own),
            "clawhost": []}
    profiles, errors = load_profiles(now)
    unknown = [h for h, src in (("nas", sched), ("homelab", hl)) if not src.get("crons")]   # machine injoignable ou collecte pas encore passée
    from . import agenda   # import tardif : agenda importe remedy, qui lit sa configuration
    reserved = {h: agenda.windows(h) for h in SIGNALS}
    ops = restart_actions({h: STATE.get("live", f"{h}_containers") for h in ("nas", "homelab")}, _unhealthy, now)
    STATE.set("derived", "ops_actions", ops)   # lu par remedy.all_actions : même chemin de validation que le plan de correction
    items = plan(now, build_items(ops + list(vul.get("actions") or []), *_executable()), profiles, jobs, unknown, reserved)
    return {"t": now, "unknown_hosts": unknown, "items": items, "errors": errors, "weeks": WEEKS, "horizon_days": HORIZON_DAYS,
            "vulns_t": vul.get("generated_at"),
            "profiles": {h: {"days": p["days"], "grid": grid(p), "signals": [s[3] for s in SIGNALS[h]]} for h, p in profiles.items()},
            "jobs": {h: [{"start": j[0], "end": j[1], "title": j[2]} for j in js if j[0] < now + 2 * 86400][:40] for h, js in jobs.items()}}


def refresh_soon():
    """Demande un recalcul au prochain passage de la boucle (un créneau vient d'être validé, annulé ou refusé)."""
    _last["t"] = 0


def run():
    """Boucle : recalcul toutes les 30 min, dès que le plan de correction existe."""
    now = time.time()
    # Les redémarrages proposés suivent l'état des conteneurs à chaque passage (2 min) : dès que la liste change, on recalcule.
    ops = restart_actions({h: STATE.get("live", f"{h}_containers") for h in ("nas", "homelab")}, _unhealthy, now)
    if {a["id"] for a in ops} != {a["id"] for a in STATE.get("derived", "ops_actions") or []}:
        _last["t"] = 0
    if now - _last["t"] < REFRESH_S and STATE.get("slow", "maint"):
        return
    if not (STATE.get("slow", "vulns") or {}).get("actions"):
        return   # le plan de correction n'est pas encore calculé : on repassera
    res = compute(now)
    STATE.set("slow", "maint", res)
    _last["t"] = now if not res["unknown_hosts"] else now - REFRESH_S + RETRY_S   # entrées incomplètes : on repasse vite
