"""VictoriaMetrics : envoi des métriques du NAS/clawhost (écriture additive) et lecture de l'historique."""
import json
import math
import re
import time
import urllib.parse
import urllib.request

from .config import VM_URL
from .state import STATE

_LBL = re.compile(r"[^a-zA-Z0-9_.:/ -]")


def _l(v):
    return _LBL.sub("_", str(v))[:80]


def _line(metric, value, labels):
    """Ligne `infradash_<métrique>{étiquettes} <valeur>` (sans accolades sans étiquette) ; None si la valeur n'est pas un nombre."""
    if value is None:
        return None
    try:
        v = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not labels:
        return f"infradash_{metric} {v}"
    lb = ",".join(f'{k}="{_l(x)}"' for k, x in labels.items())
    return f"infradash_{metric}{{{lb}}} {v}"


def _num(x):
    """Nombre fini, ou None (les booléens n'en sont pas, ni un entier trop grand pour un flottant)."""
    try:
        if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x):
            return None
    except OverflowError:
        return None
    return x


_ILOT = re.compile(r"^lan[1-6]$")   # identifiant d'îlot de la carte (rien n'est enregistré par îlot)


def _cle(x):
    """Valeur utilisable dans une clé de regroupement : une liste ou un dictionnaire (carte abîmée) devient un texte."""
    return x if x is None or isinstance(x, (str, int, float)) else str(x)


