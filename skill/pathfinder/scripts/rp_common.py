"""Shared pieces for the Pathfinder scripts: graph maths, the review score (a copy of the page's own),
snapshot validation, walk-through verification, the coverage report and the worklist."""
import collections, json, math, os, re

HUES = 'vtbopags'                       # violet teal blue orange pink amber green slate
STATUSES = ('verified', 'relocated', 'located', 'unverified')
CAPS = {'s': 220, 'cb': 280, 'bc': 280}
UNSLICED = 'not in a named slice'


def deep_merge(a, b):
    for k, v in (b or {}).items():
        if isinstance(v, dict) and isinstance(a.get(k), dict): deep_merge(a[k], v)
        else: a[k] = v
    return a


def squeeze(s, n):
    s = re.sub(r'\s+', ' ', str(s or '')).strip()
    return s if len(s) <= n else s[:n - 1].rstrip() + '…'


# ------------------------------------------------------------------------------------------ graph
def sccs(n, edges, static_only=True):
    """Strongly connected components (iterative Tarjan). Returns (component id per node, members per component),
    components in reverse topological order of the import direction."""
    adj = [[] for _ in range(n)]
    for e in edges:
        if static_only and len(e) > 2 and e[2]: continue
        adj[e[0]].append(e[1])
    idx = [-1] * n; low = [0] * n; on = [False] * n; comp = [-1] * n; st = []; members = []; k = 0
    for s in range(n):
        if idx[s] != -1: continue
        work = [[s, 0]]
        while work:
            fr = work[-1]; v = fr[0]
            if fr[1] == 0: idx[v] = low[v] = k; k += 1; st.append(v); on[v] = True
            pushed = False; a = adj[v]
            while fr[1] < len(a):
                w = a[fr[1]]; fr[1] += 1
                if idx[w] == -1: work.append([w, 0]); pushed = True; break
                elif on[w]: low[v] = min(low[v], idx[w])
            if pushed: continue
            if low[v] == idx[v]:
                m = []
                while True:
                    w = st.pop(); on[w] = False; comp[w] = len(members); m.append(w)
                    if w == v: break
                members.append(m)
            work.pop()
            if work: u = work[-1][0]; low[u] = min(low[u], low[v])
    return comp, members


def dependents(n, edges):
    """For every file, how many files import it directly or through other files (dynamic imports included)."""
    comp, members = sccs(n, edges, static_only=False)
    nc = len(members); preds = [set() for _ in range(nc)]
    for e in edges:
        a, b = comp[e[0]], comp[e[1]]
        if a != b: preds[b].add(a)              # a imports b
    mask = [0] * nc
    for c, m in enumerate(members):
        for v in m: mask[c] |= 1 << v
    reach = [0] * nc
    for c in range(nc - 1, -1, -1):            # importers come later in Tarjan's order, so walk it backwards
        r = 0
        for p in preds[c]: r |= reach[p] | mask[p]
        reach[c] = r
    bc = int.bit_count if hasattr(int, 'bit_count') else (lambda x: bin(x).count('1'))
    return [bc(reach[comp[v]]) + len(members[comp[v]]) - 1 for v in range(n)]


def layer_flag(rules):
    def flag(r, c):
        if r == c: return False
        for x in rules:
            to = x.get('to') or []; to = [to] if isinstance(to, str) else to
            if c not in to: continue
            if x.get('from'):
                fr = x['from']; fr = [fr] if isinstance(fr, str) else fr
                if r in fr: return True
            else:
                nf = x.get('notFrom') or []; nf = [nf] if isinstance(nf, str) else nf
                if r not in nf: return True
        return False
    return flag


def signals(snap):
    """The page's review signals and score, worked out the same way, so the scripts can rank files before the page exists."""
    N = snap['modules']['nodes']; E = snap['modules']['edges']; n = len(N); idx = {x['p']: i for i, x in enumerate(N)}
    dep = [x['d'] for x in N] if n and all(isinstance(x.get('d'), int) for x in N) else dependents(n, E)
    comp, members = sccs(n, E, True); cyc = [1 if len(members[comp[i]]) > 1 else 0 for i in range(n)]
    rules = (snap.get('cfg') or {}).get('layerRules') or [{'to': 'routes', 'notFrom': ['routes', 'entry']}, {'from': 'data-access', 'to': ['middleware', 'routes']}]
    flag = layer_flag(rules); lay = [0] * n
    for e in E:
        if flag(N[e[0]]['g'], N[e[1]]['g']) and not (len(e) > 2 and e[2] == 2): lay[e[0]] += 1      # a type-only import carries no code across the layer
    nc = [0] * n; rt = [0] * n; fn = [0] * n; fn_no = [0] * n; ex = [0] * n
    for r in (snap.get('routes') or {}).get('list', []):
        i = idx.get(r['file'])
        if i is not None:
            rt[i] += 1
            if not r.get('cedar'): nc[i] += 1
    for c in snap.get('code', []):
        i = idx.get(c['p'])
        if i is None: continue
        ex[i] += 1
        if c['k'] == 'f':
            fn[i] += 1
            if not c.get('cb'): fn_no[i] += 1
    pct = lambda arr, p: sorted(arr)[min(len(arr) - 1, int(len(arr) * p))] if arr else 0
    locs = [x['loc'] for x in N]; loc99 = max(1, pct(locs, 0.99)); max_dep = max([1] + dep)
    rnd = lambda v: int(math.floor(v + 0.5)); score = [0] * n; parts = [None] * n
    for i in range(n):
        p = []
        if nc[i]: p.append(('nc', min(30, 6 * nc[i])))
        if cyc[i]: p.append(('cyc', 10))
        if lay[i]: p.append(('lay', min(18, 6 * lay[i])))
        b = rnd(20 * dep[i] / max_dep)
        if b: p.append(('hub', b))
        s = rnd(15 * min(1, N[i]['loc'] / loc99))
        if s: p.append(('big', s))
        if fn_no[i]: p.append(('und', min(12, fn_no[i])))
        parts[i] = p; score[i] = sum(v for _, v in p)
    order = sorted(range(n), key=lambda i: (-score[i], -N[i]['loc']))
    return {'dep': dep, 'cyc': cyc, 'lay': lay, 'nc': nc, 'rt': rt, 'fn': fn, 'fnNo': fn_no, 'ex': ex, 'score': score, 'parts': parts, 'order': order, 'idx': idx,
            'cycles': [m for m in members if len(m) > 1]}


