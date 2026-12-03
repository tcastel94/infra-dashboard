"""Bot Telegram de maintenance : propose les créneaux avec des boutons, rend compte des exécutions (phase C).

@author : Jeff Pomponne

Ce module ne décide rien et n'exécute rien : il transmet tes choix à `agenda.py`, qui garde tous ses contrôles.

Fonctionnement
- Bot DÉDIÉ à InfraDash, interrogé en sortie (« long polling » sur api.telegram.org) : aucun port à ouvrir, aucun webhook.
- Configuration hors dépôt : ~/.config/infradash/telegram.json (droits 600) = {"enabled", "token", "chat_id"}, créé par
  tools/telegram-setup.py. Sans ce fichier, le module ne fait rien. Une instance de test ne parle jamais à Telegram.
- Une seule personne est écoutée : l'expéditeur ET la discussion doivent être `chat_id`. Tout le reste est ignoré sans réponse.

Ce qu'il envoie
- Chaque soir à PROPOSE_AT (et tout de suite pour une action de priorité haute) : un message par action validable à distance,
  avec 3 créneaux en boutons, « Maintenant », « Autres créneaux », « Refuser 7 jours ». Une action n'est pas reproposée avant 3 jours.
- La liste des actions qui se valident seulement dans l'app (phrase secrète) : bases de données, images maison, actions manuelles.
- Le compte rendu de chaque créneau : lancé, fait, échec, à confirmer, reporté, périmé, rappel « c'est l'heure ».
- Pilote (pilot.py) : chaque préavis (« le pilote lancera cette action à HH:MM, sauf opposition ») avec un bouton « S'opposer »
  (mises à jour d'images : « prévue cette nuit à HH:MM, sans opposition avant HH:MM, elle sera planifiée ») ;
  ses alertes (abandon, disjoncteur, mandat invalide), passées par `clean`. Les créneaux du pilote reportés, périmés ou en échec
  sans lancement ne sont pas répétés ici : c'est le pilote qui annonce l'abandon.
- Commandes : /creneaux (propositions maintenant), /agenda (créneaux validés), /stop (arrêt d'urgence du pilote, sans phrase secrète),
  /pilote (état des classes), /aide. Aucune commande ne signe un mandat ni ne lève l'arrêt : cela se fait dans l'app.

Sécurité et confidentialité
- Un bouton n'est pas une phrase secrète : qui tient ton téléphone déverrouillé peut valider. C'est pourquoi seules les actions
  marquées `remote_ok` par maint.py passent par ici (les plus urgentes, et les simples téléchargements d'images hors base).
- Un bouton ne transporte ni commande ni heure : seulement un jeton aléatoire que le serveur a lui-même créé, valable 3 jours,
  qui désigne une proposition gardée côté serveur. Un bouton d'un vieux message ou un texte fabriqué ne valide rien.
- Les messages sont stockés chez Telegram : ils ne contiennent ni adresse IP, ni détail de faille, ni commande. Les sorties
  d'erreur sont expurgées (`util.redact`), les adresses IP remplacées, le tout tronqué.
- Le jeton du bot n'est jamais écrit dans un journal ni dans une erreur.
"""
import html
import json
import os
import re
import secrets
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime

from . import agenda, pilot
from .config import DATA_DIR
from .state import STATE
from .util import TZ, redact

CFG_FILE = os.environ.get("INFRADASH_TELEGRAM_FILE", os.path.expanduser("~/.config/infradash/telegram.json"))
STATE_FILE = os.path.join(DATA_DIR, "tgbot.json")
PROPOSE_AT = os.environ.get("INFRADASH_TELEGRAM_AT", "18:30")   # heure de l'envoi quotidien des propositions
URGENT_HOURS = (8, 22)    # une action de priorité haute est proposée tout de suite, mais pas la nuit
RESEND_S = 3 * 86400      # une action déjà proposée n'est pas renvoyée avant 3 jours
TOKEN_TTL_S = 3 * 86400   # durée de vie des boutons d'un message
POLL_S = 25               # attente longue de getUpdates
DETAIL_MAX = 400
_IP_RX = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
_HOST = {"nas": "NAS", "homelab": "Homelab", "clawhost": "clawhost"}
_ICON = {"planifié": "🗓", "en cours": "▶️", "fait": "✅", "échec": "❌", "à confirmer": "❓", "reporté": "⏸", "périmé": "⚠️", "rappel envoyé": "⏰"}
NOTIFY = ("en cours", "fait", "échec", "à confirmer", "reporté", "périmé", "rappel envoyé")
HELP = ("<b>InfraDash — maintenance</b>\n/creneaux : les créneaux proposés maintenant\n/agenda : les créneaux validés et leur résultat\n"
        "/stop : arrêt d'urgence du pilote\n/pilote : état du pilote\n/aide : ce message\n\nLes bases de données, les redémarrages de machine et les images maison que le pilote ne reconstruit pas se valident dans l'app.")

