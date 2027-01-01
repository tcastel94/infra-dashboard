#!/usr/bin/env python3
"""InfraDash — dashboard temps réel du homelab, du NAS et de clawhost.

Lecture seule : aucune action n'est effectuée sur les machines surveillées.
"""
import hashlib
import ipaddress
import json
import mimetypes
import os
import signal
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from infradash import (actions, agenda, ai, alerts, architect, chat, claw, egress, flowmap, forecast, homelab, journal, lan, logs_ai, media, model, nas, netscan,  # noqa: E402
                       maint, network, night, pilot, ports, remedy, scores, switch, tempo, tgbot, todo, vm, vulns, watch, widget, wifi)
from infradash.config import ALLOWED_NETS, LISTEN_HOST, LISTEN_PORT, STATIC_DIR  # noqa: E402
from infradash.runner import loop  # noqa: E402
from infradash.state import STATE  # noqa: E402

NETS = [ipaddress.ip_network(n) for n in ALLOWED_NETS]
TRUSTED_HOSTNAMES = {"localhost", "homelab-netnode", "homelab-netnode.local"} | {
    h.strip().lower() for h in os.environ.get("INFRADASH_HOSTNAMES", "").split(",") if h.strip()}
STARTED = time.time()
VULNS_MIN_GAP = 1.0        # un client qui redemande /api/vulns moins d'1 s après la réponse précédente (boucle) est freiné
_VULNS_SENT = {}           # IP -> instant du dernier envoi de /api/vulns
_VULNS_JSON = [None, b""]  # (clé, réponse sérialisée) : ~135 Ko, sérialisés une fois par version de l'état


def _build_id():
    """Empreinte des fichiers de l'interface : un navigateur ouvert se recharge après un déploiement."""
    h = hashlib.sha1()
    for root, dirs, files in os.walk(STATIC_DIR):
        dirs[:] = sorted(d for d in dirs if d != "vendor")
        for f in sorted(files):
            if not f.startswith("_"):   # pages de test temporaires exclues
                st = os.stat(os.path.join(root, f))
                h.update(f"{root}/{f}:{st.st_size}:{int(st.st_mtime)}".encode())
    return h.hexdigest()[:12]


BUILD = _build_id()


def page_statique(p, reglages=""):
    """Adresse demandée -> (fichier sous static/, redirection ou None). reglages : ce qui suit le « ? », gardé par la redirection. Pur : le contrôle « rien hors de static/ » reste dans do_GET."""
    suite = f"?{reglages}" if reglages else ""
    if p in ("/", "/index.html", "/neuf"):   # l'accueil ; la barre finale est nécessaire aux liens relatifs de la page
        return "", "/neuf/" + suite
    if p == "/ancien":               # l'interface d'avant, gardée en secours
        return "", "/ancien/" + suite
    if p == "/ancien/":
        return "/index.html", None
    if p in ("/kiosk", "/kiosk/"):   # vue iPad de la cuisine
        return "/kiosk.html", None
    if p == "/neuf/":
        return "/neuf/index.html", None
    return p, None


def _vulns_body():
    v = STATE.get("slow", "vulns") or {}
    key = (id(v), v.get("generated_at"), v.get("inventory_at"))
    if _VULNS_JSON[0] != key:
        _VULNS_JSON[:] = [key, json.dumps(v, default=str, ensure_ascii=False).encode()]
    return _VULNS_JSON[1]


def derived_fast():
    STATE.set("derived", "topology", model.build_topology())
    STATE.set("derived", "flowmap", flowmap.build(flowmap.inputs()))   # après la topologie : une erreur ici ne la prive pas


def derived_slow():
    STATE.set("derived", "jobs", model.build_jobs())
    if STATE.get("slow", "nas_backups") is not None:   # pas de faux « sauvegarde absente » avant le premier inventaire
        STATE.set("derived", "backups", model.build_backups())
    STATE.set("derived", "insights", model.build_insights())
    tempo.publier()