# ------------------------------------------------------------------------------------------ validation
def validate(snap):
    """Problems that would break the page (errors) and things that would leave a feature wrong (warnings)."""
    err, warn = [], []
    meta = snap.get('meta') or {}
    for k in ('sha', 'short', 'date'):
        if not meta.get(k): err.append(f'meta.{k} is missing')
    mods = snap.get('modules') or {}; N = mods.get('nodes') or []; E = mods.get('edges') or []
    if not N: err.append('modules.nodes is empty: the page needs at least one file'); return err, warn
    paths = set()
    for i, x in enumerate(N):
        for k, t in (('p', str), ('g', str), ('a', str), ('loc', int), ('ext', list)):
            if not isinstance(x.get(k), t): err.append(f'modules.nodes[{i}].{k} must be {t.__name__} ({x.get("p")})'); break
        if x.get('p') in paths: err.append(f'modules.nodes has {x["p"]} twice')
        paths.add(x.get('p'))
        if '|' in str(x.get('g', '')): err.append(f'kind name with "|": {x["g"]}')
    for e in E:
        if not (isinstance(e, list) and len(e) >= 2 and 0 <= e[0] < len(N) and 0 <= e[1] < len(N)): err.append(f'modules.edges has a bad edge {e}'); break
    for i, c in enumerate(snap.get('code') or []):
        if not all(isinstance(c.get(k), str) for k in ('n', 'k', 'p', 's', 'cb', 'bc')) or not isinstance(c.get('l'), int): err.append(f'code[{i}] needs n, k, p, s, cb, bc as text and l as a number'); break
        if c['k'] not in ('f', 'c', 'v', 't'): err.append(f'code[{i}].k must be f, c, v or t'); break
    R = snap.get('routes') or {}
    for i, r in enumerate(R.get('list') or []):
        if not all(isinstance(r.get(k), str) for k in ('m', 'path', 'file')) or not isinstance(r.get('line'), int): err.append(f'routes.list[{i}] needs m, path, file and line'); break
        if r.get('how') not in (None, 'route', 'expression', 'file', 'unresolved'): err.append(f'routes.list[{i}].how is {r.get("how")!r}'); break
        if r['file'] not in paths: warn.append(f'route file not among the nodes: {r["file"]}')
    for m in R.get('mounts') or []:
        if not all(k in m for k in ('path', 'file', 'from', 'line')): err.append('routes.mounts entries need path, file, from, line'); break
    Ev = snap.get('events') or {}
    tnames = set()
    for i, t in enumerate(Ev.get('types') or []):
        if not isinstance(t.get('type'), str) or not isinstance(t.get('refs'), list) or not isinstance(t.get('label'), str): err.append(f'events.types[{i}] needs type, label, refs'); break
        for r in t['refs']:
            if not (isinstance(r.get('p'), str) and isinstance(r.get('tags'), list)): err.append(f'events.types[{i}].refs entries need p, l, tags'); break
        tnames.add(t['type'])
    for i, s in enumerate(Ev.get('subscriptions') or []):
        if not all(k in s for k in ('fn', 'types', 'enabled', 'actions', 'onboarding', 'p', 'l')): err.append(f'events.subscriptions[{i}] needs fn, name, types, enabled, actions, onboarding, p, l'); break
        if not isinstance(s['enabled'], str): err.append(f'events.subscriptions[{i}].enabled must be the text "true", "false" or an expression'); break
    for i, c in enumerate(Ev.get('consumers') or []):
        if not all(isinstance(c.get(k), list) for k in ('keys', 'actions', 'events', 'required')) or not isinstance(c.get('p'), str): err.append(f'events.consumers[{i}] needs p and the lists keys, actions, events, required'); break
    e2, w2 = validate_flows(snap.get('flows') or [], paths)
    return err + e2, warn + w2


def validate_flows(flows, paths=None):
    err, warn = [], []; ids = set()
    for f in flows:
        fid = f.get('id', '?')
        if not re.match(r'^[a-z0-9_]+$', str(f.get('id', ''))): err.append(f'flow id {fid!r}: lower-case letters, digits and underscores only (it is part of the page address)')
        if fid in ids: err.append(f'flow id {fid!r} is used twice')
        ids.add(fid)
        for k in ('title', 'part', 'sub'):
            if not isinstance(f.get(k), str) or not f[k].strip(): err.append(f'flow {fid}: {k} is missing')
        lanes = f.get('lanes') or []
        if len(lanes) < 2: err.append(f'flow {fid}: needs at least two lanes (the diagram divides by lanes - 1)')
        if len(lanes) > 6: warn.append(f'flow {fid}: {len(lanes)} lanes; more than six get cramped')
        for l in lanes:
            if not (isinstance(l, list) and len(l) == 2 and isinstance(l[0], str) and l[1] in HUES): err.append(f'flow {fid}: a lane is [name, hue] with hue one of {" ".join(HUES)}; got {l}')
            elif len(l[0]) > (13 if len(lanes) >= 5 else 16): warn.append(f'flow {fid}: lane name "{l[0]}" is long for {len(lanes)} lanes; keep it to about {12 if len(lanes) >= 5 else 15} characters or it spills out of its box')
        steps = f.get('steps') or []
        if len(steps) < 3: err.append(f'flow {fid}: needs at least three steps')
        if len(steps) > 14: warn.append(f'flow {fid}: {len(steps)} steps; eight to twelve reads best')
        for j, s in enumerate(steps):
            w = f'flow {fid} step {j + 1}'
            if not (isinstance(s.get('f'), int) and isinstance(s.get('t'), int) and 0 <= s['f'] < len(lanes) and 0 <= s['t'] < len(lanes)): err.append(f'{w}: f and t must be lane numbers'); continue
            if not isinstance(s.get('l'), str) or not s['l'].strip(): err.append(f'{w}: the arrow label l is missing')
            elif len(s['l']) > 34: warn.append(f'{w}: label "{s["l"]}" is {len(s["l"])} characters; over about 30 it overlaps the lanes')
            if not isinstance(s.get('n'), str) or len(s['n']) < 20: err.append(f'{w}: the note n should say what happens and why, in a sentence or two')
            ev = s.get('ev')
            if not isinstance(ev, list) or not ev: err.append(f'{w}: needs at least one code reference in ev'); continue
            for e in ev:
                if not isinstance(e.get('s'), str) or not e['s']: err.append(f'{w}: every reference needs s, the symbol or text to look for')
                if not isinstance(e.get('p'), str): err.append(f'{w}: every reference needs p, the file path')
                elif paths is not None and e['p'] and e['p'] not in paths: warn.append(f'{w}: {e["p"]} is not one of the scanned files, so the city cannot light it')
                if e.get('st') not in (None,) + STATUSES: err.append(f'{w}: st is {e.get("st")!r}')
    return err, warn