def flowmap_series(fm):
    """Séries de la carte des flux [(métrique, valeur, étiquettes)] ; fonction pure, [] si la carte est absente ou vide.
    Une valeur absente (serveur injoignable, port sans mesure) n'est pas écrite : jamais de zéro à sa place.
    Rien n'est enregistré par îlot : les pistes et les pairs d'îlot sont additionnés sous le nom « lan » du lot 1 ;
    seul l'identifiant d'un appareil (jamais sa pièce) l'enregistre. `fm_cable_bytes{cable, dir}` : débit des câbles
    mesurés par le switch (lot B), en octets/s par sens (`ab`, `ba`), câbles des pièces sous « switch-lan » (somme de leurs
    mesures connues)."""
    if not isinstance(fm, dict) or not fm:
        return []
    out = []
    d = lambda x: x if isinstance(x, dict) else {}   # noqa: E731
    l = lambda x: x if isinstance(x, list) else []   # noqa: E731
    total = _num(d(fm.get("total")).get("rate"))
    if total is not None:
        out.append(("fm_total_bytes", total, {}))
    for port, p in d(fm.get("ports")).items():
        load = _num(d(p).get("load"))
        if load is not None:
            out.append(("fm_port_load", load, {"port": port}))
    ilots = {}   # (piste « <machine>-lan », protocole, sens) -> [somme, estimé]
    for t in l(fm.get("tracks")):
        t = d(t)
        vers_ilot = isinstance(t.get("b"), str) and _ILOT.match(t["b"]) and isinstance(t.get("a"), str)
        for s in l(t.get("strands")):
            s = d(s)
            for dr in ("ab", "ba"):
                v = _num(s.get(dr))
                if not v:
                    continue
                if vers_ilot:
                    acc = ilots.setdefault((f"{t['a']}-lan", _cle(s.get("proto")), dr), [0, False])
                    acc[0] += v
                    acc[1] = acc[1] or bool(s.get("est"))
                else:
                    out.append(("fm_strand_bytes", v, {"track": t.get("id"), "proto": s.get("proto"), "dir": dr,
                                                         "est": "1" if s.get("est") else "0"}))
    for (piste, proto, dr), (v, est) in ilots.items():
        out.append(("fm_strand_bytes", v, {"track": piste, "proto": proto, "dir": dr, "est": "1" if est else "0"}))
    # débit mesuré par le switch de chaque câble (lot B, § 6), par sens ; câbles des pièces additionnés sous « switch-lan » :
    # somme des mesures connues dans ce sens, une pièce sans mesure (port éteint, débit pas encore relevé) n'efface pas les
    # autres ; un relevé périmé n'a aucune valeur, donc rien n'est écrit ; jamais une valeur None
    cables = {}   # (câble, sens) -> somme des mesures connues
    for t in l(fm.get("tracks")):
        t = d(t)
        m = d(t.get("meas"))
        if m.get("src") != "switch":
            continue
        vers_ilot = isinstance(t.get("b"), str) and _ILOT.match(t["b"]) and isinstance(t.get("a"), str)
        if not vers_ilot and not isinstance(t.get("id"), str):
            continue
        cable = f"{t['a']}-lan" if vers_ilot else t["id"]
        for dr in ("ab", "ba"):
            v = _num(m.get(dr))
            if v is not None:
                cables[(cable, dr)] = cables.get((cable, dr), 0) + v
    for (cable, dr), v in cables.items():
        out.append(("fm_cable_bytes", v, {"cable": cable, "dir": dr}))
    for a in l(fm.get("apps")):
        a = d(a)
        if a.get("state") != "on":   # ni « au repos » ni « non mesurée » : pas de série
            continue
        for dr in ("rx", "tx"):
            v = _num(a.get(dr))
            if v is not None:
                out.append(("fm_app_bytes", v, {"host": a.get("host"), "app": a.get("name"), "dir": dr}))
        pairs = {}   # pairs d'îlot additionnés sous « lan » : protocole -> somme
        for p in l(a.get("peers")):
            p = d(p)
            v = _num(p.get("rate"))
            if v is None:
                continue
            if isinstance(p.get("node"), str) and _ILOT.match(p["node"]):
                pr = _cle(p.get("proto"))
                pairs[pr] = pairs.get(pr, 0) + v
            else:
                out.append(("fm_app_peer_bytes", v, {"host": a.get("host"), "app": a.get("name"), "peer": p.get("node"), "proto": p.get("proto")}))
        for proto, v in pairs.items():
            out.append(("fm_app_peer_bytes", v, {"host": a.get("host"), "app": a.get("name"), "peer": "lan", "proto": proto}))
    for host, v in d(fm.get("unattributed")).items():
        v = _num(v)
        if v is not None:
            out.append(("fm_unattributed_bytes", v, {"host": host}))
    for dv in l(fm.get("devices")):
        if not isinstance(dv, dict) or not isinstance(dv.get("id"), str) or not dv["id"]:
            continue
        out.append(("fm_dev_present", 1 if dv.get("present") else 0, {"dev": dv["id"]}))
        liens = {}   # (serveur, protocole, sens) -> [somme, estimé]
        for lk in l(dv.get("links")):
            lk = d(lk)
            for dr in ("ab", "ba"):
                v = _num(lk.get(dr))
                if v:
                    acc = liens.setdefault((_cle(lk.get("host")), _cle(lk.get("proto")), dr), [0, False])
                    acc[0] += v
                    acc[1] = acc[1] or bool(lk.get("est"))
        for (host, proto, dr), (v, est) in liens.items():
            out.append(("fm_dev_bytes", v, {"dev": dv["id"], "host": host, "proto": proto, "dir": dr, "est": "1" if est else "0"}))
    return out