def start_collectors():
    loop("homelab.fast", 2, homelab.fast)
    loop("homelab.containers", 5, homelab.containers)
    loop("homelab.slow", 60, homelab.slow)
    loop("homelab.dns", 30, homelab.dns_check)
    loop("homelab.apt", 6 * 3600, homelab.apt_check, initial_delay=90)
    loop("nas.slow", 60, nas.slow)
    loop("nas.fast", 3, nas.fast, initial_delay=1)
    loop("nas.conntrack", 10, nas.conntrack, initial_delay=4)
    loop("nas.sched", 300, nas.very_slow, initial_delay=2)
    loop("nas.backups", 1200, nas.backups, initial_delay=6)
    loop("nas.claw_etc", 3600, nas.clawhost_etc, initial_delay=12)
    loop("clawhost.probes", 10, claw.probes, initial_delay=1)
    loop("clawhost.inventory", 1800, claw.inventory, initial_delay=30)
    loop("net.tailscale", 5, network.tailscale)
    loop("net.lan", 60, network.neighbors)
    loop("net.latency", 10, network.latency, initial_delay=2)
    loop("net.public", 300, network.public_endpoints, initial_delay=25)
    loop("net.wan", 1800, network.wan_ip, initial_delay=8)
    loop("net.homepage", 300, network.homepage_links, initial_delay=10)
    loop("net.speedtest", 600, network.speedtest, initial_delay=3)
    loop("derived.fast", 3, derived_fast, initial_delay=5)
    loop("derived.slow", 30, derived_slow, initial_delay=15)
    loop("vulns", 600, vulns.run, initial_delay=40)
    loop("netscan", 60, netscan.run, initial_delay=15)
    loop("wifi", 60, wifi.run, initial_delay=10)   # routeur : point d'accès Wi-Fi des appareils (SSH lecture seule)
    loop("switch", 15, switch.run, initial_delay=11)   # switch D-Link : ports, débits et table MAC (SNMP v2c lecture seule)
    loop("tempo", 120, tempo.run, initial_delay=3)   # tempo-pi : arrêt prévu (jour rouge) ou panne ? (GET en lecture seule)
    loop("media", 300, media.run, initial_delay=22)   # dernier téléchargement (Sonarr / Radarr, lecture seule ; inactif sans arr.json)
    loop("actions", 30, actions.publish, initial_delay=8)
    loop("forecast", 600, forecast.run, initial_delay=50)
    loop("egress", 30, egress.run, initial_delay=20)
    loop("lan.discover", 300, lan.auto, initial_delay=25)
    loop("lan.publish", 15, lan.publish, initial_delay=12)
    loop("ports", 120, ports.run, initial_delay=18)
    loop("architect", 120, architect.refresh, initial_delay=60)
    loop("scores", 60, scores.run, initial_delay=60)
    loop("alerts", 30, alerts.run, initial_delay=70)
    loop("todo", 30, todo.run, initial_delay=80)          # file « À faire » de l'accueil (alertes + axes + plan + architecte)
    loop("watch", 60, watch.run, initial_delay=45)        # veille : SMART, températures, boucles, Home Assistant (voir infradash/watch.py)
    loop("night", 60, night.maybe_run, initial_delay=100)  # rapport du matin à 06:45 (voir infradash/night.py) ; sans IA en instance de test
    loop("agenda", 30, agenda.tick, initial_delay=150)     # créneaux validés : contrôles puis exécution à l'heure dite (voir infradash/agenda.py)
    loop("tgbot.poll", 1, tgbot.poll, initial_delay=160)   # bot Telegram : écoute des boutons et commandes (inactif sans telegram.json ou en instance de test)
    loop("tgbot.notify", 20, tgbot.notify, initial_delay=170)  # bot Telegram : propositions du soir et comptes rendus d'exécution
    loop("maint", 120, maint.run, initial_delay=130)       # créneaux de maintenance proposés (voir infradash/maint.py) : calcul seul, aucune exécution
    loop("pilot", 60, pilot.run, initial_delay=180)       # pilote : actions autonomes sous mandat signé (voir infradash/pilot.py) ; en instance de test, tout reste en mode ombre
    loop("journal", 60, journal.run, initial_delay=14)    # résumé du journal sur 24 h
    if not os.environ.get("INFRADASH_STAGING"):  # une instance de test n'écrit pas dans VictoriaMetrics et ne sollicite pas le GPU
        loop("vm.push", 15, vm.push, initial_delay=30)
        loop("ai", 60, ai.maybe_run, initial_delay=180)


