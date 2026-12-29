"""Sends one chat's progress to zeraphim.tech.   Python 3.8+, no packages; needs git signed in to GitHub.

    python publish.py town2 http://localhost:8738          keep sending
    python publish.py town2 http://localhost:8738 --show   print what would be sent, send nothing
    python publish.py town2 page.txt                       take the address from the first line of a file

The file is read again every time, so when a new episode has its own port, changing that line is enough.

Reads <page>/state, the same data the local progress page shows. Only the title, the "now" line, the steps and the
frame counts leave this PC: no pictures, no file names. The result is one small file on the branch status-<name>,
replaced each time. No other branch is ever touched, and nothing in the project folder is read or written."""
import argparse, html, json, os, re, subprocess, sys, tempfile, time, urllib.request

REPO = "https://github.com/Saucekue/saucekue.github.io.git"
CHECK, HEARTBEAT = 60, 300           # seconds between looks; longest silence while nothing changes


def get(url):
    with urllib.request.urlopen(url, timeout=15) as r:
        return r.read().decode("utf8")


def count(v):
    return max(0, int(v)) if isinstance(v, (int, float)) else 0


def address(page):
    if not page.startswith("http"):
        with open(page, encoding="utf-8-sig") as f:
            page = f.readline().strip()
    if not re.match(r"http://(localhost|127\.0\.0\.1)(:\d+)?(/|$)", page):
        raise ValueError(f"not a page on this PC: {page!r}")
    return page.rstrip("/")


def read(page):
    page = address(page)
    d = json.loads(get(page + "/state"))
    title = d.get("title")
    if not title:
        m = re.search(r"<title>(.*?)</title>", get(page + "/"), re.S | re.I)
        title = html.unescape(m[1]).strip() if m else ""
    steps = [[str(s[0])[:200], s[1] if s[1] in ("done", "now", "next") else "next"] for s in d.get("steps", [])[:40]]
    return dict(title=str(title)[:120], now=str(d.get("now") or "")[:400], steps=steps,
                frames=count(d.get("frames")), total=count(d.get("total")), left=count(d.get("left")) or None)


def git(folder, *a):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never")   # never pop up a sign-in window
    r = subprocess.run(["git", "-C", folder, *a], capture_output=True, text=True, env=env, timeout=120)
    if r.returncode:
        raise RuntimeError((r.stderr or r.stdout).strip()[-300:])
    return r.stdout.strip()


def send(folder, name, state, repo):
    with open(os.path.join(folder, "state.json"), "w", encoding="utf8") as f:
        json.dump(state, f, ensure_ascii=False)
    git(folder, "add", "state.json")
    tree = git(folder, "write-tree")
    # A fresh commit without a parent, so the branch never grows. The author is neutral: this is public.
    c = git(folder, "-c", "user.name=progress", "-c", "user.email=progress@users.noreply.github.com",
            "commit-tree", tree, "-m", "progress")
    git(folder, "push", "--force", "--quiet", repo, f"{c}:refs/heads/status-{name}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("name", choices=["town", "town2"]); p.add_argument("page", help="address of the progress page, or a file holding it")
    p.add_argument("--show", action="store_true"); p.add_argument("--once", action="store_true")
    p.add_argument("--repo", default=REPO, help=argparse.SUPPRESS)
    a = p.parse_args(); page = a.page
    if a.show:
        print(json.dumps(read(page), indent=1, ensure_ascii=False)); return
    with tempfile.TemporaryDirectory(prefix="progress-") as folder:
        git(folder, "init", "-q"); last, sent = None, 0
        while True:
            try:
                s = read(page); key = {k: v for k, v in s.items() if k != "left"}
                if key != last or time.time() - sent > HEARTBEAT:
                    send(folder, a.name, dict(s, updated=int(time.time())), a.repo); last, sent = key, time.time()
                    print(time.strftime("%H:%M:%S"), "sent", flush=True)
            except Exception as e:      # page closed, PC offline: the site says how old its news is, so just try again
                print(time.strftime("%H:%M:%S"), "not sent:", e, flush=True)
                if a.once: sys.exit(1)
            if a.once: return
            time.sleep(CHECK)


if __name__ == "__main__":
    main()