def push():
    lines = []

    def g(metric, value, **labels):
        line = _line(metric, value, labels)
        if line is not None:
            lines.append(line)

    for host in ("nas", "homelab"):
        m = STATE.get("live", host) or {}
        if not m or m.get("down"):
            g("host_up", 0, host=host)
            continue
        g("host_up", 1, host=host)
        g("cpu_percent", m.get("cpu"), host=host)
        g("iowait_percent", m.get("iowait"), host=host)
        g("mem_percent", m.get("mem"), host=host)
        g("load1", (m.get("load") or [None])[0], host=host)
        g("net_rx_bytes", m.get("rx"), host=host)
        g("net_tx_bytes", m.get("tx"), host=host)
        g("disk_read_bytes", m.get("dread"), host=host)
        g("disk_write_bytes", m.get("dwrite"), host=host)
    nas = STATE.get("live", "nas") or {}
    arr = nas.get("array") or {}
    try:
        if int(arr.get("mdResyncPos", 0)):
            g("parity_progress_percent", 100 * int(arr["mdResyncPos"]) / int(arr.get("mdResyncSize") or arr.get("mdResync")), host="nas")
        else:
            g("parity_progress_percent", 0, host="nas")
    except (ValueError, ZeroDivisionError):
        pass
    slow = STATE.get("slow", "nas") or {}
    for name, d in (slow.get("disks") or {}).items():
        if str(d.get("temp", "")).isdigit():
            g("disk_temp_celsius", d["temp"], host="nas", disk=name)
        if d.get("fsSize") and d.get("fsFree"):
            try:
                g("disk_used_percent", 100 * (1 - int(d["fsFree"]) / int(d["fsSize"])), host="nas", disk=name)
            except (ValueError, ZeroDivisionError):
                pass
    gpu = slow.get("gpu") or {}
    g("gpu_temp_celsius", gpu.get("temp"), host="nas")
    g("gpu_util_percent", gpu.get("util"), host="nas")
    g("gpu_power_watts", gpu.get("power"), host="nas")
    ups = slow.get("ups") or {}
    for k, n in (("BCHARGE", "ups_charge_percent"), ("LOADPCT", "ups_load_percent"), ("TIMELEFT", "ups_runtime_minutes")):
        if ups.get(k):
            g(n, ups[k].split()[0], host="nas")
    for c in STATE.get("live", "nas_containers") or []:
        if c["state"] != "running":
            continue
        g("container_cpu_percent", c["cpu"], host="nas", container=c["name"])
        g("container_mem_bytes", c["mem"], host="nas", container=c["name"])
        g("container_net_bytes", c["rx"] + c["tx"], host="nas", container=c["name"])
    claw = STATE.get("live", "clawhost") or {}
    if claw:
        g("host_up", 1 if claw.get("up") else 0, host="clawhost")
        g("ping_ms", claw.get("ping"), host="clawhost")
        # mesures lues en SSH : mêmes séries que le NAS et le homelab, sinon ses courbes restent vides
        cm = claw.get("metrics") if claw.get("up") and isinstance(claw.get("metrics"), dict) else {}
        for serie, v in (("cpu_percent", cm.get("cpu")), ("iowait_percent", cm.get("iowait")), ("mem_percent", cm.get("mem")), ("load1", (cm.get("load") or [None])[0]),
                         ("net_rx_bytes", cm.get("rx")), ("net_tx_bytes", cm.get("tx"))):
            g(serie, v, host="clawhost")
        for p in claw.get("probes", []):
            g("probe_up", 1 if p["up"] else 0, host="clawhost", port=p["port"], probe=p["name"])
            g("probe_ms", p.get("ms"), host="clawhost", port=p["port"], probe=p["name"])
    for k, v in (STATE.get("live", "latency") or {}).items():
        g("ping_ms", v.get("ms"), host=k)
        g("ping_loss_percent", v.get("loss"), host=k)
    dns = STATE.get("live", "dns") or {}
    g("dns_ms", dns.get("ms") if dns.get("ok") else None, host="homelab")
    for e in (STATE.get("slow", "public") or {}).get("endpoints", []):
        g("public_up", 1 if e["ok"] else 0, domain=e["domain"])
        g("public_ms", e.get("ms"), domain=e["domain"])
    der = STATE.get("derived", "backups") or {}
    for c in der.get("chains", []):
        g("backup_age_hours", c.get("age_h"), chain=c["id"])
        g("backup_last_size_bytes", c.get("last_size"), chain=c["id"])
    for e in (STATE.get("derived", "topology") or {}).get("edges", []):
        g("flow_bytes", e["ab"] + e["ba"], src=e["from"], dst=e["to"], proto=e["proto"])
    fm = STATE.get("derived", "flowmap")
    try:   # une erreur dans les séries de la carte ne doit pas faire perdre les autres séries de l'envoi
        fm_lines = []
        if isinstance(fm, dict) and 0 <= time.time() - (_num(fm.get("t")) or 0) < 30:   # carte récente seulement
            for metric, value, labels in flowmap_series(fm):
                line = _line(metric, value, labels)
                if line is not None:
                    fm_lines.append(line)
        lines.extend(fm_lines)   # toutes les séries de la carte, ou aucune
    except Exception:   # noqa: BLE001
        pass
    if not lines:
        return
    req = urllib.request.Request(f"{VM_URL}/api/v1/import/prometheus", data=("\n".join(lines) + "\n").encode(), method="POST")
    with urllib.request.urlopen(req, timeout=5) as r:
        r.read()