_mx = threading.RLock()
_S = {"loaded": False, "offset": 0, "props": {}, "sent": {}, "seen": None, "last_digest": "", "strangers": 0}


# -------------------------------------------------------------------------------------------- configuration, état
def config():
    """(cfg, erreur). cfg = {token, chat_id}. Absent, illisible, droits trop larges ou instance de test : bot inactif."""
    if os.environ.get("INFRADASH_STAGING"):
        return None, "instance de test"
    try:
        st = os.stat(CFG_FILE)
        with open(CFG_FILE) as f:
            d = json.load(f)
    except FileNotFoundError:
        return None, "non configuré"
    except (OSError, ValueError) as e:
        return None, f"fichier illisible ({type(e).__name__})"
    if st.st_mode & 0o077:
        return None, "droits trop larges sur telegram.json (chmod 600 requis)"
    if not d.get("enabled") or not d.get("token") or not isinstance(d.get("chat_id"), int):
        return None, "désactivé ou incomplet"
    return d, None


def _load():
    with _mx:
        if _S["loaded"]:
            return
        try:
            with open(STATE_FILE) as f:
                d = json.load(f)
            for k in ("offset", "props", "sent", "seen", "last_digest"):
                if k in d:
                    _S[k] = d[k]
        except (OSError, ValueError):
            pass
        _S["loaded"] = True


def _save():
    tmp = STATE_FILE + ".tmp"
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        with open(tmp, "w") as f:
            json.dump({k: _S[k] for k in ("offset", "props", "sent", "seen", "last_digest")}, f, ensure_ascii=False)
        os.chmod(tmp, 0o600)
        os.replace(tmp, STATE_FILE)
    except OSError:
        pass


