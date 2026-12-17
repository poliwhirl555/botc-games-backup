#!/usr/bin/env python3
"""Offline server for the BOTC.games backup.

Usage:
  python serve_botc.py [folder] [port] [--scripts SCRIPTS_FOLDER] [--proxy]

  folder     the backup folder (default: the folder this file is in)
  port       default 8000
  --scripts  folder of your own script JSON files; powers the search box and script loading
  --proxy    for /api/ requests that are not archived, ask the real botc.games (needs internet)

- Serves /api/* from the saved files as JSON (query strings ignored)
- Rewrites https://cdn.botc.games -> /_external/cdn.botc.games on the fly (files stay untouched)
- Falls back to index.html for app routes
- Every POST is logged to post_log.txt in the backup folder
"""
import sys, os, re, json, glob, uuid, argparse, mimetypes, datetime, urllib.parse, urllib.request, urllib.error
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler

ap = argparse.ArgumentParser()
ap.add_argument("folder", nargs="?", default=os.path.dirname(os.path.abspath(__file__)))
ap.add_argument("port", nargs="?", type=int, default=8000)
ap.add_argument("--scripts", help="folder with your own script .json files")
ap.add_argument("--proxy", action="store_true", help="forward unarchived /api/ requests to the real site")
ap.add_argument("--upstream", default="https://botc.games")
ARGS = ap.parse_args()
ROOT = os.path.abspath(ARGS.folder)
PORT = ARGS.port
REWRITE = [(b"https://cdn.botc.games", b"/_external/cdn.botc.games")]
TEXT = {".js", ".css", ".html", ".json", ".htm"}
TYPES = ["townsfolk", "outsider", "minion", "demon", "fabled", "loric", "traveller"]

def norm(s):                       # same id normalisation the app uses (letters only, lowercase)
    return re.sub(r"[^a-zA-Z]", "", str(s)).lower()

def roles_by_id():
    out = {}
    for t in TYPES:
        try:
            for r in json.load(open(os.path.join(ROOT, "api", "roles", "type", t), encoding="utf8")):
                out.setdefault(norm(r.get("id")), r)
        except Exception:
            pass
    return out

# ---------- your own scripts -> the app's script format ----------
TEAM = {"townsfolk": "Townsfolk", "outsider": "Outsider", "minion": "Minion", "demon": "Demon",
        "traveler": "Traveller", "traveller": "Traveller", "fabled": "Fabled", "loric": "Loric"}

def homebrew_role(e):
    rid = norm(e.get("id") or e.get("name"))
    t = TEAM.get(str(e.get("team", "")).lower(), "Townsfolk")
    img = e.get("image")
    icon = (img[0] if isinstance(img, list) and img else img) or None
    align = "Evil" if t in ("Minion", "Demon") else ("Good" if t in ("Townsfolk", "Outsider") else "Neutral")
    return {"name": e.get("name") or rid, "id": rid, "type": t, "alignment": align, "icon": icon,
            "officialGoodIcon": None, "officialEvilIcon": None, "officialNeutralIcon": None,
            "ability": e.get("ability", ""), "firstNightReminder": e.get("firstNightReminder", ""),
            "otherNightReminder": e.get("otherNightReminder", ""), "edition": "Custom",
            "reminderTokens": [{"id": f"{rid}-{i}", "icon": icon, "name": r} for i, r in enumerate(e.get("reminders") or [])],
            "setup": bool(e.get("setup")), "inBag": True, "replaceToken": False, "replacingReminderId": None,
            "allowMultiple": False, "seesGrim": False, "publicInBag": False, "jinxes": [],
            "characteristics": [], "wikiPage": None, "homebrew": True}

def order(v):
    return [norm(x) for x in v] if isinstance(v, list) else None

def parse_script(data):
    """standard script JSON -> (meta, entries) or None"""
    if isinstance(data, list):
        meta = next((e for e in data if isinstance(e, dict) and e.get("id") == "_meta"), {})
        entries = [e for e in data if not (isinstance(e, dict) and e.get("id") == "_meta")]
    elif isinstance(data, dict) and isinstance(data.get("roles"), list):
        meta, entries = data, data["roles"]
    else:
        return None
    return (meta, entries) if entries else None