# Requêtes d'historique autorisées (aucune requête libre depuis le navigateur)
HOMELAB_Q = {
    "cpu": '100 - avg(rate(node_cpu_seconds_total{mode="idle",job="node-exporter"}[2m]))*100',
    "mem": '100*(1 - node_memory_MemAvailable_bytes{job="node-exporter"}/node_memory_MemTotal_bytes{job="node-exporter"})',
    "rx": 'sum(rate(container_network_receive_bytes_total{id="/",interface="enp0s25"}[2m]))',
    "tx": 'sum(rate(container_network_transmit_bytes_total{id="/",interface="enp0s25"}[2m]))',
    "load": 'node_load1{job="node-exporter"}',
    "temp": 'max(node_hwmon_temp_celsius{chip=~".*coretemp.*"})',
}
QUERIES = {
    "speed_dl": "speedtest_download_bits_per_second/1e6",
    "speed_ul": "speedtest_upload_bits_per_second/1e6",
    "speed_ping": "speedtest_ping_latency_milliseconds",
    "dns": 'infradash_dns_ms',
    "ping": 'infradash_ping_ms',
    "disk_temp": 'infradash_disk_temp_celsius',
    "parity": 'infradash_parity_progress_percent',
    "backup_age": 'infradash_backup_age_hours',
    "nas_top_cpu": 'topk(8, avg_over_time(infradash_container_cpu_percent{host="nas"}[5m]))',
    "homelab_containers_cpu": 'sum by (name) (rate(container_cpu_usage_seconds_total{name!=""}[2m]))*100',
    "flows": 'infradash_flow_bytes',
}


def history(key, host, rng):
    rngs = {"1h": (3600, 15), "6h": (6 * 3600, 60), "24h": (86400, 300), "7d": (7 * 86400, 1800), "30d": (30 * 86400, 7200)}
    span, step = rngs.get(rng, rngs["24h"])
    if host == "homelab" and key in HOMELAB_Q:
        q = HOMELAB_Q[key]
    elif host in ("nas", "clawhost", "homelab") and key in ("cpu", "mem", "rx", "tx", "load", "iowait"):
        q = {"cpu": "cpu_percent", "mem": "mem_percent", "rx": "net_rx_bytes", "tx": "net_tx_bytes", "load": "load1",
             "iowait": "iowait_percent"}[key]
        q = f'avg_over_time(infradash_{q}{{host="{host}"}}[{max(step, 30)}s])'
    elif key in QUERIES:
        q = QUERIES[key]
    else:
        return {"error": "requête inconnue"}
    now = time.time()
    url = f"{VM_URL}/api/v1/query_range?" + urllib.parse.urlencode({"query": q, "start": now - span, "end": now, "step": f"{step}s"})
    with urllib.request.urlopen(url, timeout=10) as r:
        data = json.loads(r.read()).get("data", {}).get("result", [])
    return {"series": [{"labels": d["metric"], "values": [[float(t), float(v)] for t, v in d["values"]]} for d in data],
            "step": step, "range": rng}
