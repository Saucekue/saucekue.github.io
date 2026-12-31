"""Puts the title, description and one picture of finished films on the Films page of zeraphim.tech.   Python 3.8+; needs git signed in to GitHub.

    python film.py town2 34 --title "My dog sued me" --description about.txt --picture frame.png     add a film, or change it
    python film.py town2 34 --uploaded       it was posted: move it to "Uploaded"
    python film.py town2 34 --ready          move it back
    python film.py town2 34 --delete         take it off the page; only when the owner asks for it
    python film.py town2 --list              what is on the page from this chat

34 is the episode number. --description is a text file (UTF-8). --picture is one good image from the film,
it is made small here. To change something later, give only that part. Only finished films, and no video is sent.
key.json from publish.py --login must be next to this script. The list is encrypted with it before it leaves this PC and
goes to the branch films-<name>; no other branch is touched. Each chat only uses its own name. Needs: pip install cryptography pillow"""
import argparse, base64, io, json, os, re, secrets, subprocess, sys, tempfile, time

REPO = "https://github.com/Saucekue/saucekue.github.io.git"
KEY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "key.json")


def git(folder, *a, raw=False):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never")   # never pop up a sign-in window
    r = subprocess.run(["git", "-C", folder, *a], capture_output=True, env=env, timeout=180)
    if r.returncode: raise RuntimeError((r.stderr or r.stdout).decode(errors="replace").strip()[-300:])
    return r.stdout if raw else r.stdout.decode().strip()


def small_picture(path):
    from PIL import Image
    im = Image.open(path).convert("RGB"); im.thumbnail((540, 960))
    b = io.BytesIO(); im.save(b, "JPEG", quality=82); return b.getvalue()        # a fresh JPEG carries no metadata


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("name", choices=["town", "town2"]); p.add_argument("episode", nargs="?")
    p.add_argument("--title"); p.add_argument("--description", metavar="FILE"); p.add_argument("--picture", metavar="FILE")
    for o in ("--uploaded", "--ready", "--delete", "--list"): p.add_argument(o, action="store_true")
    p.add_argument("--repo", default=REPO, help=argparse.SUPPRESS)
    a = p.parse_args()
    if not a.list and not re.fullmatch(r"[a-z0-9-]{1,40}", a.episode or ""): p.error("give the episode number")
    if not a.list and (bool(a.title or a.description or a.picture) + a.uploaded + a.ready + a.delete) != 1: p.error("give the text or picture, or one of --uploaded, --ready, --delete")
    if not os.path.exists(KEY): sys.exit("Nothing sent: not logged in on this PC yet. The owner runs publish.py --login first.")
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    with open(KEY) as f: box = AESGCM(base64.b64decode(json.load(f)["key"]))
    branch = f"refs/heads/films-{a.name}"

    def lock(data, label):
        nonce = secrets.token_bytes(12); return nonce + box.encrypt(nonce, data, f"{a.name}/{label}".encode())
    with tempfile.TemporaryDirectory(prefix="films-") as folder:
        git(folder, "init", "-q"); films = {}
        old = git(folder, "ls-remote", a.repo, branch).split("\t")[0]
        if old:
            git(folder, "fetch", "-q", "--depth", "1", a.repo, branch)
            git(folder, "checkout", "-q", "FETCH_HEAD", "--", ".")
            with open(os.path.join(folder, "films.bin"), "rb") as f: b = f.read()
            films = json.loads(box.decrypt(b[:12], b[12:], f"{a.name}/films".encode()))
        if a.list:
            for k, f in films.items(): print(k, "uploaded" if f["uploaded"] else "ready", "picture" if f.get("picture") else "no picture", f["title"], sep=" | ")
            return
        now, film = int(time.time() * 1000), films.get(a.episode)
        if a.title or a.description or a.picture:
            about = film and film["description"]
            if a.description:
                with open(a.description, encoding="utf-8-sig") as f: about = f.read().strip()[:5000]
            title = (a.title or (film or {}).get("title") or "").strip()[:200]
            if not title or not about: sys.exit("Nothing sent: a film needs a title and a description.")
            films[a.episode] = dict(title=title, description=about, added=film["added"] if film else now, uploaded=film["uploaded"] if film else None,
                                    changed=film["changed"] if film else now, picture=(film or {}).get("picture"))
            if a.picture:
                try: small = small_picture(a.picture)
                except Exception as e: sys.exit(f"Nothing sent: can't read that picture: {e}")
                new = films[a.episode]["picture"] = secrets.token_hex(8)
                with open(os.path.join(folder, new + ".bin"), "wb") as f: f.write(lock(small, "picture"))
        elif not film: sys.exit("Nothing sent: that episode isn't on the page.")
        elif a.delete: del films[a.episode]
        else: film.update(uploaded=now if a.uploaded else None, changed=now)
        with open(os.path.join(folder, "films.bin"), "wb") as f: f.write(lock(json.dumps(films, ensure_ascii=False).encode("utf8"), "films"))
        keep = {"films.bin"} | {f"{f['picture']}.bin" for f in films.values() if f.get("picture")}
        for n in os.listdir(folder):
            if n.endswith(".bin") and n not in keep: os.remove(os.path.join(folder, n))      # pictures nobody uses any more
        git(folder, "add", "-A")
        # A fresh commit without a parent, so old versions don't pile up. The author is neutral: this is public.
        c = git(folder, "-c", "user.name=progress", "-c", "user.email=progress@users.noreply.github.com",
                "commit-tree", git(folder, "write-tree"), "-m", "films")
        git(folder, "push", "-q", f"--force-with-lease={branch}:{old}", a.repo, f"{c}:{branch}")
    print("Done. The page shows it within about 5 minutes.")


if __name__ == "__main__":
    try: main()
    except RuntimeError as e: sys.exit(f"Not done: {e}")