class Script:
    def __init__(self, path, meta, entries, pk=None, script_id=None, hidden=False):
        self.meta, self.entries, self.hidden = meta, entries, hidden
        self.name = str(meta.get("name") or meta.get("script") or os.path.splitext(os.path.basename(path))[0])
        self.author = str(meta.get("author") or "Unknown")
        self.version = str(meta.get("version") or "1.0.0")
        if pk is None:
            pk = meta.get("pk") if meta.get("pk") is not None else str(uuid.uuid5(uuid.NAMESPACE_URL, os.path.relpath(path, ARGS.scripts)))
        self.pk = pk
        self.script_id = script_id if script_id is not None else meta.get("scriptId")
        self.homebrew = any(isinstance(e, dict) and (e.get("team") or e.get("ability")) and norm(e.get("id")) not in OFFICIAL for e in entries)
    def summary(self):
        return {"name": self.name, "author": self.author, "pk": self.pk, "scriptId": self.script_id, "version": self.version,
                "type": "full", "versions": [self.version], "homebrewCharacters": self.homebrew}
    def detail(self):
        roles = []
        for e in self.entries:
            rid = norm(e if isinstance(e, str) else e.get("id", ""))
            if rid in OFFICIAL and not (isinstance(e, dict) and e.get("team")):
                roles.append(OFFICIAL[rid])
            elif isinstance(e, dict) and e.get("name"):
                roles.append(homebrew_role(e))
        return {"script": self.name, "pk": self.pk, "scriptId": self.script_id, "logo": self.meta.get("logo"),
                "version": self.version, "author": self.author, "type": "full", "roles": roles,
                "bootlegger": self.meta.get("bootlegger") or None,
                "firstNight": order(self.meta.get("firstNight")), "otherNight": order(self.meta.get("otherNight"))}

OFFICIAL, SCRIPTS = roles_by_id(), []
if ARGS.scripts:
    for f in sorted(glob.glob(os.path.join(ARGS.scripts, "**", "*.json"), recursive=True)):
        try:
            data = json.load(open(f, encoding="utf-8-sig"))
        except Exception:
            continue
        parsed = parse_script(data)
        if parsed:
            SCRIPTS.append(Script(f, parsed[0], parsed[1]))
    print(f"Indexed {len(SCRIPTS)} scripts from {ARGS.scripts}")
    if not OFFICIAL:
        print("WARNING: no role lists found under api/roles/type - official roles can't be resolved")

CUSTOM_DIR = os.path.join(ROOT, "_custom_scripts")
NEXT_ID = [900000]
def add_custom(raw, pk=None, sid=None):
    parsed = parse_script(raw)
    if not parsed:
        return None
    if pk is None:
        pk = sid = NEXT_ID[0]; NEXT_ID[0] += 1
        os.makedirs(CUSTOM_DIR, exist_ok=True)
        json.dump({"pk": pk, "scriptId": sid, "script": raw}, open(os.path.join(CUSTOM_DIR, f"{pk}.json"), "w", encoding="utf8"), ensure_ascii=False)
    sc = Script(None, parsed[0], parsed[1], pk=pk, script_id=sid, hidden=True)
    SCRIPTS.append(sc)
    return sc

for f in sorted(glob.glob(os.path.join(CUSTOM_DIR, "*.json"))):
    try:
        d = json.load(open(f, encoding="utf8"))
        add_custom(d["script"], d["pk"], d["scriptId"])
        NEXT_ID[0] = max(NEXT_ID[0], int(d["pk"]) + 1)
    except Exception:
        pass

def search_scripts(q, homebrew=True):
    q = q.strip().lower()
    hits = [s for s in SCRIPTS if not s.hidden and (q in s.name.lower() or q in s.author.lower()) and (homebrew or not s.homebrew)]
    hits.sort(key=lambda s: (not s.name.lower().startswith(q), s.name.lower()))
    return [s.summary() for s in hits[:24]]

