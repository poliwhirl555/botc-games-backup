#!/usr/bin/env python3
"""Checks the BOTC backup through the running local server.
Start serve_botc.py first, then:  python check_backup.py [folder] [port]"""
import sys, os, json, re, urllib.request, urllib.parse

ROOT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else ".")
BASE = f"http://localhost:{sys.argv[2] if len(sys.argv) > 2 else 8000}"
bad = 0

def get(path):
    try:
        with urllib.request.urlopen(BASE + path, timeout=10) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, b""
    except Exception as e:
        return 0, str(e).encode()

def check(path, want_json=True):
    global bad
    code, body = get(path)
    note = ""
    if code == 200 and want_json:
        try:
            d = json.loads(body); note = f"{len(d)} items" if isinstance(d, (list, dict)) else "ok"
        except Exception:
            code, note = -1, "NOT valid JSON"
    flag = "ok  " if code == 200 else "FAIL"
    if code != 200: bad += 1
    print(f"{flag} {code:>3} {path} {note}")
    return body if code == 200 else None

print("== app files")
for p in ["/", "/index.html", "/town.html", "/sw.js", "/manifest.json"]:
    check(p, want_json=False)

print("\n== role data the app loads")
imgs = set()
for t in ["townsfolk", "outsider", "minion", "demon", "fabled", "loric", "traveller"]:
    b = check(f"/api/roles/type/{t}")
    if b: imgs |= set(re.findall(r"/_external/cdn\.botc\.games/[^\"'\\\s<>)]+", b.decode("utf8", "ignore")))
check("/api/roles/night-order")
for s in ["Trouble%20Brewing", "Bad%20Moon%20Rising", "Sects%20and%20Violets"]:
    b = check(f"/api/scripts/{s}/versions/latest")
    if b: imgs |= set(re.findall(r"/_external/cdn\.botc\.games/[^\"'\\\s<>)]+", b.decode("utf8", "ignore")))

print(f"\n== {len(imgs)} icon files referenced by that data")
missing = [u for u in sorted(imgs) if not os.path.isfile(os.path.join(ROOT, urllib.parse.unquote(u.lstrip("/"))))]
print(f"missing on disk: {len(missing)}")
for u in missing[:25]: print("   ", u)
print("\nRESULT:", "everything above is OK" if not bad and not missing else f"{bad} endpoint problem(s), {len(missing)} missing image(s)")