DG_KINDS = ('box', 'pill', 'cyl', 'group', 'ext', 'actor')


def validate_overview(ov, paths=None, flow_ids=()):
    """overview.json: what the system is, block diagrams on a grid, and what a newcomer does first."""
    err, warn = [], []
    if not ov: return err, warn
    if not isinstance(ov, dict): return ['overview.json must be an object'], warn
    if not isinstance(ov.get('what'), str) or len(ov.get('what') or '') < 60: warn.append('overview: what should say in two to four sentences what the system is, who uses it and what it produces')
    ids = set()
    for d in ov.get('diagrams') or []:
        did = d.get('id', '?')
        if not re.match(r'^[a-z0-9_-]+$', str(d.get('id', ''))): err.append(f'diagram id {did!r}: lower-case letters, digits, hyphens and underscores only')
        if did in ids: err.append(f'diagram id {did!r} is used twice')
        ids.add(did)
        if not isinstance(d.get('title'), str) or not d['title'].strip(): err.append(f'diagram {did}: title is missing')
        if d.get('layers') is not None:                # a technology stack: horizontal layers of items
            if not isinstance(d['layers'], list) or not d['layers']: err.append(f'diagram {did}: layers must be a non-empty list'); continue
            for l in d['layers']:
                if not isinstance(l, dict) or not l.get('t') or not isinstance(l.get('items'), list) or not l['items']: err.append(f'diagram {did}: each layer is {{"t": name, "hue": letter, "items": [...]}}'); continue
                if l.get('hue') not in (None,) + tuple(HUES): err.append(f'diagram {did} layer {l.get("t")!r}: hue must be one of {" ".join(HUES)}')
                for x in l['items']:
                    if not isinstance(x, dict) or not x.get('t'): err.append(f'diagram {did} layer {l.get("t")!r}: each item is {{"t": name, "s": optional detail, "go": optional link, "v": optional number}}')
                    elif isinstance(x.get('go'), str) and x['go'] and not x['go'].startswith('#') and paths is not None and x['go'] not in paths: warn.append(f'diagram {did}: go {x["go"]!r} is neither a page address starting with # nor a scanned file')
            continue
        nodes = d.get('n')
        if not isinstance(nodes, list) or len(nodes) < 2: err.append(f'diagram {did}: needs at least two nodes in n'); continue
        nid = set(); cells = {}
        for n in nodes:
            w = f'diagram {did} node {n.get("id")!r}'
            if not isinstance(n.get('id'), str) or not n['id']: err.append(f'diagram {did}: every node needs an id'); continue
            if n['id'] in nid: err.append(f'{w}: id used twice')
            nid.add(n['id'])
            if not all(isinstance(n.get(k), (int, float)) and n[k] >= 0 for k in ('c', 'r')): err.append(f'{w}: c and r are the column and row on the grid, from 0')
            if not isinstance(n.get('t'), str) or not n['t'].strip(): err.append(f'{w}: t, the label, is missing')
            if n.get('kind', 'box') not in DG_KINDS: err.append(f'{w}: kind must be one of {" ".join(DG_KINDS)}')
            if n.get('hue') not in (None,) + tuple(HUES): err.append(f'{w}: hue must be one of {" ".join(HUES)}')
            if n.get('kind') != 'group':
                key = (n.get('c'), n.get('r'))
                if key in cells: warn.append(f'{w}: same grid cell as {cells[key]!r}; they will overlap')
                cells[key] = n['id']
                if len(max(str(n.get('t') or '').split('\n'), key=len)) > 44 * (n.get('w') or 1): warn.append(f'{w}: the label is long; keep it to two short lines or widen the node with w')
                if isinstance(n.get('c'), (int, float)) and n['c'] + (n.get('w') or 1) > 5.01: warn.append(f'{w}: beyond five columns the diagram needs sideways scrolling on a laptop')
            go = n.get('go')
            if isinstance(go, str) and go and not go.startswith('#') and paths is not None and go not in paths: warn.append(f'{w}: go {go!r} is neither a page address starting with # nor a scanned file')
        for e in d.get('e') or []:
            if not (isinstance(e, list) and len(e) >= 2): err.append(f'diagram {did}: an edge is [from, to, label, hue, options]'); continue
            for end in e[:2]:
                if end not in nid: err.append(f'diagram {did}: edge end {end!r} is not a node id')
            if len(e) > 3 and e[3] not in (None, '') + tuple(HUES): err.append(f'diagram {did}: edge hue {e[3]!r}')
        if len([n for n in nodes if n.get('kind') != 'group']) > 16: warn.append(f'diagram {did}: more than sixteen boxes; split it into two diagrams')
    for r in ov.get('run') or []:
        if not isinstance(r, dict) or not r.get('t') or not isinstance(r.get('steps'), list): err.append('overview: each run entry is {"t": title, "steps": [commands], "note": optional}')
    first = ov.get('first') or {}
    for fid in first.get('flows') or []:
        if flow_ids and fid not in flow_ids: warn.append(f'overview: first.flows names {fid!r}, which is not in flows.json')
    for x in first.get('files') or []:
        if not isinstance(x, dict) or not x.get('p'): err.append('overview: first.files entries are {"p": path, "why": reason}')
        elif paths is not None and x['p'] not in paths: warn.append(f'overview: first.files names {x["p"]}, which is not a scanned file')
    for k in ('terms', 'envs', 'people'):
        for t in ov.get(k) or []:
            if not (isinstance(t, list) and len(t) >= 2 and all(isinstance(x, str) for x in t)): err.append(f'overview: each entry of {k} is a list of strings; got {t}')
    return err, warn


