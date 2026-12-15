/* LEVIS workspace: live mode. Only on this computer's own address (the Windows app) does the
   page ask the local server for its status. Anywhere else nothing is requested, and every room
   stays in browser mode. */
{
window.LEVIS_LIVE = null;
window.levisPost = async (path, body) => {
  const r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || ('HTTP ' + r.status));
  return j;
};
const local = /^https?:$/.test(location.protocol) && (location.hostname === '127.0.0.1' || location.hostname === 'localhost');
if (local) {
  const status = async () => { for (let i = 0; i < 2; i++) { const ctl = new AbortController(), t = setTimeout(() => ctl.abort(), 8000); try { const r = await fetch('/api/status', { signal: ctl.signal, cache: 'no-store' }); clearTimeout(t); return r.ok ? r.json() : null; } catch (e) { clearTimeout(t); } } return null; };
  status().then(s => {
    if (!s || !s.live) return;
    window.LEVIS_LIVE = s;
    const b = document.getElementById('modebadge'); b.textContent = 'LIVE'; b.className = 'badge b-live';
    const ok = k => (s.capabilities[k] || '').startsWith('ok');
    document.getElementById('modetext').textContent = `actual LEVIS code running on this computer · reasoning ${ok('reasoning') ? 'live' : 'recorded'} · W2 receipts ${ok('w2') ? 'live' : 'recorded'} · exact solver ${ok('m2') ? 'live' : 'off'}`;
    const stop = document.getElementById('stopapp'); stop.hidden = false;
    const say = (badge, cls, text) => { b.textContent = badge; b.className = 'badge ' + cls; document.getElementById('modetext').textContent = text; };
    const sleep = ms => new Promise(r => setTimeout(r, ms));
    // One status probe with its own time limit. Returns the app's instance id, or null if no answer.
    const probe = async (ms) => {
      const ctl = new AbortController(), t = setTimeout(() => ctl.abort(), ms);
      try { const r = await fetch('/api/status', { cache: 'no-store', signal: ctl.signal }); const j = await r.json(); return j.instance || '?'; }
      catch (e) { return null; } finally { clearTimeout(t); }
    };
    // F-5 (0.1.3): this page can see only whether the app ANSWERS. It never claims the process has
    // ended. RUNNING = the same instance answers. UNCONFIRMED = it stopped answering this page,
    // which a stop and a lost connection both look like. Process exit is established only by the
    // operating system: STOP-LEVIS-WORKSPACE.cmd checks it, and the launch window prints the exit code.
    stop.onclick = async () => {
      stop.disabled = true;
      const before = await probe(4000);
      if (!before) { say('UNCONFIRMED', 'b-con', 'The app is not answering this page, so its state is unknown. Check the launch window.'); stop.disabled = false; return; }
      say('LIVE', 'b-live', 'Asking the app to stop…');
      let accepted = false, why = '';
      const ctl = new AbortController(), t = setTimeout(() => ctl.abort(), 5000);
      try { const r = await fetch('/api/shutdown', { method: 'POST', signal: ctl.signal, headers: { 'Content-Type': 'application/json', 'X-LEVIS-Stop': 'yes' }, body: '{}' }); accepted = r.ok; if (!r.ok) why = 'the app answered HTTP ' + r.status; }
      catch (e) { why = 'the request did not get through (' + e.message + ')'; } finally { clearTimeout(t); }
      if (!accepted) {
        const now = await probe(3000);
        if (now === before) say('LIVE', 'b-live', `Stop failed: ${why}. The app is still running: it just answered again.`);
        else say('UNCONFIRMED', 'b-con', `Stop failed: ${why}, and the app is not answering now. Its state is unknown. Check the launch window.`);
        stop.disabled = false; return;
      }
      say('LIVE', 'b-live', 'Stop accepted. Watching whether the app stops answering…');
      const deadline = performance.now() + 10000; let misses = 0, firstMiss = 0, other = null;
      while (performance.now() < deadline) {
        const left = deadline - performance.now();
        const got = await probe(Math.max(200, Math.min(1000, left)));
        if (got === null) { if (!misses) firstMiss = performance.now(); misses++; }
        else { misses = 0; if (got !== before) other = got; }
        if (misses >= 3 && performance.now() - firstMiss >= 1500) break;
        await sleep(Math.max(0, Math.min(500, deadline - performance.now())));
      }
      if (misses >= 3) {
        say('UNCONFIRMED', 'b-con', 'The app accepted the stop and has stopped answering this page. That is what a stop looks like, but a lost connection looks the same, so this page does not claim it. The launch window prints "stopped with exit code 0" once the process has really exited; STOP-LEVIS-WORKSPACE.cmd asks the operating system directly.');
        stop.hidden = true;
      } else if (other) {
        say('LIVE', 'b-live', `A different app instance (${other.slice(0, 8)}) is now answering. The one you stopped was replaced; nothing here shows how it ended.`);
        stop.disabled = false;
      } else {
        say('LIVE', 'b-live', 'NOT stopped: the stop was accepted, but the same app is still answering after 10 seconds. Use STOP-LEVIS-WORKSPACE.cmd or close its window.');
        stop.disabled = false;
      }
    };
    window.dispatchEvent(new CustomEvent('levis-live', { detail: s }));
  }).catch(() => {});
}
}