LIVE_NEVER = ("nas_conntrack",)                       # données internes, inutiles au navigateur
LIVE_SLOWER = ("nas_containers", "homelab_containers")  # envoyées une fois sur trois (toutes les 6 s)


def payload(full, tick=0):
    snap = STATE.snapshot()
    out = {"t": time.time(), "live": snap.get("live", {}), "topology": snap.get("derived", {}).get("topology"),
           "flowmap": snap.get("derived", {}).get("flowmap"), "build": BUILD}
    for k in list(out["live"]):
        if k.startswith("_") or k in LIVE_NEVER or (k in LIVE_SLOWER and not full and tick % 3):
            del out["live"][k]
    if full:
        v = snap.get("slow", {}).get("vulns")
        if isinstance(v, dict):   # le détail complet passe par /api/vulns
            snap["slow"]["vulns"] = {k: x for k, x in v.items() if k not in ("inventory", "findings", "nofix_distro", "dismissed")}
            snap["slow"]["vulns"]["actions"] = [{k: x for k, x in a.items() if k not in ("findings", "component_ids")}
                                                for a in v.get("actions") or []]
            snap["slow"]["vulns"]["n_inventory"] = len(v.get("inventory") or [])
            snap["slow"]["vulns"]["n_findings"] = (v.get("stats") or {}).get("findings") or len(v.get("findings") or [])
        pt = snap.get("slow", {}).get("ports")
        if isinstance(pt, dict):   # la liste complète des ports passe par /api/ports
            snap["slow"]["ports"] = {"t": pt.get("t"), "hosts": {k: dict({a: b for a, b in v.items() if a not in ("ports", "free")}, n_ports=len(v.get("ports") or []))
                                                                for k, v in (pt.get("hosts") or {}).items()}}
        ns = snap.get("slow", {}).get("netscan")
        if isinstance(ns, dict):   # le navigateur n'a besoin que de la synthèse (constats bruts et appareils : lan_devices)
            snap["slow"]["netscan"] = {k: x for k, x in ns.items() if k not in ("findings", "devices", "top_bw", "top_risk")}
        out.update({"slow": snap.get("slow", {}), "derived": snap.get("derived", {}), "events": STATE.recent_events(),
                    "collectors": dict(STATE.collector_status), "uptime": time.time() - STARTED})
    return out


