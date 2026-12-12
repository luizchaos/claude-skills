---
name: "evernote-public-notes-audit"
description: "List notes in an Evernote notebook shared by link (public) and, after asking, make all or some of them private. Triggers in English or Portuguese (notas públicas, privar notas, caderno)."
---

# Audit and restrict public notes in an Evernote notebook

Use when the user asks which notes in a notebook are public / shared by link, and optionally wants that sharing removed. Typical requests:
- EN: "which notes in notebook X are public?", "make the public notes in X private"
- PT: "quais notas do caderno X estão públicas?", "remova o compartilhamento das notas do caderno X", "privar as notas"

**Language:** reply in the language the user wrote in (Portuguese or English). This file is in English, but every message, list and question you show them follows their language.

## Why the connector alone is not enough

The Evernote connector (search_notes, get_note) does **not** expose sharing status, and the search grammar has no filter for it (`sharedate:*` is silently ignored: a made-up operator returns the same result). So the audit runs in **Evernote Web in the user's Chrome** (Claude in Chrome), reading the local SQLite database that Evernote Web keeps in the browser's OPFS.

## Fields that matter (table `Nodes_Note`)

- `share_publishingPrivilege`: the **new** link sharing (Share menu):
  - `1` = Restricted access (private)
  - `2` = Anyone with the link can **view**
  - `3` = Anyone with the link can **edit**
- `share_date`: the **legacy** public link. Non-null means the note was published the old way. List these separately; the restrict flow below has only been validated for the new link sharing.
- `parent_Notebook_id`, `label` (title), `id` (GUID), `deleted` (non-null = in trash), `updated` (ms).

In the app's note list, shared notes show a green globe icon.

## Steps

### 1. Find the notebook
Use `mcp__Evernote__search_notebooks` with the name the user gave to get the notebook GUID. If several match, ask which one.

### 2. Open Evernote Web in Chrome
1. Read the `chrome-browser` skill and load the Claude in Chrome tools in a single ToolSearch (include `javascript_tool`, `browser_batch`, `list_connected_browsers`, `select_browser`).
2. Call `tabs_context_mcp` with `createIfEmpty: true`. If the extension is not connected, ask the user to open Chrome and sign in to the Claude extension; if a different Chrome shows up, use `list_connected_browsers` + `select_browser`.
3. Navigate to `https://www.evernote.com/client/web` and wait ~4 s for it to load (The user is normally already signed in to Evernote in that Chrome).

### 3. Load the local database reader
Run with `javascript_tool` (defines `window.__en`):