REQ_IS = ('met', 'partial', 'differs', 'open')


def validate_reqs(reqs, paths=None, flow_ids=()):
    """requirements.json: business requirements, the rules each one implies, and the code behind every rule."""
    err, warn = [], []; ids = set()
    if not isinstance(reqs, list): return ['requirements.json must be a list of requirements'], warn
    for q in reqs:
        qid = q.get('id', '?')
        if not re.match(r'^[a-z0-9_]+$', str(q.get('id', ''))): err.append(f'requirement id {qid!r}: lower-case letters, digits and underscores only (it is part of the page address)')
        if qid in ids: err.append(f'requirement id {qid!r} is used twice')
        ids.add(qid)
        for k in ('title', 'need'):
            if not isinstance(q.get(k), str) or not q[k].strip(): err.append(f'requirement {qid}: {k} is missing')
        if len(str(q.get('need') or '')) < 30: warn.append(f'requirement {qid}: need should say what the business needs and why, in a sentence or two')
        for t in q.get('terms') or []:
            if not (isinstance(t, list) and len(t) == 2 and all(isinstance(x, str) for x in t)): err.append(f'requirement {qid}: a term is [word, meaning]; got {t}')
        for fid in q.get('flows') or []:
            if flow_ids and fid not in flow_ids: warn.append(f'requirement {qid}: flow {fid!r} is not in flows.json')
        rules = q.get('rules')
        if not isinstance(rules, list) or not rules: err.append(f'requirement {qid}: needs at least one rule'); continue
        for j, r in enumerate(rules):
            w = f'requirement {qid} rule {j + 1}'
            if not isinstance(r.get('r'), str) or len(r['r']) < 15: err.append(f'{w}: r states the rule in business words')
            if r.get('is') not in REQ_IS: err.append(f'{w}: is must be one of {" ".join(REQ_IS)} (met: the code does it; partial: some of it; differs: the code does something else than the stated rule; open: no implementation found)')
            ev = r.get('ev') or []
            if not isinstance(ev, list): err.append(f'{w}: ev must be a list'); continue
            if r.get('is') in ('met', 'partial', 'differs') and not ev: err.append(f'{w}: a rule that is {r.get("is")} needs at least one code reference in ev')
            if r.get('is') in ('partial', 'differs') and not str(r.get('note') or '').strip(): err.append(f'{w}: say in note what is missing or what the code does instead')
            for e in ev:
                if not isinstance(e.get('s'), str) or not e['s']: err.append(f'{w}: every reference needs s, the symbol or text to look for')
                if not isinstance(e.get('p'), str): err.append(f'{w}: every reference needs p, the file path')
                elif paths is not None and e['p'] and e['p'] not in paths: warn.append(f'{w}: {e["p"]} is not one of the scanned files')
    return err, warn


def verify_reqs(reqs, repo):
    """Same check as walk-through references: each rule's evidence is looked up in the working tree."""
    return verify_flows([{'steps': [{'ev': r.get('ev') or []} for r in q.get('rules') or []]} for q in reqs], repo)


def verify_flows(flows, repo, near=12):
    """Check every code reference against the working tree and set its status:
    verified (symbol on the cited line), relocated (within a few lines), located (elsewhere in the file), unverified."""
    cache = {}; tally = collections.Counter()

    def lines_of(p):
        if p not in cache:
            try:
                with open(os.path.join(repo, p), encoding='utf-8', errors='replace') as fh: cache[p] = fh.read().split('\n')
            except OSError: cache[p] = None
        return cache[p]

    for f in flows:
        searched = 0; total = 0
        for s in f.get('steps', []):
            for e in s.get('ev', []):
                total += 1; p = e.get('p') or ''; sym = e.get('s') or ''; cited = e.get('l') if isinstance(e.get('l'), int) else 0
                L = lines_of(p) if p else None
                if L is None: e['st'] = 'unverified'; e['l'] = cited; tally['unverified'] += 1; continue
                hits = [i + 1 for i, ln in enumerate(L) if sym in ln]
                if not hits and re.match(r'^[\w$.]+$', sym):          # Class.method written as one symbol: look for the last part
                    tail = re.split(r'[.#]', sym)[-1]; hits = [i + 1 for i, ln in enumerate(L) if re.search(r'(?<![\w$])%s(?![\w$])' % re.escape(tail), ln)]
                if not hits: e['st'] = 'unverified'; e['l'] = cited; tally['unverified'] += 1; continue
                if cited and cited in hits: e['st'] = 'verified'
                else:
                    best = min(hits, key=lambda h: abs(h - cited)) if cited else hits[0]
                    if cited and abs(best - cited) <= near: e['st'] = 'relocated'
                    else: e['st'] = 'located'; searched += 1
                    e['l'] = best
                tally[e['st']] += 1
        if total and searched > total / 2: f['search'] = 1
        else: f.pop('search', None)
    return tally


