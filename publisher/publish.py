"""Sends one chat's progress to zeraphim.tech.   Python 3.8+; needs git signed in to GitHub.

    python publish.py --login                    once per PC, typed by the owner in their own terminal window
    python publish.py town2 settings.json        keep sending
    python publish.py town2 settings.json --show    print what would be sent; send nothing
    python publish.py town2 settings.json --once    send one time

settings.json, read again on every round, so a new episode only needs new lines here:
    {"page": "http://localhost:8738",            the local progress page; its /state is read
     "frames": "D:/.../ep16_final_frames",       optional: folder with finished frames, the newest one is sent
     "voice": "C:/.../voiceover_final.wav"}      optional: the narrator alone, NEVER a mix with songs

A step in /state is [text, "done"|"now"|"next"], and may have a third part with its own progress, every field optional:
    ["Animate all shots", "now", {"done": 34, "total": 83, "unit": "shots", "note": "Bean climbs the wall"}]

Everything is locked: the title, the "now" line, the steps, the frame counts, the newest frame (made small) and the voice
are encrypted here with AES-256-GCM, with a key made from the site's login (PBKDF2), and only leave this PC like that. Only
the time of the last update is public. Until somebody has logged in on this PC nothing is sent. The password itself is never stored or sent;
key.json next to this script holds the key and must stay on this PC.
File names are never sent. Everything goes to the branch status-<name>, replaced each time; no other branch is touched
and project files are only read. Needs: pip install cryptography pillow imageio-ffmpeg"""
import argparse, base64, getpass, hashlib, html, io, json, os, re, secrets, subprocess, sys, tempfile, time, urllib.request

REPO = "https://github.com/Saucekue/saucekue.github.io.git"
KEY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "key.json")
CHECK, HEARTBEAT, PICTURE = 60, 300, 180     # seconds between looks, longest silence, time between pictures
ROUNDS = 600_000
SALT = "/MvvArd3hK5qh5zzHaEMOw=="        # the same on both PCs, so one login on the site opens both chats
TEST = "FwbvaoxgwQkq2Kej4ZFOnvqGXa9+Kv6KrNKKw0ZR"        # opens only with the right login
QUIET = {"creationflags": 0x00004000} if os.name == "nt" else {}      # below normal priority, the render goes first


def login():
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    print("Log in with the username and password of zeraphim.tech.\n")
    user = input("Username: ").strip().lower()
    word = getpass.getpass("Password (nothing shows while you type): ")
    key = hashlib.pbkdf2_hmac("sha256", f"{user}\n{word}".encode("utf8"), base64.b64decode(SALT), ROUNDS)
    t = base64.b64decode(TEST)
    try: AESGCM(key).decrypt(t[:12], t[12:], b"site/check")
    except Exception: sys.exit("That username or password isn't right. Nothing was changed.")
    with open(KEY, "w") as f:
        json.dump(dict(key=base64.b64encode(key).decode()), f)
    print("Done. This PC can now send its progress.")


def load_settings(path):
    with open(path, encoding="utf-8-sig") as f:
        s = json.load(f)
    if not re.match(r"http://(localhost|127\.0\.0\.1)(:\d+)?/?$", s.get("page", "")):
        raise ValueError(f"not a page on this PC: {s.get('page')!r}")
    s["page"] = s["page"].rstrip("/")
    return s


def get(url):
    with urllib.request.urlopen(url, timeout=15) as r:
        return r.read().decode("utf8")


def count(v):
    return max(0, int(v)) if isinstance(v, (int, float)) else 0


def step(s):
    out = [str(s[0])[:200], s[1] if s[1] in ("done", "now", "next") else "next"]
    if len(s) > 2 and isinstance(s[2], dict):
        p = {k: count(s[2].get(k)) for k in ("done", "total")}
        p.update({k: str(s[2].get(k) or "")[:n] for k, n in (("unit", 30), ("note", 120))})
        out.append({k: v for k, v in p.items() if v or k == "done"})
    return out


def read(page):
    d = json.loads(get(page + "/state"))
    title = d.get("title")
    if not title:
        m = re.search(r"<title>(.*?)</title>", get(page + "/"), re.S | re.I)
        title = html.unescape(m[1]).strip() if m else ""
    steps = [step(s) for s in d.get("steps", [])[:40]]
    return dict(title=str(title)[:120], now=str(d.get("now") or "")[:400], steps=steps,
                frames=count(d.get("frames")), total=count(d.get("total")), left=count(d.get("left")) or None)


def newest_frame(folder):
    """newest picture that has been finished for a few seconds"""
    ready = time.time() - 8
    f = [(e.stat().st_mtime, e.path) for e in os.scandir(folder) if e.name.lower().endswith((".png", ".jpg"))]
    return max((x for x in f if x[0] < ready), default=(0, None))[1]


def small_picture(path):
    from PIL import Image
    im = Image.open(path).convert("RGB"); im.thumbnail((540, 960))
    b = io.BytesIO(); im.save(b, "JPEG", quality=80); return b.getvalue()        # a fresh JPEG carries no metadata


