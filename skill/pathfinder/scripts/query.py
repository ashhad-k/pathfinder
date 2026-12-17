#!/usr/bin/env python3
"""query.py - ask the knowledge base questions without loading it into context.

    python3 query.py --dir <knowledge dir> summary
    python3 query.py --dir D top [N]                 highest review scores, with the reasons
    python3 query.py --dir D file <path>             everything known about one file
    python3 query.py --dir D slice <name> | kind <name> | area <path>
    python3 query.py --dir D routes [text] [--no-guard]
    python3 query.py --dir D events [text]
    python3 query.py --dir D find <text>             exports whose name or notes contain the text
    python3 query.py --dir D path <from> <to>        shortest import path between two files
    python3 query.py --dir D cycles
    python3 query.py --dir D reqs                    business requirements, their rules and the code cited for each
    python3 query.py --dir D layers                  every import that breaks a layer rule, with both files and their kinds
    python3 query.py --dir D todo [N]                the N highest-ranked files and how many notes each still needs
    python3 query.py --dir D tables [text]           database tables and the files that read or write them (after a build)

Reads snapshot.json when it exists (it includes notes and flows), otherwise scan.json.
"""
import argparse, collections, json, os, signal, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rp_common as C


def main():
    if hasattr(signal, 'SIGPIPE'): signal.signal(signal.SIGPIPE, signal.SIG_DFL)      # piping into head is fine
    ap = argparse.ArgumentParser(); ap.add_argument('--dir', required=True); ap.add_argument('cmd'); ap.add_argument('args', nargs='*'); ap.add_argument('--no-guard', action='store_true')
    a = ap.parse_args(); d = os.path.abspath(a.dir)
    src = next((p for p in (os.path.join(d, 'snapshot.json'), os.path.join(d, 'scan.json')) if os.path.exists(p)), None) or sys.exit(f'No snapshot.json or scan.json in {d}')
    snap = json.load(open(src, encoding='utf-8')); N = snap['modules']['nodes']; E = snap['modules']['edges']; S = C.signals(snap); idx = S['idx']
    imp = collections.defaultdict(list); by = collections.defaultdict(list)
    for e in E: imp[e[0]].append(e[1]); by[e[1]].append(e[0])
    code = collections.defaultdict(list)
    for c in snap.get('code', []): code[c['p']].append(c)
    R = (snap.get('routes') or {}).get('list', []); T = (snap.get('events') or {}).get('types', [])
    why = lambda i: ', '.join(f'{k}+{v}' for k, v in S['parts'][i]) or 'nothing flagged'
    line = lambda i: f'{S["score"][i]:3d}  {N[i]["p"]}  ({N[i]["loc"]} lines, {S["dep"][i]} dependents, {N[i]["g"]}, slice {N[i].get("sl", "-")}; {why(i)})'
    cmd = a.cmd; arg = a.args

    def resolve(p):
        if p in idx: return idx[p]
        hits = [i for i, n in enumerate(N) if n['p'].endswith(p)]
        if len(hits) == 1: return hits[0]
        sys.exit(f'{p}: ' + ('no such file in the snapshot' if not hits else 'ambiguous: ' + ', '.join(N[i]['p'] for i in hits[:8])))

    if cmd == 'summary':
        print(C.coverage_report(snap)); print('\nMeta:', snap['meta'], '\nRoot:', snap['cfg'].get('root') or '(repository root)')
    elif cmd == 'top':
        for i in S['order'][:int(arg[0]) if arg else 25]: print(line(i))
    elif cmd == 'file':
        i = resolve(arg[0]); n = N[i]; print(line(i)); print('area', n['a'], '| packages:', ', '.join(n['ext']) or 'none')
        print(f'imports ({len(imp[i])}):', ', '.join(N[j]['p'] for j in imp[i][:40])); print(f'imported by ({len(by[i])}):', ', '.join(N[j]['p'] for j in by[i][:40]))
        for r in [r for r in R if r['file'] == n['p']][:60]: print(f'  route {r["m"]} {r["path"]}  line {r["line"]}  guard: {r.get("cedar") or "none found"}  owner: {r.get("owner") or "-"}')
        for t in T:
            for r in t['refs']:
                if r['p'] == n['p']: print(f'  event {t["type"]}  line {r["l"]}  {" ".join(r["tags"]) or "names it"}')
        for f in snap.get('flows', []):
            for j, s in enumerate(f['steps']):
                if any(e['p'] == n['p'] for e in s['ev']): print(f'  flow {f["id"]} step {j + 1}: {s["l"]}')
        fx = ((snap.get('facts') or {}).get('files') or {}).get(n['p']) or {}
        for t in fx.get('t', []): print(f'  table {t[0]}  line {t[2]}  ' + {'w': 'writes', 'r': 'reads', 'wr': 'reads and writes'}.get(t[1], t[1]) + ('  (outside its own schema)' if t[3] else ''))
        if fx.get('env'): print('  settings read:', ', '.join(fx['env']))
        if fx.get('tests'): print('  tests that import it:', ', '.join(fx['tests'][:12]))
        for c in sorted(code[n['p']], key=lambda c: c['l']):
            print(f'  {c["k"]} {c["n"]}  line {c["l"]}' + (f'\n      does: {c["s"]}' if c['s'] else '') + (f'\n      called by: {c["cb"]}' if c['cb'] else '') + (f'\n      business case: {c["bc"]}' if c['bc'] else ''))
    elif cmd in ('slice', 'kind', 'area'):
        key = {'slice': 'sl', 'kind': 'g', 'area': 'a'}[cmd]
        if not arg:
            for k, v in collections.Counter(n.get(key) or '-' for n in N).most_common(): print(f'{v:5d}  {k}')
        else:
            for i in [i for i in S['order'] if (N[i].get(key) or '') == arg[0]][:80]: print(line(i))
    elif cmd == 'routes':
        q = ' '.join(arg).lower()
        for r in R:
            if (not q or q in f'{r["m"]} {r["path"]} {r["file"]} {r.get("cedar") or ""} {r.get("owner") or ""}'.lower()) and (not a.no_guard or not r.get('cedar')):
                print(f'{r["m"]:6s} {r["path"]}  {r["file"]}:{r["line"]}  guard: {r.get("cedar") or "NONE FOUND"} ({r.get("how") or "-"}{", enforced" if r.get("enf") else ""})  owner: {r.get("owner") or "-"}')
    elif cmd == 'events':
        q = ' '.join(arg).lower(); subs = (snap.get('events') or {}).get('subscriptions', [])
        for t in T:
            if q and q not in t['type'].lower(): continue
            print(f'{t["type"]}  ({t.get("src")})  {t.get("desc") or t.get("label")}')
            for r in t['refs'][:12]: print(f'    {r["p"]}:{r["l"]}  {" ".join(r["tags"]) or "names it"}')
            for s in subs:
                if t['type'] in s['types']: print(f'    subscription {s["fn"]}  {s["p"]}:{s["l"]}')
    elif cmd == 'find':
        q = ' '.join(arg).lower(); n = 0
        for c in snap.get('code', []):
            if q in f'{c["n"]} {c["s"]} {c["cb"]} {c["bc"]}'.lower():
                print(f'{c["p"]}:{c["l"]}  {c["k"]} {c["n"]}  {c["s"][:100]}'); n += 1
                if n >= 60: print('...'); break
    elif cmd == 'path':
        s, t = resolve(arg[0]), resolve(arg[1]); prev = {s: None}; q = collections.deque([s])
        while q:
            x = q.popleft()
            if x == t: break
            for y in imp[x]:
                if y not in prev: prev[y] = x; q.append(y)
        if t not in prev: print('no import path'); return
        chain = []; x = t
        while x is not None: chain.append(N[x]['p']); x = prev[x]
        print('\n  imports '.join(reversed(chain)))
    elif cmd == 'cycles':
        for m in sorted(S['cycles'], key=len, reverse=True)[:20]: print(len(m), 'files:', ', '.join(N[i]['p'] for i in m[:10]) + (' ...' if len(m) > 10 else ''))
    elif cmd == 'reqs':
        for q in snap.get('reqs') or []:
            print(f'{q["id"]}  {q["title"]}  ({q.get("area") or "-"})')
            for r in q['rules']:
                print(f'    [{r["is"]:7s}] {r["r"]}' + (f'  -- {r["note"]}' if r.get('note') else ''))
                for e in r.get('ev') or []: print(f'              {e["p"]}:{e.get("l")}  {e["s"]}  ({e.get("st") or "not checked"})')
        if not snap.get('reqs'): print('No requirements in the snapshot. Write requirements.json and rebuild.')
    elif cmd == 'layers':
        flag = C.layer_flag((snap.get('cfg') or {}).get('layerRules') or [{'to': 'routes', 'notFrom': ['routes', 'entry']}, {'from': 'data-access', 'to': ['middleware', 'routes']}]); k = 0
        for e in E:
            if flag(N[e[0]]['g'], N[e[1]]['g']):
                if len(e) > 2 and e[2] == 2: continue                 # type-only: not counted
                k += 1; print(f'{N[e[0]]["p"]} ({N[e[0]]["g"]})  imports  {N[e[1]]["p"]} ({N[e[1]]["g"]})' + ('  [type-only or lazy import]' if len(e) > 2 and e[2] else ''))
        print(f'{k} imports break the layer rules. A false alarm usually means a file has the wrong kind: fix kinds.rules in profile.json.')
    elif cmd == 'todo':
        top = S['order'][:int(arg[0]) if arg else max(10, min(60, len(N) // 10))]; tot = ns = nb = 0
        for rank, i in enumerate(top):
            ex = [c for c in code[N[i]['p']] if c['k'] in ('f', 'c')]; a_ = sum(1 for c in ex if not c['s']); b_ = sum(1 for c in ex if not c['bc'])
            tot += len(ex); ns += a_; nb += b_
            if a_ or b_: print(f'{rank + 1:3d}  score {S["score"][i]:3d}  {N[i]["loc"]:5d} lines  {len(ex):3d} exports, {a_:3d} without a summary, {b_:3d} without a business case  {N[i]["p"]}')
        pc = lambda x: f'{round(100 * (tot - x) / tot)}%' if tot else 'n/a'
        print(f'{len(top)} files, {tot} exported functions and classes: summary on {pc(ns)}, business case on {pc(nb)} (targets 80% and 60%)')
    elif cmd == 'tables':
        F = snap.get('facts') or {}; q = ' '.join(arg).lower()
        if not F.get('tables'): sys.exit('No table facts in the snapshot. Run build_page.py with --repo; set facts.tablesFrom in profile.json if the schema lives in an unusual place.')
        for t, ps in F['tables'].items():
            if q and q not in t: continue
            print(f'{t}  ({len(ps)} files)')
            for p in ps[:40]:
                rec = next((x for x in F['files'].get(p, {}).get('t', []) if x[0] == t), None)
                if rec: print(f'    {p}:{rec[2]}  ' + {'w': 'writes', 'r': 'reads', 'wr': 'reads and writes'}.get(rec[1], rec[1]) + ('  (outside its own schema)' if rec[3] else ''))
    else:
        sys.exit(__doc__)


if __name__ == '__main__':
    main()