# ------------------------------------------------------------------------------------------ coverage
def coverage(snap):
    """What each part of the page will have to show. Returns rows of (area, status, facts, what to do) and summary numbers."""
    N = snap['modules']['nodes']; E = snap['modules']['edges']; code = snap.get('code') or []; R = (snap.get('routes') or {}).get('list') or []
    Ev = snap.get('events') or {}; T = Ev.get('types') or []; flows = snap.get('flows') or []; cfg = snap.get('cfg') or {}; scan = snap.get('scan') or {}
    n = len(N); S = signals(snap); rows = []
    def row(area, status, facts, todo=''): rows.append((area, status, facts, todo))
    pc = lambda a, b: f'{round(100 * a / b)}%' if b else 'n/a'

    # modules and import graph
    linked = len({e[0] for e in E} | {e[1] for e in E})
    unres = sum((scan.get('unresolved_imports') or {}).values())
    st = 'ok' if n and linked >= 0.6 * n else 'thin'
    row('Modules: import graph', st, f'{n} files, {len(E)} imports, {pc(linked, n)} of files connected, {unres} relative or internal imports unresolved',
        '' if st == 'ok' else 'Many files have no resolved import. Check for path aliases, a monorepo layout or a language the scanner resolves poorly, and narrow or fix the scope (profile.json include/root).')
    kinds = collections.Counter(x['g'] for x in N); other = kinds.get('other', 0)
    st = 'ok' if other <= 0.3 * n and len(kinds) >= 3 else 'thin'
    row('Kinds of code (matrix, colours, layering)', st, ', '.join(f'{k} {v}' for k, v in kinds.most_common(8)),
        '' if st == 'ok' else f'{pc(other, n)} of files are "other" or there are fewer than three kinds. Add kinds.rules to profile.json so folders map to the layers this repository really has.')
    row('Layering signal', 'ok' if cfg.get('layerRules') else 'thin', f'{sum(S["lay"])} imports break {len(cfg.get("layerRules") or [])} layer rules; {sum(S["cyc"])} files in {len(S["cycles"])} static import cycles',
        '' if cfg.get('layerRules') else 'No layer rules: write layerRules in profile.json from the architecture the repository documents or enforces.')
    slices = collections.Counter(x.get('sl') or UNSLICED for x in N); uns = slices.get(UNSLICED, 0)
    st = 'ok' if uns <= 0.5 * n and len(slices) >= (4 if n >= 60 else 2) else 'thin'
    row('Feature slices (queue by feature, mind map)', st, f'{len(slices) - (1 if uns else 0)} slices; {pc(uns, n)} of files in none; largest: ' + ', '.join(f'{k} {v}' for k, v in slices.most_common(6) if k != UNSLICED),
        '' if st == 'ok' else 'Most files fall outside a named slice. Add slices rules to profile.json (glob to feature name) for the product areas a reviewer would recognise.')
    # packages
    pk = collections.Counter(x for nd in N for x in nd['ext']); std = set((cfg.get('pkg') or {}).get('stdNames') or [])
    row('Packages graph', 'ok' if pk else 'empty', f'{len(pk)} packages ({len([p for p in pk if p not in std])} third-party, {len([p for p in pk if p in std])} standard library)' if pk else 'no external imports found',
        '' if pk else 'No package imports were recognised. If the code does import packages, the language driver missed them: report it and add the nodes[].ext lists by hand through extra.json.')
    # exports and notes
    fns = [c for c in code if c['k'] == 'f']; with_s = sum(1 for c in code if c['s']); with_cb = sum(1 for c in fns if c['cb']); with_bc = sum(1 for c in code if c['bc'])
    files_ex = len({c['p'] for c in code})
    st = 'empty' if not code else ('ok' if files_ex >= 0.5 * n else 'thin')
    row('Code map: exports', st, f'{len(code)} exports ({len(fns)} functions) in {files_ex} of {n} files', '' if st == 'ok' else 'Few files have exports. If the language exports differently from what the scanner expects, list the main declarations by hand in extra.json code.')
    st = 'ok' if fns and with_cb >= 0.5 * len(fns) else 'thin'
    row('Called by notes (signal, floors, queue)', st, f'{pc(with_cb, len(fns))} of exported functions have one ({scan.get("cb_from_doc", "?")} from doc comments, {scan.get("cb_derived", "?")} derived from references)',
        '' if st == 'ok' else 'Under half of the exported functions have a caller. Check that imports resolve; for framework-invoked code (handlers, jobs, hooks) write the caller in notes.json.')
    top = S['order'][:max(10, min(60, n // 10))]; top_paths = {N[i]['p'] for i in top}
    top_code = [c for c in code if c['p'] in top_paths and c['k'] in ('f', 'c')]; top_bc = sum(1 for c in top_code if c['bc']); top_s = sum(1 for c in top_code if c['s'])
    st = 'ok' if top_code and top_bc >= 0.6 * len(top_code) and top_s >= 0.8 * len(top_code) else ('thin' if with_bc or with_s else 'empty')
    row('Summaries and Business case notes', st, f'summary on {pc(with_s, len(code))} of exports, Business case on {pc(with_bc, len(code))}; in the {len(top)} highest-ranked files: summary {pc(top_s, len(top_code))}, Business case {pc(top_bc, len(top_code))}',
        '' if st == 'ok' else 'Write notes.json for the highest-ranked files (see worklist.md): one line on what each export does and one on why the business needs it. Aim for 80% summaries and 60% Business case in those files.')
    # routes
    if R:
        g = sum(1 for r in R if r.get('cedar')); o = sum(1 for r in R if r.get('owner')); files_r = len({r['file'] for r in R})
        st = 'ok' if g >= 0.15 * len(R) or len(R) < 8 else 'thin'
        row('Routes and permission checks', st, f'{len(R)} routes in {files_r} files; {cfg.get("guard", {}).get("name", "permission check")} found on {pc(g, len(R))}; {sum(1 for r in R if r.get("enf"))} enforced; {len((snap["routes"].get("mounts") or []))} mounts; {len(snap["routes"].get("unmounted") or [])} never mounted',
            '' if st == 'ok' else 'Hardly any route has a recognised check. Find how this repository guards routes (middleware, decorator, policy call) and add guard.patterns to profile.json, then rescan.')
        row('Route owners', 'ok' if o >= 0.5 * len(R) else 'thin', f'{pc(o, len(R))} of routes have an owner ({(cfg.get("owner") or {}).get("source") or ("inferred from the route file" if (cfg.get("owner") or {}).get("derived") else "no source")})',
            '' if o >= 0.5 * len(R) else 'Add owners.rules to profile.json (path or file glob to team or service), or a CODEOWNERS file the scanner can read.')
        px = cfg.get('proxy')
        row('Second route check (proxy, API spec or tests)', 'ok' if px else 'thin', f'{px["name"]}: {sum(1 for r in R if r.get("px"))} of {len(R)} pass' if px else 'none configured; the page hides this column',
            '' if px else 'Optional. If the repository has a dev proxy, gateway config or API spec the scanner did not find, describe it under proxy in profile.json and set px through extra.json.')
    else:
        row('Routes and permission checks', 'empty', 'no HTTP routes found', 'If the code serves HTTP, the framework was not recognised: add routes.patterns to profile.json or list routes in extra.json. If it serves none, say so in the hand-off; the page shows an explanation instead of the view.')
    # events
    if T:
        nopub = sum(1 for t in T if not any('publish' in ' '.join(r['tags']) for r in t['refs'])); nosub = sum(1 for t in T if not any(t['type'] in s['types'] for s in Ev.get('subscriptions') or []) and not any(t['type'] in c['events'] for c in Ev.get('consumers') or []))
        described = sum(1 for t in T if t.get('desc'))
        st = 'ok' if len(T) >= 3 and described >= 0.5 * len(T) else 'thin'
        row('Events: bus, subscriptions, consumers', st, f'{len(T)} event types, {len(Ev.get("subscriptions") or [])} subscriptions, {len(Ev.get("consumers") or [])} consumer modules; {nopub} with no publish call found, {nosub} with no listener; {described} described',
            '' if st == 'ok' else 'Check the list against the code (false hits are possible) and add a one-line description for each type under eventNotes in extra.json. Remove wrong ones with events.ignore in profile.json.')
    else:
        row('Events: bus, subscriptions, consumers', 'empty', 'no event types found', 'If the code has an event bus, queue or signals, add events.publish / events.subscribe patterns (or events.registry) to profile.json, or list them in extra.json. If it has none, say so in the hand-off.')
    # flows
    if flows:
        ev = collections.Counter(e.get('st') or 'unverified' for f in flows for s in f['steps'] for e in s['ev']); tot = sum(ev.values()); bad = ev.get('unverified', 0)
        parts = list(dict.fromkeys(f['part'] for f in flows))
        st = 'ok' if len(flows) >= 5 and not bad and ev.get('verified', 0) >= 0.7 * tot else 'thin'
        row('Flows: walk-throughs and quiz', st, f'{len(flows)} flows in {len(parts)} parts, {sum(len(f["steps"]) for f in flows)} steps, {tot} code references: ' + ', '.join(f'{k} {ev[k]}' for k in STATUSES if ev.get(k)),
            '' if st == 'ok' else ('Fix the references that were not found. ' if bad else '') + ('Cite exact lines so references verify. ' if ev.get('verified', 0) < 0.7 * tot else '') + ('Write at least five flows; eight to twelve cover a large codebase well (see worklist.md for candidates).' if len(flows) < 5 else ''))
    else:
        row('Flows: walk-throughs and quiz', 'empty', 'none written yet', 'Write flows.json: the walk-throughs are authored, not scanned. Start from the candidates in worklist.md and follow references/flows.md.')
    # start here
    ov = snap.get('overview') or {}; dg = ov.get('diagrams') or []
    have = [bool(ov.get('what') and len(ov['what']) >= 60), len(dg) >= 2, bool(ov.get('run')), bool((ov.get('first') or {}).get('flows') or (ov.get('first') or {}).get('files')), bool(ov.get('terms') or any(q.get('terms') for q in snap.get('reqs') or []))]
    miss = [name for ok_, name in zip(have, ('what the system is', 'at least two authored diagrams (system context first)', 'how to run it', 'what to read first', 'the team\'s vocabulary')) if not ok_]
    row('Start here: overview, diagrams, first steps', 'ok' if not miss else 'thin', f'{len(dg)} authored diagrams and three computed ones; ' + ('overview written' if ov.get('what') else 'no overview written') + f'; run steps for {len(ov.get("run") or [])} parts; {len(ov.get("terms") or [])} terms',
        '' if not miss else 'Write overview.json following references/overview.md. Still missing: ' + '; '.join(miss) + '.')
    # business requirements
    reqs = snap.get('reqs') or []
    if reqs:
        rules = [r for q in reqs for r in q['rules']]; ev = collections.Counter(e.get('st') or 'unverified' for r in rules for e in r.get('ev') or []); bad = ev.get('unverified', 0)
        kinds = collections.Counter(r['is'] for r in rules)
        st = 'ok' if len(reqs) >= 3 and not bad and all(len(q['rules']) >= 2 for q in reqs) else 'thin'
        row('Business requirements and rules', st, f'{len(reqs)} requirements, {len(rules)} rules (' + ', '.join(f'{k} {kinds[k]}' for k in REQ_IS if kinds.get(k)) + f'), {sum(ev.values())} code references: ' + (', '.join(f'{k} {ev[k]}' for k in STATUSES if ev.get(k)) or 'none'),
            '' if st == 'ok' else ('Fix the references that were not found. ' if bad else '') + 'Write at least three requirements with two or more rules each, following references/requirements.md.')
    else:
        row('Business requirements and rules', 'thin', 'none written yet', 'Write requirements.json: what the product must do, the rules that follow, and the code behind each rule. Start from the product documents listed in worklist.md and follow references/requirements.md.')
    # links, city, compare
    web = (snap.get('meta') or {}).get('web'); blob = (cfg.get('host') or {}).get('blob', '')
    row('Links to the code host', 'ok' if web or (blob and '{web}' not in blob) else 'thin', f'{(cfg.get("host") or {}).get("name", "?")}: {web or "no remote"}', '' if web else 'No git remote. File links are hidden unless profile.json sets cfg.host.blob (for example a vscode://file/... template).')
    row('City, queue, search, compare', 'ok', f'{n} blocks, {sum(x["loc"] for x in N)} lines, {len({x["a"] for x in N})} areas; these views are computed from the sections above', '')
    return rows, {'n': n, 'edges': len(E), 'code': len(code), 'routes': len(R), 'events': len(T), 'flows': len(flows), 'top': top}


def coverage_report(snap, brief=False):
    rows, _ = coverage(snap); mark = {'ok': '[ok]   ', 'thin': '[thin] ', 'empty': '[EMPTY]'}
    out = ['What the page will have to show:']
    for area, st, facts, todo in rows: out.append(f'  {mark[st]} {area}: {facts}')
    todos = [(area, todo) for area, st, facts, todo in rows if todo]
    if todos and not brief:
        out.append(''); out.append('To do before hand-off:')
        for k, (area, todo) in enumerate(todos, 1): out.append(f'  {k}. {area}. {todo}')
    elif todos: out.append(f'  {len(todos)} of {len(rows)} areas still need work.')
    else: out.append('  Every area is filled.')
    return '\n'.join(out)


# ------------------------------------------------------------------------------------------ worklist
def worklist(snap, top_files=30):
    """Markdown that tells whoever enriches the snapshot exactly what to read and write next, and a skeleton for notes.json."""
    N = snap['modules']['nodes']; E = snap['modules']['edges']; code = snap.get('code') or []; S = signals(snap); cfg = snap.get('cfg') or {}
    R = (snap.get('routes') or {}).get('list') or []; Ev = snap.get('events') or {}; flows = snap.get('flows') or []
    by_file = collections.defaultdict(list)
    for c in code: by_file[c['p']].append(c)
    imp = collections.defaultdict(list); by = collections.defaultdict(list)
    for e in E: imp[e[0]].append(e[1]); by[e[1]].append(e[0])
    out = ['# Pathfinder worklist', '', 'Generated by build_page.py. Work top to bottom; rerun build_page.py after each part to see what is left.', '']
    # 1 notes
    todo = collections.OrderedDict(); out += ['## 1. Notes for the highest-ranked files', '',
        'For each export below, read the cited lines and write an entry in `notes.json` (skeleton: `notes.todo.json`).',
        '`s` says what it does in one sentence. `bc` says why the product needs it: the rule, risk or user need it serves. Write `cb` only where it is empty and you can see the real caller (a framework hook, a job runner, a route table).', '']
    n_files = 0
    for i in S['order']:
        p = N[i]['p']; ex = [c for c in by_file.get(p, []) if c['k'] in ('f', 'c')]
        need = [c for c in ex if not c['bc'] or not c['s']]
        if not need: continue
        n_files += 1
        if n_files > top_files: break
        ex_sorted = sorted(by_file[p], key=lambda c: c['l'])
        out.append(f'### {p}  (score {S["score"][i]}, {N[i]["loc"]} lines, {S["dep"][i]} dependents, kind {N[i]["g"]}, slice {N[i].get("sl", "?")})')
        for c in need[:14]:
            k = ex_sorted.index(c); end = ex_sorted[k + 1]['l'] - 1 if k + 1 < len(ex_sorted) else N[i]['loc']
            miss = [x for x in ('s', 'bc', 'cb') if not c[x] and (x != 'cb' or c['k'] == 'f')]
            out.append(f'- `{c["n"]}` lines {c["l"]}-{min(end, c["l"] + 120)} needs {", ".join(miss)}' + (f'; called by: {c["cb"]}' if c['cb'] else ''))
            todo[f'{p}#{c["n"]}'] = {x: '' for x in miss}
        if len(need) > 14: out.append(f'- and {len(need) - 14} more exports in this file')
        out.append('')
    if not todo: out += ['Nothing left: the highest-ranked files have their notes.', '']
    # 2 flows
    out += ['## 2. Walk-throughs to write (flows.json)', '']
    have = {f['id'] for f in flows}
    if flows: out += [f'Already written: {", ".join(f["title"] for f in flows)}.', '']
    cands = []
    entry = [x['p'] for x in N if x['g'] == 'entry'][:4]; mw = [N[i]['p'] for i in S['order'] if N[i]['g'] == 'middleware'][:4]
    if R:
        hot = collections.Counter(r['file'] for r in R).most_common(3)
        cands.append(('What happens on one request', 'Runtime', f'entry {", ".join(entry) or "?"}; middleware {", ".join(mw) or "none classified"}; a typical route file: {hot[0][0]} ({hot[0][1]} routes); then the domain and data-access files it imports'))
        auth = [N[i]['p'] for i in S['order'] if re.search(r'auth|login|session|token|oauth|jwt|passport|identity', N[i]['p'], re.I)][:6]
        if auth: cands.append(('Signing in', 'Runtime', 'candidates: ' + ', '.join(auth)))
        nog = [r for r in R if r.get('cedar')][:1]
        if nog: cands.append(('How a permission check is decided', 'Runtime', f'start at {nog[0]["file"]}:{nog[0]["line"]} ({nog[0]["m"]} {nog[0]["path"]}, {nog[0]["cedar"]}) and follow the guard into its implementation'))
    T = Ev.get('types') or []
    if T:
        best = max(T, key=lambda t: len(t['refs']))
        cands.append(('Delivering one event', 'Events and jobs', f'{best["type"]}: ' + ', '.join(f'{r["p"]}:{r["l"]} [{" ".join(r["tags"]) or "names it"}]' for r in best['refs'][:6]) + '. Use the id `eventflow` so the Events page links to it.'))
    jobs = [N[i]['p'] for i in S['order'] if N[i]['g'] == 'jobs'][:5]
    if jobs: cands.append(('One background job run', 'Events and jobs', 'candidates: ' + ', '.join(jobs)))
    integ = [N[i]['p'] for i in S['order'] if N[i]['g'] == 'integrations'][:5]
    if integ: cands.append(('Calling an outside system', 'Integrations', 'candidates: ' + ', '.join(integ)))
    load = collections.Counter()
    for i in range(len(N)): load[N[i].get('sl') or UNSLICED] += S['score'][i]
    for sl, v in [x for x in load.most_common(9) if x[0] != UNSLICED][:6]:
        files = [N[i]['p'] for i in S['order'] if N[i].get('sl') == sl][:5]
        cands.append((f'The main path through "{sl}"', 'Features', f'review load {v}; start from ' + ', '.join(files)))
    for title, part, hint in cands: out.append(f'- **{title}** (part: {part}). {hint}')
    out += ['', 'Each flow: 2 to 6 lanes, 8 to 12 steps, and for every step at least one reference `{p, l, s}` where the symbol `s` really is on line `l`. See references/flows.md.', '']
    # 3 routes, events, kinds
    out += ['## 3. Checks on what the scanner inferred', '']
    if R:
        nog = collections.Counter(r['file'] for r in R if not r.get('cedar')).most_common(8)
        out.append(f'- Routes with no {cfg.get("guard", {}).get("name", "permission check")} found, by file: ' + (', '.join(f'{p} ({c})' for p, c in nog) or 'none') + '. Open two or three and see how they really check access; if it is a pattern, add it to profile.json guard.patterns and rescan.')
        vals = collections.Counter((r.get('cedar') or '').split('(')[0] for r in R if r.get('cedar')).most_common(8)
        out.append('- Guards recognised: ' + (', '.join(f'{v} ({c})' for v, c in vals) or 'none') + '. Remove false ones with guard.ignore, or name the real guard with guard.patterns.')
    if T:
        out.append('- Event types found: ' + ', '.join(t['type'] for t in T[:40]) + (f' and {len(T) - 40} more' if len(T) > 40 else '') + '. Strike the ones that are not domain events (profile.json events.ignore) and describe the rest (extra.json eventNotes).')
    kinds = collections.Counter(x['g'] for x in N)
    out.append('- Kinds of code: ' + ', '.join(f'{k} {v}' for k, v in kinds.most_common()) + '. Sample of "other": ' + ', '.join([x['p'] for x in N if x['g'] == 'other'][:8]) + '.')
    sl = collections.Counter(x.get('sl') or UNSLICED for x in N)
    out.append('- Feature slices: ' + ', '.join(f'{k} {v}' for k, v in sl.most_common(16)) + '.')
    cyc = S['cycles']
    if cyc: out.append(f'- {len(cyc)} static import cycles; the largest has {max(len(m) for m in cyc)} files, for example ' + ', '.join(N[i]['p'] for i in max(cyc, key=len)[:4]) + '.')
    return '\n'.join(out) + '\n', todo


# ---- wording check: prompts for a second look at authored text (see references/writing.md)
_NUM = r'(?:one|two|three|four|five|six|seven|eight|nine|ten|\d+)'
_W_TITLE = [
    (re.compile(r'^%s\b[^,.;:]{2,40}[,;:.]\s*(?:and\s+)?(?:%s|a single|no)\b' % (_NUM, _NUM), re.I), 'counted slogan: name what it shows'),
    (re.compile(r'^%s\s+\w+' % _NUM, re.I), 'starts with a count the reader does not need'),
    (re.compile(r'^from\s.+\sto\s', re.I), 'from X to Y: say what it covers'),
    (re.compile(r'^\w+(?:\s\w+){0,3}\.\s+\w+(?:\s\w+){0,3}\.?$'), 'two short fragments: write one label'),
    (re.compile(r'\b(?:the power of|the art of|at its core|by design|made simple|demystified|under the hood|deep dive|at a glance)\b', re.I), 'stock phrase: name the thing'),
    (re.compile(r'[!]$'), 'exclamation mark'),
]
_W_ANY = [
    (re.compile(r"\bnot (?:just|only|merely|simply)\b[^.]{0,80}\bbut\b|\b(?:is|are|was)n[’']t (?:just |only )?about\b|\bnot about\b[^.]{0,60}\babout\b|\bmore than (?:just )?an?\b", re.I), 'negative parallelism: say the one thing'),
    (re.compile(r'\b(?:seamless(?:ly)?|robust|leverag(?:e|es|ing)|unlock(?:s|ing)?|elevat(?:e|es|ing)|supercharg\w+|streamlin\w+|cutting[- ]edge|game[- ]chang\w+|holistic|pivotal|crucial|effortless(?:ly)?|delve|tapestry|testament|ever[- ]evolving|world[- ]class|best[- ]in[- ]class|next[- ]generation|state[- ]of[- ]the[- ]art|empower\w*)\b', re.I), 'inflated word: give the consequence instead'),
    (re.compile(r'\u2014'), 'em dash: use a full stop, comma or colon'),
    (re.compile(r"\b(?:it(?:'s| is) (?:worth noting|important to note)|in today's|in a world where|when it comes to|at the end of the day|needless to say)\b", re.I), 'filler opening or signpost'),
    (re.compile(r'\?\s+(?:It|The|This|That|Because|By|Yes|No)\b'), 'question answered by the next sentence'),
]

def wording_check(snap):
    """[(where, text, why)] for authored titles and prose that match a formulaic pattern. Advice, never an error."""
    out = []; seen = set()
    def look(where, text, title=False):
        if not isinstance(text, str) or not text.strip(): return
        for rx, why in (_W_TITLE if title else []) + _W_ANY:
            if rx.search(text.strip()):
                k = (text, why)
                if k not in seen: seen.add(k); out.append((where, text.strip()[:110], why))
                return
    ov = snap.get('overview') or {}
    look('overview what', ov.get('what'))
    for d in ov.get('diagrams') or []:
        w = 'diagram ' + str(d.get('id'))
        for k in ('title', 'tab'): look(f'{w} {k}', d.get(k), True)
        for k in ('sub', 'cap'): look(f'{w} {k}', d.get(k))
        for b in d.get('body') or []:
            if isinstance(b, list) and len(b) > 1:
                for x in (b[1] if isinstance(b[1], list) else [b[1]]): look(f'{w} body', x)
        if d.get('title') and d.get('kick') and d['title'].strip().lower() == d['kick'].strip().lower(): out.append((f'{w} kick', d['kick'], 'kick repeats the title'))
    for r in ov.get('run') or []: look('run step', r.get('t'), True)
    for c in ov.get('conventions') or []: look('convention', c)
    for f in snap.get('flows') or []:
        w = 'flow ' + str(f.get('id')); look(w + ' title', f.get('title'), True); look(w + ' sub', f.get('sub'))
        for j, st in enumerate(f.get('steps') or []): look(f'{w} step {j + 1}', st.get('n'))
    for q in snap.get('reqs') or []:
        w = 'requirement ' + str(q.get('id')); look(w + ' title', q.get('title'), True)
        for k in ('need', 'how'): look(f'{w} {k}', q.get(k))
        for j, r in enumerate(q.get('rules') or []):
            for k in ('r', 'why', 'note'): look(f'{w} rule {j + 1}', r.get(k))
    for c in snap.get('code') or []:
        if c.get('bc'): look(f"note {c['p']}#{c['n']}", c['bc'])
    return out

def wording_report(snap, limit=25):
    w = wording_check(snap)
    if not w: return 'Wording check: nothing flagged.'
    lines = [f'Wording check: {len(w)} to read again (references/writing.md). These are prompts, not errors.']
    lines += [f'  - {where}: "{text}"  ->  {why}' for where, text, why in w[:limit]]
    if len(w) > limit: lines.append(f'  ... and {len(w) - limit} more')
    return '\n'.join(lines)