```js
window.__en = {
  async load() {
    const root = await navigator.storage.getDirectory();
    const d = await (await root.getDirectoryHandle('.opfs-sahpool')).getDirectoryHandle('.opaque');
    let best = null;
    for await (const [n, h] of d.entries()) { const f = await h.getFile(); if (!best || f.size > best.size) best = { n, f }; }
    const B = new Uint8Array(await best.f.arrayBuffer()).slice(4096); // sahpool files carry a 4096-byte header
    const dv = new DataView(B.buffer);
    let PS = dv.getUint16(16); if (PS === 1) PS = 65536; const U = PS - B[20];
    const varint = p => { let v = 0; for (let i = 0; i < 8; i++) { const b = B[p+i]; v = v*128 + (b & 0x7f); if (!(b & 0x80)) return [v, i+1]; } return [v*256 + B[p+8], 9]; };
    const payload = (p, len) => { const X = U-35; if (len <= X) return B.subarray(p, p+len); const M = ((U-12)*32/255|0)-23; const K = M + ((len-M) % (U-4)); const local = K <= X ? K : M; const out = new Uint8Array(len); out.set(B.subarray(p, p+local), 0); let off = local, ov = dv.getUint32(p+local); while (off < len && ov) { const base = (ov-1)*PS; const nxt = dv.getUint32(base); const n = Math.min(U-4, len-off); out.set(B.subarray(base+4, base+4+n), off); off += n; ov = nxt; } return out; };
    const td = new TextDecoder();
    const record = buf => { const v = new DataView(buf.buffer, buf.byteOffset, buf.byteLength); let p = 0; const vi = () => { let r = 0; for (let i = 0; i < 9; i++) { const b = buf[p++]; if (i == 8) { r = r*256 + b; break; } r = r*128 + (b & 0x7f); if (!(b & 0x80)) break; } return r; }; const hl = vi(); const types = []; while (p < hl) types.push(vi()); let q = hl; const vals = []; for (const t of types) { let val = null; if (t >= 1 && t <= 6) { const sz = [0,1,2,3,4,6,8][t]; let x = 0n; for (let i = 0; i < sz; i++) x = (x << 8n) | BigInt(buf[q+i]); const bits = BigInt(sz*8); if (x >> (bits-1n)) x -= (1n << bits); val = Number(x); q += sz; } else if (t === 7) { val = v.getFloat64(q); q += 8; } else if (t === 8) val = 0; else if (t === 9) val = 1; else if (t >= 12) { const n = t % 2 === 0 ? (t-12)/2 : (t-13)/2; val = t % 2 === 0 ? '[blob]' : td.decode(buf.subarray(q, q+n)); q += n; } vals.push(val); } return vals; };
    const scan = (root, cb) => { const st = [root]; while (st.length) { const pg = st.pop(); const base = (pg-1)*PS; const hp = base + (pg === 1 ? 100 : 0); const type = B[hp]; const nc = dv.getUint16(hp+3); const hdr = (type === 2 || type === 5) ? 12 : 8; if (type === 5) { st.push(dv.getUint32(hp+8)); for (let i = 0; i < nc; i++) { const c = base + dv.getUint16(hp+hdr+2*i); st.push(dv.getUint32(c)); } } else if (type === 13) { for (let i = 0; i < nc; i++) { let c = base + dv.getUint16(hp+hdr+2*i); const [len, a] = varint(c); c += a; const [, b] = varint(c); c += b; cb(record(payload(c, len))); } } } };
    const master = []; scan(1, r => master.push(r));
    const t = master.find(r => r[0] === 'table' && r[1] === 'Nodes_Note');
    const cs = [...t[4].matchAll(/`([^`]+)`\s+[A-Z]/g)].map(m => m[1]);
    const rows = []; scan(t[3], r => rows.push(Object.fromEntries(cs.map((c, i) => [c, r[i]]))));
    return rows;
  },
  async publicIn(nbGuid) {
    const rows = (await this.load()).filter(r => r.parent_Notebook_id === nbGuid);
    const level = { 2: 'link: can view', 3: 'link: can edit' };
    const pub = rows.filter(r => r.share_publishingPrivilege !== 1 || r.share_date != null).map(r => ({
      id: r.id, t: r.label, p: r.share_publishingPrivilege,
      level: level[r.share_publishingPrivilege] || (r.share_date != null ? 'legacy public link' : 'value ' + r.share_publishingPrivilege),
      legacy: r.share_date != null, trash: r.deleted != null,
      u: new Date(r.updated).toISOString().slice(0, 10)
    })).sort((a, b) => b.u.localeCompare(a.u));
    return { notebookTotal: rows.length, public: pub };
  }
};
'ok'
```

Then run `const r = await __en.publicIn('<notebook GUID>'); window.__pub = r.public; ({total: r.notebookTotal, n: r.public.length})` and read the list in chunks (e.g. `__pub.slice(0,30).map(x => x.u+'|'+x.level+'|'+x.t).join('\n')`), because javascript_tool output gets truncated on long lists.

If `share_publishingPrivilege` is 1 everywhere but the user says there are public notes, check on screen (globe icon / Share menu) before claiming there are none.

### 4. Show the list and ask
Present the public notes grouped by level (can edit / can view / legacy link), with title and date, in the user's language. State the notebook total. Then ask with `AskUserQuestion` (options in their language):
- **Restrict all** (Recommended) / **Privar todas** (Recomendado)
- **Restrict only some**: the user says which (by title, level or date range) / **Privar só algumas**
- **Change nothing** / **Não mudar nada**

Do not change anything before they answer. Their answer is the authorization; do not ask again.

### 5. Restrict the chosen notes
Run with `javascript_tool` (defines the automation, which drives the same Share menu shown on screen). It matches both Portuguese and English Evernote UI labels:

```js
window.__sleep = ms => new Promise(r => setTimeout(r, ms));
window.__waitFor = async (fn, ms = 8000) => { const t0 = Date.now(); while (Date.now() - t0 < ms) { const v = fn(); if (v) return v; await __sleep(150); } return null; };
window.__fire = el => { for (const type of ['pointerdown','mousedown','pointerup','mouseup','click']) el.dispatchEvent(new (type.startsWith('pointer') ? PointerEvent : MouseEvent)(type, { bubbles: true, cancelable: true, view: window, button: 0 })); };
window.__norm = s => (s || '').replace(/\s+/g, ' ').trim();
window.__esc = () => document.body.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
const SHARE = /^(Compartilhar|Share)$/i;
const LINK_OPEN = /Qualquer pessoa com o link|Anyone with the link/i;
const RESTRICTED = /Restrito|Restricted/i;
const RESTRICT_OPT = /^(Acesso restrito|Restricted access|Restricted)/i;
window.__restrict = async note => {
  location.hash = '#/note/' + note.id;
  if (!await __waitFor(() => __norm(document.title).startsWith(__norm(note.t).slice(0, 30)))) return { t: note.t, id: note.id, ok: false, step: 'open note' };
  await __sleep(600); __esc();
  const btn = await __waitFor(() => [...document.querySelectorAll('button')].find(b => SHARE.test(b.getAttribute('aria-label') || '') || SHARE.test(b.textContent.trim())));
  if (!btn) return { t: note.t, id: note.id, ok: false, step: 'Share button' };
  __fire(btn);
  const mi = await __waitFor(() => [...document.querySelectorAll('[role=menuitem]')].find(e => LINK_OPEN.test(e.textContent) || RESTRICTED.test(e.textContent)));
  if (!mi) return { t: note.t, id: note.id, ok: false, step: 'link menu' };
  const before = mi.textContent.slice(0, 60);
  if (RESTRICTED.test(mi.textContent) && !LINK_OPEN.test(mi.textContent)) { __esc(); return { t: note.t, id: note.id, ok: true, before, alreadyRestricted: true }; }
  __fire(mi);
  const opt = await __waitFor(() => [...document.querySelectorAll('a,[role=menuitem],[role=option],li')].find(e => RESTRICT_OPT.test(e.textContent.trim())));
  if (!opt) return { t: note.t, id: note.id, ok: false, step: 'Restricted access option', before };
  __fire(opt);
  const done = await __waitFor(() => [...document.querySelectorAll('[role=menuitem]')].find(e => RESTRICTED.test(e.textContent) && !LINK_OPEN.test(e.textContent)), 6000);
  __esc();
  return { t: note.t, id: note.id, ok: !!done, before };
};
'ok'
```

The Portuguese labels are validated; the English ones are best guesses. If the Evernote UI is in English and the first test fails, open the Share panel on screen, read the real labels, and adjust the regexes.

Test on **one** note first (`await __restrict(__targets[0])`) and check the result (`ok: true`, `before` showing the old level). If it worked, run the rest in the background, since 100+ notes take a few minutes (~1.5 s each):

```js
window.__results = []; window.__running = true;
(async () => { for (const n of __targets.slice(1)) { let r; try { r = await __restrict(n); } catch (e) { r = { t: n.t, id: n.id, ok: false, step: 'error ' + e.message }; } __results.push(r); await __sleep(400); } window.__running = false; })();
```

(`window.__targets` = the chosen list, filtered from `__pub`.) Poll with a `browser_batch` of 10 s waits followed by `({running: __running, done: __results.length, ok: __results.filter(r => r.ok).length, failed: __results.filter(r => !r.ok)})`. Retry failures once; if they still fail, do them on screen (Share → link menu → Restricted access) and tell the user.

Notes with a **legacy public link** (`legacy: true`): this flow has not been validated for them. Open one on screen, see what the Share panel shows, and only then decide; if there's no way to turn it off, tell the user.

### 6. Verify and wrap up
1. Wait ~5 s and run `await __en.publicIn('<GUID>')` again: the chosen notes should no longer appear.
2. Close the tab you opened (`tabs_close_mcp`).
3. Reply briefly in the user's language: how many notes were restricted (by level), that the re-check confirmed it, that links already sent will stop working, and what was left out (not chosen, failed, legacy link).

## Cautions
- Only touch the requested notebook. If you notice public notes in other notebooks, just mention them and offer.
- The local database is a snapshot and may lag the server by a few minutes.
- Don't show GUIDs in the conversation; refer to notes by title.
- Changing access is reversible through the same menu, but a re-enabled link may differ from the old one.