class Handler(BaseHTTPRequestHandler):
    server_version = "InfraDash/2.0"
    timeout = 60   # une connexion lente ne monopolise pas un fil indéfiniment (s'applique à chaque envoi, pas à la durée du flux)

    def log_message(self, fmt, *args):  # journal discret
        # args[0] n'est pas toujours du texte : sur une connexion muette, http.server passe l'exception TimeoutError
        if "/api/stream" not in (str(args[0]) if args else ""):
            sys.stderr.write("%s %s\n" % (self.address_string(), fmt % args))

    def _host_ok(self):
        """Anti « DNS rebinding » : l'en-tête Host doit être une IP ou un nom connu (sinon un site tiers pourrait lire l'API)."""
        h = self.headers.get("Host")
        if not h:
            return True
        name = (urlparse("//" + h).hostname or "").lower()
        try:
            ipaddress.ip_address(name)
            return True
        except ValueError:
            return name in TRUSTED_HOSTNAMES or (name.startswith("homelab-netnode.") and name.endswith(".ts.net"))

    def _allowed(self):
        try:
            ip = ipaddress.ip_address(self.client_address[0].replace("::ffff:", ""))
        except ValueError:
            return False
        return any(ip in n for n in NETS)

    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        data = body if isinstance(body, bytes) else body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if not self._allowed() or not self._host_ok():
            return self._send(403, '{"error":"forbidden"}')
        u = urlparse(self.path)
        p = u.path
        try:
            if p == "/api/state":
                return self._send(200, json.dumps(payload(True), default=str, ensure_ascii=False), extra={"Cache-Control": "no-store"})
            if p == "/api/stream":
                return self._stream()
            if p == "/api/history":
                q = parse_qs(u.query)
                res = vm.history(q.get("key", [""])[0], q.get("host", [""])[0], q.get("range", ["24h"])[0])
                return self._send(200, json.dumps(res), extra={"Cache-Control": "no-store"})
            if p == "/api/vulns":
                ip = self.client_address[0]
                if time.time() - _VULNS_SENT.get(ip, 0) < VULNS_MIN_GAP:
                    time.sleep(2)   # frein : un onglet qui boucle (ancien code en mémoire) passe à ~0,5 requête/s
                self._send(200, _vulns_body(), extra={"Cache-Control": "no-store"})
                _VULNS_SENT[ip] = time.time()
                return
            if p == "/api/egress":
                return self._send(200, json.dumps(STATE.get("slow", "egress") or {}, default=str, ensure_ascii=False),
                                  extra={"Cache-Control": "no-store"})
            if p == "/api/vulns/refresh":
                return self._send(200, json.dumps(vulns.refresh_status(), default=str, ensure_ascii=False),
                                  extra={"Cache-Control": "no-store"})
            if p == "/api/lan/scan":
                return self._send(200, json.dumps(STATE.get("slow", "lan_scan") or {}, default=str, ensure_ascii=False), extra={"Cache-Control": "no-store"})
            if p == "/api/lan/inventory":
                return self._send(200, json.dumps(STATE.get("slow", "lan_inventory") or {}, default=str, ensure_ascii=False), extra={"Cache-Control": "no-store"})
            if p == "/api/ports":
                return self._send(200, json.dumps(STATE.get("slow", "ports") or {}, default=str, ensure_ascii=False), extra={"Cache-Control": "no-store"})
            if p == "/api/ports/free":
                q = parse_qs(u.query)
                try:
                    res = ports.free_ports(q.get("host", [""])[0], int(q.get("from", ["1024"])[0]), int(q.get("to", ["65535"])[0]), int(q.get("n", ["20"])[0]))
                except ValueError:
                    res = {"error": "paramètres invalides"}
                return self._send(200, json.dumps(res), extra={"Cache-Control": "no-store"})
            if p == "/api/remedy/catalog":
                return self._send(200, json.dumps(remedy.catalog(), default=str, ensure_ascii=False), extra={"Cache-Control": "no-store"})
            if p == "/api/remedy/status":
                return self._send(200, json.dumps(remedy.status(), default=str, ensure_ascii=False), extra={"Cache-Control": "no-store"})
            if p == "/api/chat/status":   # moteurs disponibles de l'assistant (modèle local, Haiku configuré ou non)
                return self._send(200, json.dumps(chat.status(), default=str, ensure_ascii=False), extra={"Cache-Control": "no-store"})
            if p == "/api/night":   # rapport du matin (le plus récent, ou ?date=AAAA-MM-JJ) + état instantané pour la vue iPad
                day = parse_qs(u.query).get("date", [None])[0]
                return self._send(200, json.dumps({"report": night.public(night.load(day)), "dates": night.dates(), "live": night.live(), "build": BUILD},
                                                  default=str, ensure_ascii=False), extra={"Cache-Control": "no-store"})
            if p == "/api/maint":   # créneaux de maintenance proposés et agenda des créneaux validés (lecture seule)
                return self._send(200, json.dumps(dict(STATE.get("slow", "maint") or {"items": [], "pending": True}, agenda=agenda.public(), telegram=tgbot.status()), default=str, ensure_ascii=False),
                                  extra={"Cache-Control": "no-store"})
            if p == "/api/pilot":   # état public du pilote : mandats, décisions, arrêt d'urgence (lecture seule)
                return self._send(200, json.dumps(pilot.public(), default=str, ensure_ascii=False), extra={"Cache-Control": "no-store"})
            if p == "/api/night/dossier":   # dossier d'escalade en Markdown (sans appel à l'IA ; POST pour y joindre ses hypothèses)
                md = night.dossier_for(parse_qs(u.query).get("date", [None])[0])
                if md is None:
                    return self._send(404, '{"error":"aucun rapport"}')
                return self._send(200, md, "text/markdown; charset=utf-8", {"Cache-Control": "no-store"})
            if p.rstrip("/") == "/api/widget":   # résumé pour le widget iPhone (lecture seule, voir infradash/widget.py)
                return self._send(200, json.dumps(widget.build(), default=str, ensure_ascii=False), extra={"Cache-Control": "no-store"})
            if p == "/api/health":
                return self._send(200, json.dumps({"ok": True, "uptime": time.time() - STARTED}))
            p, ailleurs = page_statique(p, u.query)
            if ailleurs:
                # 302 et non 301 : un 301 reste en mémoire dans le navigateur, et un retour arrière ne se verrait pas
                return self._send(302, "", "text/plain; charset=utf-8", {"Location": ailleurs, "Cache-Control": "no-store"})
            path = os.path.realpath(os.path.join(STATIC_DIR, p.lstrip("/")))
            if not path.startswith(os.path.realpath(STATIC_DIR) + os.sep) or not os.path.isfile(path):
                return self._send(404, '{"error":"not found"}')
            ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/javascript",):
                ctype += "; charset=utf-8"
            with open(path, "rb") as f:
                cache = "no-cache" if path.endswith((".html", ".js", ".css")) and "vendor" not in path else "max-age=86400"
                return self._send(200, f.read(), ctype, {"Cache-Control": cache})
        except BrokenPipeError:
            pass
        except Exception as e:  # noqa
            try:
                self._send(500, json.dumps({"error": str(e)}))
            except Exception:
                pass

    def do_POST(self):
        """Actions possibles : analyses IA locale (diagnostic, question, architecte), revérification des vulnérabilités, acquittement
        d'alertes, réglages des notifications, scan du réseau local et fiche des appareils (nom, icône…), les actions du catalogue
        infradash/actions.py (diagnostics en lecture seule, pause / reprise de la parité), le pilote (infradash/pilot.py : signer ou révoquer un
        mandat, arrêt d'urgence et reprise, désaccord sur une décision, levée d'une retenue — jamais d'exécution directe, le pilote passe par l'agenda) et — désactivé par défaut, phrase secrète
        obligatoire — l'exécution des commandes du plan de correction après validation par infradash/remedy.py (aucune commande
        n'est jamais lue dans la requête : seulement un identifiant d'action, un numéro et l'empreinte du plan affiché)."""
        if not self._allowed() or not self._host_ok():
            return self._send(403, '{"error":"forbidden"}')
        # Protection CSRF : en-tête personnalisé obligatoire (impossible à poser depuis un autre site sans pré-vol CORS)
        origin = self.headers.get("Origin")
        if self.headers.get("X-InfraDash") != "1" or (origin and urlparse(origin).netloc != self.headers.get("Host")):
            return self._send(403, '{"error":"en-tête manquant"}')
        try:
            p = urlparse(self.path).path
            n = int(self.headers.get("Content-Length") or 0)
            if n < 0 or n > (16384 if p == "/api/chat/ask" else 4096):   # le chat envoie aussi les derniers échanges
                return self._send(413, '{"error":"corps invalide ou trop volumineux"}')
            body = json.loads(self.rfile.read(n) or b"{}") if n else {}
            if p == "/api/chat/ask":   # assistant en langage naturel : réponse en flux NDJSON (voir infradash/chat.py)
                return self._chat_stream(body)
            if p == "/api/ai/run":
                return self._send(200, json.dumps(ai.request_run(), default=str, ensure_ascii=False))
            if p == "/api/ai/ask" and hasattr(ai, "ask"):
                q = str(body.get("question", ""))[:500].strip()
                if not q:
                    return self._send(400, '{"error":"question vide"}')
                return self._send(200, json.dumps(ai.ask(q), default=str, ensure_ascii=False))
            if p == "/api/logs/ask":   # question en langage naturel sur les logs Loki (catalogue fermé, voir infradash/logs_ai.py)
                q = str(body.get("question", ""))[:500].strip()
                if not q:
                    return self._send(400, '{"error":"question vide"}')
                return self._send(200, json.dumps(logs_ai.ask(q, use_llm=body.get("llm", True) is not False), default=str, ensure_ascii=False))
            if p == "/api/logs/digest":   # vue d'ensemble déterministe, sans IA
                return self._send(200, json.dumps(logs_ai.digest(str(body.get("window") or "24h")), default=str, ensure_ascii=False))
            if p == "/api/vulns/refresh":
                focus = body.get("focus")
                return self._send(200, json.dumps(vulns.request_refresh(str(focus)[:200] if focus else None),
                                                  default=str, ensure_ascii=False))
            if p == "/api/actions/run":   # action du catalogue (identifiant seul), confirmée dans l'interface
                return self._send(200, json.dumps(actions.run(str(body.get("id") or "")[:40]), default=str, ensure_ascii=False))
            if p == "/api/lan/scan":
                return self._send(200, json.dumps(lan.request_scan(bool(body.get("deep", True))), default=str, ensure_ascii=False))
            if p == "/api/lan/device":
                fields = {k: body[k] for k in ("name", "icon", "cat", "note", "trusted", "conn", "room") if k in body}
                return self._send(200, json.dumps(lan.set_meta(body.get("mac"), fields), default=str, ensure_ascii=False))
            if p == "/api/architect/run":
                return self._send(200, json.dumps(architect.request_run(), default=str, ensure_ascii=False))
            if p == "/api/maint/approve":   # valide un créneau : slot (0-2), start (horodatage) ou now ; phrase secrète exigée si l'action est exécutable
                slot, start = body.get("slot"), body.get("start")
                return self._send(200, json.dumps(agenda.approve(str(body.get("item") or "")[:200], slot=slot if isinstance(slot, int) else None,
                                                                 start=start if isinstance(start, (int, float)) else None, now=body.get("now") is True,
                                                                 pin=body.get("pin"), ip=self.client_address[0]), default=str, ensure_ascii=False))
            if p == "/api/maint/cancel":   # annule un créneau validé qui n'a pas commencé
                return self._send(200, json.dumps(agenda.cancel(str(body.get("entry") or "")[:20], self.client_address[0]), ensure_ascii=False))
            if p == "/api/maint/refuse":   # refuse une proposition pendant 7 jours (undo : la rétablit)
                return self._send(200, json.dumps(agenda.refuse(str(body.get("item") or "")[:200], undo=body.get("undo") is True), ensure_ascii=False))
            if p == "/api/pilot/mandate":   # signe un mandat (classe, mode) ; phrase secrète vérifiée par le pilote
                return self._send(200, json.dumps(pilot.sign(str(body.get("classe") or "")[:40], str(body.get("mode") or "")[:20], body.get("pin"),
                                                             self.client_address[0]), default=str, ensure_ascii=False))
            if p == "/api/pilot/revoke":   # révoque le mandat d'une classe
                return self._send(200, json.dumps(pilot.revoke(str(body.get("classe") or "")[:40], self.client_address[0]), default=str, ensure_ascii=False))
            if p == "/api/pilot/stop":   # arrêt d'urgence, sans phrase secrète
                return self._send(200, json.dumps(pilot.stop(f"depuis {self.client_address[0]}"), default=str, ensure_ascii=False))
            if p == "/api/pilot/resume":   # lève l'arrêt d'urgence ; phrase secrète exigée
                return self._send(200, json.dumps(pilot.resume(body.get("pin"), self.client_address[0]), default=str, ensure_ascii=False))
            if p == "/api/pilot/release":   # lève la retenue d'une action après un échec de mise à jour ; sans phrase secrète : ne lance rien
                return self._send(200, json.dumps(pilot.release_hold(str(body.get("action") or "")[:200]), default=str, ensure_ascii=False))
            if p == "/api/pilot/disagree":   # désaccord sur une décision du pilote (undo : le retire)
                return self._send(200, json.dumps(pilot.disagree(str(body.get("decision") or "")[:40], undo=body.get("undo") is True), default=str, ensure_ascii=False))
            if p == "/api/remedy/plan":
                return self._send(200, json.dumps(remedy.plan(str(body.get("action") or "")[:200], body.get("index"), self.client_address[0]),
                                                  default=str, ensure_ascii=False))
            if p == "/api/remedy/run":
                return self._send(200, json.dumps(remedy.execute(str(body.get("plan_id") or "")[:20], str(body.get("fingerprint") or "")[:40],
                                                                 body.get("pin"), self.client_address[0]), default=str, ensure_ascii=False))
            if p == "/api/night/dossier":   # idem, en demandant à l'IA locale les hypothèses examinées (une seule fois par rapport)
                md = night.dossier_for(str(body.get("date") or "")[:10] or None, with_hypotheses=bool(body.get("hypotheses", True)))
                return self._send(200, json.dumps({"ok": md is not None, "markdown": md}, ensure_ascii=False))
            if p == "/api/night/run":   # régénère le rapport du jour (5 min minimum entre deux demandes)
                return self._send(200, json.dumps(night.run_now(), default=str, ensure_ascii=False))
            if p == "/api/todo/set":   # fait / plus tard / ignoré / rouvrir sur un item de la file « À faire »
                return self._send(200, json.dumps(todo.set_status(str(body.get("key") or "")[:200], str(body.get("status") or "")[:12], body.get("days")),
                                                  default=str, ensure_ascii=False))
            if p == "/api/alerts/ack":
                if body.get("all"):
                    alerts.ack_all(body.get("level"))
                elif body.get("key"):
                    (alerts.unack if body.get("undo") else alerts.ack)(str(body["key"])[:200])
                return self._send(200, json.dumps(STATE.get("derived", "alerts") or {}, default=str, ensure_ascii=False))
            if p == "/api/settings":
                allowed = {k: bool(v) for k, v in body.items() if k in ("notify_unraid", "notify_warn")}
                if allowed:
                    alerts.set_settings(allowed)
                return self._send(200, json.dumps(alerts.get_settings(), default=str))
            return self._send(404, '{"error":"not found"}')
        except Exception as e:  # noqa
            return self._send(500, json.dumps({"error": str(e)}))

    def _chat_stream(self, body):
        """Flux NDJSON (une ligne JSON par événement) ; le corps se termine à la fermeture de la connexion (HTTP/1.0)."""
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Accel-Buffering", "no")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()

        def emit(ev):
            self.wfile.write(json.dumps(ev, default=str, ensure_ascii=False).encode() + b"\n")
            self.wfile.flush()

        try:
            chat.ask_stream(body, emit)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass   # le navigateur a fermé le panneau ou interrompu la réponse

    def _stream(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        n = 0
        try:
            while True:
                full = n % 10 == 0
                data = json.dumps(payload(full, n), default=str, ensure_ascii=False)
                self.wfile.write(f"event: {'full' if full else 'live'}\ndata: {data}\n\n".encode())
                self.wfile.flush()
                n += 1
                time.sleep(2)
        except (BrokenPipeError, ConnectionResetError, OSError):
            return


def main():
    mimetypes.add_type("application/javascript", ".js")
    mimetypes.add_type("image/svg+xml", ".svg")
    start_collectors()
    srv = ThreadingHTTPServer((LISTEN_HOST, LISTEN_PORT), Handler)
    srv.daemon_threads = True
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    print(f"InfraDash en écoute sur http://{LISTEN_HOST}:{LISTEN_PORT}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
