"""Sends Vesper's progress to zeraphim.tech, and nothing else.   Python 3.8+; needs git signed in to GitHub.

    python publish.py --login          once, typed by the owner: opens a small sign-in box
    python publish.py                  keep sending
    python publish.py --show           print what would be sent; send nothing
    python publish.py --once           send one time

It reads one file, progress_public.json in the folder above this script (or the file given as an argument):
    {"percent": 42, "steps": [["Planning", "done"], ["Production", "now", {"done": 4, "total": 9}], ["Testing", "next"]]}
Sent are the percentage, each step's text and state, and its done/total. Every other field is left out, notes too.
There is no code for pictures or sound.

It is encrypted here with AES-256-GCM, with a key made from the site's login (PBKDF2). Only the time the file last changed
is public. Without a login nothing is sent. The password is never stored or sent; key.json next to this script holds the
key and must stay on this PC. Only the branch status-vesper is written. That limit is in this script: the GitHub sign-in
on this PC could write to the whole repo.   Needs: pip install cryptography"""
import argparse, base64, getpass, hashlib, json, os, secrets, subprocess, sys, tempfile, time

NAME = "vesper"
REPO = "https://github.com/Saucekue/saucekue.github.io.git"
HERE = os.path.dirname(os.path.abspath(__file__))
KEY = os.path.join(HERE, "key.json")
SOURCE = os.path.join(os.path.dirname(HERE), "progress_public.json")
CHECK = 60          # seconds between looks; something is sent only when the file has changed
ROUNDS = 600_000
SALT = "/MvvArd3hK5qh5zzHaEMOw=="
TEST = "FwbvaoxgwQkq2Kej4ZFOnvqGXa9+Kv6KrNKKw0ZR"        # opens only with the right login


def sign_in(user, word):
    """writes key.json and returns True if the login is right"""
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    key = hashlib.pbkdf2_hmac("sha256", f"{user.strip().lower()}\n{word}".encode("utf8"), base64.b64decode(SALT), ROUNDS)
    t = base64.b64decode(TEST)
    try: AESGCM(key).decrypt(t[:12], t[12:], b"site/check")
    except InvalidTag: return False
    with open(KEY, "w") as f:
        json.dump(dict(key=base64.b64encode(key).decode()), f)
    return True


def login():
    import cryptography      # say so now if it is missing, not after the typing
    try:
        import tkinter as tk
        w = tk.Tk()
    except Exception:        # no window possible: ask in the terminal
        print("Sign in with the username and password of zeraphim.tech.\n")
        ok = sign_in(input("Username: "), getpass.getpass("Password (nothing shows while you type): "))
        sys.exit(print("Signed in.") if ok else "That username or password isn't right. Nothing was changed.")
    w.title("Sign in to zeraphim.tech"); w.resizable(False, False); w.attributes("-topmost", True)
    f = tk.Frame(w, padx=24, pady=18); f.pack(); done = []
    tk.Label(f, text="Username").pack(anchor="w"); user = tk.Entry(f, width=34); user.pack(pady=(2, 10))
    tk.Label(f, text="Password").pack(anchor="w"); word = tk.Entry(f, width=34, show="\u2022"); word.pack(pady=(2, 4))
    show = tk.BooleanVar(w)
    tk.Checkbutton(f, text="Show password", variable=show,
                   command=lambda: word.config(show="" if show.get() else "\u2022")).pack(anchor="w")
    say = tk.Label(f, text="", wraplength=260, justify="left"); say.pack(anchor="w", pady=6)

    def go(_=None):
        if done: return
        try: ok = sign_in(user.get(), word.get())
        except Exception as e: say.config(text=f"Couldn't save the login: {e}"); return
        if not ok: say.config(text="That username or password isn't right."); return
        done.append(1); word.delete(0, "end"); say.config(text="Signed in. You can close this."); w.after(2500, w.destroy)
    tk.Button(f, text="Sign in", command=go).pack(anchor="e"); w.bind("<Return>", go); user.focus_set(); w.mainloop()
    sys.exit(None if done else "Not signed in. Nothing was changed.")


def count(v):
    return max(0, int(v)) if isinstance(v, (int, float)) else 0


def step(s):
    out = [str(s[0])[:200], s[1] if s[1] in ("done", "now", "next") else "next"]
    if len(s) > 2 and isinstance(s[2], dict) and count(s[2].get("total")):
        out.append(dict(done=count(s[2].get("done")), total=count(s[2]["total"])))
    return out


def read(path):
    """what is sent, and when the file last changed"""
    with open(path, encoding="utf-8-sig") as f:
        d = json.load(f); changed = os.fstat(f.fileno()).st_mtime
    if not isinstance(d.get("percent"), (int, float)): raise ValueError("percent is missing")
    return dict(percent=min(100, count(d["percent"])), steps=[step(s) for s in d.get("steps", [])[:40]]), int(min(changed, time.time()))


def lock(k, data):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    nonce = secrets.token_bytes(12)
    return nonce + AESGCM(base64.b64decode(k)).encrypt(nonce, data, f"{NAME}/state".encode())


def git(folder, *a):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never")   # never pop up a sign-in window
    r = subprocess.run(["git", "-C", folder, *a], capture_output=True, text=True, env=env, timeout=180)
    if r.returncode: raise RuntimeError((r.stderr or r.stdout).strip()[-300:])
    return r.stdout.strip()


def send(folder, state, changed, k, repo):
    data = lock(k, json.dumps(state, ensure_ascii=False).encode("utf8"))
    public = dict(updated=changed, locked=dict(salt=SALT, rounds=ROUNDS, state=hashlib.sha256(data).hexdigest()[:16]))
    with open(os.path.join(folder, "state.bin"), "wb") as f: f.write(data)
    with open(os.path.join(folder, "state.json"), "w") as f: json.dump(public, f)
    git(folder, "add", "-A")
    # A fresh commit without a parent, so the branch never grows. The author is neutral: this is public.
    c = git(folder, "-c", "user.name=progress", "-c", "user.email=progress@users.noreply.github.com",
            "commit-tree", git(folder, "write-tree"), "-m", "progress")
    git(folder, "push", "--force", "--quiet", repo, f"{c}:refs/heads/status-{NAME}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("file", nargs="?", default=SOURCE)
    for o in ("--login", "--show", "--once"): p.add_argument(o, action="store_true")
    p.add_argument("--repo", default=REPO, help=argparse.SUPPRESS)
    a = p.parse_args()
    if a.login: return login()
    if a.show: print(json.dumps(read(a.file)[0], indent=1, ensure_ascii=False)); return
    if not os.path.exists(KEY): sys.exit("Nothing sent: not signed in yet. The owner runs this script with --login first.")
    with tempfile.TemporaryDirectory(prefix="progress-") as folder:
        git(folder, "init", "-q"); last = None
        while True:
            try:
                state, changed = read(a.file)
                with open(KEY) as f: k = json.load(f)["key"]
                if (state, k) != last:
                    send(folder, state, changed, k, a.repo); last = state, k
                    print(time.strftime("%H:%M:%S"), "sent", flush=True)
            except Exception as e:      # PC offline, file being replaced: just try again
                print(time.strftime("%H:%M:%S"), "not sent:", e, flush=True)
                if a.once: sys.exit(1)
            if a.once: return
            time.sleep(CHECK)


if __name__ == "__main__":
    main()
