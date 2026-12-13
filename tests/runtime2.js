// In-page stand-in for the Claude runtime (db + user), injected before the page loads.
// Store is a flat map of full document paths -> data, handed in from the previous tester.
window.__installRuntime = function (uid, store, owner) {
  let saved = null; try { saved = JSON.parse(sessionStorage.getItem('__store') || 'null'); } catch (e) {}
  const S = saved || store || {};
  const persist = () => { try { sessionStorage.setItem('__store', JSON.stringify(S)); } catch (e) {} };
  const subs = [];
  const clone = (x) => JSON.parse(JSON.stringify(x));
  const merge = (t, s) => {
    for (const [k, v] of Object.entries(s)) {
      if (v === null) delete t[k];
      else if (v && typeof v === 'object' && !Array.isArray(v) && t[k] && typeof t[k] === 'object' && !Array.isArray(t[k])) merge(t[k], v);
      else t[k] = clone(v);
    }
    return t;
  };
  const kids = (col) => Object.keys(S).filter((p) => p.startsWith(col + '/') && p.slice(col.length + 1).indexOf('/') < 0);
  const snapOf = (p) => ({ id: p.split('/').pop(), exists: p in S, data: () => clone(S[p]) });
  const notify = () => subs.forEach((s) => { try { s.fire(); } catch (e) {} });
  const docRef = (p) => ({
    id: p.split('/').pop(),
    get: async () => snapOf(p),
    delete: async () => { delete S[p]; window.__writes.push({ op: 'delete', p }); persist(); notify(); },
    set: async (d) => { S[p] = clone(d); window.__writes.push({ op: 'set', p, d: clone(d) }); persist(); notify(); },
    update: async (d) => {
      if (!(p in S)) { const e = new Error('not found'); e.code = 'not_found'; throw e; }
      merge(S[p], d); window.__writes.push({ op: 'update', p, d: clone(d) }); persist(); notify();
    },
  });
  const query = (col, filters) => {
    const run = () => kids(col).filter((p) => filters.every(([f, op, v]) => op === '==' ? S[p]?.[f] === v : true)).map(snapOf);
    return {
      where: (f, op, v) => query(col, [...filters, [f, op, v]]),
      get: async () => { const docs = run(); return { docs, size: docs.length, empty: !docs.length }; },
      onSnapshot: (cb) => { const s = { fire: () => cb({ docs: run() }) }; subs.push(s); setTimeout(s.fire, 30); return () => subs.splice(subs.indexOf(s), 1); },
    };
  };
  const db = {
    collection: (col) => Object.assign(query(col, []), { doc: (id) => docRef(col + '/' + id) }),
    doc: (p) => docRef(p),
  };
  window.__writes = [];
  window.__store = S;
  window.claude = {
    use: async (k) => k === 'downloads' ? { save: async (x) => { window.__saved = x; } } : k === 'db' ? db : k === 'user' ? { id: async () => uid, isOwner: async () => !!owner, can: async () => true } : null,
  };
};