class H(SimpleHTTPRequestHandler):
    def json(self, obj, local=True):
        data = json.dumps(obj).encode()
        if local:
            for a, b in REWRITE:
                data = data.replace(a, b)
        self.reply(200, data, "application/json")

    def proxy(self, method, body=b""):
        if not ARGS.proxy:
            return False
        h = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
        if body:
            h["Content-Type"] = self.headers.get("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(urllib.request.Request(ARGS.upstream + self.path, data=body or None, method=method, headers=h), timeout=15) as r:
                self.reply(r.status, r.read(), r.headers.get("Content-Type", "application/json"))
        except urllib.error.HTTPError as e:
            self.reply(e.code, e.read(), e.headers.get("Content-Type", "application/json"))
        except Exception:
            self.reply(502, b'{"error":"upstream unreachable"}', "application/json")
        return True

    def do_GET(self):
        path = urllib.parse.unquote(urllib.parse.urlsplit(self.path).path)
        full = os.path.normpath(os.path.join(ROOT, path.lstrip("/")))
        if not full.startswith(ROOT):
            return self.reply(403, b"forbidden", "text/plain")
        is_api = path.startswith("/api/")

        if is_api:
            m = re.match(r"^/api/scripts/search/(.*)$", path)
            if m and any(not x.hidden for x in SCRIPTS):
                qs = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                res = search_scripts(m.group(1), qs.get("homebrew", ["true"])[0].lower() != "false")
                if res or not ARGS.proxy:
                    return self.json(res)
            elif m and self.proxy("GET"):
                return
            m = re.match(r"^/api/scripts/by-pk/([^/]+)$", path)
            if m and not os.path.isfile(full):
                s = next((s for s in SCRIPTS if str(s.pk) == m.group(1)), None)
                if s:
                    return self.json(s.detail())
            m = re.match(r"^/api/scripts/by-script-id/(\d+)/versions(?:/([^/]+))?$", path)
            if m and not os.path.isfile(full):
                same = [s for s in SCRIPTS if str(s.script_id) == m.group(1)]
                if same and m.group(2) is None:
                    return self.json(sorted({s.version for s in same}, reverse=True))
                s = next((s for s in same if s.version == m.group(2) or m.group(2) == "latest"), None)
                if s:
                    return self.json(s.detail())
            m = re.match(r"^/api/scripts/([^/]+)/versions/[^/]+$", path)
            if m and not os.path.isfile(full):
                s = next((s for s in SCRIPTS if s.name.lower() == m.group(1).lower()), None)
                if s:
                    return self.json(s.detail())

        if path.rstrip("/") == "/api/roles" and not os.path.isfile(os.path.join(ROOT, "api", "roles", "index.html")):
            allr, seen = [], set()                     # "all roles" was never archived: build it from the per-type lists
            for t in TYPES:
                try:
                    for r in json.load(open(os.path.join(ROOT, "api", "roles", "type", t), encoding="utf8")):
                        if r.get("id") not in seen:
                            seen.add(r.get("id")); allr.append(r)
                except Exception:
                    pass
            return self.json(allr)
        if os.path.isdir(full):
            full = os.path.join(full, "index.html")
        if not os.path.isfile(full):
            if is_api and self.proxy("GET"):
                return
            if is_api or os.path.splitext(path)[1]:
                return self.reply(404, b'{"error":"not archived"}', "application/json")
            full = os.path.join(ROOT, "index.html")          # SPA fallback
            if not os.path.isfile(full):
                return self.reply(404, b"index.html is missing from the backup - run harvest_missing.js", "text/plain")
        data = open(full, "rb").read()
        ext = os.path.splitext(full)[1].lower()
        ctype = "application/json" if is_api else (mimetypes.guess_type(full)[0] or "application/octet-stream")
        if is_api or ext in TEXT:
            for a, b in REWRITE:
                data = data.replace(a, b)
        self.reply(200, data, ctype)

    def reply(self, code, data, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        path = urllib.parse.urlsplit(self.path).path
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n) if n else b""
        with open(os.path.join(ROOT, "post_log.txt"), "a", encoding="utf8") as lf:   # share this if something still fails
            lf.write(f"{datetime.datetime.now().isoformat()} POST {path} {body[:600]!r}\n")
        if path.rstrip("/") == "/api/roles/bulk":
            try:
                data = json.loads(body or b"null")
            except Exception:
                data = None
            def pick(x):                              # the request is the list of ids, possibly wrapped in an object
                if isinstance(x, list): return x
                if isinstance(x, dict):
                    lists = [v for v in x.values() if isinstance(v, list)]
                    return max(lists, key=len) if lists else []
                return []
            ids = [str(i["id"]) if isinstance(i, dict) and "id" in i else str(i) for i in pick(data)]
            roles = roles_by_id()                    # app expects {roles: [one per requested id, in order], missing: [ids]}
            found = [roles.get(norm(i)) for i in ids]
            return self.json({"roles": found, "missing": [i for i, r in zip(ids, found) if r is None]})
        if path.rstrip("/") == "/api/scripts/upload-custom":
            try:
                data = json.loads(body or b"null")
            except Exception:
                data = None
            cands = [data] if isinstance(data, list) else (list(data.values()) if isinstance(data, dict) else [])
            sc = None
            for c in cands:
                if isinstance(c, str):
                    try: c = json.loads(c)
                    except Exception: continue
                sc = add_custom(c)
                if sc: break
            if not sc:
                return self.reply(400, b'{"error":"could not read script"}', "application/json")
            return self.json({"created": True, "pk": sc.pk, "scriptId": sc.script_id, "version": sc.version,
                              "name": sc.name, "author": sc.author}, local=False)
        if path.startswith("/api/") and self.proxy("POST", body):
            return
        self.reply(404, b"{}", "application/json")   # analytics/auth/etc. fail quietly

    def log_message(self, fmt, *a):
        if "404" in (a[1] if len(a) > 1 else ""):
            sys.stderr.write("404  " + a[0] + "\n")

print(f"Serving {ROOT} at http://localhost:{PORT}" + ("  (proxying unarchived /api/ to " + ARGS.upstream + ")" if ARGS.proxy else ""))
ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
