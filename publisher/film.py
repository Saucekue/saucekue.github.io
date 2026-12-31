"""Puts one finished film on the Films page of zeraphim.tech.   Python 3.8+; key.json from publish.py --login must be next to it.

    python film.py town2 34 "D:/.../film_with_song.mp4" --title "My dog sued me" --description about.txt
    python film.py --list                    what is on the page and how much room is left
    python film.py town2 34 --uploaded       move a film to "Uploaded" after it was posted

Only the finished film with the music, in full quality: no drafts, no version without music, no small phone copy.
34 is the episode number. Sending the same number again replaces the old file. --description is a text file (UTF-8).
The film goes to private storage, not into the public repo. Deleting is done by the owner on the page.
Needs: pip install cryptography imageio-ffmpeg"""
import argparse, base64, json, os, re, subprocess, sys, time, urllib.error, urllib.request

API = "@@API@@"
FILMS = "@@FILMS@@"        # the films key, locked with the site's login
KEY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "key.json")
QUIET = {"creationflags": 0x00004000} if os.name == "nt" else {}


def films_key():
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    if not os.path.exists(KEY): sys.exit("Nothing sent: not logged in on this PC yet. The owner runs publish.py --login first.")
    with open(KEY) as f: k = base64.b64decode(json.load(f)["key"])
    b = base64.b64decode(FILMS)
    return AESGCM(k).decrypt(b[:12], b[12:], b"site/films").decode()


def ask(key, method, path, data=None, tries=1):
    raw = isinstance(data, bytes)
    body = data if raw or data is None else json.dumps(data).encode("utf8")
    for i in range(tries):
        try:
            r = urllib.request.Request(API + path, data=body, method=method, headers={
                "Authorization": "Bearer " + key, "User-Agent": "film-upload/1",
                "Content-Type": "application/octet-stream" if raw else "application/json"})
            with urllib.request.urlopen(r, timeout=600) as a: return json.load(a)
        except urllib.error.HTTPError as e:
            try: why = json.load(e)["error"]
            except Exception: why = str(e)
            if e.code < 500 or e.code == 507 or i == tries - 1: raise RuntimeError(why)
        except OSError as e:
            if i == tries - 1: raise RuntimeError(f"no connection: {e}")
        time.sleep(5 * (i + 1))


def look(path):
    """refuses a film without sound, returns a small picture for the page"""
    import imageio_ffmpeg
    exe = imageio_ffmpeg.get_ffmpeg_exe()
    info = subprocess.run([exe, "-hide_banner", "-i", path], capture_output=True, timeout=60, **QUIET).stderr.decode(errors="replace")
    if "Video:" not in info: sys.exit("Nothing sent: this is not a video.")
    if "Audio:" not in info: sys.exit("Nothing sent: this film has no sound. Send the finished one with the music.")
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", info)
    at = min(2.0, (int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])) / 2) if m else 0
    r = subprocess.run([exe, "-v", "error", "-ss", str(at), "-i", path, "-frames:v", "1", "-vf", "scale=540:-2", "-q:v", "4", "-f", "mjpeg", "-"],
                       capture_output=True, timeout=120, **QUIET)
    return base64.b64encode(r.stdout).decode() if r.returncode == 0 and r.stdout else None


def send(key, a):
    with open(a.description, encoding="utf-8-sig") as f: about = f.read()
    size, poster = os.path.getsize(a.film), look(a.film)
    up = ask(key, "POST", "/films", dict(id=f"{a.chat}-{a.episode}", title=a.title, description=about, size=size), 3)
    parts = []
    try:
        with open(a.film, "rb") as f:
            while True:
                piece = f.read(up["part"])
                if not piece: break
                parts.append(ask(key, "PUT", f"/upload/{up['version']}/{len(parts) + 1}", piece, 5))
                print(f"{100 * f.tell() // size}% sent", flush=True)
        done = ask(key, "POST", f"/upload/{up['version']}", dict(parts=parts, poster=poster))
    except BaseException:
        try: ask(key, "DELETE", f"/upload/{up['version']}")
        except Exception: pass
        raise
    print("The film is on the page" + (" and replaced the old one." if done["replaced"] else "."))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("chat", nargs="?", choices=["town", "town2"]); p.add_argument("episode", nargs="?"); p.add_argument("film", nargs="?")
    p.add_argument("--title"); p.add_argument("--description", metavar="FILE")
    p.add_argument("--uploaded", action="store_true"); p.add_argument("--list", action="store_true")
    a = p.parse_args()
    try:
        if a.list:
            d = ask(films_key(), "GET", "/films", tries=3)
            for f in d["films"]: print(f["id"], "uploaded" if f["uploaded"] else "ready", f"{f['size'] / 1e6:.0f} MB", f["title"], sep=" | ")
            print(f"{d['used'] / 1e9:.1f} of {d['cap'] / 1e9:.1f} GB used"); return
        if not a.chat or not a.episode: p.error("give the chat's name and the episode number")
        if a.uploaded: ask(films_key(), "PATCH", f"/films/{a.chat}-{a.episode}", dict(uploaded=True), 3); print("Moved to Uploaded."); return
        if not (a.film and a.title and a.description): p.error("give the film, --title and --description")
        send(films_key(), a)
    except RuntimeError as e: sys.exit(f"Not done: {e}")


if __name__ == "__main__":
    main()
