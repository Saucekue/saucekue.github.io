// Shared by both pages: the sign-in, small helpers and the town in the header.
const LOGIN = {salt: "/MvvArd3hK5qh5zzHaEMOw==", rounds: 600000, test: "FwbvaoxgwQkq2Kej4ZFOnvqGXa9+Kv6KrNKKw0ZR"};      // opens only with the right login
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
function span(s) {
  const m = Math.max(1, Math.round(s / 60)), h = Math.floor(m / 60), d = Math.floor(h / 24);
  return d ? `${d} d ${h % 24} h` : h ? `${h} h ${m % 60} min` : `${m} min`;
}


// Everything arrives encrypted (AES-GCM). After one login this browser keeps the key made from it, in a form
// that can be used but not read out; the password itself is never kept.
const $ = q => document.querySelector(q), bytes = s => Uint8Array.from(atob(s), c => c.charCodeAt(0));
let key = null;
function store(mode, run) {
  return new Promise((ok, no) => {
    const o = indexedDB.open("town", 1); o.onupgradeneeded = () => o.result.createObjectStore("keys"); o.onerror = () => no(o.error);
    o.onsuccess = () => { const q = run(o.result.transaction("keys", mode).objectStore("keys")); q.onsuccess = () => ok(q.result); q.onerror = () => no(q.error); };
  }).catch(() => null);      // private windows may not allow it: then the login lasts until the tab closes
}
const cipher = (label, data) => [{name: "AES-GCM", iv: data.slice(0, 12), additionalData: new TextEncoder().encode(label)}, data.slice(12)];
async function keyFrom(user, password, may = ["decrypt"]) {
  const raw = await crypto.subtle.importKey("raw", new TextEncoder().encode(user.trim().toLowerCase() + "\n" + password), "PBKDF2", false, ["deriveKey"]);
  return crypto.subtle.deriveKey({name: "PBKDF2", hash: "SHA-256", salt: bytes(LOGIN.salt), iterations: LOGIN.rounds}, raw, {name: "AES-GCM", length: 256}, false, may);
}
async function fits(k) {
  const [how, data] = cipher("site/check", bytes(LOGIN.test));
  try { await crypto.subtle.decrypt(how, k, data); return true; } catch { return false; }
}

// The town in the header: this many windows are lit.
function town(lit) {
  const H = [[0,90,62,0],[84,70,92,1],[150,104,54,0],[250,66,80,1],[312,96,60,0],[404,74,100,1],[474,88,66,0],[561,68,128,2],[628,92,64,0],[716,72,94,1],[784,104,56,0],[884,68,84,1],[948,96,62,0],[1040,72,98,1],[1108,92,58,0]];
  let shapes = "", spots = [];
  for (const [x, w, h, roof] of H) {
    const y = 150 - h;
    shapes += `<path d="M${x} 150V${y}${roof === 1 ? `h${w}` : `l${w / 2} -${roof ? 22 : 24}l${w / 2} ${roof ? 22 : 24}`}V150z"/>`;
    for (let r = y + 14; r < 128; r += 24) for (let c = x + 13; c < x + w - 18; c += 23) spots.push([c, r]);
  }
  // spread the lights over the whole town, starting near the middle so phones see them too
  spots = spots.map((p, i) => [p, (i * 37) % 101 / 101 + Math.abs(p[0] - 600) / 500]).sort((p, q) => p[1] - q[1]).map(p => p[0]);
  document.querySelector("#town").innerHTML = shapes + spots.map(([x, y], i) => `<rect class="w${i < lit ? " on" : ""}" x="${x}" y="${y}" width="11" height="13" rx="2"/>`).join("");
}

// Calls ready() once at the start, signed in or not, and again after somebody signs in.
async function signIn(ready) {
  $("#lock").addEventListener("submit", async e => {
    e.preventDefault(); const b = $("#lock button"); b.disabled = true; $("#say").textContent = "Signing in…";
    const k = await keyFrom($("#user").value, $("#pw").value);
    if (await fits(k)) { key = k; $("#pw").value = $("#say").textContent = ""; await store("readwrite", s => s.put(k, "key")); ready(); }
    else $("#say").textContent = "That username or password isn't right.";
    b.disabled = false;
  });
  $("#bye").addEventListener("click", async () => { await store("readwrite", s => s.clear()); location.reload(); });
  if (window.isSecureContext) { const k = await store("readonly", s => s.get("key")); if (k && await fits(k)) key = k; }
  else {
    const a = el("a", "", "Open the secure page"); a.href = "https://" + location.host + location.pathname;
    $("#say").replaceChildren(a, " to sign in. Signing in is switched off on this one."); for (const x of $("#lock").elements) x.disabled = true;
  }
  ready();
}