def small_voice(path):
    import imageio_ffmpeg
    r = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-threads", "1", "-i", path, "-map", "0:a", "-map_metadata", "-1",
                        "-ac", "1", "-b:a", "64k", "-f", "mp3", "-"], capture_output=True, timeout=300, **QUIET)
    if r.returncode: raise RuntimeError(r.stderr.decode(errors="replace")[-200:])
    return r.stdout


class Locked:
    """the encrypted files, made again only when their source has changed"""
    def __init__(self, name): self.name, self.src, self.out, self.time = name, {}, {}, {}

    def update(self, settings, state):
        with open(KEY) as f: k = json.load(f)["key"]
        for kind, find, shrink in (("shot", newest_frame, small_picture), ("voice", lambda p: p, small_voice)):
            path = settings.get("frames" if kind == "shot" else "voice")
            if not path:
                self.out.pop(kind, None); self.src.pop(kind, None); continue
            try:
                if kind == "shot" and self.src.get(kind, [None])[0] == path and time.time() - self.time.get(kind, 0) < PICTURE: continue
                p = find(path)
                if not p: self.out.pop(kind, None); self.src.pop(kind, None); continue
                mark = [path, p, os.path.getmtime(p), k]
                if self.src.get(kind) == mark: continue
                self.out[kind] = self.lock(k, kind, shrink(p)); self.src[kind] = mark; self.time[kind] = time.time()
            except Exception as e:
                self.out.pop(kind, None); self.src.pop(kind, None)
                print(time.strftime("%H:%M:%S"), f"{kind} left out:", e, flush=True)
        self.out["state"] = self.lock(k, "state", json.dumps(state, ensure_ascii=False).encode("utf8"))
        return dict(salt=SALT, rounds=ROUNDS, **{n: hashlib.sha256(b).hexdigest()[:16] for n, b in self.out.items()})

    def lock(self, k, kind, data):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        nonce = secrets.token_bytes(12)
        return nonce + AESGCM(base64.b64decode(k)).encrypt(nonce, data, f"{self.name}/{kind}".encode())


def git(folder, *a):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never")   # never pop up a sign-in window
    r = subprocess.run(["git", "-C", folder, *a], capture_output=True, text=True, env=env, timeout=180)
    if r.returncode:
        raise RuntimeError((r.stderr or r.stdout).strip()[-300:])
    return r.stdout.strip()


def send(folder, name, state, files, repo):
    want = {"state.json": json.dumps(state, ensure_ascii=False).encode("utf8"), **{k + ".bin": v for k, v in files.items()}}
    for n in ("state.json", "state.bin", "shot.bin", "voice.bin"):
        p = os.path.join(folder, n)
        if n in want:
            with open(p, "wb") as f: f.write(want[n])
        elif os.path.exists(p): os.remove(p)
    git(folder, "add", "-A")
    tree = git(folder, "write-tree")
    # A fresh commit without a parent, so the branch never grows. The author is neutral: this is public.
    c = git(folder, "-c", "user.name=progress", "-c", "user.email=progress@users.noreply.github.com",
            "commit-tree", tree, "-m", "progress")
    git(folder, "push", "--force", "--quiet", repo, f"{c}:refs/heads/status-{name}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("name", nargs="?", choices=["town", "town2"]); p.add_argument("settings", nargs="?")
    p.add_argument("--login", action="store_true")
    p.add_argument("--show", action="store_true"); p.add_argument("--once", action="store_true")
    p.add_argument("--repo", default=REPO, help=argparse.SUPPRESS)
    a = p.parse_args()
    if a.login: return login()
    if not a.settings: p.error("give the chat's name and the settings file")
    if a.show:
        s = load_settings(a.settings); print("STEPS:", json.dumps(read(s["page"]), indent=1, ensure_ascii=False))
        print("FILES:", json.dumps(dict(logged_in=os.path.exists(KEY), voice=s.get("voice"),
                                         picture=newest_frame(s["frames"]) if s.get("frames") else None), indent=1)); return
    if not os.path.exists(KEY): sys.exit("Nothing sent: not logged in on this PC yet. The owner runs publish.py --login first.")
    locked = Locked(a.name)
    with tempfile.TemporaryDirectory(prefix="progress-") as folder:
        git(folder, "init", "-q"); last, sent = None, 0
        while True:
            try:
                s = load_settings(a.settings); d = read(s["page"]); lock = locked.update(s, d)
                key = [{k: v for k, v in d.items() if k != "left"}, lock.get("shot"), lock.get("voice")]
                if key != last or time.time() - sent > HEARTBEAT:
                    send(folder, a.name, dict(updated=int(time.time()), locked=lock), locked.out, a.repo); last, sent = key, time.time()
                    print(time.strftime("%H:%M:%S"), "sent", *locked.out, flush=True)
            except Exception as e:      # page closed, PC offline: the site says how old its news is, so just try again
                print(time.strftime("%H:%M:%S"), "not sent:", e, flush=True)
                if a.once: sys.exit(1)
            if a.once: return
            time.sleep(CHECK)


if __name__ == "__main__":
    main()