def _api(method, params=None, timeout=15):
    """Appel à l'API du bot. Les erreurs ne citent jamais l'URL (elle contient le jeton)."""
    cfg, err = config()
    if not cfg:
        raise RuntimeError(f"Telegram inactif : {err}")
    req = urllib.request.Request(f"https://api.telegram.org/bot{cfg['token']}/{method}", data=json.dumps(params or {}).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Telegram {method} : HTTP {e.code}") from None
    except (OSError, ValueError) as e:
        raise RuntimeError(f"Telegram {method} : {type(e).__name__}") from None
    if not d.get("ok"):
        raise RuntimeError(f"Telegram {method} : refusé")
    return d.get("result")


# ------------------------------------------------------------------------------------------------------- messages
def clean(text, limit=DETAIL_MAX):
    """Texte libre (détail d'un échec, sortie d'une commande) → sans secret, sans adresse IP, court."""
    t = _IP_RX.sub("[adresse]", redact(str(text or "")))
    t = re.sub(r"sha256:[0-9a-f]{12,}", "sha256:…", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t if len(t) <= limit else t[:limit - 1].rstrip() + "…"


def _short(ts):
    d = datetime.fromtimestamp(ts, TZ)
    return f"{['lun.', 'mar.', 'mer.', 'jeu.', 'ven.', 'sam.', 'dim.'][d.weekday()]} {d.day:02d}/{d.month:02d} {d.hour:02d}:{d.minute:02d}"


def _dur(m):
    return f"{m} min" if m < 60 else f"{m // 60} h {m % 60:02d}"


def proposal(item, tok, slots=None, alt=False):
    """Message de proposition pour une action validable à distance → (texte HTML, clavier). Fonction pure."""
    slots = item["slots"] if slots is None else slots
    e = html.escape
    lines = [f"🛠 <b>{e(item['title'])}</b>", f"{_HOST.get(item['host'], item['host'])} · {_dur(item['duration_min'])} · priorité {e(item['priority'])}",
             e(item.get("impact", "")).capitalize() + "."]
    if len(item.get("actions") or []) > 1:
        lines.append("Contenu : " + e(" · ".join(item.get("titles") or [])))
    lines.append("")
    lines.append("<b>Autres créneaux calmes</b>" if alt else "<b>Créneaux proposés</b>")
    rows = []
    for i, s in enumerate(slots):
        lines.append(f"{i + 1}. {e(s['label'])} (note {s['score']})")
        if s.get("reasons"):
            lines.append(f"   <i>{e(s['reasons'][0])}</i>")
        rows.append([{"text": f"✅ {_short(s['start'])}", "callback_data": f"v:{tok}:{i}"}])
    rows.append([{"text": "▶️ Maintenant", "callback_data": f"m:{tok}:0"}] + ([] if alt else [{"text": "🔁 Autres créneaux", "callback_data": f"o:{tok}:0"}]))
    rows.append([{"text": "🚫 Refuser 7 jours", "callback_data": f"r:{tok}:0"}])
    return "\n".join(lines), {"inline_keyboard": rows}


def app_only(items):
    """Rappel des actions qui ne se valident que dans l'app → texte HTML, ou None s'il n'y en a pas. Fonction pure."""
    its = [i for i in items if not i.get("remote_ok") and i.get("slots")]
    if not its:
        return None
    lines = ["🔐 <b>À valider dans l'app</b> (phrase secrète ou action manuelle)"]
    for i in its[:12]:
        lines.append(f"• {html.escape(i['title'])} — {html.escape(i['slots'][0]['label'])}" + ("" if i.get("auto") else " <i>(manuelle)</i>"))
    return "\n".join(lines)


def _maj_classe(e):
    """Classe de MAJ_CLASSES d'un créneau du pilote, ou None s'il n'est pas de mise à jour. Classe du mandat si elle est dans MAJ_CLASSES ;
    illisible (mandat absent, pas un dictionnaire, classe inconnue) : maj_images (phrases fixes, jamais le détail). Classe absente d'un
    mandat lisible ou redemarrage : None (format du projet 1), texte inchangé."""
    if e.get("origin") != "pilote":
        return None
    m = e.get("mandate")
    if isinstance(m, dict) and m.get("classe") in (None, "redemarrage"):
        return None
    c = m.get("classe") if isinstance(m, dict) else None
    return c if isinstance(c, str) and c in pilot.MAJ_CLASSES else pilot.MAJ_CLASSES[0]


def _maj_pilote(e):
    """Vrai pour un créneau du pilote d'une classe de mise à jour (ou de classe illisible) : voir `_maj_classe`."""
    return _maj_classe(e) is not None


def _maj_nom(classe):
    """« reconstruction » pour une classe qui reconstruit (CLASSES[classe]["reconstruction"]), « mise à jour » sinon, y compris classe inconnue."""
    spec = pilot.CLASSES.get(classe) if isinstance(classe, str) else None
    return "reconstruction" if isinstance(spec, dict) and spec.get("reconstruction") is True else "mise à jour"


def _maj_phrase(e):
    """Phrase FIXE du compte rendu d'un créneau de mise à jour du pilote (« mise à jour » ou « reconstruction » selon sa classe) : selon l'état et `result` (done, total, undo, launched) seulement,
    jamais le détail de l'agenda (ni commande, ni sortie, ni nom d'image, ni version). « remise » seulement si le retour arrière est
    `fait` ET que `done` vaut exactement l'entier 0 (même règle que pilot._retour_maj et night._maj_etat) ; sinon partiel ou à confirmer."""
    st = e.get("status")
    r = e.get("result") if isinstance(e.get("result"), dict) else {}
    done, total = r.get("done"), r.get("total")
    ok = lambda v: type(v) is int and v >= 0   # noqa: E731
    compte = f" ({done}/{total} lancée(s))" if ok(done) and ok(total) and total > 0 else ""
    classe = _maj_classe(e) or pilot.MAJ_CLASSES[0]
    nom = _maj_nom(classe)
    if st == "fait":
        if ok(done) and ok(total) and done < total:
            return f"Fait — {nom} partielle{compte}, le reste revient au plan : à voir dans l'app."
        return f"Fait — {nom} faite{compte}."
    if st == "échec":
        if r.get("launched") is not True:
            return "Échec — non lancée (échec avant lancement)."
        if r.get("undo") == "fait":
            if type(done) is int and done == 0:
                return f"Échec — retour arrière fait : {'image remise' if nom == 'reconstruction' else 'images remises'}, à voir dans l'app."
            return f"Échec — retour arrière partiel{compte}, état à confirmer dans l'app."
        return f"Échec après lancement{compte} — état à confirmer dans l'app."
    if st == "à confirmer":
        return f"À confirmer — une commande a pu partir{compte}, état à vérifier dans l'app."
    if r.get("launched") is True:
        return f"{str(st).capitalize()} — interrompue après lancement, à confirmer dans l'app."
    return f"{str(st).capitalize()} — non lancée."


def entry_text(e):
    """Compte rendu d'un créneau de l'agenda → texte HTML. Fonction pure. Créneau de mise à jour du pilote (maj_images, maj_maison) (ou de classe illisible) :
    titre par `maj_title`, phrase fixe par `_maj_phrase` ; les autres créneaux (utilisateur, redemarrage) gardent leur texte."""
    st = e["status"]
    maj = _maj_pilote(e)
    titre = maj_title(e.get("title")) if maj else e["title"]
    head = f"{_ICON.get(st, 'ℹ️')} <b>{html.escape(titre)}</b>" + (" <i>(pilote)</i>" if e.get("origin") == "pilote" else "") + "\n"
    when = _short(e["start"])
    if maj and st not in ("planifié", "en cours"):
        return head + _maj_phrase(e)
    if st == "planifié":
        return head + (f"Exécution prévue {when}." if e.get("auto") else f"Rappel posé pour {when} (action manuelle).")
    if st == "en cours":
        return head + f"Exécution lancée ({e.get('n_units', 0)} commande(s)). Contrôles réussis."
    if st == "rappel envoyé":
        return head + "C'est l'heure : action manuelle, les commandes sont dans l'app."
    return head + f"{st.capitalize()} — {html.escape(clean(e.get('detail')))}"


def agenda_text(entries, now):
    """Réponse à /agenda. Fonction pure."""
    act = [e for e in entries if e["status"] in ("planifié", "en cours")]
    done = [e for e in entries if e["status"] in NOTIFY and e["status"] != "en cours" and now - e["start"] < 7 * 86400]
    if not act and not done:
        return "Aucun créneau validé, aucune exécution cette semaine."
    lines = []

    def titre(e):   # créneau de mise à jour du pilote : titre sans version (comme ses comptes rendus)
        return html.escape(maj_title(e.get("title")) if _maj_pilote(e) else e["title"])

    if act:
        lines.append("<b>Validés</b>")
        lines += [f"{_ICON.get(e['status'], '')} {_short(e['start'])} — {titre(e)}" for e in sorted(act, key=lambda e: e["start"])]
    if done:
        lines.append("<b>Cette semaine</b>")
        lines += [f"{_ICON.get(e['status'], '')} {_short(e['start'])} — {titre(e)} ({e['status']})" for e in sorted(done, key=lambda e: -e["start"])[:10]]
    return "\n".join(lines)


def parse_callback(data):
    """« action:jeton:numéro » → (action, jeton, numéro) ou None si le texte n'a pas exactement cette forme."""
    m = re.fullmatch(r"([vmorucx]):([0-9a-f]{8,12}):(\d)", str(data or ""))
    return (m.group(1), m.group(2), int(m.group(3))) if m else None


def _hhmm(ts):
    """Heure locale « HH:MM » d'un horodatage, ou None s'il est illisible."""
    if isinstance(ts, bool) or not isinstance(ts, (int, float)):
        return None
    try:
        return datetime.fromtimestamp(ts, TZ).strftime("%H:%M")
    except (OverflowError, OSError, ValueError):
        return None


MAJ_TITRE_FIXE = "Mise à jour d'images"


def maj_title(title):
    """Titre d'un élément d'une classe de mise à jour (maj_images, maj_maison) → titre sans version, sans tag ni empreinte d'image. Fonction pure, appliquée après `clean` et avant
    l'échappement HTML : coupé à la première parenthèse ouvrante, flèche (→ -> =>), ou mot
    contenant un chiffre, « : », « @ », « CVE- » ou « GHSA- » (toute casse). Le nombre d'un « Lot de N … » (un
    nombre d'éléments) est simplement retiré. Trop court : libellé fixe."""
    t = re.sub(r"^(Lot de) \d+ ", r"\1 ", clean(title))
    m = re.search(r"\(|→|->|=>", t)
    if m:
        t = t[:m.start()]
    mots = []
    for w in t.split():
        if re.search(r"\d", w) or re.search(r"(?i)cve-|ghsa-", w) or ":" in w or "@" in w:
            break
        mots.append(w)
    t = " ".join(mots).strip(" \t.,;:-–—/")
    return t if len(t) >= 3 else MAJ_TITRE_FIXE


def notice_text(n):
    """Préavis du pilote → (texte HTML, clavier). Fonction pure : le titre vient du plan de maintenance, il est nettoyé puis échappé.
    Classe de MAJ_CLASSES : `at` est l'échéance de l'opposition, `slot` l'heure du créneau de nuit, « mise à jour » ou « reconstruction »
    selon la classe. Classe absente ou inconnue : texte du redémarrage."""
    clavier = {"inline_keyboard": [[{"text": "✋ S'opposer", "callback_data": f"x:{n['tok']}:0"}]]}
    if n.get("classe") in pilot.MAJ_CLASSES:
        if not (_hhmm(n.get("slot")) and _hhmm(n.get("at"))):
            return None, None   # heure illisible : rien ne part (le texte du redémarrage serait faux)
        text = (f"🤖 <b>{html.escape(maj_title(n['title']))}</b>\n{_maj_nom(n['classe']).capitalize()} prévue cette nuit à {_hhmm(n['slot'])}. "
                f"Sans opposition avant {_hhmm(n['at'])}, elle sera planifiée.")
        return text, clavier
    titre = html.escape(clean(n["title"]))
    hhmm = datetime.fromtimestamp(n["at"], TZ).strftime("%H:%M")
    return f"🤖 <b>{titre}</b>\nLe pilote lancera cette action à {hhmm}, sauf opposition.", clavier


def pilot_text(state):
    """Réponse à /pilote : une ligne par classe. Fonction pure."""
    lines = ["⛔ arrêté"] if state.get("stopped") else []
    for c in state.get("classes") or []:
        ligne = f"• {html.escape(clean(c.get('label')))} : {html.escape(str(c.get('effective')))}"
        if isinstance(c.get("mandate_expires"), (int, float)):
            ligne += f" · mandat jusqu'au {datetime.fromtimestamp(c['mandate_expires'], TZ).strftime('%d/%m/%Y')}"
        if c.get("tripped_at"):
            ligne += " · disjoncté"
        nuit = c.get("tonight")
        if isinstance(nuit, dict) and _hhmm(nuit.get("slot")):
            ligne += f" · cette nuit : {html.escape(maj_title(nuit.get('title')))} à {_hhmm(nuit['slot'])}" + (" (planifiée)" if nuit.get("deposited") else "")
        lines.append(ligne)
    lines.append("Pour armer ou relancer le pilote : dans l'app, avec la phrase secrète.")
    return "\n".join(lines)


# ------------------------------------------------------------------------------------------------------ envois
def _send(text, keyboard=None):
    cfg, _ = config()
    p = {"chat_id": cfg["chat_id"], "text": text, "parse_mode": "HTML", "disable_web_page_preview": True}
    if keyboard:
        p["reply_markup"] = keyboard
    return _api("sendMessage", p)


def _edit(msg_id, text, keyboard=None):
    cfg, _ = config()
    try:
        _api("editMessageText", {"chat_id": cfg["chat_id"], "message_id": msg_id, "text": text, "parse_mode": "HTML",
                                 "reply_markup": keyboard or {"inline_keyboard": []}})
    except RuntimeError:
        pass   # message trop ancien ou déjà identique : sans gravité


def _items():
    return (STATE.get("slow", "maint") or {}).get("items") or []


def _busy_ids():
    ag = agenda.public()
    return {e["item_id"] for e in ag["entries"] if e["status"] in ("planifié", "en cours")} | set(ag["refused"])


def _new_prop(item, slots, now, msg_id=None):
    tok = secrets.token_hex(4)
    with _mx:
        _S["props"][tok] = {"item_id": item["id"], "title": item["title"], "slots": [s["start"] for s in slots], "t": now, "msg_id": msg_id}
    return tok


def send_proposal(item, now):
    tok = _new_prop(item, item["slots"], now)
    text, kb = proposal(item, tok)
    r = _send(text, kb)
    with _mx:
        _S["props"][tok]["msg_id"] = (r or {}).get("message_id")
        _S["sent"][item["id"]] = now
        _save()


def to_propose(items, busy, sent, now, force=False, urgent_only=False):
    """Actions à proposer maintenant. Fonction pure : validables à distance, avec créneau, ni planifiées ni refusées, et pas
    déjà proposées dans les 3 derniers jours (sauf `force`, la commande /creneaux)."""
    out = []
    for i in items:
        if not i.get("remote_ok") or not i.get("slots") or i["id"] in busy:
            continue
        if urgent_only and (i.get("priority") != "haute" or i["id"] in sent):
            continue
        if not force and now - sent.get(i["id"], 0) < RESEND_S:
            continue
        out.append(i)
    return out


def digest(now, force=False, urgent_only=False):
    """Envoie les propositions dues → nombre de messages envoyés."""
    items = _items()
    with _mx:
        sent = dict(_S["sent"])
    todo = to_propose(items, _busy_ids(), sent, now, force, urgent_only)
    for it in todo:
        send_proposal(it, now)
    if todo and not urgent_only or force:
        txt = app_only(items)
        if txt:
            _send(txt)
        if force and not todo and not txt:
            _send("Aucune action à planifier pour l'instant.")
    return len(todo)


# ------------------------------------------------------------------------------------------- réponses aux boutons
def _answer(cq_id, text="", alert=False):
    try:
        _api("answerCallbackQuery", {"callback_query_id": cq_id, "text": text[:190], "show_alert": alert})
    except RuntimeError:
        pass


def on_callback(cq, cfg, now):
    """Un bouton a été pressé. Seul l'utilisateur autorisé, dans la discussion autorisée, est écouté."""
    ok_user = (cq.get("from") or {}).get("id") == cfg["chat_id"] and ((cq.get("message") or {}).get("chat") or {}).get("id") == cfg["chat_id"]
    if not ok_user:
        return _stranger(cq.get("id"))
    parsed = parse_callback(cq.get("data"))
    msg_id = (cq.get("message") or {}).get("message_id")
    if not parsed:
        return _answer(cq["id"], "Bouton illisible.", True)
    act, tok, n = parsed
    if act == "x":   # opposition à un préavis du pilote : le jeton est celui du préavis, pas une proposition
        r = pilot.oppose(tok)
        _answer(cq["id"], "Opposition enregistrée." if r["ok"] else clean(r.get("error")), not r["ok"])
        if r["ok"]:
            spec = pilot.CLASSES.get(r.get("classe")) if r.get("classe") in pilot.MAJ_CLASSES else None
            if spec:   # classe de mise à jour : durée lue dans ses réglages (7 jours)
                _edit(msg_id, f"🚫 Opposition enregistrée : noté, le pilote n'y touche plus pendant {spec['oppose_s'] // 86400} jours.")
            else:
                _edit(msg_id, "🚫 Opposition enregistrée : rien ne sera lancé pour cette action pendant 24 h.")
        return
    if act == "c":   # annuler un créneau validé : le jeton est l'identifiant du créneau
        r = agenda.cancel(tok, "telegram")
        _answer(cq["id"], "Créneau annulé." if r["ok"] else r["error"], not r["ok"])
        if r["ok"]:
            _edit(msg_id, "🗑 Créneau annulé. /creneaux pour le reproposer.")
        return
    with _mx:
        p = _S["props"].get(tok)
    if not p or now - p["t"] > TOKEN_TTL_S:
        return _answer(cq["id"], "Proposition expirée : envoie /creneaux pour en recevoir une nouvelle.", True)
    it = next((i for i in _items() if i["id"] == p["item_id"]), None)
    if not it:
        return _answer(cq["id"], "Cette action n'est plus dans le plan de correction.", True)
    title = html.escape(it["title"])
    if act == "r":
        agenda.refuse(it["id"])
        _answer(cq["id"], "Refusé 7 jours.")
        return _edit(msg_id, f"🚫 <b>{title}</b>\nRefusé pour 7 jours.", {"inline_keyboard": [[{"text": "↩️ Reproposer", "callback_data": f"u:{tok}:0"}]]})
    if act == "u":
        agenda.refuse(it["id"], undo=True)
        _answer(cq["id"], "De nouveau proposé.")
        _edit(msg_id, f"↩️ <b>{title}</b>\nDe nouveau proposé.")
        return send_proposal(it, now)
    if act == "o":
        alt = [s for s in it.get("alt") or [] if s["start"] > now]
        if not alt:
            return _answer(cq["id"], "Pas d'autre créneau calme dans les 7 prochains jours.", True)
        tok2 = _new_prop(it, alt, now, msg_id)
        text, kb = proposal(it, tok2, alt, alt=True)
        _answer(cq["id"])
        with _mx:
            _save()
        return _edit(msg_id, text, kb)
    if act == "m":
        r = agenda.approve(it["id"], now=True, via="telegram")
    else:
        if n >= len(p["slots"]):
            return _answer(cq["id"], "Créneau introuvable.", True)
        if p["slots"][n] <= now:
            return _answer(cq["id"], "Ce créneau est déjà passé : demande d'autres créneaux.", True)
        r = agenda.approve(it["id"], start=p["slots"][n], via="telegram", proposed=True)
    if not r.get("ok"):
        return _answer(cq["id"], r.get("error") or "Refusé.", True)
    en = r["entry"]
    with _mx:
        if _S["seen"] is not None:
            _S["seen"][en["id"]] = "planifié"
        _save()
    _answer(cq["id"], "Validé.")
    _edit(msg_id, f"🗓 <b>{title}</b>\n" + ("Lancement immédiat demandé." if act == "m" else f"Validé : exécution {_short(en['start'])}.")
          + "\nLes contrôles seront rejoués juste avant.", {"inline_keyboard": [[{"text": "❌ Annuler ce créneau", "callback_data": f"c:{en['id']}:0"}]]})


def on_message(msg, cfg, now):
    if (msg.get("from") or {}).get("id") != cfg["chat_id"] or (msg.get("chat") or {}).get("id") != cfg["chat_id"]:
        return _stranger(None)
    cmd = (msg.get("text") or "").strip().split()[0].split("@")[0].lower() if msg.get("text") else ""
    if cmd in ("/creneaux", "/créneaux"):
        return digest(now, force=True)
    if cmd == "/agenda":
        return _send(agenda_text(agenda.public()["entries"], now))
    if cmd == "/stop":
        r = pilot.stop("telegram")
        if r.get("ok"):
            return _send("⛔ Pilote arrêté. Pour le relancer : dans l'app, avec la phrase secrète.")
        return _send("⚠️ Pilote arrêté et créneaux du pilote annulés pour cette exécution du serveur, mais l'arrêt n'a pas pu être "
                     "enregistré : un redémarrage du serveur le lèverait. Retire aussi le mandat dans l'app : « Repasser en ombre ».")
    if cmd == "/pilote":
        return _send(pilot_text(pilot.public()))
    return _send(HELP)


def _stranger(cq_id):
    """Message ou bouton venant de quelqu'un d'autre : aucune réponse, une ligne au journal au plus une fois par heure."""
    if cq_id:
        _answer(cq_id)
    with _mx:
        if time.time() - _S["strangers"] > 3600:
            _S["strangers"] = time.time()
            STATE.event("warn", "dashboard", "Bot Telegram : message d'un expéditeur non autorisé ignoré", "", "maint")


def handle(update, cfg, now):
    if update.get("callback_query"):
        return on_callback(update["callback_query"], cfg, now)
    if update.get("message"):
        return on_message(update["message"], cfg, now)


# -------------------------------------------------------------------------------------------------------- boucles
def poll():
    """Boucle d'écoute : attend jusqu'à 25 s un message ou un bouton, puis le traite."""
    cfg, _ = config()
    if not cfg:
        time.sleep(30)
        return
    _load()
    ups = _api("getUpdates", {"offset": _S["offset"], "timeout": POLL_S, "allowed_updates": ["message", "callback_query"]}, timeout=POLL_S + 10)
    for u in ups or []:
        with _mx:
            _S["offset"] = max(_S["offset"], int(u["update_id"]) + 1)
            _save()   # avant le traitement : une mise à jour qui ferait planter n'est jamais rejouée
        handle(u, cfg, time.time())


def changes(entries, seen):
    """Créneaux dont l'état a changé depuis le dernier passage et mérite un message → [entrée]. Fonction pure."""
    return [e for e in entries if seen.get(e["id"]) != e["status"] and e["status"] in NOTIFY and not _pilot_silent(e)]


def _pilot_silent(e):
    """Créneau du pilote dont l'abandon est déjà annoncé par le pilote : reporté, périmé, ou en échec sans avoir rien lancé."""
    if e.get("origin") != "pilote":
        return False
    return e["status"] in ("reporté", "périmé") or (e["status"] == "échec" and not (e.get("result") or {}).get("launched"))


def _notify_pilot():
    """Préavis à envoyer et alertes du pilote. `notice_sent` / `message_sent` seulement si Telegram a accepté le message : sinon renvoi
    au prochain passage (rien n'est déposé entre-temps pour un préavis ; une alerte reste dans la file gardée par le pilote)."""
    for n in pilot.pending_notices():
        try:
            text, kb = notice_text(n)
            if text is None:
                continue   # préavis du soir à l'heure illisible : ni envoi ni notice_sent
            _send(text, kb)
        except RuntimeError:
            continue
        pilot.notice_sent(n["item_id"], time.time())
    for m in pilot.pending_messages():
        try:
            _send(html.escape(clean(m["text"])))
        except RuntimeError:
            continue
        pilot.message_sent(m["id"])


def notify():
    """Boucle d'envoi (20 s) : comptes rendus des créneaux, propositions du soir, action urgente dès qu'elle apparaît."""
    cfg, _ = config()
    if not cfg:
        return
    _load()
    now = time.time()
    try:
        _notify_pilot()
    except Exception:  # noqa — un pilote illisible n'empêche pas les comptes rendus des créneaux
        pass
    entries = agenda.public()["entries"]
    with _mx:
        first = _S["seen"] is None
        if first:
            _S["seen"] = {}   # premier démarrage : on prend l'existant comme point de départ, sans rien renvoyer
        todo = [] if first else changes(entries, _S["seen"])
    for e in todo:
        _send(entry_text(e))
    with _mx:
        for e in entries:
            _S["seen"][e["id"]] = e["status"]
        _S["props"] = {k: v for k, v in _S["props"].items() if now - v["t"] < TOKEN_TTL_S}
        if todo or first:
            _save()
    d = datetime.fromtimestamp(now, TZ)
    today = d.strftime("%Y-%m-%d")
    if URGENT_HOURS[0] <= d.hour < URGENT_HOURS[1]:
        digest(now, urgent_only=True)
    if d.strftime("%H:%M") >= PROPOSE_AT and _S["last_digest"] != today:
        with _mx:
            _S["last_digest"] = today
            _save()
        digest(now)


def status():
    cfg, err = config()
    return {"enabled": bool(cfg), "reason": err, "propose_at": PROPOSE_AT}
