#!/usr/bin/env python3
"""scan_repo.py - read a repository and write the machine-made part of a Pathfinder snapshot.

    python3 scan_repo.py --repo /path/to/repo [--out DIR] [--include GLOB ...] [--exclude GLOB ...]
                         [--max-files 6000] [--name "Display name"] [--keep-tests]

Writes <out>/scan.json (meta, cfg, modules, code, routes, events, plus scan statistics).
Reads  <out>/profile.json if it exists: repository-specific rules written by whoever runs the scan
(scope, kinds, layer rules, guard patterns, owners, event patterns, vocabulary). See references/profile.md.

Only the Python standard library is used. Parsing is by regular expression (Python files use the ast
module), so every section is a careful approximation: build_page.py reports what is thin.
"""
import argparse, ast, bisect, collections, datetime, fnmatch, hashlib, json, os, re, subprocess, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rp_common as C

# --------------------------------------------------------------------------------------------- discovery
LANG = {'.js': 'js', '.jsx': 'js', '.mjs': 'js', '.cjs': 'js', '.ts': 'js', '.tsx': 'js', '.mts': 'js', '.cts': 'js', '.vue': 'js', '.svelte': 'js',
        '.py': 'py', '.go': 'go', '.java': 'java', '.kt': 'kt', '.kts': 'kt', '.cs': 'cs', '.rb': 'rb', '.php': 'php', '.rs': 'rs',
        '.c': 'c', '.h': 'c', '.cc': 'c', '.cpp': 'c', '.cxx': 'c', '.hpp': 'c', '.hh': 'c', '.hxx': 'c'}
LANG_NAME = {'js': 'JavaScript/TypeScript', 'py': 'Python', 'go': 'Go', 'java': 'Java', 'kt': 'Kotlin', 'cs': 'C#', 'rb': 'Ruby', 'php': 'PHP', 'rs': 'Rust', 'c': 'C/C++'}
SKIP_DIRS = {'.git', '.hg', '.svn', 'node_modules', 'bower_components', 'vendor', 'third_party', 'thirdparty', '.venv', 'venv', '__pycache__', '.tox', '.mypy_cache', '.pytest_cache',
             '.next', '.nuxt', '.svelte-kit', '.turbo', '.cache', '.parcel-cache', 'coverage', '.nyc_output', '.gradle', '.mvn', '.idea', '.vscode', 'Pods', '.terraform', 'site-packages',
             '.reviewplane', '.pathfinder', 'dist', 'target', '.yarn', '.pnpm-store', 'DerivedData'}
UNTRACKED_SKIP = SKIP_DIRS | {'build', 'out', 'obj', 'bin'}
TEST_RE = re.compile(r'(^|/)(tests?|__tests__|specs?|__mocks__|mocks?|e2e|cypress|playwright|testdata|test-utils|testing|fixtures?|__fixtures__|stories|__snapshots__|benchmarks?)/'
                     r'|[._-](test|tests|spec|stories|e2e|bench|mock|fixture)\.[a-z]+$|(^|/)test_[^/]+\.py$|_test\.(go|py|rb|rs)$|(Tests?|IT|Spec)\.(java|kt|cs)$|(^|/)conftest\.py$|_spec\.rb$', re.I)
DOCS_RE = re.compile(r'(^|/)(docs?|documentation|examples?|samples?|demos?|website|scripts?/release|\.github|\.storybook|\.husky)/', re.I)
GEN_RE = re.compile(r'\.min\.(js|css)$|\.bundle\.js$|\.d\.ts$|\.pb\.go$|_pb2(_grpc)?\.py$|\.generated\.\w+$|\.g\.(cs|dart)$|\.designer\.cs$|(^|/)(generated|__generated__|gen)/'
                    r'|(^|/)migrations/\d[\w.-]*\.(py|sql|js|ts|rb|php)$|(^|/)db/migrate/|(^|/)Migrations/\d[\w.-]*\.cs$|\.snap$|-lock\.|\.lock$', re.I)
TOOLING_RE = re.compile(r'(^|/)([\w.-]+\.config\.(js|cjs|mjs|ts|mts)|\.eslintrc\.(js|cjs)|\.prettierrc\.(js|cjs)|gulpfile\.\w+|Gruntfile\.\w+|setup\.py|noxfile\.py|Rakefile|babel\.config\.\w+|jest\.setup\.\w+|webpack\.[\w.-]+\.js)$', re.I)


def sh(cmd, cwd):
    try:
        return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=120).stdout.strip()
    except Exception:
        return ''


KEEP_PREFIX = []      # folders a profile's `keep` globs name; the untracked walk must not prune them


def list_files(repo):
    """Tracked files when the folder is a git work tree, otherwise a walk that skips the usual build and vendor folders."""
    out = sh(['git', 'ls-files', '-z', '--cached', '--others', '--exclude-standard'], repo) if os.path.isdir(os.path.join(repo, '.git')) or sh(['git', 'rev-parse', '--is-inside-work-tree'], repo) == 'true' else ''
    if out:
        files = [f for f in out.split('\0') if f and not any(seg in SKIP_DIRS or (seg.startswith('.') and seg not in ('.', '..')) for seg in f.split('/')[:-1])]
        return files, True
    files = []
    for base, dirs, names in os.walk(repo):
        rel = os.path.relpath(base, repo).replace(os.sep, '/')
        dirs[:] = [d for d in dirs if not d.startswith('.') and (d not in UNTRACKED_SKIP or any(k.startswith((d if rel == '.' else f'{rel}/{d}') + '/') for k in KEEP_PREFIX))]
        for n in names:
            files.append(n if rel == '.' else f'{rel}/{n}')
    return files, False


def git_meta(repo):
    sha = sh(['git', 'rev-parse', 'HEAD'], repo)
    meta = {'sha': sha, 'short': sha[:8], 'date': sh(['git', 'show', '-s', '--format=%cs', 'HEAD'], repo) or datetime.date.today().isoformat(), 'web': ''}
    url = sh(['git', 'remote', 'get-url', 'origin'], repo) or sh(['git', 'config', '--get', 'remote.origin.url'], repo)
    m = re.match(r'^(?:ssh://)?git@([^:/]+)[:/](.+?)(?:\.git)?/?$', url) or re.match(r'^https?://(?:[^@/]+@)?([^/]+)/(.+?)(?:\.git)?/?$', url)
    if m and not re.search(r'[\s<>"\']', url):
        meta['web'] = f'https://{m.group(1)}/{m.group(2)}'
    branch = sh(['git', 'rev-parse', '--abbrev-ref', 'HEAD'], repo)
    return meta, (branch if branch and branch != 'HEAD' else 'main')


def host_cfg(web):
    h = web.lower()
    if not web:
        return {'name': 'the repository', 'blob': '', 'line': ''}      # no remote: the page hides its open-in-host links
    if 'gitlab' in h: return {'name': 'GitLab', 'blob': '{web}/-/blob/{sha}/{path}', 'line': '#L{line}'}
    if 'bitbucket' in h: return {'name': 'Bitbucket', 'blob': '{web}/src/{sha}/{path}', 'line': '#lines-{line}'}
    if 'dev.azure.com' in h or 'visualstudio.com' in h: return {'name': 'Azure DevOps', 'blob': '{web}?version=GC{sha}&path=/{path}', 'line': '&line={line}&lineEnd={line}&lineStartColumn=1&lineEndColumn=200'}
    if 'gitea' in h or 'codeberg' in h: return {'name': 'Gitea', 'blob': '{web}/src/commit/{sha}/{path}', 'line': '#L{line}'}
    return {'name': 'GitHub', 'blob': '{web}/blob/{sha}/{path}', 'line': '#L{line}'}


def glob_match(path, pats):
    for p in pats:
        p = p.rstrip('/')
        if fnmatch.fnmatchcase(path, p) or fnmatch.fnmatchcase(path, p + '/*') or path == p or path.startswith(p + '/'):
            return True
    return False


class F:
    """One source file."""
    __slots__ = ('p', 'lang', 'text', 'code', 'lines', 'loc', 'imports', 'decls', 'funcs', 'tokens', 'pkg', 'binds', 'extra', 'i')

    def __init__(self, p, lang, text):
        self.p, self.lang, self.text = p, lang, text
        self.code = None            # text with comments blanked out, same length and line breaks
        self.lines = None
        self.loc = text.count('\n') + (0 if text.endswith('\n') or not text else 1)
        self.imports = []           # (spec, dynamic 0/1, line, names or None)
        self.decls = []             # dict(n, k, l, doc)
        self.funcs = []             # (line, name) of every function, exported or not: used to name a caller
        self.tokens = None
        self.pkg = ''               # package / namespace / module name where the language has one
        self.binds = {}             # local name -> import spec (JS) or imported symbol
        self.extra = {}
        self.i = -1


def read_text(path, limit=1_500_000):
    try:
        if os.path.getsize(path) > limit: return None
        with open(path, 'rb') as fh: raw = fh.read()
    except OSError:
        return None
    if b'\0' in raw[:4000]: return None
    try: t = raw.decode('utf-8')
    except UnicodeDecodeError: t = raw.decode('latin-1')
    if t.startswith('﻿'): t = t[1:]
    n = t.count('\n') + 1
    if len(t) / n > 400 and len(t) > 20000: return None     # minified or generated
    return t.replace('\r\n', '\n').replace('\r', '\n')


# --------------------------------------------------------------------------------------------- text helpers
_C_TOK = re.compile(r'("(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'|`(?:\\.|[^`\\])*`)|(/\*.*?\*/|//[^\n]*)', re.S)
_HASH_TOK = re.compile(r'("(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\')|(#[^\n]*)')
_blank = lambda s: re.sub(r'[^\n]', ' ', s)


def blank_comments(text, lang):
    """Comments become spaces; strings stay. Length and line numbers are unchanged."""
    if lang in ('rb',):
        t = re.sub(r'^=begin\b.*?^=end\b[^\n]*', lambda m: _blank(m.group(0)), text, flags=re.S | re.M)
        return _HASH_TOK.sub(lambda m: m.group(1) if m.group(1) else _blank(m.group(2)), t)
    if lang == 'php':
        t = _C_TOK.sub(lambda m: m.group(1) if m.group(1) else _blank(m.group(2)), text)
        return re.sub(r'(?m)(^|\s)#(?!\[)[^\n]*', lambda m: m.group(1) + _blank(m.group(0)[len(m.group(1)):]), t)
    return _C_TOK.sub(lambda m: m.group(1) if m.group(1) else _blank(m.group(2)), text)


def line_of(text, pos, _cache={}):
    key = id(text)
    starts = _cache.get(key)
    if starts is None or starts[0] is not text:
        idx = [0]; idx.extend(m.end() for m in re.finditer(r'\n', text))
        _cache.clear(); _cache[key] = starts = (text, idx)
    return bisect.bisect_right(starts[1], pos)


def balanced(text, start, open_ch='(', close_ch=')', limit=6000):
    """Text from the bracket at `start` to its partner (inclusive), or up to `limit` characters."""
    depth = 0; i = start; end = min(len(text), start + limit); q = None
    while i < end:
        ch = text[i]
        if q:
            if ch == '\\': i += 2; continue
            if ch == q: q = None
        elif ch in '"\'`': q = ch
        elif ch == open_ch: depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0: return text[start:i + 1]
        i += 1
    return text[start:end]


DOC_LINE = {'js': r'\s*(//|\*|/\*\*?)', 'go': r'\s*//', 'java': r'\s*(//|\*|/\*\*?)', 'kt': r'\s*(//|\*|/\*\*?)', 'cs': r'\s*(///?|\*|/\*\*?)', 'rb': r'\s*#', 'php': r'\s*(//|\*|/\*\*?|#(?!\[))',
            'rs': r'\s*(///?|//!|\*|/\*\*?)', 'c': r'\s*(//|\*|/\*\*?)', 'py': r'\s*#'}
SKIP_ABOVE = re.compile(r'^\s*(@[\w.]+(\(.*\))?|#\[.*\]|\[[\w.,\s()"=:<>]+\]|#!\[.*\]|template\s*<.*>|export\s*$|public\s*$|static\s*$)\s*$')


def doc_above(lines, idx, lang):
    """The comment block that ends on the line before lines[idx] (annotations and decorators in between are skipped)."""
    pat = re.compile(DOC_LINE.get(lang, r'\s*(//|#|\*)'))
    j = idx - 1
    while j >= 0 and (SKIP_ABOVE.match(lines[j]) or (lines[j].rstrip().endswith(')') and re.match(r'^\s*@', lines[j]))): j -= 1
    out = []
    while j >= 0 and len(out) < 60:
        ln = lines[j]
        if not ln.strip():
            break
        if pat.match(ln) or ln.strip().endswith('*/') or (out and '/*' in ln):
            out.append(ln); j -= 1
            if ln.lstrip().startswith('/*'): break
        else:
            break
    out.reverse()
    return clean_doc('\n'.join(out))


def clean_doc(doc):
    if not doc: return ''
    doc = re.sub(r'^\s*/\*+!?', '', doc); doc = re.sub(r'\*+/\s*$', '', doc)
    lines = []
    for ln in doc.split('\n'):
        ln = re.sub(r'^\s*(///?|//!|#+|\*+|--)\s?', '', ln.rstrip())
        lines.append(ln)
    doc = '\n'.join(lines)
    doc = re.sub(r'</?(summary|remarks|para|c|code|see|returns|value)\b[^>]*>', '', doc)
    doc = re.sub(r'<param\b[^>]*>.*?</param>', '', doc, flags=re.S)
    return doc.strip()


CB_LABEL = re.compile(r'^\s*@?(called[ _-]?by|callers?|used[ _-]?by|invoked[ _-]?by|consumers?)\s*[:\-–]\s*(.*)$', re.I)
BC_LABEL = re.compile(r'^\s*@?(business[ _-]?case|business[ _-]?(reason|rule|context)|why|rationale|purpose|motivation|reason)\s*[:\-–]\s*(.*)$', re.I)
TAG_LINE = re.compile(r'^\s*(@\w+|:param|:return|:raises|Args:|Returns:|Raises:|Parameters|Example|Examples:|Usage:|Note:|TODO|FIXME|eslint-|istanbul |noqa|type:|pylint:|ts-|prettier-)', re.I)


def squeeze(s, n):
    s = re.sub(r'\s+', ' ', s or '').strip()
    return s if len(s) <= n else s[:n - 1].rstrip() + '…'


def parse_notes(doc):
    """(summary, called by, business case) from a doc comment. Labelled lines win; the first paragraph is the summary."""
    if not doc: return '', '', ''
    s, cb, bc = [], [], []; cur = s; seen_blank = False
    for ln in doc.split('\n'):
        m = CB_LABEL.match(ln)
        if m: cur = cb; cur.append(m.group(2)); continue
        m = BC_LABEL.match(ln)
        if m: cur = bc; cur.append(m.group(3)); continue
        if TAG_LINE.match(ln):
            cur = None; continue
        if not ln.strip():
            if cur is s and s: seen_blank = True
            if cur is not s: cur = None
            continue
        if cur is s and seen_blank: continue
        if cur is not None: cur.append(ln.strip())
    return squeeze(' '.join(s), 220), squeeze(' '.join(cb), 280), squeeze(' '.join(bc), 280)


# --------------------------------------------------------------------------------------------- language drivers
# Each driver fills f.imports, f.decls, f.funcs (and f.pkg / f.binds where useful) from one file.
def D(n, k, l, doc=''):
    return {'n': n, 'k': k, 'l': l, 'doc': doc}


JS_IMPORT = re.compile(r'\bimport\s+(?:type\s+)?([\w$*\s{},]+?)\s+from\s*["\']([^"\'\n]+)["\']')
JS_IMPORT_BARE = re.compile(r'(?m)^\s*import\s*["\']([^"\'\n]+)["\']')
JS_REEXPORT = re.compile(r'\bexport\s+(?:type\s+)?(\*(?:\s+as\s+[\w$]+)?|\{[^}]*\})\s*from\s*["\']([^"\'\n]+)["\']')
JS_REQUIRE = re.compile(r'(?:\b(?:const|let|var)\s+([\w$]+|\{[^}]*\})\s*=\s*)?\brequire\s*\(\s*["\']([^"\'\n]+)["\']\s*\)')
JS_DYN = re.compile(r'\bimport\s*\(\s*["\']([^"\'\n]+)["\']\s*\)')
JS_EXPORT = re.compile(r'(?m)^[ \t]*export\s+(default\s+)?(?:declare\s+)?(?:abstract\s+)?(async\s+function\*?|function\*?|class|const|let|var|type|interface|enum|namespace)\s+([\w$]+)')
JS_EXPORT_DEFAULT = re.compile(r'(?m)^[ \t]*export\s+default\s+(?!function|class|async|abstract)([\w$]+)?')
JS_EXPORT_LIST = re.compile(r'\bexport\s*\{([^}]*)\}(?!\s*from)')
JS_CJS_OBJ = re.compile(r'\bmodule\.exports\s*=\s*\{')
JS_CJS_ONE = re.compile(r'\bmodule\.exports\s*=\s*(?:new\s+)?(?:async\s+)?(?:function\s*\*?\s*|class\s+)?([\w$]+)')
JS_CJS_PROP = re.compile(r'(?m)^[ \t]*(?:module\.)?exports\.([\w$]+)\s*=\s*(.{0,40})')
JS_FUNC = re.compile(r'(?m)^[ \t]*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\*?\s+([\w$]+)|^[ \t]*(?:export\s+)?(?:const|let|var)\s+([\w$]+)\s*(?::[^=\n]+)?=\s*(?:async\s*)?(?:function\b|\([^)\n]*\)\s*(?::[^=\n]+)?=>|[\w$]+\s*=>)')
JS_LOCAL = lambda name: re.compile(r'(?m)^[ \t]*(?:export\s+)?(?:default\s+)?(?:(async\s+function\*?|function\*?|class)\s+%s\b|(const|let|var)\s+%s\s*(?::[^=\n]+)?=\s*(.{0,60}))' % (re.escape(name), re.escape(name)))
JS_METHOD = re.compile(r'(?m)^[ \t]+(?:public\s+|static\s+|async\s+|override\s+|readonly\s+)*(?!private\b|protected\b|if\b|for\b|while\b|switch\b|catch\b|return\b|function\b|constructor\b|else\b|do\b|try\b|await\b|new\b|get\s|set\s)([A-Za-z_$][\w$]*)\s*(?:<[^>\n]*>)?\s*\([^)\n]*\)\s*(?::\s*[^{\n;]+)?\{')


def js_kind(word, rhs=''):
    if word and ('function' in word): return 'f'
    if word == 'class': return 'c'
    if word in ('type', 'interface', 'enum', 'namespace'): return 't'
    r = (rhs or '').strip()
    if re.match(r'(async\s*)?(function\b|\([^)]*\)\s*(:[^=]+)?=>|[\w$]+\s*=>)', r) or re.match(r'(async\s*)?\(', r) and '=>' in r: return 'f'
    if re.match(r'[\w$.]+\(\s*(async\s*)?(function\b|\([^)]*\)\s*=>|[\w$]+\s*=>)', r): return 'f'      # catchAsync(async (req, res) => ...)
    if r.startswith('class'): return 'c'
    return 'v'


def parse_js(f):
    text = f.text
    if f.p.endswith(('.vue', '.svelte')):       # keep only the script blocks, on their own lines
        keep = [' '] * len(text)
        for m in re.finditer(r'<script\b[^>]*>(.*?)</script>', text, re.S):
            keep[m.start(1):m.end(1)] = text[m.start(1):m.end(1)]
        text = ''.join('\n' if o == '\n' else k for o, k in zip(f.text, keep))
    code = f.code = blank_comments(text, 'js'); lines = f.lines = f.text.split('\n')
    L = lambda pos: line_of(code, pos)

    def bind(clause, spec):
        clause = clause.strip()
        m = re.match(r'^([\w$]+)', clause)
        if m and not clause.startswith('{') and not clause.startswith('*'): f.binds[m.group(1)] = spec
        m = re.search(r'\*\s+as\s+([\w$]+)', clause)
        if m: f.binds[m.group(1)] = spec
        m = re.search(r'\{([^}]*)\}', clause)
        if m:
            for part in m.group(1).split(','):
                part = re.sub(r'^\s*type\s+', '', part.strip())
                if not part: continue
                local = re.split(r'\s+as\s+|\s*:\s*', part)[-1].strip()
                if re.match(r'^[\w$]+$', local): f.binds[local] = spec

    for m in JS_IMPORT.finditer(code):
        # `import type {..}` and `import {type A, type B}` vanish at compile time: flag 2, kept out of cycles like a dynamic import
        names = m.group(1).strip(); inner = names.strip('{} \n')
        tonly = bool(re.match(r'import\s+type\s', code[m.start():m.start() + 24])) or (names.startswith('{') and inner and all(re.match(r'type\s', x.strip()) for x in inner.split(',') if x.strip()))
        f.imports.append((m.group(2), 2 if tonly else 0, L(m.start()), None)); bind(m.group(1), m.group(2))
    for m in JS_IMPORT_BARE.finditer(code): f.imports.append((m.group(1), 0, L(m.start()), None))
    for m in JS_REEXPORT.finditer(code): f.imports.append((m.group(2), 0, L(m.start()), None))
    for m in JS_REQUIRE.finditer(code):
        f.imports.append((m.group(2), 0, L(m.start()), None))
        if m.group(1): bind(m.group(1), m.group(2))
    for m in JS_DYN.finditer(code): f.imports.append((m.group(1), 1, L(m.start()), None))
    for m in JS_FUNC.finditer(code): f.funcs.append((L(m.start()), m.group(1) or m.group(2)))

    seen = {}

    def add(name, kind, line):
        if not name or name in seen or not re.match(r'^[\w$.]+$', name): return
        seen[name] = 1
        f.decls.append(D(name, kind, line, doc_above(lines, line - 1, 'js')))

    def local(name):
        m = JS_LOCAL(name).search(code)
        if not m: return None
        return js_kind(m.group(1) or '', m.group(3) or ''), L(m.start())

    for m in JS_EXPORT.finditer(code):
        word, name = m.group(2), m.group(3); rhs = code[m.end():m.end() + 80]
        rhs = re.sub(r'^\s*(?::[^=\n]+)?=\s*', '', rhs) if word in ('const', 'let', 'var') else ''
        k = js_kind(word, rhs); ln = L(m.start()); add(name, k, ln)
        if k == 'c': js_methods(f, code, m.end(), name, add)
    for m in JS_EXPORT_DEFAULT.finditer(code):
        name = m.group(1); info = local(name) if name else None
        add(name or 'default', info[0] if info else 'v', info[1] if info else L(m.start()))
    for m in JS_EXPORT_LIST.finditer(code):
        for part in m.group(1).split(','):
            part = re.sub(r'^\s*type\s+', '', part.strip())
            if not part: continue
            bits = re.split(r'\s+as\s+', part); src = bits[0].strip(); name = bits[-1].strip(); info = local(src)
            add(name, info[0] if info else 'v', info[1] if info else L(m.start()))
    m = JS_CJS_OBJ.search(code)
    if m:
        body = balanced(code, m.end() - 1, '{', '}', 20000)[1:-1]; depth = 0; cur = ''; parts = []
        for ch in body:
            if ch in '{[(': depth += 1
            elif ch in '}])': depth -= 1
            if ch == ',' and depth == 0: parts.append(cur); cur = ''
            else: cur += ch
        parts.append(cur); base = m.end()
        for part in parts:
            pm = re.match(r'\s*(?:async\s+)?(?:\.\.\.)?([\w$]+)\s*(:\s*(.{0,60})|\(|$|\s*$)', part, re.S)
            if pm and not part.strip().startswith('...'):
                name = pm.group(1); val = (pm.group(3) or '').strip(); src = val if re.match(r'^[\w$]+$', val) else name
                info = local(src); pos = base + body.find(part)
                kind = info[0] if info else ('f' if pm.group(2) == '(' or js_kind('', val) == 'f' else js_kind('', val))
                add(name, kind, info[1] if info else L(pos))
    else:
        m = JS_CJS_ONE.search(code)
        if m and m.group(1) not in ('require', 'Object', 'function', 'class', 'async', 'new'):
            name = m.group(1); info = local(name)
            add(name, info[0] if info else ('c' if 'class' in m.group(0) else 'f' if 'function' in m.group(0) else 'v'), info[1] if info else L(m.start()))
            if info and info[0] == 'c':
                cm = re.search(r'\bclass\s+%s\b' % re.escape(name), code)
                if cm: js_methods(f, code, cm.end(), name, add)
    for m in JS_CJS_PROP.finditer(code):
        name = m.group(1); info = local(name)
        add(name, info[0] if info else js_kind('', m.group(2)), info[1] if info else L(m.start()))


def js_methods(f, code, pos, cls, add, cap=40):
    b = code.find('{', pos)
    if b < 0: return
    body = balanced(code, b, '{', '}', 120000); n = 0
    for m in JS_METHOD.finditer(body):
        name = m.group(1)
        if name.startswith('_') or name.startswith('#'): continue
        line = line_of(code, b + m.start(1)); f.funcs.append((line, f'{cls}.{name}'))
        # only methods at the first nesting level of the class body
        if body.count('{', 0, m.start()) - body.count('}', 0, m.start()) != 1: continue
        add(f'{cls}.{name}', 'f', line); n += 1
        if n >= cap: break


def parse_py(f):
    f.lines = f.text.split('\n'); f.code = f.text
    try:
        tree = ast.parse(f.text)
    except (SyntaxError, ValueError, RecursionError):
        return parse_py_regex(f)
    f.extra['ast'] = tree
    allnames = None
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == '__all__' for t in node.targets) and isinstance(node.value, (ast.List, ast.Tuple)):
            allnames = {e.value for e in node.value.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)}
    top = set(id(n) for n in tree.body)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                f.imports.append((a.name, 0 if id(node) in top else 1, node.lineno, None)); f.binds[(a.asname or a.name).split('.')[0]] = a.name
        elif isinstance(node, ast.ImportFrom):
            mod = '.' * (node.level or 0) + (node.module or '')
            names = [a.name for a in node.names]
            f.imports.append((mod, 0 if id(node) in top else 1, node.lineno, names))
            for a in node.names: f.binds[a.asname or a.name] = mod
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            f.funcs.append((node.lineno, node.name))
    public = lambda n: (n in allnames) if allnames is not None else not n.startswith('_')

    def doc(node):
        d = ast.get_docstring(node) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) else None
        if d: return d
        line = (node.decorator_list[0].lineno if getattr(node, 'decorator_list', None) else node.lineno)
        return doc_above(f.lines, line - 1, 'py')

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and public(node.name):
            f.decls.append(D(node.name, 'f', node.lineno, doc(node)))
        elif isinstance(node, ast.ClassDef) and public(node.name):
            f.decls.append(D(node.name, 'c', node.lineno, doc(node))); n = 0
            for sub in node.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)) and not sub.name.startswith('_') and n < 40:
                    f.decls.append(D(f'{node.name}.{sub.name}', 'f', sub.lineno, doc(sub))); n += 1
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for t in targets:
                if isinstance(t, ast.Name) and t.id != '__all__' and ((allnames is not None and t.id in allnames) or (allnames is None and re.match(r'^[A-Z][A-Z0-9_]{2,}$', t.id))):
                    f.decls.append(D(t.id, 'v', node.lineno, doc_above(f.lines, node.lineno - 1, 'py')))


def parse_py_regex(f):
    for m in re.finditer(r'(?m)^(\s*)(?:from\s+([.\w]+)\s+import\s+([^\n#]+)|import\s+([\w.]+))', f.text):
        ln = line_of(f.text, m.start()); dyn = 1 if m.group(1) else 0
        if m.group(2): f.imports.append((m.group(2), dyn, ln, [x.strip().split(' as ')[0] for x in m.group(3).strip('() ').split(',') if x.strip()]))
        else: f.imports.append((m.group(4), dyn, ln, None))
    for m in re.finditer(r'(?m)^(async\s+def|def|class)\s+(\w+)', f.text):
        ln = line_of(f.text, m.start())
        if 'def' in m.group(1): f.funcs.append((ln, m.group(2)))
        if not m.group(2).startswith('_'): f.decls.append(D(m.group(2), 'c' if m.group(1) == 'class' else 'f', ln, doc_above(f.lines, ln - 1, 'py')))


def parse_go(f):
    code = f.code = blank_comments(f.text, 'go'); lines = f.lines = f.text.split('\n'); L = lambda pos: line_of(code, pos)
    m = re.search(r'(?m)^package\s+(\w+)', code); f.pkg = m.group(1) if m else ''
    for m in re.finditer(r'(?m)^import\s*\(([^)]*)\)|^import\s+(?:([\w.]+)\s+)?"([^"]+)"', code):
        if m.group(1) is not None:
            for im in re.finditer(r'(?m)^\s*(?:([\w.]+)\s+)?"([^"]+)"', m.group(1)):
                f.imports.append((im.group(2), 0, L(m.start(1) + im.start()), None)); f.binds[im.group(1) or im.group(2).rsplit('/', 1)[-1].replace('-', '_')] = im.group(2)
        else:
            f.imports.append((m.group(3), 0, L(m.start()), None)); f.binds[m.group(2) or m.group(3).rsplit('/', 1)[-1].replace('-', '_')] = m.group(3)
    for m in re.finditer(r'(?m)^func\s+(?:\(\s*\w*\s*\*?(\w+)(?:\[[^\]]*\])?\s*\)\s*)?(\w+)\s*[(\[]', code):
        recv, name = m.group(1), m.group(2); ln = L(m.start()); full = f'{recv}.{name}' if recv else name
        f.funcs.append((ln, full))
        if name[:1].isupper() and (not recv or recv[:1].isupper()): f.decls.append(D(full, 'f', ln, doc_above(lines, ln - 1, 'go')))
    for m in re.finditer(r'(?m)^type\s+(\w+)\s+(struct|interface|func|\w)', code):
        if m.group(1)[:1].isupper():
            ln = L(m.start()); f.decls.append(D(m.group(1), 'c' if m.group(2) == 'struct' else 't', ln, doc_above(lines, ln - 1, 'go')))
    for m in re.finditer(r'(?m)^(?:var|const)\s+(\w+)\b|^(?:var|const)\s*\(([^)]*)\)', code):
        if m.group(1):
            if m.group(1)[:1].isupper(): ln = L(m.start()); f.decls.append(D(m.group(1), 'v', ln, doc_above(lines, ln - 1, 'go')))
        else:
            for vm in re.finditer(r'(?m)^\s*([A-Z]\w*)\b', m.group(2)):
                ln = L(m.start(2) + vm.start(1)); f.decls.append(D(vm.group(1), 'v', ln, doc_above(lines, ln - 1, 'go')))


JV_TYPE = re.compile(r'(?m)^[ \t]*(?:@\w+(?:\([^)\n]*\))?\s+)*((?:public|protected|private|internal|abstract|final|static|sealed|open|data|partial|readonly|unsafe|export)\s+)*(class|interface|enum|record|struct|object|trait|@interface)\s+(\w+)')
JV_METHOD = re.compile(r'(?m)^[ \t]+(?:@\w+(?:\([^)\n]*\))?\s+)*((?:public|protected|internal|static|final|abstract|synchronized|virtual|override|async|sealed|default|extern|new|unsafe|suspend|open|inline|operator)\s+)+(?:<[^>\n]+>\s+)?(?:[\w.<>\[\],?\s]+?\s+)?(\w+)\s*\(([^)\n]*)\)?\s*(?:throws\s+[\w.,\s]+)?\s*(?:where\s+[^{\n]+)?(\{|=>|;|$)')
KT_FUN = re.compile(r'(?m)^([ \t]*)(?:@\w+(?:\([^)\n]*\))?\s+)*((?:public|internal|protected|private|override|suspend|inline|open|abstract|operator|infix|tailrec)\s+)*fun\s+(?:<[^>\n]+>\s+)?(?:[\w.<>?]+\.)?(\w+)\s*\(')


def parse_java(f):
    lang = f.lang; code = f.code = blank_comments(f.text, lang); lines = f.lines = f.text.split('\n'); L = lambda pos: line_of(code, pos)
    m = re.search(r'(?m)^\s*package\s+([\w.]+)', code); f.pkg = m.group(1) if m else ''
    for m in re.finditer(r'(?m)^\s*import\s+(static\s+)?([\w.]+)(\.\*)?', code):
        f.imports.append((m.group(2) + ('.*' if m.group(3) else ''), 0, L(m.start()), None)); f.binds[m.group(2).rsplit('.', 1)[-1]] = m.group(2)
    types = []
    for m in JV_TYPE.finditer(code):
        mods = m.group(0); name = m.group(3); ln = L(m.start(3))
        types.append((m.start(), name))
        if 'private' in mods.split(name)[0]: continue
        f.decls.append(D(name, 't' if m.group(2) in ('interface', 'trait', '@interface', 'enum') else 'c', ln, doc_above(lines, ln - 1, lang)))
    owner = lambda pos: next((n for s, n in reversed(types) if s <= pos), '')
    if lang == 'kt':
        for m in KT_FUN.finditer(code):
            mods = m.group(2) or ''; name = m.group(3); ln = L(m.start(3)); own = owner(m.start()) if m.group(1) else ''
            full = f'{own}.{name}' if own else name; f.funcs.append((ln, full))
            if 'private' not in m.group(0).split('fun')[0]: f.decls.append(D(full, 'f', ln, doc_above(lines, ln - 1, lang)))
        return
    n = collections.Counter()
    for m in JV_METHOD.finditer(code):
        mods = m.group(0).split(m.group(2) + '(')[0]; name = m.group(2); own = owner(m.start())
        if name in ('if', 'for', 'while', 'switch', 'catch', 'return', 'new', 'throw', 'else', 'synchronized', 'using', 'lock', 'foreach') or not own: continue
        ln = L(m.start(2)); full = f'{own}.{name}'; f.funcs.append((ln, full))
        if 'public' in mods and name != own and n[own] < 40:
            n[own] += 1; f.decls.append(D(full, 'f', ln, doc_above(lines, ln - 1, lang)))


def parse_cs(f):
    code = f.code = blank_comments(f.text, 'cs'); L = lambda pos: line_of(code, pos)
    m = re.search(r'(?m)^\s*namespace\s+([\w.]+)', code); ns = m.group(1) if m else ''
    for m in re.finditer(r'(?m)^\s*(?:global\s+)?using\s+(?:static\s+)?(?:\w+\s*=\s*)?([\w.]+)\s*;', code):
        f.imports.append((m.group(1), 0, L(m.start()), None))
    f.lang = 'cs'; parse_java_like_cs(f, code); f.pkg = ns


def parse_java_like_cs(f, code):
    lines = f.lines = f.text.split('\n'); L = lambda pos: line_of(code, pos); types = []
    for m in JV_TYPE.finditer(code):
        name = m.group(3); ln = L(m.start(3)); types.append((m.start(), name))
        if re.search(r'\bprivate\b', m.group(0)): continue
        f.decls.append(D(name, 't' if m.group(2) in ('interface', 'enum') else 'c', ln, doc_above(lines, ln - 1, 'cs')))
    owner = lambda pos: next((n for s, n in reversed(types) if s <= pos), ''); n = collections.Counter()
    for m in JV_METHOD.finditer(code):
        name = m.group(2); own = owner(m.start()); mods = m.group(0).split(name + '(')[0]
        if name in ('if', 'for', 'while', 'switch', 'catch', 'return', 'new', 'throw', 'else', 'using', 'lock', 'foreach', 'nameof', 'typeof') or not own: continue
        ln = L(m.start(2)); full = f'{own}.{name}'; f.funcs.append((ln, full))
        if 'public' in mods and name != own and n[own] < 40:
            n[own] += 1; f.decls.append(D(full, 'f', ln, doc_above(lines, ln - 1, 'cs')))


def parse_rb(f):
    code = f.code = blank_comments(f.text, 'rb'); lines = f.lines = f.text.split('\n'); L = lambda pos: line_of(code, pos)
    for m in re.finditer(r'(?m)^\s*(require_relative|require|load)\s*\(?\s*["\']([^"\']+)["\']', code):
        f.imports.append((('./' if m.group(1) == 'require_relative' else '') + m.group(2), 0, L(m.start()), None))
    stack = []; private_at = {}
    for m in re.finditer(r'(?m)^([ \t]*)(class|module|def|private|protected|public)\b[ \t]*((?:self\.)?[\w:.?!=]+)?', code):
        ind = len(m.group(1).expandtabs(2)); word = m.group(2); name = m.group(3) or ''; ln = L(m.start(2))
        while stack and stack[-1][0] >= ind and word in ('class', 'module'): stack.pop()
        if word in ('class', 'module'):
            full = '::'.join([s[1] for s in stack] + [name]); stack.append((ind, name)); private_at.pop(ind + 2, None)
            f.decls.append(D(full, 'c', ln, doc_above(lines, ln - 1, 'rb')))
        elif word in ('private', 'protected') and not name: private_at[ind] = True
        elif word == 'public' and not name: private_at.pop(ind, None)
        elif word == 'def' and name:
            own = stack[-1][1] if stack and stack[-1][0] < ind else ''; nm = name.replace('self.', '')
            full = f'{own}.{nm}' if own else nm; f.funcs.append((ln, full))
            if not private_at.get(ind) and not nm.startswith('_') and nm != 'initialize': f.decls.append(D(full, 'f', ln, doc_above(lines, ln - 1, 'rb')))
    for m in re.finditer(r'(?m)^[ \t]*([A-Z][A-Z0-9_]{2,})\s*=[^=]', code):
        ln = L(m.start(1)); f.decls.append(D(m.group(1), 'v', ln, doc_above(lines, ln - 1, 'rb')))
    f.extra['consts'] = set(re.findall(r'\b([A-Z]\w+(?:::[A-Z]\w+)*)\b', code))


def parse_php(f):
    code = f.code = blank_comments(f.text, 'php'); lines = f.lines = f.text.split('\n'); L = lambda pos: line_of(code, pos)
    m = re.search(r'(?m)^\s*namespace\s+([\w\\]+)', code); f.pkg = m.group(1) if m else ''
    for m in re.finditer(r'(?m)^\s*use\s+(?:function\s+|const\s+)?([\w\\]+)(?:\s*\{([^}]*)\})?(?:\s+as\s+\w+)?\s*;', code):
        if m.group(2):
            for part in m.group(2).split(','):
                if part.strip(): f.imports.append((m.group(1) + part.strip().split(' as ')[0], 0, L(m.start()), None))
        else: f.imports.append((m.group(1), 0, L(m.start()), None))
    for m in re.finditer(r'\b(?:require|include)(?:_once)?\s*\(?\s*(?:__DIR__\s*\.\s*)?["\']([^"\']+\.php)["\']', code):
        f.imports.append(('./' + m.group(1).lstrip('/'), 0, L(m.start()), None))
    types = []
    for m in re.finditer(r'(?m)^[ \t]*(?:(?:abstract|final|readonly)\s+)*(class|interface|trait|enum)\s+(\w+)', code):
        ln = L(m.start(2)); types.append((m.start(), m.group(2))); f.decls.append(D(m.group(2), 't' if m.group(1) in ('interface', 'enum') else 'c', ln, doc_above(lines, ln - 1, 'php')))
    owner = lambda pos: next((n for s, n in reversed(types) if s <= pos), '')
    for m in re.finditer(r'(?m)^([ \t]*)((?:public|protected|private|static|final|abstract)\s+)*function\s+&?(\w+)\s*\(', code):
        own = owner(m.start()) if m.group(1) else ''; name = m.group(3); ln = L(m.start(3)); full = f'{own}.{name}' if own else name
        f.funcs.append((ln, full))
        if not re.search(r'\b(private|protected)\b', m.group(0)) and not name.startswith('__'): f.decls.append(D(full, 'f', ln, doc_above(lines, ln - 1, 'php')))


def rs_expand(prefix, rest):
    rest = rest.strip(); b = rest.find('{')
    if b < 0:
        for part in rest.split(','):
            part = part.strip().split(' as ')[0].strip()
            if part: yield prefix + part
        return
    head = rest[:b].strip(); inner = balanced(rest, b, '{', '}')[1:-1]; depth = 0; cur = ''
    for ch in inner + ',':
        if ch == '{': depth += 1
        elif ch == '}': depth -= 1
        if ch == ',' and depth == 0:
            if cur.strip(): yield from rs_expand(prefix + head, cur)
            cur = ''
        else: cur += ch


def parse_rs(f):
    code = f.code = blank_comments(f.text, 'rs'); lines = f.lines = f.text.split('\n'); L = lambda pos: line_of(code, pos)
    for m in re.finditer(r'(?m)^\s*(?:pub(?:\([^)]*\))?\s+)?mod\s+(\w+)\s*;', code): f.imports.append(('mod:' + m.group(1), 0, L(m.start()), None))
    for m in re.finditer(r'(?m)^\s*(?:pub(?:\([^)]*\))?\s+)?use\s+([^;]+);', code):
        body = re.sub(r'\s+', ' ', m.group(1)).strip(); ln = L(m.start())
        for path in rs_expand('', body): f.imports.append(('use:' + path.replace(' ', ''), 0, ln, None))
    impl = []
    for m in re.finditer(r'(?m)^impl(?:<[^>]*>)?\s+(?:[\w:<>,\s]+\s+for\s+)?(\w+)', code): impl.append((m.start(), m.group(1)))
    owner = lambda pos: next((n for s, n in reversed(impl) if s <= pos), '')
    for m in re.finditer(r'(?m)^([ \t]*)(pub(?:\([^)]*\))?\s+)?(?:async\s+|const\s+|unsafe\s+|extern\s+"[^"]*"\s+)*(fn|struct|enum|trait|type|const|static|union)\s+(\w+)', code):
        ind, pub, word, name = m.group(1), m.group(2), m.group(3), m.group(4); ln = L(m.start(4))
        own = owner(m.start()) if ind and word == 'fn' else ''; full = f'{own}::{name}' if own else name
        if word == 'fn': f.funcs.append((ln, full))
        if pub: f.decls.append(D(full, {'fn': 'f', 'struct': 'c', 'enum': 't', 'trait': 't', 'type': 't', 'union': 'c'}.get(word, 'v'), ln, doc_above(lines, ln - 1, 'rs')))


def parse_c(f):
    code = f.code = blank_comments(f.text, 'c'); lines = f.lines = f.text.split('\n'); L = lambda pos: line_of(code, pos)
    for m in re.finditer(r'(?m)^[ \t]*#\s*include\s*([<"])([^>"\n]+)[>"]', code):
        f.imports.append((('"' if m.group(1) == '"' else '<') + m.group(2), 0, L(m.start()), None))
    header = f.p.rsplit('.', 1)[-1] in ('h', 'hpp', 'hh', 'hxx')
    for m in re.finditer(r'(?m)^(?:template\s*<[^>\n]*>\s*)?(?:class|struct)\s+(?:\w+\s+)?(\w+)\s*(?:final\s*)?(?::[^{;\n]+)?\{', code):
        ln = L(m.start(1)); f.decls.append(D(m.group(1), 'c', ln, doc_above(lines, ln - 1, 'c')))
    for m in re.finditer(r'(?m)^(?!\s*(?:if|for|while|switch|return|else|typedef|using|namespace|class|struct|#)\b)((?:[\w:<>,*&~\[\]]+[ \t]+)+[*&]*)([\w:~]+)\s*\(([^;{}()]*)\)\s*(?:const\s*)?(?:noexcept\s*)?(?:override\s*)?(\{|;)', code):
        pre, name, end = m.group(1), m.group(2), m.group(4); ln = L(m.start(2))
        if name in ('if', 'for', 'while', 'switch', 'return', 'sizeof', 'defined') or 'static' in pre.split(): 
            if end == '{': f.funcs.append((ln, name))
            continue
        if end == '{': f.funcs.append((ln, name))
        if (header and end == ';') or (not header and end == '{'): f.decls.append(D(name.replace('::', '.'), 'f', ln, doc_above(lines, ln - 1, 'c')))
    if header:
        for m in re.finditer(r'(?m)^[ \t]*#\s*define\s+([A-Z][A-Z0-9_]{2,})\b(?!\s*$)', code):
            if not m.group(1).endswith(('_H', '_H_', '_HPP', '_INCLUDED')):
                ln = L(m.start(1)); f.decls.append(D(m.group(1), 'v', ln, doc_above(lines, ln - 1, 'c')))


PARSERS = {'js': parse_js, 'py': parse_py, 'go': parse_go, 'java': parse_java, 'kt': parse_java, 'cs': parse_cs, 'rb': parse_rb, 'php': parse_php, 'rs': parse_rs, 'c': parse_c}
TOKEN = re.compile(r'[A-Za-z_$][\w$]*')


# --------------------------------------------------------------------------------------------- the scan
JS_EXTS = ['.ts', '.tsx', '.js', '.jsx', '.mjs', '.cjs', '.mts', '.cts', '.vue', '.svelte']
ASSET_RE = re.compile(r'\.(css|scss|sass|less|styl|svg|png|jpe?g|gif|webp|ico|woff2?|ttf|eot|json|ya?ml|md|txt|html?|graphql|gql|wasm|mp[34]|pdf)(\?.*)?$', re.I)
NODE_STD = set('assert async_hooks buffer child_process cluster console constants crypto dgram diagnostics_channel dns domain events fs http http2 https inspector module net os path perf_hooks process '
               'punycode querystring readline repl stream string_decoder sys timers tls trace_events tty url util v8 vm wasi worker_threads zlib test'.split())
PY_STD = set(getattr(sys, 'stdlib_module_names', ())) | {'__future__', 'typing_extensions'} - {'typing_extensions'}
RB_STD = set('json set time date yaml uri net/http fileutils securerandom digest openssl logger csv erb optparse pathname tempfile open3 socket stringio bigdecimal forwardable singleton timeout zlib base64 '
             'benchmark English ostruct shellwords tmpdir pp open-uri cgi find io/console monitor thread etc rbconfig delegate observer strscan psych'.split())
C_STD = set('assert.h ctype.h errno.h float.h limits.h locale.h math.h setjmp.h signal.h stdarg.h stdbool.h stddef.h stdint.h stdio.h stdlib.h string.h time.h unistd.h fcntl.h pthread.h inttypes.h '
            'sys/types.h sys/stat.h sys/socket.h sys/time.h netinet/in.h arpa/inet.h dirent.h wchar.h complex.h'.split())
ECOS = {
    'js': ('npm', {'name': 'npm', 'pkg': 'npm package', 'url': 'https://www.npmjs.com/package/{name}', 'std': 'Node built-in module', 'stdShort': 'Node built-in', 'stdUrl': 'https://nodejs.org/api/{name}.html', 'stdDoc': 'Node documentation'},
           {'third': 'npm', 'std': 'Node built-ins', 'thirdPhrase': 'from npm', 'stdPhrase': 'that ship with Node'}),
    'py': ('pypi', {'name': 'PyPI', 'pkg': 'Python package', 'url': 'https://pypi.org/project/{name}/', 'std': 'Python standard-library module', 'stdShort': 'standard library', 'stdUrl': 'https://docs.python.org/3/library/{name}.html', 'stdDoc': 'Python documentation'},
           {'third': 'PyPI', 'std': 'Standard library', 'thirdPhrase': 'third-party', 'stdPhrase': 'from the Python standard library'}),
    'go': ('go', {'name': 'pkg.go.dev', 'pkg': 'Go module', 'url': 'https://pkg.go.dev/{name}', 'std': 'Go standard-library package', 'stdShort': 'standard library', 'stdUrl': 'https://pkg.go.dev/{name}', 'stdDoc': 'Go documentation'},
           {'third': 'Modules', 'std': 'Standard library', 'thirdPhrase': 'third-party modules', 'stdPhrase': 'from the Go standard library'}),
    'java': ('maven', {'name': 'Maven Central', 'pkg': 'Java library', 'url': 'https://central.sonatype.com/search?q={name}', 'std': 'JDK package', 'stdShort': 'JDK', 'stdUrl': '', 'stdDoc': ''},
             {'third': 'Libraries', 'std': 'JDK', 'thirdPhrase': 'third-party libraries', 'stdPhrase': 'from the JDK'}),
    'cs': ('nuget', {'name': 'NuGet', 'pkg': '.NET library', 'url': 'https://www.nuget.org/packages?q={name}', 'std': '.NET base class library', 'stdShort': '.NET', 'stdUrl': 'https://learn.microsoft.com/dotnet/api/{name}', 'stdDoc': '.NET documentation'},
           {'third': 'NuGet', 'std': '.NET', 'thirdPhrase': 'third-party', 'stdPhrase': 'from the .NET base class library'}),
    'rb': ('gems', {'name': 'RubyGems', 'pkg': 'Ruby gem', 'url': 'https://rubygems.org/gems/{name}', 'std': 'Ruby standard library', 'stdShort': 'standard library', 'stdUrl': '', 'stdDoc': ''},
           {'third': 'Gems', 'std': 'Standard library', 'thirdPhrase': 'gems', 'stdPhrase': 'from the Ruby standard library'}),
    'php': ('packagist', {'name': 'Packagist', 'pkg': 'Composer package', 'url': 'https://packagist.org/search/?q={name}', 'std': 'PHP built-in', 'stdShort': 'built-in', 'stdUrl': '', 'stdDoc': ''},
            {'third': 'Composer', 'std': 'Built-in', 'thirdPhrase': 'Composer packages', 'stdPhrase': 'built in'}),
    'rs': ('crates', {'name': 'crates.io', 'pkg': 'Rust crate', 'url': 'https://crates.io/crates/{name}', 'std': 'Rust standard library', 'stdShort': 'standard library', 'stdUrl': 'https://doc.rust-lang.org/{name}/', 'stdDoc': 'Rust documentation'},
           {'third': 'Crates', 'std': 'Standard library', 'thirdPhrase': 'crates', 'stdPhrase': 'from the Rust standard library'}),
    'c': ('c', {'name': 'the vendor', 'pkg': 'External library', 'url': '', 'std': 'Standard header', 'stdShort': 'standard header', 'stdUrl': '', 'stdDoc': ''},
          {'third': 'Libraries', 'std': 'Standard headers', 'thirdPhrase': 'external libraries', 'stdPhrase': 'standard headers'}),
}
ECOS['kt'] = ECOS['java']


def load_jsonc(path):
    try:
        t = open(path, encoding='utf-8').read()
    except OSError:
        return None
    t = _C_TOK.sub(lambda m: m.group(1) if m.group(1) and not m.group(1).startswith('`') else ('' if m.group(2) else m.group(0)), t)
    t = re.sub(r',(\s*[}\]])', r'\1', t)
    try: return json.loads(t)
    except ValueError: return None


class Scan:
    def __init__(self, repo, profile, args):
        self.repo = repo; self.profile = profile; self.args = args
        self.files = []; self.by = {}; self.stats = collections.OrderedDict(); self.notes = []
        self.pk = collections.defaultdict(set)     # file index -> package names
        self.pkstd = set(); self.pkeco = {}; self.edges = {}
        self.unresolved = collections.Counter()
        g = profile.get('guard', {}) or {}
        self.guard_pats = [re.compile(p) for p in g.get('patterns', [])]; self.guard_name = g.get('name', 'guard'); self.guard_ignore = set(g.get('ignore', [])); self.guard_body = bool(g.get('body')); self.guard_only = bool(g.get('only'))
        self.enf_rx = re.compile(g['enforced']) if g.get('enforced') else None; self.res_rx = re.compile(g['resource']) if g.get('resource') else None

    def note(self, msg): self.notes.append(msg)

    # ---- which files
    def discover(self):
        KEEP_PREFIX[:] = [g.split('*')[0] for g in self.profile.get('keep', [])]
        allf, tracked = list_files(self.repo); self.all_files = allf; self.allset = set(allf)
        inc = (self.args.include or []) + self.profile.get('include', []); exc = (self.args.exclude or []) + self.profile.get('exclude', [])
        src = [p for p in allf if os.path.splitext(p)[1].lower() in LANG]
        skipped = collections.Counter(); keep = []; self.tests = []
        keepg = self.profile.get('keep', [])
        for p in src:
            if exc and glob_match(p, exc): skipped['excluded by rule'] += 1; continue
            if keepg and glob_match(p, keepg): keep.append(p); continue      # profile `keep` wins over the test, mock, docs and tooling rules
            if inc and not glob_match(p, inc): skipped['outside the include scope'] += 1; continue
            if GEN_RE.search(p): skipped['generated, minified or migration'] += 1; continue
            if TEST_RE.search(p) and not self.args.keep_tests: self.tests.append(p); skipped['tests, mocks and fixtures'] += 1; continue
            if not inc and DOCS_RE.search(p): skipped['docs and examples'] += 1; continue
            if TOOLING_RE.search(p): skipped['build tooling'] += 1; continue
            keep.append(p)
        if len(keep) < 5 and skipped['docs and examples']:        # the repository is its examples: keep them
            keep = [p for p in src if not GEN_RE.search(p) and not TEST_RE.search(p)]; skipped['docs and examples'] = 0
        self.skipped = skipped; self.tracked = tracked
        over = len(keep) - self.args.max_files
        if over > 0:
            tops = collections.Counter(p.split('/')[0] if '/' in p else '(root)' for p in keep)
            depth = 1                                   # go down past folders that hold everything (src/, src/vs/) to where the tree really splits
            while depth < 6:
                lvl = collections.Counter('/'.join(p.split('/')[:depth]) for p in keep if p.count('/') >= depth)
                if not lvl or lvl.most_common(1)[0][1] < 0.9 * len(keep): break
                depth += 1
            here = collections.Counter('/'.join(p.split('/')[:depth]) for p in keep if p.count('/') >= depth)
            two = collections.Counter('/'.join(p.split('/')[:depth + 1]) for p in keep if p.count('/') >= depth + 1)
            msg = [f'{len(keep)} source files are in scope, more than --max-files {self.args.max_files}.', 'Largest folders:']
            msg += [f'  {n:6d}  {d}/' for d, n in here.most_common(12)] + ['One level down:'] + [f'  {n:6d}  {d}/' for d, n in two.most_common(16)]
            msg += ['Pick a scope with --include (one or more folders or globs), or raise --max-files. A page stays quick up to roughly 8,000 files.']
            if not self.args.auto_scope: sys.exit('\n'.join(msg))
            chosen = []; total = 0
            for d, n in tops.most_common():
                if total + n <= self.args.max_files: chosen.append(d); total += n
            keep = [p for p in keep if (p.split('/')[0] if '/' in p else '(root)') in chosen]
            self.note(f'Auto-scope kept the largest top-level folders that fit under {self.args.max_files} files: {", ".join(chosen)}. {over + (len(keep) and 0)} files were over the limit before that.')
        for p in sorted(keep):
            t = read_text(os.path.join(self.repo, p))
            if t is None: skipped['too large, binary or minified'] += 1; continue
            f = F(p, LANG[os.path.splitext(p)[1].lower()], t); f.i = len(self.files); self.files.append(f); self.by[p] = f
        self.langs = collections.Counter(f.lang for f in self.files)
        if not self.files: sys.exit('No source files in scope. Check --repo, --include and --exclude.')

    def parse(self):
        for f in self.files:
            try: PARSERS[f.lang](f)
            except Exception as e:      # one odd file must not stop the scan
                self.note(f'Could not parse {f.p}: {type(e).__name__}: {e}')
            if f.code is None: f.code = f.text
            if f.lines is None: f.lines = f.text.split('\n')
            f.tokens = set(TOKEN.findall(f.code)); f.funcs.sort()

    # ---- edges and packages
    def edge(self, a, b, dyn=0):
        if a == b or b is None: return
        k = (a, b); self.edges[k] = min(self.edges.get(k, 2), int(dyn or 0))

    def pkgadd(self, f, name, lang, std=False):
        name = name.strip()
        if not name or len(name) > 80 or not re.match(r'^[@\w][\w.@/\-:\\]*$', name): return
        self.pk[f.i].add(name); self.pkeco.setdefault(name, ECOS[lang][0])
        if std: self.pkstd.add(name)

    def resolve(self):
        groups = collections.defaultdict(list)
        for f in self.files: groups['java' if f.lang == 'kt' else f.lang].append(f)
        for lang, fs in groups.items(): getattr(self, 'resolve_' + lang)(fs)

    # JavaScript / TypeScript
    def resolve_js(self, files):
        if not files: return
        repo = self.repo; cfgs = {}; pkgs = {}
        for p in self.all_files:
            b = os.path.basename(p)
            if re.match(r'^(ts|js)config(\.[\w-]+)?\.json$', b):
                j = load_jsonc(os.path.join(repo, p)); co = (j or {}).get('compilerOptions') or {}
                if co.get('paths') or co.get('baseUrl'):
                    d = os.path.dirname(p); cur = cfgs.setdefault(d, {'base': None, 'paths': {}})
                    if co.get('baseUrl') is not None and cur['base'] is None: cur['base'] = os.path.normpath(os.path.join(d, co['baseUrl'])).replace(os.sep, '/').lstrip('./') if os.path.normpath(os.path.join(d, co['baseUrl'])) != '.' else ''
                    for k, v in (co.get('paths') or {}).items():
                        base = cur['base'] if cur['base'] is not None else d
                        cur['paths'].setdefault(k, [os.path.normpath(os.path.join(base, x)).replace(os.sep, '/') for x in v if isinstance(x, str)])
            elif b == 'package.json' and 'node_modules' not in p:
                j = load_jsonc(os.path.join(repo, p)) or {}
                if isinstance(j.get('name'), str): pkgs[j['name']] = (os.path.dirname(p), j)
                imp = j.get('imports')                   # Node subpath imports: "#lib/*": "./src/lib/*"
                if isinstance(imp, dict):
                    d = os.path.dirname(p); cur = cfgs.setdefault(d, {'base': None, 'paths': {}})
                    for k, v in imp.items():
                        if isinstance(v, dict): v = v.get('default') or v.get('import') or v.get('node') or next((x for x in v.values() if isinstance(x, str)), None)
                        if isinstance(k, str) and k.startswith('#') and isinstance(v, str): cur['paths'].setdefault(k, [os.path.normpath(os.path.join(d, v)).replace(os.sep, '/')])
            elif re.match(r'^svelte\.config\.(js|ts|mjs)$', b):      # SvelteKit's built-in alias
                d = os.path.dirname(p); cur = cfgs.setdefault(d, {'base': None, 'paths': {}})
                cur['paths'].setdefault('$lib', [os.path.join(d, 'src/lib').replace(os.sep, '/')]); cur['paths'].setdefault('$lib/*', [os.path.join(d, 'src/lib/*').replace(os.sep, '/')])
        exists = self.by.__contains__

        def probe(base):
            base = os.path.normpath(base).replace(os.sep, '/')
            if base.startswith('..'): return None
            if base == '.': base = ''
            if exists(base): return base
            stem, ext = os.path.splitext(base)
            if ext in ('.js', '.mjs', '.cjs', '.jsx'):
                for e in ('.ts', '.tsx', '.mts', '.cts'):
                    if exists(stem + e): return stem + e
            for e in JS_EXTS:
                if exists(base + e): return base + e
            for e in JS_EXTS:
                c = (base + '/index' + e).lstrip('/')
                if exists(c): return c
            return None

        def nearest_cfg(d):
            while True:
                if d in cfgs: return cfgs[d]
                if not d: return None
                d = os.path.dirname(d)

        def alias(f, spec):
            c = nearest_cfg(os.path.dirname(f.p))
            if c:
                for pat, targets in c['paths'].items():
                    if pat.endswith('*') and spec.startswith(pat[:-1]):
                        for t in targets:
                            r = probe(t.replace('*', spec[len(pat) - 1:]))
                            if r: return r
                    elif pat == spec:
                        for t in targets:
                            r = probe(t)
                            if r: return r
                if c['base'] is not None:
                    r = probe(os.path.join(c['base'], spec))
                    if r: return r
            if spec[:2] in ('@/', '~/'):
                d = os.path.dirname(f.p)
                while True:
                    for sub in ('src', 'app', ''):
                        r = probe(os.path.join(d, sub, spec[2:]))
                        if r: return r
                    if not d: break
                    d = os.path.dirname(d)
            name = '/'.join(spec.split('/')[:2]) if spec.startswith('@') else spec.split('/')[0]
            if name in pkgs:
                d, j = pkgs[name]; rest = spec[len(name):].lstrip('/')
                if rest:
                    return probe(os.path.join(d, rest)) or probe(os.path.join(d, 'src', rest))
                for key in ('source', 'module', 'main', 'types'):
                    v = j.get(key)
                    if isinstance(v, str):
                        r = probe(os.path.join(d, v)) or probe(os.path.join(d, re.sub(r'^(\./)?(dist|build|lib|out)/', 'src/', v)))
                        if r: return r
                return probe(os.path.join(d, 'src/index')) or probe(os.path.join(d, 'index')) or probe(os.path.join(d, 'lib/index'))
            return None

        for f in files:
            res = {}
            for spec, dyn, line, _ in f.imports:
                spec = spec.split('?')[0]
                if spec.startswith('.') or spec.startswith('/'):
                    if ASSET_RE.search(spec): continue
                    t = probe(os.path.join(os.path.dirname(f.p), spec)) if spec.startswith('.') else probe(spec.lstrip('/'))
                    if t: self.edge(f.i, self.by[t].i, dyn); res[spec] = t
                    else: self.unresolved['js'] += 1
                    continue
                t = alias(f, spec)
                if t: self.edge(f.i, self.by[t].i, dyn); res[spec] = t; continue
                if ASSET_RE.search(spec) or not re.match(r'^(node:)?(@[\w.-]+/)?[\w.-]+', spec) or spec[:2] in ('@/', '~/') or spec.startswith('#'): continue
                bare = spec[5:] if spec.startswith('node:') else spec
                name = '/'.join(bare.split('/')[:2]) if bare.startswith('@') else bare.split('/')[0]
                self.pkgadd(f, name, 'js', std=spec.startswith('node:') or name in NODE_STD)
            f.extra['res'] = res

    # Python
    def resolve_py(self, files):
        mods = {}; tops = set()
        haspkg = lambda d: (d + '/__init__.py' if d else '__init__.py') in self.allset
        for f in files:
            parts = f.p[:-3].split('/'); d = os.path.dirname(f.p)
            while d and haspkg(d): d = os.path.dirname(d)
            for root in {d, ''} | {r for r in ('src', 'lib', 'app') if f.p.startswith(r + '/')}:
                rel = f.p[len(root) + 1:] if root else f.p
                segs = rel[:-3].split('/')
                if segs[-1] == '__init__': segs = segs[:-1]
                if segs: mods.setdefault('.'.join(segs), f.p); tops.add(segs[0])
        def find(name):
            return mods.get(name)
        for f in files:
            d = os.path.dirname(f.p); res = {}
            for spec, dyn, line, names in f.imports:
                if spec.startswith('.'):
                    level = len(spec) - len(spec.lstrip('.')); mod = spec[level:]; base = d
                    for _ in range(level - 1): base = os.path.dirname(base)
                    target = os.path.join(base, mod.replace('.', '/')) if mod else base
                    hit = False
                    for n in (names or []):
                        for c in (f'{target}/{n}.py', f'{target}/{n}/__init__.py'):
                            c = c.lstrip('/')
                            if c in self.by: self.edge(f.i, self.by[c].i, dyn); res[n] = c; hit = True; break
                        else:
                            for c in (f'{target}.py', f'{target}/__init__.py'):
                                c = c.lstrip('/')
                                if c in self.by: self.edge(f.i, self.by[c].i, dyn); res[n] = c; hit = True; break
                    if not hit: self.unresolved['py'] += 1
                    continue
                hit = False
                for n in (names or [None]):
                    t = (find(f'{spec}.{n}') if n else None) or find(spec)
                    if not t and not names:
                        segs = spec.split('.')
                        while len(segs) > 1 and not t: segs = segs[:-1]; t = find('.'.join(segs))
                    if t: self.edge(f.i, self.by[t].i, dyn); res[n or spec.split('.')[-1]] = t; hit = True
                if hit: continue
                top = spec.split('.')[0]
                if top in tops: self.unresolved['py'] += 1; continue
                self.pkgadd(f, top, 'py', std=top in PY_STD)
            f.extra['res'] = res

    # Go
    def resolve_go(self, files):
        mods = []
        for p in self.all_files:
            if os.path.basename(p) == 'go.mod':
                try: m = re.search(r'(?m)^module\s+(\S+)', open(os.path.join(self.repo, p), encoding='utf-8').read())
                except OSError: m = None
                if m: mods.append((m.group(1), os.path.dirname(p)))
        mods.sort(key=lambda x: -len(x[0])); bydir = collections.defaultdict(list)
        for f in files: bydir[os.path.dirname(f.p)].append(f)
        sym = {d: {dd['n'].split('.')[0]: f for f in fs for dd in f.decls} for d, fs in bydir.items()}
        for f in files:
            for alias_, path in f.binds.items():
                target = None
                for mod, md in mods:
                    if path == mod or path.startswith(mod + '/'):
                        target = os.path.join(md, path[len(mod):].lstrip('/')).replace(os.sep, '/').rstrip('/'); break
                if target is not None:
                    if target not in bydir: self.unresolved['go'] += 1; continue
                    used = set(re.findall(r'\b%s\.([A-Z]\w*)' % re.escape(alias_), f.code)); hit = False
                    for s_ in used:
                        g = sym[target].get(s_)
                        if g: self.edge(f.i, g.i); hit = True
                    if not hit:
                        base = os.path.basename(target); rep = next((g for g in bydir[target] if os.path.basename(g.p) in (base + '.go', 'doc.go')), max(bydir[target], key=lambda g: g.loc))
                        self.edge(f.i, rep.i)
                    continue
                first = path.split('/')[0]
                if '.' not in first: self.pkgadd(f, path, 'go', std=True)
                else:
                    segs = path.split('/'); n = 3 if first in ('github.com', 'gitlab.com', 'bitbucket.org', 'golang.org', 'google.golang.org') else 2
                    name = '/'.join(segs[:n])
                    if len(segs) > n and re.match(r'^v\d+$', segs[n]): name += '/' + segs[n]
                    self.pkgadd(f, name, 'go')

    # Java and Kotlin
    def resolve_java(self, files):
        if not files: return
        fq = {}; bypkg = collections.defaultdict(dict); roots = set()
        for f in files:
            base = os.path.splitext(os.path.basename(f.p))[0]
            for name in {base} | {d['n'] for d in f.decls if '.' not in d['n'] and d['k'] in ('c', 't')}:
                fq.setdefault(f'{f.pkg}.{name}' if f.pkg else name, f); bypkg[f.pkg].setdefault(name, f)
            if f.pkg: roots.add(f.pkg)
        pk = [f.pkg.split('.') for f in files if f.pkg]; common = pk[0][:] if pk else []
        for q in pk:
            k = 0
            while k < len(common) and k < len(q) and common[k] == q[k]: k += 1
            common = common[:k]
        roots = {'.'.join(common)} if len(common) >= 2 else {'.'.join(q[:3]) for q in pk}
        internal = lambda spec: any(spec == r or spec.startswith(r + '.') for r in roots)
        for f in files:
            for spec, dyn, line, _ in f.imports:
                if spec.endswith('.*'):
                    for name, g in bypkg.get(spec[:-2], {}).items():
                        if name in f.tokens: self.edge(f.i, g.i)
                    if spec[:-2] in bypkg: continue
                    spec = spec[:-2]
                segs = spec.split('.'); t = None
                while segs and not t: t = fq.get('.'.join(segs)); segs = segs[:-1]
                if t: self.edge(f.i, t.i); continue
                two = '.'.join(spec.split('.')[:2])
                if internal(spec): self.unresolved['java'] += 1; continue
                first = spec.split('.')[0]
                self.pkgadd(f, first if first in ('java', 'javax', 'kotlin') else two, 'java', std=first in ('java', 'javax', 'kotlin'))
            for name, g in bypkg.get(f.pkg, {}).items():       # same package: no import needed
                if g is not f and name in f.tokens: self.edge(f.i, g.i)

    # C#
    def resolve_cs(self, files):
        byns = collections.defaultdict(dict); roots = set(); globs = set()
        for f in files:
            for d in f.decls:
                if '.' not in d['n'] and d['k'] in ('c', 't'): byns[f.pkg].setdefault(d['n'], f)
            if f.pkg: roots.add('.'.join(f.pkg.split('.')[:2]))
            for m in re.finditer(r'(?m)^\s*global\s+using\s+(?:static\s+)?([\w.]+)\s*;', f.code): globs.add(m.group(1))
        for f in files:
            spaces = {f.pkg} | globs
            segs = f.pkg.split('.') if f.pkg else []
            for k in range(1, len(segs)): spaces.add('.'.join(segs[:k]))
            for spec, dyn, line, _ in f.imports:
                if spec in byns or any(n == spec or n.startswith(spec + '.') for n in byns): spaces.add(spec); continue
                first = spec.split('.')[0]
                if any(spec == r or spec.startswith(r + '.') for r in roots): continue      # an internal namespace with no types of its own
                if first == 'System': self.pkgadd(f, 'System', 'cs', std=True)
                else: self.pkgadd(f, '.'.join(spec.split('.')[:2]), 'cs')
            for ns in spaces:
                for name, g in byns.get(ns, {}).items():
                    if g is not f and name in f.tokens: self.edge(f.i, g.i)

    # Ruby
    def resolve_rb(self, files):
        consts = {}; suffix = collections.defaultdict(list)
        camel = lambda s: ''.join(w[:1].upper() + w[1:] for w in s.split('_'))
        for f in files:
            parts = f.p[:-3].split('/')
            for k in range(len(parts)): suffix['/'.join(parts[k:])].append(f)
            m = re.match(r'^(?:.*/)?(?:app/[^/]+|lib)/(.+)\.rb$', f.p)
            if m:
                segs = [s for s in m.group(1).split('/') if s != 'concerns']
                consts.setdefault('::'.join(camel(s) for s in segs), f); consts.setdefault(camel(segs[-1]), f)
        for f in files:
            for spec, dyn, line, _ in f.imports:
                if spec.startswith('./'):
                    c = os.path.normpath(os.path.join(os.path.dirname(f.p), spec)).replace(os.sep, '/')
                    t = self.by.get(c + '.rb') or self.by.get(c)
                    if t: self.edge(f.i, t.i)
                    else: self.unresolved['rb'] += 1
                    continue
                cand = suffix.get(spec[:-3] if spec.endswith('.rb') else spec)
                if cand: self.edge(f.i, cand[0].i); continue
                top = spec.split('/')[0]
                self.pkgadd(f, top, 'rb', std=spec in RB_STD or top in RB_STD)
            for c in f.extra.get('consts', ()):
                t = consts.get(c)
                if t and t is not f: self.edge(f.i, t.i)

    # PHP
    def resolve_php(self, files):
        fq = {}; byns = collections.defaultdict(dict); roots = set()
        for f in files:
            for d in f.decls:
                if '.' not in d['n'] and d['k'] in ('c', 't'):
                    fq.setdefault((f.pkg + '\\' if f.pkg else '') + d['n'], f); byns[f.pkg].setdefault(d['n'], f)
            if f.pkg: roots.add(f.pkg.split('\\')[0])
        for f in files:
            for spec, dyn, line, _ in f.imports:
                if spec.startswith('./'):
                    c = os.path.normpath(os.path.join(os.path.dirname(f.p), spec)).replace(os.sep, '/')
                    if c in self.by: self.edge(f.i, self.by[c].i)
                    continue
                spec = spec.lstrip('\\'); t = fq.get(spec)
                if t: self.edge(f.i, t.i); continue
                segs = spec.split('\\')
                if segs[0] in roots: self.unresolved['php'] += 1; continue
                if len(segs) > 1: self.pkgadd(f, '/'.join(segs[:2]).lower(), 'php')
            for name, g in byns.get(f.pkg, {}).items():
                if g is not f and name in f.tokens: self.edge(f.i, g.i)

    # Rust
    def resolve_rs(self, files):
        crates = {}
        for p in self.all_files:
            if os.path.basename(p) == 'Cargo.toml':
                try: t = open(os.path.join(self.repo, p), encoding='utf-8').read()
                except OSError: continue
                m = re.search(r'(?ms)^\[package\].*?^name\s*=\s*"([^"]+)"', t); d = os.path.dirname(p)
                if m:
                    root = next((c for c in (f'{d}/src/lib.rs'.lstrip('/'), f'{d}/src/main.rs'.lstrip('/')) if c in self.by), None)
                    if root: crates[m.group(1).replace('-', '_')] = root
        def modfile(dirpath, name):
            for c in (f'{dirpath}/{name}.rs', f'{dirpath}/{name}/mod.rs'):
                c = c.lstrip('/')
                if c in self.by: return c
            return None
        def moddir(f):       # the folder that holds this module's children
            b = os.path.basename(f.p); d = os.path.dirname(f.p)
            return d if b in ('mod.rs', 'lib.rs', 'main.rs') else f'{d}/{b[:-3]}'.lstrip('/')
        def crate_root(f):
            d = os.path.dirname(f.p)
            while True:
                for c in ('lib.rs', 'main.rs'):
                    if (f'{d}/{c}'.lstrip('/')) in self.by and os.path.basename(d) == 'src': return f'{d}/{c}'.lstrip('/')
                if not d: return None
                d = os.path.dirname(d)
        def walk(start_dir, segs):
            cur = None; d = start_dir
            for s_ in segs:
                nxt = modfile(d, s_)
                if not nxt: break
                cur = nxt; d = moddir(self.by[nxt])
            return cur
        for f in files:
            for spec, dyn, line, _ in f.imports:
                if spec.startswith('mod:'):
                    t = modfile(moddir(f), spec[4:])
                    if t: self.edge(f.i, self.by[t].i)
                    continue
                segs = [s_ for s_ in spec[4:].split('::') if s_]
                if not segs: continue
                head = segs[0]; t = None
                if head == 'crate':
                    r = crate_root(f); t = walk(os.path.dirname(r), segs[1:]) if r else None
                    if not t and r and len(segs) > 1: t = r
                elif head == 'self': t = walk(moddir(f), segs[1:])
                elif head == 'super':
                    d = moddir(f); k = 0
                    while k < len(segs) and segs[k] == 'super': d = os.path.dirname(d); k += 1
                    t = walk(d, segs[k:])
                elif head in crates: t = walk(os.path.dirname(crates[head]), segs[1:]) or crates[head]
                else:
                    t = walk(moddir(f), segs)
                    if not t and re.match(r'^[a-z_][a-z0-9_]*$', head): self.pkgadd(f, head, 'rs', std=head in ('std', 'core', 'alloc', 'proc_macro', 'test'))
                if t and t != f.p: self.edge(f.i, self.by[t].i)

    # C and C++
    def resolve_c(self, files):
        suffix = collections.defaultdict(list)
        for f in files:
            parts = f.p.split('/')
            for k in range(len(parts)): suffix['/'.join(parts[k:])].append(f)
        for f in files:
            for spec, dyn, line, _ in f.imports:
                quoted = spec[0] == '"'; path = spec[1:]; t = None
                if quoted:
                    c = os.path.normpath(os.path.join(os.path.dirname(f.p), path)).replace(os.sep, '/')
                    t = self.by.get(c)
                if not t:
                    cand = suffix.get(path)
                    if cand: t = min(cand, key=lambda g: len(os.path.commonprefix([g.p, f.p])) * -1)
                if t: self.edge(f.i, t.i); continue
                if quoted: self.unresolved['c'] += 1; continue
                std = path in C_STD or ('.' not in path and '/' not in path)
                self.pkgadd(f, path if std else (path.split('/')[0] if '/' in path else os.path.splitext(path)[0]), 'c', std=std)

    # ---- kinds of code, areas and feature slices
    KIND_ORDER = ['entry', 'routes', 'middleware', 'ui', 'domain', 'events', 'jobs', 'integrations', 'data-access', 'db', 'config', 'util', 'other']
    DIR_KIND = [
        ('middleware', r'^(middlewares?|interceptors?|guards?|filters?|policies|policy|decorators?|authz?|authn|permissions?)$'),
        ('routes', r'^(routes?|routers?|controllers?|endpoints?|viewsets?|resolvers?|rest|handlers?|graphql)$'),
        ('events', r'^(events?|listeners?|subscribers?|consumers?|producers?|publishers?|pubsub|messaging|signals?|webhooks?|notifications?|emitters?)$'),
        ('jobs', r'^(jobs?|workers?|tasks?|crons?|schedulers?|scheduled|queues?|processors?|commands?|cli|management)$'),
        ('db', r'^(db|database|databases|migrations?|migrate|seeds?|seeders?|prisma|sql)$'),
        ('data-access', r'^(repositor(y|ies)|repos?|daos?|dal|data-access|data_access|dataaccess|persistence|models?|entit(y|ies)|schemas?|orm|queries|mappers?|datastore|storage)$'),
        ('integrations', r'^(integrations?|clients|adapters?|providers?|connectors?|gateways?|external|vendors?|sdk|plugins?|drivers?|infrastructure|infra)$'),
        ('ui', r'^(components?|pages|screens?|ui|widgets?|layouts?|hooks?|containers?|scenes?|templates?|styles?|views|frontend|client|web|stores?|reducers?|menus?|editor|forms?|tables?)$'),
        ('config', r'^(config|configs|configuration|settings|conf|env|constants?|i18n|locales?)$'),
    ]
    DIR_GENERIC = [
        ('util', r'^(utils?|utilities|helpers?|common|shared|support|tools?|misc)$'),
        ('domain', r'^(services?|domains?|usecases?|use-cases|use_cases|logic|business|core|lib|libs|modules?|features?|application|managers?|engine|operations?|api|apis|app|apps|src|internal|pkg)$'),
    ]
    FILE_KIND = [
        ('routes', r'(\.|-|_)?(controller|router|routes?|resource|endpoint|viewset|resolver)s?\.\w+$|Controller\.\w+$|^(urls|views|api)\.py$|_controller\.rb$'),
        ('middleware', r'(\.|-|_)(middleware|guard|interceptor|filter|policy|polic(y|ies)|decorator|strategy)\.\w+$|^middleware\.\w+$|(Filter|Interceptor|Middleware|Guard)\.\w+$|_policy\.rb$'),
        ('data-access', r'(\.|-|_)(repository|repo|dao|model|entity|schema|mapper)s?\.\w+$|(Repository|Dao|Entity|Mapper|DbContext)\.\w+$|^(models|schemas|serializers)\.py$'),
        ('events', r'(\.|-|_)(listener|subscriber|consumer|producer|publisher|event|events|handler)s?\.\w+$|(Listener|Consumer|Subscriber|EventHandler|Publisher)\.\w+$|^signals\.py$'),
        ('jobs', r'(\.|-|_)(job|worker|task|cron|processor|scheduler|command)s?\.\w+$|(Job|Worker|Scheduler|Task)\.\w+$|^tasks\.py$|_job\.rb$'),
        ('integrations', r'(\.|-|_)(client|adapter|provider|connector|gateway)s?\.\w+$|(Client|Adapter|Gateway|Connector)\.\w+$'),
        ('config', r'(\.|-|_)?(config|settings|constants?|conf|module)\.\w+$|(Config|Configuration|Settings|Options|Constants|Module|Startup|Provider)\.\w+$'),
        ('util', r'(\.|-|_)?(utils?|helpers?)\.\w+$|(Utils?|Helpers?|Extensions)\.\w+$'),
        ('domain', r'(\.|-|_)(service|usecase|manager|dto|interface|types?|enum|input|args|validator|validation|pipe|helper)s?\.\w+$|(Service|Manager|UseCase|Handler|Dto|Validator|Specification|Exception)\.\w+$|^services\.py$'),
        ('ui', r'\.(vue|svelte)$|^(admin|forms|tables|filtersets)\.py$'),
    ]
    FILE_WHOLE = [
        ('routes', r'^(routers?|routes?|handlers?|controllers?|urls|views|endpoints?|api|resources?)\.\w+$'), ('middleware', r'^(middlewares?|guards?|interceptors?|permissions?|policies|auth)\.\w+$'),
        ('data-access', r'^(models?|entities|entity|schemas?|serializers?|repositor(y|ies)|store|dao|queries|crud)\.\w+$'), ('db', r'^(db|database|session|migrations?)\.\w+$'),
        ('events', r'^(events?|signals?|listeners?|consumers?|subscribers?|publishers?|webhooks?)\.\w+$'), ('jobs', r'^(tasks?|jobs?|workers?|cron|scheduler|commands?)\.\w+$'),
        ('config', r'^(config|configuration|settings|constants?|conf|env)\.\w+$'), ('util', r'^(utils?|utilities|helpers?|common|misc|tools)\.\w+$'),
        ('domain', r'^(services?|usecases?|logic|validators?|validations?|managers?|deps|dependencies|core)\.\w+$'), ('integrations', r'^(clients?|adapters?|providers?|gateways?)\.\w+$'),
    ]
    CONTENT_KIND = [
        ('routes', r'@(Rest)?Controller\b|\[ApiController\]|:\s*Controller(Base)?\b|@Controller\s*\(|\bAPIRouter\s*\(|\bBlueprint\s*\('), ('data-access', r'@(Entity|Table|Document|MappedSuperclass|Embeddable|Repository)\b|:\s*DbContext\b|\(models\.Model\)|\bextends\s+(Jpa|Crud|PagingAndSorting)Repository|@Entity\s*\(|:\s*IRepository|extends\s+Model\b|declarative_base|\(SQLModel|\(Base\)'),
        ('config', r'@Configuration\b|@ConfigurationProperties|@Module\s*\(|:\s*Profile\b|BaseSettings'), ('events', r'@EventListener\b|INotificationHandler<|IConsumer<|@OnEvent\s*\('), ('jobs', r'@Scheduled\b|:\s*BackgroundService\b|IHostedService|@Cron\s*\(|@Processor\s*\('),
        ('middleware', r'implements\s+(NestMiddleware|CanActivate|NestInterceptor)|:\s*IMiddleware\b|OncePerRequestFilter|HandlerInterceptor|:\s*(Action|Authorization)Filter'), ('domain', r'@Service\b|@Injectable\s*\(|@Component\b|:\s*I\w+Service\b'),
    ]
    ENTRY_FILE = re.compile(r'^(index|main|app|server|cli|manage|wsgi|asgi|program|startup|bootstrap|__main__|application)\.\w+$|Application\.(java|kt)$', re.I)

    def classify(self):
        files = self.files
        # display root: the folder every file sits under, if there is one
        dcount = collections.Counter()
        for f in files:
            parts = f.p.split('/')[:-1]
            for k in range(1, len(parts) + 1): dcount['/'.join(parts[:k])] += 1
        self.dcount = dcount; root = ''
        while True:                                       # step down while one folder holds at least nine files in ten
            kids = [(c, d) for d, c in dcount.items() if d.count('/') == (root.count('/') + 1 if root else 0) and (d.startswith(root + '/') if root else True)]
            best = max(kids, default=(0, ''))
            if best[0] >= 0.9 * len(files) and best[0] >= len(files) - 40: root = best[1]
            else: break
        self.root = self.profile.get('root', root).strip('/')
        rn = len(self.root.split('/')) if self.root else 0
        rules = [(pat, kind) for pat, kind in (self.profile.get('kinds', {}) or {}).get('rules', [])]
        dk = [(k, re.compile(p, re.I)) for k, p in self.DIR_KIND]; dg = [(k, re.compile(p, re.I)) for k, p in self.DIR_GENERIC]; fk = [(k, re.compile(p)) for k, p in self.FILE_KIND]
        fw = [(k, re.compile(p, re.I)) for k, p in self.FILE_WHOLE]; ck = [(k, re.compile(p)) for k, p in self.CONTENT_KIND]
        self.kind = [''] * len(files)
        for f in files:
            parts = f.p.split('/'); dirs = parts[rn:-1]; base = parts[-1]; kind = None
            for pat, k in rules:
                if glob_match(f.p, [pat]): kind = k; break
            if not kind and self.ENTRY_FILE.search(base):
                par = dirs[-1] if dirs else ''
                if base.lower().startswith('index.'): ok = not dirs or dirs == ['src']
                else: ok = par in ('', 'src', 'cmd', 'bin', 'app', 'server', 'api', 'backend', 'main') or (len(dirs) >= 2 and dirs[-2] == 'cmd') or f.lang in ('java', 'kt', 'cs')
                if ok: kind = 'entry'
            if not kind and f.lang == 'go' and (base == 'main.go' or (f.pkg == 'main' and re.search(r'(?m)^func main\(', f.code))): kind = 'entry'
            if not kind and ((f.lang in ('java', 'kt') and re.search(r'\bstatic\s+void\s+main\s*\(|^fun\s+main\s*\(', f.code, re.M)) or (f.lang == 'cs' and re.search(r'\bstatic\s+(async\s+)?(void|int|Task(<int>)?)\s+Main\s*\(', f.code))
                             or (f.lang == 'c' and re.search(r'(?m)^(int|void)\s+main\s*\(', f.code)) or (f.lang == 'rs' and base == 'main.rs')): kind = 'entry'
            if not kind:
                dkind = None
                for k, d in enumerate(dirs):
                    if re.match(r'^(stores?|storage|datastore)$', d, re.I):
                        dkind = 'ui' if f.lang == 'js' and any(x in ('app', 'client', 'frontend', 'web', 'ui') for x in parts[:rn + k]) else 'data-access'; break
                    hit = next((kk for kk, rx in dk if rx.match(d)), None)
                    if hit: dkind = hit; break
                fkind = next((k for k, rx in fk if rx.search(base)), None) or next((k for k, rx in fw if rx.match(base)), None)
                if f.lang == 'py' and dkind == 'ui' and 'views' in dirs: dkind = 'routes'
                # the folder names the part of the system; a file name that says controller or middleware still wins inside a ui or config folder
                kind = fkind if (fkind in ('routes', 'middleware') and dkind in ('ui', 'config', None)) or not dkind else dkind
            if not kind and base.endswith(('.tsx', '.jsx', '.vue', '.svelte')): kind = 'ui'
            if not kind: kind = next((k for k, rx in ck if rx.search(f.code[:20000])), None)
            if not kind: kind = next((k for d in reversed(dirs) for k, rx in dg if rx.match(d)), None)
            self.kind[f.i] = kind or 'other'
        # areas: start one folder below the root and split any area that holds too much
        n = len(files); limit = max(12, int(n * 0.10))
        area = ['/'.join(f.p.split('/')[:min(rn + 1, f.p.count('/'))]) or self.root or '(top level)' for f in files]
        for depth in (rn + 2, rn + 3):
            cnt = collections.Counter(area)
            for a, c in list(cnt.items()):
                if c <= limit: continue
                subs = collections.Counter('/'.join(f.p.split('/')[:depth]) for f in files if area[f.i] == a and f.p.count('/') >= depth)
                if len(subs) >= 3 and sum(subs.values()) >= c * 0.6:
                    for f in files:
                        if area[f.i] == a and f.p.count('/') >= depth: area[f.i] = '/'.join(f.p.split('/')[:depth])
        self.area = area
        self.slices(rn)

    LAYERISH = re.compile(r'^(src|lib|libs|app|apps|server|client|backend|frontend|api|apis|internal|pkg|cmd|core|common|shared|main|java|kotlin|python|modules?|features?|domains?|services?|packages?|components?|'
                          r'routes?|routers?|controllers?|handlers?|views|models?|entit(y|ies)|repositor(y|ies)|data-access|dal|dao|middlewares?|utils?|helpers?|config|jobs?|workers?|tasks?|events?|listeners?|consumers?|'
                          r'schemas?|types?|interfaces?|dto|dtos|validators?|validations?|docs|scenes|pages|hooks|stores?|menus?|actions?|reducers?|policies|presenters?|commands?|queues?|processors?|emails?|templates?|'
                          r'graphql|resolvers?|filters?|forms?|tables?|tests?|migrations?|management|static|assets|scripts?|bin|web|www|public|com|org|net|io|dev|co|v\d+|plugins?|ui|primitives?|initializers|environments|http|providers|console|resources|database|exceptions|interfaces|specifications|entities|extensions|elements?|widgets?|layouts?|screens?|containers?|constants?|errors?|exceptions?|settings|conf|i18n|locales?|typings|generated|impl|base|abstract)$', re.I)
    GENERIC_STEM = set('index main app utils util config constants types base common helpers helper init setup mod test default core shared server client api lib v1 v2 abstract errors error exceptions settings urls views models admin apps forms tables serializers filters filtersets signals tasks'.split())

    def slices(self, rn):
        files = self.files; prule = self.profile.get('slices', []); raw = []; keys = collections.Counter()
        for f in files:
            parts = f.p.split('/'); dirs = parts[rn:-1]; hit = next((nm for pat, nm in prule if glob_match(f.p, [pat])), None)
            if hit: raw.append((2, hit)); keys[hit.lower()] += 1; continue
            folder = None
            for k, d in enumerate(dirs):
                if self.dcount.get('/'.join(parts[:rn + k + 1]), 0) > 0.5 * len(files): continue      # a folder that holds most of the code is a container, not a feature
                if re.match(r'^(integrations?|plugins?|providers?|connectors?|adapters?)$', d, re.I) and k + 1 < len(dirs): folder = f'{d}/{dirs[k + 1]}'; break
                if not self.LAYERISH.match(d): folder = d; break
            if folder: raw.append((1, folder)); keys[folder.lower()] += 1
            else: raw.append((0, parts[-1]))
        ks = sorted((k for k, c in keys.items() if c >= 2 and '/' not in k), key=len, reverse=True)
        def words(stem):
            return [w.lower() for w in re.findall(r'[A-Za-z][a-z0-9]*|[A-Z]+(?![a-z])|\d+', re.sub(r'[-_.]+', ' ', stem))]
        def hit(stem):
            w = words(stem); st = ''.join(w)
            if not w: return None
            for k in ks:
                kk = re.sub(r'[-_]', '', k)
                for v in (kk, kk + 's', kk[:-1] if kk.endswith('s') else kk):
                    if st == v or (st.startswith(v) and (w[0] == v or ''.join(w[:2]) == v or ''.join(w[:3]) == v)): return k
            return None
        tok = collections.Counter(); out = []
        for f, (lvl, v) in zip(files, raw):
            if lvl: out.append(v); continue
            stem = re.sub(r'\.(d\.ts|[a-z0-9]+)$', '', v, flags=re.I); stem = re.sub(r'(Controller|Service|Repository|Router|Routes?|Model|Handler|Manager)$', '', stem) or stem
            k = hit(stem)
            if k: out.append(k); continue
            w = words(stem)
            while len(w) > 1 and w[0] in ('use', 'get', 'set', 'is', 'has', 'with', 'create', 'make', 'handle', 'on', 'do', 'the', 'base', 'abstract', 'i'): w = w[1:]
            t = w[0] if w else stem.lower()
            if t in self.GENERIC_STEM or len(t) < 3: out.append('~'); continue
            tok[t] += 1; out.append('~' + t)
        key = lambda o: re.sub(r'(ies|s)$', lambda m: 'y' if m.group(1) == 'ies' else '', o.lstrip('~').lower()) or o.lower()
        cnt = collections.Counter(key(o) for o in out if o != '~'); canon = {}
        for o in sorted((o for o in out if o != '~'), key=lambda o: (o.startswith('~'), not o.islower(), o)): canon.setdefault(key(o), o.lstrip('~'))
        self.slice = [(canon[key(o)] if o != '~' and (cnt[key(o)] >= 3 or not o.startswith('~') and cnt[key(o)] >= 2) else 'not in a named slice').replace('|', '/') for o in out]

    # ---- constants: NAME.key -> 'value', so a route or an event that passes a constant can show its value
    def constants(self):
        self.cobj = {}; self.cval = {}
        blk = re.compile(r'\b(?:const|let|var|enum|class|object|static|final|readonly|export)?\s*(?:enum|class|object)?\s*\b([A-Za-z_]\w*)\s*(?::\s*[\w<>,\s\[\]]+)?(?:=\s*(?:Object\.freeze\(\s*)?|\([^)\n]*\)\s*:?|extends\s+[\w.]+\s*|:\s*)?\{')
        pair = re.compile(r'(?:^|[{,;\n])\s*["\']?([A-Za-z_]\w*)["\']?\s*[:=]\s*(?:\(?\s*)?["\']([^"\'\n]{1,90})["\']')
        simple = re.compile(r'(?m)^\s*(?:export\s+)?(?:public\s+|private\s+|internal\s+|static\s+|final\s+|const\s+|let\s+|var\s+|readonly\s+|string\s+|String\s+)*([A-Z][A-Z0-9_]{2,}|[A-Za-z]\w*(?:_EVENT_TYPE|EventType|Topic|Channel|Queue))\s*(?::\s*[\w.\[\]]+\s*)?=\s*["\']([^"\'\n]{1,90})["\']')
        for f in self.files:
            code = f.code
            if f.lang == 'py':
                for m in re.finditer(r'(?m)^class\s+(\w+)[^\n]*:\n((?:[ \t]+[^\n]*\n|\n)+)', code):
                    d = dict(re.findall(r'(?m)^[ \t]+([A-Z][A-Z0-9_]*)\s*(?::\s*[\w.\[\]]+\s*)?=\s*["\']([^"\'\n]{1,90})["\']\s*(?:#.*)?$', m.group(2)))
                    if d: self.cobj.setdefault(m.group(1), (d, f))
            else:
                for m in blk.finditer(code):
                    name = m.group(1)
                    if name in ('if', 'for', 'while', 'switch', 'function', 'return', 'else', 'try', 'catch', 'do', 'default', 'module', 'exports'): continue
                    body = balanced(code, m.end() - 1, '{', '}', 6000)
                    if body.count('\n') > 200: continue
                    d = {k: v for k, v in pair.findall(body)}
                    if d and name not in self.cobj: self.cobj[name] = (d, f); f.extra.setdefault('cobj', {})[name] = (m.start(), d)
            for m in simple.finditer(code): self.cval.setdefault(m.group(1), (m.group(2), f, line_of(code, m.start(1))))

    def const(self, expr):
        expr = re.sub(r'\s+', '', expr or '')
        segs = [s_ for s_ in re.split(r'\.|::|->', expr) if s_]
        if len(segs) >= 2 and segs[-2] in self.cobj and segs[-1] in self.cobj[segs[-2]][0]: return self.cobj[segs[-2]][0][segs[-1]]
        if len(segs) == 1 and segs[0] in self.cval: return self.cval[segs[0]][0]
        if len(segs) >= 2 and segs[-1] in self.cval and segs[-1].isupper(): return self.cval[segs[-1]][0]
        return None

    # ---- routes
    METHODS = ('get', 'post', 'put', 'patch', 'delete', 'head', 'options', 'all', 'any')
    GUARD_WORDS = ('authoriz', 'authoris', 'authentic', 'permission', 'permit', 'rbac', 'acl', 'jwt', 'passport', 'guard', 'protect', 'cedar', 'secured', 'polic', 'oauth', 'bearer', 'apikey', 'api_key',
                   'loginrequired', 'login_required', 'loggedin', 'logged_in', 'isadmin', 'is_admin', 'adminonly', 'admin_only', 'requirerole', 'require_role', 'hasrole', 'has_role', 'hasanyrole', 'hasauthority',
                   'haspermission', 'has_permission', 'rolesallowed', 'roles_allowed', 'roles_required', 'roles_accepted', 'allowanonymous', 'allow_anonymous', 'permitall', 'denyall', 'currentuser', 'current_user',
                   'get_current', 'verifytoken', 'verify_token', 'checktoken', 'requireuser', 'require_user', 'requireadmin', 'require_admin', 'requirelogin', 'require_login', 'requiresignin', 'ensurelogged',
                   'restrict', 'token_required', 'tokenrequired', 'session_required', 'signedin', 'signed_in', 'accesscontrol', 'access_control', 'superuser', 'staff_member', 'isauthenticated', 'is_authenticated',
                   'requireauth', 'require_auth', 'ensureauth', 'checkauth', 'check_auth', 'withauth', 'with_auth', 'needsauth', 'authmiddleware', 'auth_middleware', 'authenticated', 'entitle', 'privilege',
                   'requirescope', 'require_scope', 'checkscope', 'requirepermission', 'allowany', 'isowner', 'is_owner', 'verified_user', 'requires_auth', 'auth_required', 'authrequired', 'security(')

    def is_guard(self, ident):
        segs = ident.split('.'); last = re.sub(r'[^a-z_]', '', segs[-1].lower()); head = segs[0].lower()
        if len(segs) > 1 and head in ('passport', 'auth', 'authz', 'authn', 'guard', 'guards', 'policy', 'policies', 'permissions', 'acl', 'rbac', 'security', 'authorize', 'jwt'): return True
        if len(segs) == 1 and last in ('auth', 'authn', 'authz', 'authenticate', 'authorize', 'can', 'cannot', 'secure', 'security', 'roles', 'role', 'scopes', 'public', 'admin', 'allow', 'deny', 'permissions', 'authed', 'private'): return True
        if 'author' in last and not re.search(r'authori[sz]|authorit', last): last = last.replace('author', '')
        return any(w in last for w in self.GUARD_WORDS) or bool(re.match(r'^(auth|authn|authz)[_A-Z]|^(is|has|require|requires|ensure|check|verify|needs|with|must)_?(auth|login|admin|user|role|perm|scope|access|token|session|owner|member|staff)', segs[-1], re.I) or bool(re.search(r'^[a-z][a-z0-9_]*_required$|^requires?_[a-z0-9_]+$', segs[-1])))

    def guard_from_call(self, ident, inner, how='route', bare=False):
        """A guard as the snapshot stores it. With `bare`, the value is the argument alone (a profile pattern names the guard)."""
        inner = (inner or '').strip()
        m = re.match(r'^\s*(["\'`])(.+?)\1', inner, re.S)
        if m:
            v = squeeze(m.group(2), 90); return {'v': v if bare else f'{ident}({v})', 'how': how, 'expr': None, 'spec': 1}
        m = re.match(r'^\s*([A-Za-z_$][\w$]*(?:(?:\.|::)[A-Za-z_$][\w$]*)+|[A-Z][A-Z0-9_]{2,})\s*(?:[,)]|$)', inner)
        if m:
            val = self.const(m.group(1))
            if val is not None: return {'v': val if bare else f'{ident}({val})', 'how': 'expression' if how == 'route' else how, 'expr': m.group(1), 'spec': 1}
            return {'v': m.group(1) if bare else f'{ident}({m.group(1)})', 'how': 'unresolved' if how == 'route' else how, 'expr': m.group(1), 'spec': 1}
        if inner and not bare:
            return {'v': squeeze(f'{ident}({inner})', 90), 'how': how, 'expr': None, 'spec': 1 if re.search(r'["\']|[A-Z]{3,}|Role|Scope|Polic|Perm', inner) else 0}
        return {'v': ident, 'how': how, 'expr': None, 'spec': 0}

    def find_guard(self, text, how='route'):
        """First guard named in a piece of code: profile patterns first, then any call or identifier with an auth-like name."""
        for rx in self.guard_pats:
            m = rx.search(text)
            if m: return self.guard_from_call(self.guard_name, m.group(1), how, bare=True) if m.groups() and (m.group(1) or '').strip() else {'v': squeeze(m.group(0), 60), 'how': how, 'expr': None, 'spec': 0}
        if self.guard_only: return None                   # the profile says its patterns are the only check that counts
        rx = re.compile(r'@?([A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$!?]*)*)\s*(\()?'); i = 0; n = len(text); q = None
        while i < n:                                      # callees at the top level only: an identifier inside another call's arguments is not a guard
            ch = text[i]
            if q:
                if ch == '\\': i += 2; continue
                if ch == q: q = None
                i += 1; continue
            if ch in '"\'`': q = ch; i += 1; continue
            if ch == '(':
                i += len(balanced(text, i, limit=3000)) or 1; continue
            m = rx.match(text, i) if (ch.isalpha() or ch in '_$@') and (i == 0 or not (text[i - 1].isalnum() or text[i - 1] in '_$.')) else None
            if not m: i += 1; continue
            ident = m.group(1)
            if ident not in self.guard_ignore and ident not in ('function', 'async', 'await', 'return', 'const', 'new', 'req', 'res', 'request', 'response', 'next', 'ctx', 'true', 'false', 'null', 'undefined') and self.is_guard(ident):
                return self.guard_from_call(ident, balanced(text, m.end() - 1)[1:-1] if m.group(2) else '', how)
            i = m.end() - (1 if m.group(2) else 0)
        return None

    def add_route(self, f, pos_or_line, method, path, guard=None, calltext='', is_line=False):
        line = pos_or_line if is_line else line_of(f.code, pos_or_line)
        m = method.upper(); m = 'ANY' if m in ('ALL', 'ANY', 'MATCH', 'REQUEST', 'ROUTE', '') else m
        r = {'m': m, 'local': path, 'file': f.p, 'line': line, 'g': guard, 'call': calltext[:6000], 'var': None}
        self.routes.append(r); return r

    def routes_scan(self):
        self.routes = []; self.mounts = []; self.rfiles = set(); self.prefix_of = {}; self.py_dep_alias = {}
        for f in self.files:                              # dependency aliases, so a parameter typed CurrentUser counts as a check
            if f.lang == 'py' and 'Depends(' in f.code:
                for m in re.finditer(r'(?m)^(\w+)\s*(?::\s*\w+\s*)?=\s*Annotated\[[^\n]*?\b(?:Depends|Security)\(\s*([\w.]+)', f.code):
                    nm = m.group(2)
                    if self.is_guard(nm) or re.search(r'user|auth|token|permission|role|scope|admin|api_key|verify|current', nm, re.I):
                        self.py_dep_alias[m.group(1)] = {'v': nm, 'how': 'route', 'expr': m.group(1), 'spec': 1 if re.search(r'admin|superuser|role|permission|scope', nm, re.I) else 0}
        for f in self.files:
            try:
                if f.lang == 'js': self.routes_js(f)
                elif f.lang == 'py': self.routes_py(f)
                elif f.lang in ('java', 'kt'): self.routes_java(f)
                elif f.lang == 'cs': self.routes_cs(f)
                elif f.lang == 'go': self.routes_go(f)
                elif f.lang == 'rb': self.routes_rb(f)
                elif f.lang == 'php': self.routes_php(f)
                elif f.lang == 'rs': self.routes_rs(f)
            except Exception as e:
                self.note(f'Route detection failed in {f.p}: {type(e).__name__}: {e}')
        for spec in (self.profile.get('routes', {}) or {}).get('patterns', []):      # custom detectors from the profile
            rx = re.compile(spec['regex'], re.M)
            for f in self.files:
                if spec.get('files') and not glob_match(f.p, [spec['files']]): continue
                for m in rx.finditer(f.code):
                    meth = m.group(spec['method']) if isinstance(spec.get('method'), int) else spec.get('method', 'ANY')
                    self.add_route(f, m.start(), meth, spec.get('prefix', '') + m.group(spec.get('path', 1)), self.find_guard(balanced(f.code, f.code.find('(', m.start())) if '(' in f.code[m.start():m.start() + 200] else ''))
        self.routes_finish()

    def region_prefix(self, regions, pos):
        return ''.join(p for a, b, p in regions if a <= pos < b)

    # Express, Koa, Fastify, Hono and friends; NestJS; Next.js file routes
    JS_ROUTER_NEW = re.compile(r'(?:const|let|var)\s+([\w$]+)\s*(?::[^=\n]+)?=\s*(?:await\s+)?(?:new\s+)?((?:[\w$]+\.)*(?:express|Router|Hono|OpenAPIHono|fastify|Fastify|Koa|KoaRouter|Elysia|createServer|polka|createRouter|Application|restana))\s*(?:<[^>]*>)?\s*\(')
    JS_SERVER_PKGS = re.compile(r'^(express|koa|@koa/router|koa-router|fastify|hono|@hono/.*|restify|polka|router|express-promise-router|find-my-way|elysia|@fastify/.*|itty-router|@nestjs/.*)$')

    def routes_js(self, f):
        code = f.code
        if '@Controller' in code or '@Resolver' in code: self.routes_nest(f)
        m = re.search(r'(?:^|/)(?:src/)?app/(.*/)?route\.(ts|js|tsx|jsx|mjs)$', f.p)
        if m:
            path = '/' + '/'.join(re.sub(r'^\[\.\.\.(\w+)\]$', r'*\1', re.sub(r'^\[(\w+)\]$', r':\1', s_)) for s_ in (m.group(1) or '').strip('/').split('/') if s_ and not (s_.startswith('(') and s_.endswith(')')))
            g = self.find_guard(code, 'file') if re.search(r'getServerSession|requireAuth|withAuth|getToken|currentUser|requireUser|verifyToken|\bauth\s*\(', code) else None
            for mm in re.finditer(r'(?m)^export\s+(?:async\s+)?(?:function|const)\s+(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\b', code): self.add_route(f, mm.start(), mm.group(1), path, g)
            return
        m = re.search(r'(?:^|/)(?:src/)?pages/(api/.*)\.(ts|js|tsx|jsx)$', f.p)
        if m:
            path = '/' + '/'.join(re.sub(r'^\[(\w+)\]$', r':\1', s_) for s_ in re.sub(r'/index$', '', m.group(1)).split('/'))
            self.add_route(f, 0, 'ANY', path, self.find_guard(code, 'file') if re.search(r'getServerSession|requireAuth|withAuth|getToken|verifyToken', code) else None); return
        uses_server = any(self.JS_SERVER_PKGS.match(v or '') for v in f.binds.values()) or any(self.JS_SERVER_PKGS.match(s_[0]) for s_ in f.imports)
        sure = {m.group(1): m.group(2) for m in self.JS_ROUTER_NEW.finditer(code)}
        if not sure and not uses_server: 
            if not re.search(r'\b(router|app|api|server|fastify)\s*\.\s*(get|post|put|patch|delete|use|route)\s*\(', code): return
        maybe = {'app', 'router', 'api', 'routes', 'server', 'fastify', 'route', 'r', 'apiRouter', 'publicRouter', 'privateRouter'} if uses_server or sure else {'router', 'app'}
        vprefix = {}; vguard = {}; f.extra['creates_app'] = bool(re.search(r'\b(express|fastify|Fastify|polka)\s*\(\s*[{)]|new\s+(Koa|Hono|OpenAPIHono|Elysia)\b|\.listen\s*\(', code))
        is_router = lambda v: v in sure or v in maybe

        def target_of(arg):
            arg = arg.strip()
            m = re.match(r'^(?:await\s+)?(?:require|import)\s*\(\s*["\']([^"\']+)["\']\s*\)', arg)
            if m: return f.extra.get('res', {}).get(m.group(1))
            m = re.match(r'^([\w$]+)(?:\.[\w$]+)*(?:\(\s*\))?$', arg)
            if m:
                name = m.group(1)
                if name in sure and name not in f.binds: return ('var', name)
                spec = f.binds.get(name)
                if spec: return f.extra.get('res', {}).get(spec)
            return None

        def split_args(inner):
            out = []; depth = 0; cur = ''; q = None
            for ch in inner:
                if q:
                    cur += ch
                    if ch == q: q = None
                    continue
                if ch in '"\'`': q = ch
                elif ch in '([{': depth += 1
                elif ch in ')]}': depth -= 1
                if ch == ',' and depth == 0: out.append(cur); cur = ''
                else: cur += ch
            if cur.strip(): out.append(cur)
            return out

        # mounts and router-wide guards
        for m in re.finditer(r'(?<![\w$.])([\w$]+)\s*\.\s*(use|register|route|mount|nest)\s*\(', code):
            obj, verb = m.group(1), m.group(2)
            if not is_router(obj): continue
            call = balanced(code, m.end() - 1); args = split_args(call[1:-1])
            if not args: continue
            pm = re.match(r'^\s*(["\'`])([^"\'`]*)\1\s*$', args[0]); prefix = pm.group(2) if pm else ''
            rest = args[1:] if pm else args
            if verb == 'route' and len(rest) != 1: continue
            if verb == 'register':
                om = re.search(r'prefix\s*:\s*(["\'`])([^"\'`]*)\1', call); prefix = om.group(2) if om else prefix; rest = args[:1]
            tgt = None
            for a in reversed(rest):
                wm = re.match(r'^\s*(?:mount|prefix|Router\.prefix)\s*\(\s*(?:(["\'`])([^"\'`]*)\1\s*,\s*)?(.+)\)\s*$', a, re.S)       # app.use(mount('/api', api))
                if wm: prefix = prefix + (wm.group(2) or ''); a = wm.group(3)
                tgt = target_of(a)
                if tgt: break
            if isinstance(tgt, tuple): vprefix[tgt[1]] = vprefix.get(obj, '') + prefix
            elif tgt: self.mounts.append({'path': prefix, 'file': tgt, 'from': f.p, 'line': line_of(code, m.start()), 'var': obj})
            elif verb == 'use':
                g = self.find_guard(','.join(rest), 'file')
                if g and not prefix: vguard.setdefault(obj, (m.start(), g))
        for m in re.finditer(r'\{\s*path\s*:\s*(["\'`])([^"\'`]*)\1\s*,\s*(?:route|router|handler|routes)\s*:\s*([\w$.]+)', code):     # tables of { path, route }
            tgt = target_of(m.group(3))
            if tgt and not isinstance(tgt, tuple): self.mounts.append({'path': m.group(2), 'file': tgt, 'from': f.p, 'line': line_of(code, m.start()), 'var': None})
        f.extra['vprefix'] = vprefix

        def emit(obj, method, path, pos, call):
            args = split_args(call[1:-1]); mid = ','.join(args[1:-1]) if len(args) > 2 else ''
            opt = ' '.join(a for a in args[1:] if a.strip().startswith('{') and re.search(r'preHandler|onRequest|preValidation|beforeHandler|middleware|guards?|config\s*:', a))
            g = self.find_guard(mid + ' ' + opt) if (mid or opt) else None
            if not g and obj in vguard and vguard[obj][0] < pos: g = dict(vguard[obj][1])
            r = self.add_route(f, pos, method, vprefix.get(obj, '') + path, g, call); r['var'] = obj

        for m in re.finditer(r'(?<![\w$.])([\w$]+)\s*\.\s*(get|post|put|patch|delete|all|head|options|del)\s*\(\s*(["\'`])([^"\'`\n]*)\3', code):
            obj, method, path = m.group(1), m.group(2), m.group(4)
            if not is_router(obj) or (obj not in sure and not re.match(r'^(/|\*|$)', path)): continue
            if '${' in path: path = re.sub(r'\$\{[^}]*\}', ':param', path)
            emit(obj, 'delete' if method == 'del' else method, path, m.start(), balanced(code, code.find('(', m.end(2))))
        for m in re.finditer(r'(?<![\w$.])([\w$]+)\s*\.\s*route\s*\(\s*(["\'`])([^"\'`\n]*)\2\s*\)', code):       # router.route('/x').get(...).post(...)
            obj, path = m.group(1), m.group(3)
            if not is_router(obj): continue
            pos = m.end()
            while True:
                mm = re.compile(r'\s*\.\s*(get|post|put|patch|delete|all|head|options)\s*\(').match(code, pos)
                if not mm: break
                call = balanced(code, mm.end() - 1); args = split_args(call[1:-1]); mid = ','.join(args[:-1]) if len(args) > 1 else ''
                g = self.find_guard(mid) if mid else None
                if not g and obj in vguard and vguard[obj][0] < pos: g = dict(vguard[obj][1])
                r = self.add_route(f, mm.start(1), mm.group(1), vprefix.get(obj, '') + path, g, call); r['var'] = obj
                pos = mm.end() - 1 + len(call)
        for m in re.finditer(r'(?<![\w$.])([\w$]+)\s*\.\s*route\s*\(\s*\{', code):                                    # fastify.route({ method, url })
            if not is_router(m.group(1)): continue
            body = balanced(code, m.end() - 1, '{', '}'); mm = re.search(r'\bmethod\s*:\s*(?:\[\s*)?(["\'])(\w+)\1', body); um = re.search(r'\b(?:url|path)\s*:\s*(["\'`])([^"\'`]*)\1', body)
            if mm and um: self.add_route(f, m.start(), mm.group(2), vprefix.get(m.group(1), '') + um.group(2), self.find_guard(re.sub(r'\bhandler\s*:.*', '', body, flags=re.S)), body)

    def routes_nest(self, f):
        code = f.code; lines = code.split('\n'); classes = []
        for m in re.finditer(r'@Controller\s*\(\s*(?:(["\'`])([^"\'`]*)\1|\{[^}]*?path\s*:\s*(["\'`])([^"\'`]*)\3[^}]*\}|\[?\s*)?[^)]*\)', code):
            tail = code[m.end():m.end() + 600]; head = code[max(0, m.start() - 400):m.start()]
            cg = self.find_guard(' '.join(re.findall(r'@(?:UseGuards|Roles|Permissions?|Auth\w*|Public|RequirePermissions?)\s*\([^)]*\)', head[head.rfind('\n\n') + 1:] + tail[:tail.find('class ') if 'class ' in tail else 0])), 'file')
            classes.append((m.start(), '/' + (m.group(2) or m.group(4) or '').strip('/'), cg))
        if not classes: return
        for m in re.finditer(r'@(Get|Post|Put|Patch|Delete|All|Head|Options)\s*\(\s*(?:(["\'`])([^"\'`]*)\2|\[\s*(["\'`])([^"\'`]*)\4)?[^)]*\)', code):
            own = next((c for c in reversed(classes) if c[0] <= m.start()), None)
            if not own: continue
            ln = line_of(code, m.start()) - 1; a = ln; b = ln
            while a > 0 and re.match(r'^\s*(@|\)|[\w\'"`\[\]{},.: ]+\)\s*$)', lines[a - 1]) and lines[a - 1].strip(): a -= 1
            while b + 1 < len(lines) and lines[b + 1].strip().startswith('@'): b += 1
            block = '\n'.join(lines[a:b + 1]); block = block.replace(m.group(0), ' ')
            decos = ' '.join(re.findall(r'@(?:UseGuards|Roles|Permissions?|Auth\w*|Public|RequirePermissions?|Scopes?|Polic\w+|CheckPolicies|CheckAbilities)\s*\([^)]*\)', block))
            g = self.find_guard(decos) if decos else (dict(own[2]) if own[2] else None)
            sub = (m.group(3) or m.group(5) or '').strip('/')
            self.add_route(f, m.start(), m.group(1), (own[1].rstrip('/') + ('/' + sub if sub else '')) or '/', g, block)

    # Flask, FastAPI and Django
    def routes_py(self, f):
        tree = f.extra.get('ast')
        if tree is None or not re.search(r'\.route\(|\.(get|post|put|patch|delete|api_route|websocket)\(|urlpatterns|\.register\(|add_url_rule|include_router|register_blueprint', f.code): return
        src = lambda n: ast.unparse(n) if n is not None else ''
        sval = lambda n: n.value if isinstance(n, ast.Constant) and isinstance(n.value, str) else None
        vprefix = {}; vguard = {}

        def dep_guard(nodes):
            for n in nodes:
                for c in ast.walk(n):
                    if isinstance(c, ast.Name) and c.id in self.py_dep_alias: return dict(self.py_dep_alias[c.id])
                    if isinstance(c, ast.Call) and src(c.func).split('.')[-1] in ('Depends', 'Security') and c.args:
                        name = src(c.args[0]); sc = next((src(k.value) for k in c.keywords if k.arg == 'scopes'), '')
                        if self.is_guard(name) or re.search(r'user|auth|token|permission|role|scope|admin|session|api_key|verify|current', name, re.I):
                            return {'v': f'{name}{sc}' if sc else name, 'how': 'route', 'expr': None, 'spec': 1 if sc or re.search(r'admin|superuser|role|permission|scope', name, re.I) else 0}
            return None

        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                fn = src(node.value.func).split('.')[-1]
                if fn in ('Blueprint', 'APIRouter', 'Router', 'Namespace', 'APIBlueprint'):
                    kw = {k.arg: k.value for k in node.value.keywords}
                    vprefix[node.targets[0].id] = sval(kw.get('url_prefix')) or sval(kw.get('prefix')) or ''
                    if 'dependencies' in kw:
                        g = dep_guard([kw['dependencies']])
                        if g: g['how'] = 'file'; vguard[node.targets[0].id] = g
            if isinstance(node, ast.Call):
                fn = src(node.func)
                if fn.endswith(('.include_router', '.register_blueprint', '.add_namespace', '.add_router', '.mount')) and node.args:
                    kw = {k.arg: k.value for k in node.keywords}; prefix = sval(kw.get('prefix')) or sval(kw.get('url_prefix')) or sval(kw.get('path')) or ''
                    if fn.endswith('.mount') or fn.endswith('.add_router'):
                        if len(node.args) >= 2 and sval(node.args[0]) is not None: prefix = sval(node.args[0]); targ = node.args[1]
                        else: continue
                    else: targ = node.args[0]
                    t = src(targ); base = t.split('.')[0]; var = t.split('.')[-1]; obj = fn.rsplit('.', 1)[0]
                    tf = f.extra.get('res', {}).get(base) or f.extra.get('res', {}).get(var)
                    g = dep_guard([kw['dependencies']]) if 'dependencies' in kw else None
                    if tf: self.mounts.append({'path': prefix, 'file': tf, 'from': f.p, 'line': node.lineno, 'var': obj, 'tvar': var, 'g': g})
                    elif base in vprefix and base == var: vprefix[var] = vprefix.get(obj, '') + prefix + vprefix[var]
        f.extra['vprefix'] = vprefix
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                routes = []; others = []
                for d in node.decorator_list:
                    call = d if isinstance(d, ast.Call) else None; fn = src(call.func if call else d); parts = fn.split('.')
                    verb = parts[-1].lower() if len(parts) > 1 else ''
                    if call and verb in ('route', 'api_route', 'get', 'post', 'put', 'patch', 'delete', 'head', 'options', 'websocket') and call.args and sval(call.args[0]) is not None:
                        kw = {k.arg: k.value for k in call.keywords}; ms = [verb]
                        if verb in ('route', 'api_route'):
                            ms = [e.value for e in getattr(kw.get('methods'), 'elts', []) if isinstance(e, ast.Constant)] or ['GET' if verb == 'route' and isinstance(node, ast.FunctionDef) or verb == 'route' else 'ANY']
                        if verb == 'websocket': ms = ['GET']
                        routes.append(('.'.join(parts[:-1]), ms, sval(call.args[0]), d, kw))
                    else: others.append(d)
                if not routes: continue
                g = None
                for d in others:
                    name = src(d.func if isinstance(d, ast.Call) else d)
                    pg = next((rx.search('@' + src(d)) for rx in self.guard_pats if rx.search('@' + src(d))), None)      # the profile's own decorators first
                    if pg: g = {'v': squeeze((pg.group(1) if pg.groups() and pg.group(1) else name), 60), 'how': 'route', 'expr': None, 'spec': None, 'enf': 0, 'res': None}; break
                    if self.is_guard(name): g = self.guard_from_call(name, ', '.join(src(a) for a in d.args) if isinstance(d, ast.Call) else ''); break
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    g = g or dep_guard(list(node.args.defaults) + [x for x in node.args.kw_defaults if x is not None] + [a.annotation for a in node.args.args + node.args.kwonlyargs if a.annotation is not None])
                for obj, ms, path, d, kw in routes:
                    gg = g or (dep_guard([kw['dependencies']]) if 'dependencies' in kw else None) or (dict(vguard[obj.split('.')[-1]]) if obj.split('.')[-1] in vguard else None)
                    for mth in ms:
                        r = self.add_route(f, node.lineno, mth, vprefix.get(obj.split('.')[-1], '') + path, gg, src(d), is_line=True); r['var'] = obj.split('.')[-1]
        if 'urlpatterns' in f.code or '.register(' in f.code: self.routes_django(f, tree, src, sval)

    def routes_django(self, f, tree, src, sval):
        dj = lambda p: '/' + re.sub(r'<(?:\w+:)?(\w+)>', r':\1', re.sub(r'\(\?P<(\w+)>[^)]*\)', r':\1', p.lstrip('^').rstrip('$'))).lstrip('/')
        regs = collections.defaultdict(list)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and src(node.func).endswith('.register') and len(node.args) >= 2 and sval(node.args[0]) is not None:
                regs[src(node.func).rsplit('.', 1)[0]].append((sval(node.args[0]), src(node.args[1]), node.lineno))
        f.extra['drf'] = regs
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and src(node.func).split('.')[-1] in ('path', 're_path', 'url') and len(node.args) >= 2 and sval(node.args[0]) is not None): continue
            p = dj(sval(node.args[0])); view = node.args[1]; vs = src(view)
            if isinstance(view, ast.Call) and src(view.func).split('.')[-1] == 'include':
                a0 = view.args[0] if view.args else None
                if isinstance(a0, ast.Tuple) and a0.elts: a0 = a0.elts[0]
                mod = sval(a0) if a0 is not None else None
                if mod:
                    tf = self.pymod(mod)
                    if tf: self.mounts.append({'path': p, 'file': tf, 'from': f.p, 'line': node.lineno, 'var': None})
                elif a0 is not None and src(a0).endswith('.urls'):
                    rv = src(a0)[:-5]; tf = f.extra.get('res', {}).get(rv.split('.')[0])
                    if rv in regs:
                        for pre, vset, ln in regs[rv]:
                            for mth, suffix in (('ANY', ''), ('ANY', '/:pk')): self.add_route(f, ln, mth, (p.rstrip('/') + '/' + pre.strip('/') + suffix), self.django_view_guard(f, vset), vset, is_line=True)
                    elif tf: self.mounts.append({'path': p, 'file': tf, 'from': f.p, 'line': node.lineno, 'var': None, 'tvar': rv.split('.')[-1]})
                continue
            name = re.sub(r'\.as_view\(.*\)$', '', vs)
            self.add_route(f, node.lineno, 'ANY', p, self.django_view_guard(f, name), vs, is_line=True)
        if regs and not any(r['file'] == f.p for r in self.routes):       # a router module that someone else includes
            for rv, items in regs.items():
                for pre, vset, ln in items:
                    for suffix in ('', '/:pk'):
                        r = self.add_route(f, ln, 'ANY', '/' + pre.strip('/') + suffix, self.django_view_guard(f, vset), vset, is_line=True); r['var'] = rv.split('.')[-1]

    def pymod(self, mod):
        if not hasattr(self, '_pymods'):
            self._pymods = {}
            for g in self.files:
                if g.lang != 'py': continue
                segs = g.p[:-3].split('/')
                if segs[-1] == '__init__': segs = segs[:-1]
                for k in range(len(segs)): self._pymods.setdefault('.'.join(segs[k:]), g.p)
        return self._pymods.get(mod)

    def django_view_guard(self, f, name):
        """Look at the view a URL points to: decorators, permission_classes, permission mixins."""
        base = name.split('.')[0]; leaf = name.split('.')[-1].split('(')[0]
        tf = f.extra.get('res', {}).get(leaf) or f.extra.get('res', {}).get(base); g = self.by.get(tf) if tf else f
        cands = [g] if g else []
        if g and g.p.endswith('__init__.py'): cands += [self.by[t] for t in set(g.extra.get('res', {}).values()) if t in self.by][:40]
        for g in cands:
            tree = g.extra.get('ast')
            if tree is None: continue
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name == leaf:
                    for d in node.decorator_list:
                        nm = ast.unparse(d.func if isinstance(d, ast.Call) else d)
                        if self.is_guard(nm): return self.guard_from_call(nm, ', '.join(ast.unparse(a) for a in d.args) if isinstance(d, ast.Call) else '', 'route')
                    if isinstance(node, ast.ClassDef):
                        for b in node.bases:
                            bn = ast.unparse(b)
                            if re.search(r'LoginRequired|PermissionRequired|UserPassesTest|AccessMixin|StaffRequired|SuperuserRequired', bn): return {'v': bn, 'how': 'file', 'expr': None, 'spec': 0 if 'Login' in bn else 1}
                        for st in node.body:
                            if isinstance(st, ast.Assign) and any(isinstance(t, ast.Name) and t.id in ('permission_classes', 'permission_required', 'authentication_classes', 'required_scopes') for t in st.targets):
                                v = ast.unparse(st.value); tid = st.targets[0].id
                                if tid == 'permission_classes' and re.search(r'AllowAny', v): return {'v': 'AllowAny (public)', 'how': 'file', 'expr': None, 'spec': 0}
                                return {'v': squeeze(f'{tid}={v}', 90), 'how': 'file', 'expr': None, 'spec': 0 if v in ('[IsAuthenticated]', '(IsAuthenticated,)') else 1}
                    return None
        return None

    # Spring MVC and JAX-RS
    def routes_java(self, f):
        code = f.code
        if not re.search(r'@(RequestMapping|GetMapping|PostMapping|PutMapping|PatchMapping|DeleteMapping|Path|GET|POST|PUT|DELETE)\b', code): return
        arg = lambda t: (re.search(r'(?:value|path)\s*=\s*\{?\s*"([^"]*)"', t) or re.search(r'^\s*\(\s*\{?\s*"([^"]*)"', t) or [None, ''])[1]
        classes = []
        for m in re.finditer(r'(?m)^[ \t]*(?:public\s+|abstract\s+|final\s+|open\s+)*(?:class|interface)\s+(\w+)', code):
            head = code[max(0, m.start() - 700):m.start()]; head = head[max(head.rfind(';'), head.rfind('}')) + 1:]
            pm = re.search(r'@(?:RequestMapping|Path)\s*(\([^)]*\))', head)
            gm = re.search(r'@(PreAuthorize|Secured|RolesAllowed|PermitAll|DenyAll)\s*(\([^)]*\))?', head)
            classes.append((m.start(), '/' + arg(pm.group(1)).strip('/') if pm else '', self.guard_from_call(gm.group(1), (gm.group(2) or '')[1:-1], 'file') if gm else None))
        for m in re.finditer(r'@(Get|Post|Put|Patch|Delete|Request)Mapping\b\s*(\((?:[^()"]|"[^"]*"|\([^()]*\))*\))?|@(GET|POST|PUT|PATCH|DELETE|HEAD)\b(?!\w)', code):
            own = next((c for c in reversed(classes) if c[0] <= m.start()), None)
            if not own and not m.group(1): continue
            if m.group(1) == 'Request' and (not own or own[0] > m.start()): continue
            a = code.rfind('\n\n', 0, m.start()); a = max(a, code.rfind('}', 0, m.start()), code.rfind(';', 0, m.start())) + 1
            b = code.find('{', m.end()); b = b if 0 < b - m.end() < 900 else m.end() + 300
            block = code[a:b]
            if m.group(1):
                t = m.group(2) or ''; sub = arg(t); meth = m.group(1).upper()
                if meth == 'REQUEST':
                    mm = re.search(r'RequestMethod\.(\w+)', t); meth = mm.group(1) if mm else 'ANY'
                    if re.search(r'\b(class|interface)\s+\w+', block.split(m.group(0))[-1][:200]) : continue
            else:
                meth = m.group(3); pm = re.search(r'@Path\s*\(\s*"([^"]*)"', block); sub = pm.group(1) if pm else ''
            gm = re.search(r'@(PreAuthorize|Secured|RolesAllowed|PermitAll|DenyAll)\s*(\((?:[^()"]|"[^"]*")*\))?', block)
            g = self.guard_from_call(gm.group(1), (gm.group(2) or '')[1:-1]) if gm else (dict(own[2]) if own and own[2] else None)
            base = own[1] if own else ''
            self.add_route(f, m.start(), meth, (base.rstrip('/') + '/' + sub.strip('/')).rstrip('/') or '/', g, block)

    # ASP.NET controllers and minimal APIs
    def routes_cs(self, f):
        code = f.code
        if not re.search(r'\[Http(Get|Post|Put|Patch|Delete)|\.Map(Get|Post|Put|Patch|Delete|Group)\s*\(', code): return
        classes = []
        for m in re.finditer(r'(?m)^[ \t]*(?:public\s+|sealed\s+|abstract\s+|partial\s+)*class\s+(\w+)', code):
            head = code[max(0, m.start() - 600):m.start()]; head = head[max(head.rfind(';'), head.rfind('}'), head.rfind('{')) + 1:]
            rm = re.search(r'\[Route\s*\(\s*"([^"]*)"', head); gm = re.search(r'\[(Authorize|AllowAnonymous)\s*(\(([^)]*)\))?', head)
            classes.append((m.start(), m.group(1), rm.group(1) if rm else '', self.guard_from_call(gm.group(1), gm.group(3) or '', 'file') if gm else None))
        for m in re.finditer(r'\[Http(Get|Post|Put|Patch|Delete|Head|Options)\s*(?:\(\s*(?:"([^"]*)")?[^)]*\))?\s*\]', code):
            own = next((c for c in reversed(classes) if c[0] <= m.start()), None)
            if not own: continue
            a = max(code.rfind('}', 0, m.start()), code.rfind(';', 0, m.start()), code.rfind('{', 0, m.start())) + 1; b = code.find('(', m.end()); block = code[a:b if b > 0 else m.end() + 200]
            sig = re.search(r'(\w+)\s*$', block); action = sig.group(1) if sig else ''
            rm = re.search(r'\[Route\s*\(\s*"([^"]*)"', block); sub = m.group(2) if m.group(2) is not None else (rm.group(1) if rm else '')
            ctrl = re.sub(r'Controller$', '', own[1]); path = sub if sub.startswith('/') or sub.startswith('~/') else (own[2].rstrip('/') + '/' + sub).rstrip('/')
            path = '/' + path.lstrip('~/').replace('[controller]', ctrl).replace('[action]', action); path = re.sub(r'\{(\w+)[^}]*\}', r':\1', path)
            gm = re.search(r'\[(Authorize|AllowAnonymous)\s*(\(([^)]*)\))?', block)
            self.add_route(f, m.start(), m.group(1), path, self.guard_from_call(gm.group(1), gm.group(3) or '') if gm else (dict(own[3]) if own[3] else None), block)
        vprefix = {}
        for m in re.finditer(r'(?:var|RouteGroupBuilder)\s+(\w+)\s*=\s*(\w+)\s*\.MapGroup\s*\(\s*"([^"]*)"', code): vprefix[m.group(1)] = vprefix.get(m.group(2), '') + m.group(3)
        for m in re.finditer(r'(?<![\w.])(\w+)\s*\.Map(Get|Post|Put|Patch|Delete)\s*\(\s*"([^"]*)"', code):
            e = code.find(';', m.end()); chain = code[m.start():e if e > 0 else m.end() + 400]
            gm = re.search(r'\.(RequireAuthorization|AllowAnonymous)\s*\(([^)]*)\)', chain)
            self.add_route(f, m.start(), m.group(2), re.sub(r'\{(\w+)[^}]*\}', r':\1', vprefix.get(m.group(1), '') + m.group(3)), self.guard_from_call(gm.group(1), gm.group(2)) if gm else None, chain)

    # gin, echo, chi, fiber, gorilla/mux and net/http
    def routes_go(self, f):
        code = f.code
        if not re.search(r'\.(GET|POST|PUT|PATCH|DELETE|Get|Post|Put|Patch|Delete|HandleFunc|Handle|Any)\s*\(\s*"', code): return
        vprefix = {}; vguard = {}; regions = []
        for m in re.finditer(r'(\w+)\s*:?=\s*(\w+)\s*\.\s*(?:Group|PathPrefix|Route)\s*\(\s*"([^"]*)"', code): vprefix[m.group(1)] = vprefix.get(m.group(2), '') + m.group(3)
        for m in re.finditer(r'(\w+)\s*\.\s*Route\s*\(\s*"([^"]*)"\s*,\s*func\s*\(', code):
            b = code.find('{', m.end())
            if b > 0: regions.append((b, b + len(balanced(code, b, '{', '}', 60000)), vprefix.get(m.group(1), '') + m.group(2)))
        for m in re.finditer(r'(\w+)\s*\.\s*Use\s*\(([^)\n]*)\)', code):
            g = self.find_guard(m.group(2), 'file')
            if g: vguard.setdefault(m.group(1), (m.start(), g))
        fp = self.gofuncprefix.get(f.p, {})
        for m in re.finditer(r'(?<![\w.])(\w+)\s*\.\s*(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS|Any|Get|Post|Put|Patch|Delete|Head|Options|HandleFunc|Handle|Methods)\s*\(\s*"([^"]*)"', code):
            obj, verb, path = m.group(1), m.group(2), m.group(3)
            if verb == 'Methods' or obj in ('http', 'client', 'c', 'ctx', 'req', 'resp', 'w', 'url', 'os', 'strings', 'viper', 'redis', 'cache', 'store', 'db') and verb not in ('HandleFunc', 'Handle'): continue
            call = balanced(code, code.find('(', m.end(2))); meth = verb.upper()
            if verb in ('HandleFunc', 'Handle'):
                mm = re.match(r'^(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\s+(.*)$', path); tail = code[m.start() + len(m.group(0)) + len(call) - 10:m.start() + len(call) + 200]
                mt = re.search(r'\.Methods\s*\(([^)]*)\)', code[m.start():m.start() + len(call) + 160])
                if mm: meth, path = mm.group(1), mm.group(2)
                elif mt: meth = (re.search(r'"(\w+)"|Method(\w+)', mt.group(1)) or [0, 'ANY', None])[1] or re.search(r'Method(\w+)', mt.group(1)).group(1)
                else: meth = 'ANY'
            if not path.startswith('/') and path not in ('', '*'): continue
            enc = next((n for l, n in reversed(f.funcs) if l <= line_of(code, m.start())), '')
            pre = vprefix.get(obj, '') if obj in vprefix else fp.get(enc.split('.')[-1], '')
            args = call[1:-1].split(',', 1)[1] if ',' in call else ''
            g = self.find_guard(args.rsplit(',', 1)[0]) if args.count(',') else None
            if not g and obj in vguard: g = dict(vguard[obj][1])
            if not g and enc.split('.')[-1] in self.gofuncguard.get(f.p, {}): g = dict(self.gofuncguard[f.p][enc.split('.')[-1]])
            self.add_route(f, m.start(), meth, re.sub(r'\{(\w+)[^}]*\}', r':\1', self.region_prefix(regions, m.start()) + pre + path), g, call)

    def go_func_prefixes(self):
        """pkg.Register(v1.Group("/users")): the routes inside Register belong under /users, behind whatever v1.Use(...) set before the call."""
        self.gofuncprefix = collections.defaultdict(dict); self.gofuncguard = collections.defaultdict(dict); decl = collections.defaultdict(list)
        for f in self.files:
            if f.lang == 'go':
                for l, n in f.funcs: decl[n.split('.')[-1]].append(f)
        for f in self.files:
            if f.lang != 'go' or '.Group(' not in f.code: continue
            vp = {}; uses = []
            for m in re.finditer(r'(\w+)\s*:?=\s*(\w+)\s*\.\s*Group\s*\(\s*"([^"]*)"', f.code): vp[m.group(1)] = vp.get(m.group(2), '') + m.group(3)
            for m in re.finditer(r'(\w+)\s*\.\s*Use\s*\(([^\n]*)\)', f.code):
                g = self.find_guard(m.group(2), 'file')
                if g: uses.append((m.start(), m.group(1), g))
            def guard_at(var, pos): return next((g for p_, v, g in reversed(uses) if v == var and p_ < pos), None)
            for m in re.finditer(r'(?:(\w+)\.)?(\w+)\s*\(\s*(\w+)\s*\.\s*Group\s*\(\s*"([^"]*)"\s*\)', f.code):
                for g in decl.get(m.group(2), []):
                    self.gofuncprefix[g.p][m.group(2)] = vp.get(m.group(3), '') + m.group(4)
                    if guard_at(m.group(3), m.start()): self.gofuncguard[g.p][m.group(2)] = guard_at(m.group(3), m.start())
            for m in re.finditer(r'(?:(\w+)\.)?(\w+)\s*\(\s*(\w+)\s*[,)]', f.code):
                if m.group(3) in vp:
                    for g in decl.get(m.group(2), []):
                        self.gofuncprefix[g.p].setdefault(m.group(2), vp[m.group(3)])
                        if guard_at(m.group(3), m.start()): self.gofuncguard[g.p].setdefault(m.group(2), guard_at(m.group(3), m.start()))

    # Rails routes, plus Sinatra-style verbs
    def routes_rb(self, f):
        code = f.code
        if not f.p.endswith('routes.rb') and '/routes/' not in f.p:
            if re.search(r'Sinatra|Grape::API|Roda|Hanami', code):
                for m in re.finditer(r'(?m)^[ \t]*(get|post|put|patch|delete)\s+["\'](/[^"\']*)["\']', code): self.add_route(f, m.start(), m.group(1), m.group(2), self.find_guard(code[max(0, m.start() - 300):m.start()], 'file'))
            return
        REST = [('index', 'GET', ''), ('create', 'POST', ''), ('new', 'GET', '/new'), ('show', 'GET', '/:id'), ('edit', 'GET', '/:id/edit'), ('update', 'PATCH', '/:id'), ('destroy', 'DELETE', '/:id')]
        stack = []; pos = 0
        for ln, line in enumerate(code.split('\n'), 1):
            s_ = line.strip(); pre = ''.join(x[0] for x in stack)
            if not s_: continue
            opens = bool(re.search(r'\bdo\b(\s*\|[^|]*\|)?\s*$', s_))
            m = re.match(r'^(namespace|scope|resources|resource|member|collection|concern|constraints|defaults|controller|shallow|authenticate|authenticated|unauthenticated|devise_scope|with_options)\b\s*(.*)$', s_)
            if m:
                word, rest = m.group(1), m.group(2); seg = ''
                names = re.findall(r':(\w+)', rest.split(' do')[0].split(', only')[0].split(', except')[0].split(', path')[0].split(', controller')[0].split(', module')[0].split(', as')[0])
                pm = re.search(r'path:\s*["\']([^"\']*)["\']', rest) or re.match(r'^["\']([^"\']*)["\']', rest)
                if word == 'namespace': seg = '/' + (pm.group(1).strip('/') if pm else (names[0] if names else ''))
                elif word == 'scope': seg = '/' + pm.group(1).strip('/') if pm and pm.group(1).strip('/') else ('/' + names[0] if names and not re.search(r'(module|as|controller):', rest.split(names[0])[0]) and rest.startswith(':') else '')
                elif word in ('resources', 'resource'):
                    only = re.search(r'only:\s*(\[[^\]]*\]|:\w+)', rest); exc = re.search(r'except:\s*(\[[^\]]*\]|:\w+)', rest)
                    for nm in (names[:1] if pm else names) or []:
                        base = pre + '/' + (pm.group(1).strip('/') if pm and re.search(r'path:', rest) else nm)
                        for act, meth, suf in REST:
                            if word == 'resource' and act == 'index': continue
                            if only and act not in re.findall(r':(\w+)', only.group(1)): continue
                            if exc and act in re.findall(r':(\w+)', exc.group(1)): continue
                            r = self.add_route(f, ln, meth, base + (suf.replace('/:id', '') if word == 'resource' else suf), None, s_, is_line=True); r['ctrl'] = nm; r['act'] = act
                    if names: seg = '/' + names[0] + ('' if word == 'resource' else f'/:{names[0].rstrip("s")}_id')
                elif word == 'member': seg = '/:id' if stack and not stack[-1][0].endswith('_id') else ''
                if word == 'member' and stack and stack[-1][0].endswith('_id'): stack_prefix_fix = True
                if opens: stack.append((seg, word))
                continue
            m = re.match(r'^(get|post|put|patch|delete|match|root)\b\s*(?:\(?\s*)?(?:["\']([^"\']*)["\']|:(\w+))?(.*)$', s_)
            if m:
                verb = m.group(1); p = m.group(2) if m.group(2) is not None else (m.group(3) or ''); rest = m.group(4)
                if verb == 'root': p = ''; verb = 'get'
                hm = re.search(r'=>\s*["\']([^"\']+)["\']|to:\s*["\']([^"\']+)["\']', rest); to = (hm.group(1) or hm.group(2)) if hm else ''
                if not hm and '=>' in s_ and m.group(2) is not None: hm2 = re.search(r'["\']([^"\']+)["\']\s*=>\s*["\']([^"\']+)["\']', s_); to = hm2.group(2) if hm2 else ''
                base = pre
                if stack and stack[-1][1] == 'member' and pre.endswith('_id'): base = re.sub(r'/:\w+_id$', '/:id', pre)
                r = self.add_route(f, ln, 'ANY' if verb == 'match' else verb, base + '/' + p.strip('/') if p else base or '/', None, s_, is_line=True)
                if '#' in to: r['ctrl'], r['act'] = to.split('#')[0], to.split('#')[1]
                elif stack: r['ctrl'] = next((re.findall(r'\w+', x[0])[0] for x in reversed(stack) if x[1] in ('resources', 'resource') and re.findall(r'\w+', x[0])), '')
                if opens: stack.append(('', 'block'))
                continue
            if opens: stack.append(('', 'block'))
            elif re.match(r'^end\b', s_) and stack: stack.pop()

    # Laravel and Symfony
    def routes_php(self, f):
        code = f.code
        if 'Route::' in code:
            regions = []; rguards = []
            for m in re.finditer(r'Route::((?:(?:middleware|prefix|name|domain|controller|namespace|as)\s*\((?:[^()]|\([^()]*\))*\)\s*->\s*)*)group\s*\(', code):
                call = balanced(code, m.end() - 1, '(', ')', 200000); chain = m.group(1) + call[:300]
                pm = re.search(r'prefix\s*\(\s*["\']([^"\']*)["\']|["\']prefix["\']\s*=>\s*["\']([^"\']*)["\']', chain); mm = re.search(r'middleware\s*\(\s*(\[[^\]]*\]|["\'][^"\']*["\'])|["\']middleware["\']\s*=>\s*(\[[^\]]*\]|["\'][^"\']*["\'])', chain)
                a = m.end(); b = m.end() + len(call)
                if pm: regions.append((a, b, '/' + (pm.group(1) or pm.group(2) or '').strip('/')))
                if mm: rguards.append((a, b, (mm.group(1) or mm.group(2))))
            for m in re.finditer(r'Route::(get|post|put|patch|delete|any|match|options|resource|apiResource|view|redirect)\s*\(', code):
                call = balanced(code, m.end() - 1); verb = m.group(1); e = code.find(';', m.end()); chain = code[m.start():e if e > 0 else m.end() + 300]
                pm = re.search(r'(?:\[[^\]]*\]\s*,\s*)?["\']([^"\']*)["\']', call)
                if not pm: continue
                path = self.region_prefix(regions, m.start()) + '/' + pm.group(1).strip('/'); path = re.sub(r'\{(\w+)\??\}', r':\1', path)
                mw = re.search(r'->middleware\s*\(\s*(\[[^\]]*\]|["\'][^"\']*["\'])', chain); mws = ' '.join([mw.group(1)] if mw else []) + ' ' + ' '.join(g for a, b, g in rguards if a <= m.start() < b)
                names = [x for x in re.findall(r'["\']([^"\']+)["\']', mws) if re.match(r'^(auth|can|role|permission|verified|admin|guest|scope|scopes|ability|abilities|password\.confirm|signed)', x)]
                g = {'v': ', '.join(names)[:90], 'how': 'route' if mw else 'file', 'expr': None, 'spec': 1 if any(':' in x for x in names) else 0} if names else None
                if verb in ('resource', 'apiResource'):
                    for meth, suf in (('GET', ''), ('POST', ''), ('GET', '/:id'), ('PUT', '/:id'), ('DELETE', '/:id')): self.add_route(f, m.start(), meth, path + suf, g, chain)
                else: self.add_route(f, m.start(), 'ANY' if verb in ('any', 'match', 'view', 'redirect') else verb, path, g, chain)
        cls = re.search(r'#\[Route\s*\(\s*["\']([^"\']*)["\'][^\]]*\]\s*(?:#\[[^\]]*\]\s*)*(?:final\s+|abstract\s+)?class\b', code); base = cls.group(1) if cls else ''
        for m in re.finditer(r'#\[Route\s*\(\s*["\']([^"\']*)["\']([^\]]*)\]', code):
            if cls and m.start() == cls.start(): continue
            ms = re.findall(r'["\'](GET|POST|PUT|PATCH|DELETE)["\']', m.group(2)) or ['ANY']; tail = code[m.end():m.end() + 300]
            gm = re.search(r'#\[IsGranted\s*\(\s*([^\]]*)\)\s*\]', tail)
            for meth in ms: self.add_route(f, m.start(), meth, re.sub(r'\{(\w+)[^}]*\}', r':\1', base.rstrip('/') + '/' + m.group(1).strip('/')), self.guard_from_call('IsGranted', gm.group(1)) if gm else None, tail)

    # axum, actix-web and rocket
    def routes_rs(self, f):
        code = f.code
        for m in re.finditer(r'#\[\s*(?:\w+::)?(get|post|put|patch|delete|head)\s*\(\s*"([^"]*)"', code): self.add_route(f, m.start(), m.group(1), re.sub(r'[{<](\w+)[^}>]*[}>]', r':\1', m.group(2)), None)
        for m in re.finditer(r'\.route\s*\(\s*"([^"]*)"\s*,', code):
            call = balanced(code, code.find('(', m.start()))
            ms = re.findall(r'\b(get|post|put|patch|delete|head|any)\s*\(', call) or ['any']
            for meth in dict.fromkeys(ms): self.add_route(f, m.start(), meth, re.sub(r'[{:<](\w+)[}>]?', r':\1', m.group(1)) if '{' in m.group(1) or '<' in m.group(1) else m.group(1), self.find_guard(call.split(',', 1)[1]) if 'auth' in call.lower() else None, call)
        for m in re.finditer(r'web::resource\s*\(\s*"([^"]*)"\s*\)', code):
            e = code.find(';', m.end()); chain = code[m.end():e if e > 0 else m.end() + 400]
            for meth in dict.fromkeys(re.findall(r'web::(get|post|put|patch|delete)\s*\(', chain)) or ['any']: self.add_route(f, m.start(), meth, re.sub(r'\{(\w+)[^}]*\}', r':\1', m.group(1)), None, chain)

    def routes_finish(self):
        by_target = collections.defaultdict(list)
        for m in self.mounts: by_target[m['file']].append(m)
        memo = {}
        join = lambda *parts: re.sub(r'/{2,}', '/', '/' + '/'.join(p.strip('/') for p in parts if p and p.strip('/'))) or '/'

        def full(file, var=None, seen=()):
            key = (file, var)
            if key in memo: return memo[key]
            ms = [m for m in by_target.get(file, []) if m['from'] not in seen and m['from'] != file]
            if var: ms = [m for m in ms if m.get('tvar') in (None, var)] or ms
            if not ms: memo[key] = ('', None); return memo[key]
            m = ms[0]; ff = self.by.get(m['from'])
            base, g = full(m['from'], m.get('var'), seen + (file,))
            vp = ff.extra.get('vprefix', {}).get(m.get('var') or '', '') if ff else ''
            memo[key] = (join(base, vp, m['path']), m.get('g') or g); return memo[key]

        rfiles = collections.OrderedDict()
        for r in self.routes: rfiles.setdefault(r['file'], []).append(r)
        for m in list(self.mounts):                       # router mounted through an index file that only re-exports it
            if m['file'] not in rfiles and m['file'] in self.by and self.BARREL.search(m['file']):
                inner = [self.files[b].p for (a, b) in self.edges if a == self.by[m['file']].i and self.files[b].p in rfiles]
                if 1 <= len(inner) <= 4: self.mounts.extend(dict(m, file=t) for t in inner)
        live = set(rfiles); grew = True
        while grew:                                       # keep a mount only if it leads to routes, directly or through another mount
            grew = False
            for m in self.mounts:
                if m['file'] in live and m['from'] not in live: live.add(m['from']); grew = True
        self.mounts = [m for m in self.mounts if m['file'] in live and m['file'] in self.by]
        by_target.clear()
        for m in self.mounts: by_target[m['file']].append(m)
        self.unmounted = []
        for p, rs in rfiles.items():
            f = self.by[p]
            if f.lang in ('js', 'py') and self.mounts and p not in by_target and not f.extra.get('creates_app'):
                vp = f.extra.get('vprefix', {})
                if f.lang == 'js' or any(r.get('var') in vp for r in rs): self.unmounted.append(p)
        owners = self.owner_rules(); out = []; seen = set()
        for r in self.routes:
            pre, mg = full(r['file'], r.get('var'))
            path = join(pre, r['local']); path = re.sub(r'<(?:\w+:)?(\w+)>', r':\1', path); path = re.sub(r'\{(\w+)(?::[^}]*)?\}', r':\1', path)
            key = (r['m'], path, r['file'], r['line'])
            if key in seen: continue
            seen.add(key); g = r['g'] or (dict(mg, how='file') if mg else None); call = r.get('call') or ''
            if not g and self.guard_body and call:        # the house check is called inside the handler, not passed as middleware
                for rx in self.guard_pats:
                    gm = rx.search(call)
                    if gm: g = self.guard_from_call(self.guard_name, gm.group(1), 'route', bare=True) if gm.groups() and (gm.group(1) or '').strip() else {'v': squeeze(gm.group(0), 60), 'how': 'route', 'expr': None, 'spec': 0}; break
            enf = 1 if (self.enf_rx.search(call) if self.enf_rx else (g and g.get('spec'))) else 0
            rm = self.res_rx.search(call) if self.res_rx else None
            if r.get('ctrl') and not g: g = self.rails_guard(r)
            out.append({'m': r['m'], 'path': path, 'file': r['file'], 'line': r['line'], 'cedar': g['v'] if g else None, 'how': g['how'] if g else None, 'expr': g.get('expr') if g else None,
                        'res': rm.group(1) if rm and rm.groups() else None, 'enf': enf if g else 0, 'owner': owners(path, r['file']), 'px': 1})
        self.route_list = out
        self.mount_list = [{'path': join(full(m['from'], m.get('var'))[0], (self.by[m['from']].extra.get('vprefix', {}).get(m.get('var') or '', '') if m['from'] in self.by else ''), m['path']), 'file': m['file'], 'from': m['from'], 'line': m['line']} for m in self.mounts if m['file'] in self.by]
        self.proxy_check()

    def rails_guard(self, r):
        cands = [p for p in self.by if p.endswith(f"/{r['ctrl']}_controller.rb")]
        for p in cands:
            m = re.search(r'before_action\s+:(\w*(?:auth|require|ensure|verify|login|signed|admin|authoriz)\w*[!?]?)', self.by[p].code)
            if m: return {'v': m.group(1), 'how': 'file', 'expr': None, 'spec': 0}
        return None

    def owner_rules(self):
        prof = self.profile.get('owners', {}) or {}; rules = prof.get('rules', []); co = []
        self.owner_cfg = {'name': prof.get('name', 'Owner'), 'source': prof.get('source', '')}
        if not rules:
            for cand in ('CODEOWNERS', '.github/CODEOWNERS', 'docs/CODEOWNERS', '.gitlab/CODEOWNERS'):
                if cand in self.allset:
                    try: lines = open(os.path.join(self.repo, cand), encoding='utf-8').read().split('\n')
                    except OSError: continue
                    for ln in lines:
                        ln = ln.split('#')[0].strip(); parts = ln.split()
                        if len(parts) >= 2 and not ln.startswith('['): co.append((parts[0], ' '.join(x.lstrip('@') for x in parts[1:3])))
                    if co: self.owner_cfg = {'name': 'Code owner', 'source': cand}
                    break
        def co_match(pat, path):
            if pat == '*': return True
            if pat.startswith('/'):
                p = pat[1:]; return path.startswith(p) if p.endswith('/') else (fnmatch.fnmatchcase(path, p) or path.startswith(p + '/') or fnmatch.fnmatchcase(path, p + '/*'))
            return fnmatch.fnmatchcase(path, '*' + pat.rstrip('/') + ('*' if pat.endswith('/') else '')) or ('/' + pat.strip('/') + '/') in ('/' + path) or fnmatch.fnmatchcase(os.path.basename(path), pat)
        use_slice = not rules and not co
        if use_slice: self.owner_cfg = {'name': 'Owning feature', 'source': '', 'derived': 1}
        def owner(path, file):
            for pat, who in rules:
                if (pat.startswith('/') and (fnmatch.fnmatchcase(path, pat) or path == pat.rstrip('/*') or path.startswith(pat.rstrip('*')))) or (not pat.startswith('/') and glob_match(file, [pat])): return who
            hit = None
            for pat, who in co:
                if co_match(pat, file): hit = who
            if hit: return hit
            if use_slice:
                s_ = self.slice[self.by[file].i]
                if s_ != 'not in a named slice': return s_
                stem = re.sub(r'[._-]?(controller|router|routes?|views?|api|handlers?|endpoints?|resource|urls)$', '', re.sub(r'\.\w+$', '', os.path.basename(file)), flags=re.I)
                if stem.lower() in ('', 'index', 'main', 'app', 'server', 'mod', '__init__'): stem = os.path.basename(os.path.dirname(file))
                return stem or None
            return None
        return owner

    def proxy_check(self):
        """A second check on every route: the dev proxy if the repo has one, else the OpenAPI spec, else whether any test names the path."""
        self.proxy_cfg = None; self.vite_keys = []; R = self.route_list
        if not R: return
        prof = self.profile.get('proxy')
        if prof is False: return
        norm = lambda p: '/' + '/'.join(':' if (s_.startswith((':', '{', '<', '$', '*')) or re.match(r'^(\d+|[0-9a-f]{8}-[0-9a-f-]{27,})$', s_)) else s_ for s_ in p.split('?')[0].strip('/').split('/'))
        keys = []; src_name = None
        for p in self.all_files:
            b = os.path.basename(p)
            if re.match(r'^(vite|vue)\.config\.\w+$', b) or re.match(r'^webpack[\w.-]*\.js$', b) or b == 'setupProxy.js':
                t = read_text(os.path.join(self.repo, p)) or ''
                for m in re.finditer(r'\bproxy\s*:\s*\{', t):
                    body = balanced(t, m.end() - 1, '{', '}', 20000); depth = 0
                    for km in re.finditer(r'[{}]|(["\'`])([^"\'`\n]+)\1\s*:', body):
                        if km.group(0) == '{': depth += 1
                        elif km.group(0) == '}': depth -= 1
                        elif depth == 1: keys.append(km.group(2))
                for m in re.finditer(r'createProxyMiddleware\s*\(\s*(["\'])(/[^"\']*)\1|\.use\s*\(\s*(["\'])(/[^"\']*)\3\s*,\s*createProxyMiddleware', t): keys.append(m.group(2) or m.group(4))
                if keys and not src_name: src_name = 'Vite' if b.startswith('vite') else 'webpack' if b.startswith('webpack') else 'the dev server'
        if keys:
            self.vite_keys = keys = list(dict.fromkeys(keys))
            def fwd(path):
                for k in keys:
                    if k.startswith('^'):
                        try:
                            if re.match(k, path): return 1
                        except re.error: pass
                    elif path == k or path.startswith(k.rstrip('/') + '/') or path.startswith(k) and k.endswith('/'): return 1
                return 0
            for r in R: r['px'] = fwd(r['path'])
            self.proxy_cfg = {'name': f'{src_name} dev proxy', 'short': src_name, 'colorBy': 'Dev proxy', 'yes': 'Forwarded', 'no': 'Not forwarded', 'noLong': 'Not forwarded, so the front end cannot reach it in local development',
                              'noLabel': f'Not forwarded by {src_name}', 'noSub': 'the front end cannot reach them locally', 'stepYes': 'Forwards it to the API', 'stepNo': 'Does not forward it, so the front end cannot reach it in local development'}
            return
        specs = [p for p in self.all_files if re.search(r'(^|/)(openapi|swagger)[\w.-]*\.(ya?ml|json)$', p, re.I) and 'node_modules' not in p]
        spec_paths = set()
        for p in specs[:6]:
            t = read_text(os.path.join(self.repo, p), 6_000_000) or ''
            if p.endswith('.json'):
                try: spec_paths.update(norm(k) for k in (json.loads(t).get('paths') or {}))
                except (ValueError, AttributeError): pass
            else:
                inside = False
                for ln in t.split('\n'):
                    if re.match(r'^paths\s*:', ln): inside = True; continue
                    if inside and re.match(r'^\S', ln) and not ln.startswith('#'): inside = False
                    m = re.match(r'^\s{1,4}["\']?(/[^\s"\':]*)["\']?\s*:\s*$', ln)
                    if inside and m: spec_paths.add(norm(m.group(1)))
        if len(spec_paths) >= 3:
            def documented(path):
                n = norm(path)
                return 1 if n in spec_paths or any(n.endswith(sp) and sp.count('/') >= 2 for sp in spec_paths) else 0
            for r in R: r['px'] = documented(r['path'])
            nm = os.path.basename(specs[0])
            self.proxy_cfg = {'name': 'OpenAPI spec', 'short': 'OpenAPI', 'colorBy': 'In the API spec', 'yes': 'Documented', 'no': 'Not documented', 'noLong': f'Not listed in {nm}', 'noLabel': 'Not in the OpenAPI spec',
                              'noSub': f'{nm} does not list them', 'stepYes': f'Lists this route ({nm})', 'stepNo': f'Does not list this route ({nm})'}
            return
        if not self.tests: return
        seen = set(); loose = set(); budget = 40_000_000
        for p in self.tests[:5000]:
            t = read_text(os.path.join(self.repo, p))
            if not t: continue
            budget -= len(t)
            if budget < 0: break
            for m in re.finditer(r'["\'`](\$?\{[^}"\'`]*\})?((?:https?://[^/"\'`\s]+)?/[\w\-./:{}$<>\[\]@~%]+)', t):
                s_ = re.sub(r'^https?://[^/]+', '', m.group(2)); s_ = re.sub(r'\$\{[^}]*\}?', ':x', s_)
                (loose if m.group(1) else seen).add(norm(s_))
        if not seen and not loose: return
        tails = collections.defaultdict(set)
        for s_ in seen | loose: tails[s_.rsplit('/', 1)[-1]].add(s_)
        def named(path):
            n = norm(path)
            if n in seen: return 1
            last = n.rsplit('/', 1)[-1]
            return 1 if any((n.endswith(s_) and (s_.count('/') >= 2 or s_ in loose)) or (s_.endswith(n) and n.count('/') >= 2) for s_ in tails.get(last, ())) else 0
        for r in R: r['px'] = named(r['path'])
        self.proxy_cfg = {'name': 'Test suite', 'short': 'Tests', 'colorBy': 'Named in a test', 'yes': 'Named in a test', 'no': 'No test names it', 'noLong': 'No test file contains this path', 'noLabel': 'No test names the path',
                          'noSub': 'no test file contains the path', 'stepYes': 'A test file names this path', 'stepNo': 'No test file contains this path'}

    # ---- events: who publishes, who subscribes
    EV_NOISE = set('''click change input submit keydown keyup keypress load unload resize scroll focus blur mouseover mouseout mousedown mouseup mousemove mouseenter mouseleave touchstart touchend touchmove wheel
        drag drop dragover dragstart dragend contextmenu dblclick select copy paste cut error close open message data end finish drain readable connect connection disconnect exit ready listening request response
        timeout success warning abort progress loadend loadstart online offline popstate hashchange storage visibilitychange beforeunload domcontentloaded pointerdown pointerup pointermove pointerover
        pointerleave pointercancel animationend transitionend sigint sigterm sighup uncaughtexception unhandledrejection upgrade socket lookup secureconnect pipe unpipe line pause resume start stop update
        create delete remove add save init destroy text json html utf8 utf-8 base64 hex binary get post put patch head options'''.split())
    EV_PUB = [
        re.compile(r'(?<![\w$])(?:[\w$]+\s*(?:\.|->|::)\s*)*(emit|emitAsync|emitEvent|publish|publishEvent|publish_event|dispatchEvent|dispatch_event|sendEvent|send_event|fireEvent|fire_event|trigger|triggerEvent|raiseEvent|raise_event|broadcast|notify|produce|addEvent|add_event|recordEvent|record_event|instrument|send_task)\s*\(\s*(?:[\w$.]+\s*,\s*)?(["\'`])([A-Za-z][\w.:\-]*)\2'),
        re.compile(r'(?<![\w$])(?:[\w$]+\s*(?:\.|->|::)\s*)*(publish\w*|emit\w*|dispatch\w*|sendEvent\w*|enqueue\w*|produce\w*|record\w*Event\w*|track\w*)\s*\(\s*(?:[\w$.]+\s*,\s*)?\{[^{}]{0,300}?\b(?:type|event|eventType|event_type|topic|eventName|event_name)\s*[:=]\s*(["\'`])([A-Za-z][\w.:\-]*)\2', re.S),
        re.compile(r'\b[\w$]*[Qq]ueue[\w$]*\s*\.\s*(add)\s*\(\s*(["\'`])([A-Za-z][\w.:\-]*)\2'),
        re.compile(r'\b[\w$]*Event[\w$]*\s*\.\s*(create\w*|schedule\w*|build\w*|record\w*|log\w*|add\w*)\s*\(\s*(?:[\w$.]+\s*,\s*)?\{[^{}]{0,300}?\bname\s*:\s*(["\'`])([A-Za-z][\w.:\-]*)\2', re.S),
    ]
    EV_SUB_LIST = re.compile(r'\b(?:static\s+)?(applicableEvents|subscribedEvents|handledEvents|eventNames|eventTypes|listensTo|subscribesTo|handles|topics)\b\s*(?::[^=\n]+)?=\s*\[([^\]]{1,2000})\]')
    EV_PUB_CONST = re.compile(r'(?<![\w$])(?:[\w$]+\s*(?:\.|->|::)\s*)*(emit|emitAsync|emitEvent|publish|publishEvent|publish_event|dispatchEvent|sendEvent|send_event|trigger|broadcast|produce|recordEvent)\s*\(\s*(?:[\w$.]+\s*,\s*)?(?:\{[^{}]{0,200}?\b(?:type|event|eventType|event_type|topic)\s*:\s*)?([A-Z][\w$]*(?:(?:\.|::)[\w$]+)+|[A-Z][A-Z0-9_]{3,})\b', re.S)
    EV_PUB_NEW = re.compile(r'\b(publishEvent|publish|Publish|PublishAsync|dispatch|Dispatch|raise|Raise|event|Emit|Notify|AddDomainEvent|RegisterDomainEvent|RaiseDomainEvent|AddEvent|registerEvent|apply|fire)\s*(?:<[\w.]+>)?\s*\(\s*(?:this\s*,\s*)?new\s+([A-Z]\w*)\s*[({]')
    EV_SUB = [
        re.compile(r'(?<![\w$])(?:[\w$]+\s*(?:\.|->|::)\s*)*(on|once|addListener|subscribe|subscribeTo|listen|listenTo|registerHandler|register_handler|registerConsumer|consume|on_event|onEvent|addHandler|add_handler)\s*\(\s*(["\'`])([A-Za-z][\w.:\-*]*)\2'),
        re.compile(r'@(OnEvent|EventPattern|MessagePattern|Processor|Process|SubscribeMessage|KafkaListener|RabbitListener|JmsListener|SqsListener|StreamListener|on_event|event_handler|listens_for|subscribe|consumer|handler)\s*\(\s*(?:\w+\s*=\s*)?[\[{]?\s*(["\'`])([A-Za-z][\w.:\-*]*)\2'),
        re.compile(r'\bnew\s+(Worker)\s*\(\s*(["\'`])([A-Za-z][\w.:\-]*)\2'),
    ]
    EV_SUB_CONST = re.compile(r'(?<![\w$])(?:[\w$]+\s*(?:\.|->|::)\s*)*(on|once|addListener|subscribe|subscribeTo|listen|registerHandler|registerConsumer|consume|onEvent|addHandler)\s*\(\s*([A-Z][\w$]*(?:(?:\.|::)[\w$]+)+|[A-Z][A-Z0-9_]{3,})\b')
    EV_SUB_TYPED = re.compile(r'\b(INotificationHandler|IConsumer|IHandleMessages|IEventHandler|IIntegrationEventHandler|IDomainEventHandler|ApplicationListener|IHandle|IAsyncNotificationHandler|EventSubscriber|IRequestHandler)\s*<\s*([A-Z]\w+)\s*[,>]')
    EV_SUB_SPRING = re.compile(r'@(?:Transactional)?EventListener\b[^\n]*\n(?:\s*@[^\n]*\n)*\s*(?:public\s+|protected\s+)?(?:fun\s+\w+\s*\(\s*\w+\s*:\s*([A-Z]\w+)|[\w<>\[\]]+\s+\w+\s*\(\s*(?:final\s+)?([A-Z]\w+)\s+\w+)')
    EV_CLASSY = re.compile(r'^[A-Z][a-z0-9]+(?:[A-Z][a-z0-9]*)+$')

    def events_scan(self):
        prof = self.profile.get('events', {}) or {}; ignore = set(prof.get('ignore', []))
        types = collections.OrderedDict(); pubs = collections.defaultdict(list); subs = collections.defaultdict(list); weak = {}
        ptag = 'publishes'

        def shaped(name, strong=False):
            if not name or name in ignore or len(name) < 3 or len(name) > 90 or name.lower() in self.EV_NOISE or not re.match(r'^[A-Za-z][\w.:\-]*$', name): return False
            if re.search(r'\.(js|ts|py|json|html|css|png|svg|go|rb|php|java|cs|md|ya?ml)$', name) or name.startswith(('http', 'www.', 'update:')) or name.endswith(('.', ':', '-')): return False
            if strong: return True
            return bool(re.search(r'[.:]', name)) or (bool(re.search(r'[_-]', name)) and len(name) >= 6) or bool(self.EV_CLASSY.match(name) and re.search(r'(Event|Message|Notification|Created|Updated|Deleted|Changed|Completed|Started|Failed|Requested|Command)$', name))

        def site(f, pos, name, expr, role, handler=''):
            if not expr and not shaped(name):
                weak.setdefault(name, {'pub': [], 'sub': []})['pub' if role == 'pub' else 'sub'].append((f, pos, handler)); return
            if expr and not shaped(name, True): return
            t = types.setdefault(name, {'type': name, 'expr': expr, 'refs': {}, 'reg': None})
            if expr and not t['expr']: t['expr'] = expr
            ln = line_of(f.code, pos); t['refs'].setdefault((f.p, ln), set()).add(ptag if role == 'pub' else 'subscribes')
            (pubs if role == 'pub' else subs)[name].append((f, ln, handler, pos - (f.code.rfind('\n', 0, pos) + 1)))

        def handler_of(code, end):
            m = re.compile(r'\s*,\s*(?:async\s+)?([\w$.]+)\s*[,)]').match(code, end)
            return m.group(1) if m and m.group(1) not in ('function', 'async') else ''

        extra_pub = [re.compile(p) for p in prof.get('publish', [])]; extra_sub = [re.compile(p) for p in prof.get('subscribe', [])]
        for f in self.files:
            code = f.code; ui = self.kind[f.i] == 'ui'
            if not re.search(r'emit|publish|dispatch|subscribe|\.on\(|[Ll]isten|[Ee]vent|[Qq]ueue|[Tt]opic|[Ss]ignal|consume|\.delay\(|perform_', code) and not extra_pub and not extra_sub: continue
            for rxs, role in ((extra_pub, 'pub'), (extra_sub, 'sub')):       # patterns from profile.json: the last group is the event name or a constant
                for rx in rxs:
                    for m in rx.finditer(code):
                        cap = (m.group(m.lastindex) if m.lastindex else m.group(0)).strip(); quoted = cap[:1] in '\'"`'
                        raw = cap.strip('\'"` '); val = None if quoted else self.const(raw)
                        if not quoted and not val: continue                                       # a variable or a constant the scanner could not resolve
                        name = val or raw
                        if re.match(r'^[A-Za-z][\w.:\-]*$', name): site(f, m.start(), name, raw if val else name, role, handler_of(code, m.end()) if role == 'sub' else '')
            if ui: continue
            for rx in self.EV_PUB:
                for m in rx.finditer(code): site(f, m.start(), m.group(3), None, 'pub')
            for m in self.EV_PUB_CONST.finditer(code):
                val = self.const(m.group(2))
                if val: site(f, m.start(), val, re.sub(r'\s+', '', m.group(2)), 'pub')
            for m in self.EV_PUB_NEW.finditer(code):
                if re.search(r'(Event|Message|Notification|Created|Updated|Deleted|Changed|Completed|Started|Failed|Requested)$', m.group(2)): site(f, m.start(), m.group(2), None, 'pub')
            for rx in self.EV_SUB:
                for m in rx.finditer(code): site(f, m.start(), m.group(3), None, 'sub', handler_of(code, m.end()))
            for m in self.EV_SUB_CONST.finditer(code):
                val = self.const(m.group(2))
                if val: site(f, m.start(), val, re.sub(r'\s+', '', m.group(2)), 'sub', handler_of(code, m.end()))
            for m in self.EV_SUB_TYPED.finditer(code):
                if not re.search(r'(Query|Request)$', m.group(2)): site(f, m.start(), m.group(2), None, 'sub')
            for m in self.EV_SUB_LIST.finditer(code):
                for sm in re.finditer(r'(["\'`])([A-Za-z][\w.:\-]*)\1', m.group(2)): site(f, m.start(2) + sm.start(), sm.group(2), None, 'sub')
            for m in self.EV_SUB_SPRING.finditer(code): site(f, m.start(), m.group(1) or m.group(2), None, 'sub')
            if f.lang == 'py':
                for m in re.finditer(r'(?m)^(\w+)\s*=\s*(?:[\w.]+\.)?Signal\s*\(', code): types.setdefault(m.group(1), {'type': m.group(1), 'expr': None, 'refs': {}, 'reg': (f.p, line_of(code, m.start()), '', '', 'signal')})
                for m in re.finditer(r'@receiver\s*\(\s*\[?\s*([\w.]+)', code): site(f, m.start(), m.group(1).split('.')[-1], m.group(1), 'sub')
                for m in re.finditer(r'\b(\w+)\.connect\s*\(\s*(\w+)', code):
                    if m.group(1) in types or re.match(r'^(pre|post)_(save|delete|init|migrate)|m2m_changed|request_(started|finished)$', m.group(1)): site(f, m.start(), m.group(1), m.group(1), 'sub', m.group(2))
                for m in re.finditer(r'\b(\w+)\.send(?:_robust)?\s*\(\s*(?:sender\b|self\b|\w+\s*=)', code): site(f, m.start(), m.group(1), m.group(1), 'pub')
                for m in re.finditer(r'(?m)^@(?:[\w.]+\.)?(?:shared_task|task|actor|job)\b[^\n]*\n(?:@[^\n]*\n)*\s*(?:async\s+)?def\s+(\w+)', code): site(f, m.start(), m.group(1), 'task', 'sub', m.group(1))
            if f.lang == 'php':
                for m in re.finditer(r'\bevent\s*\(\s*new\s+\\?([\w\\]+)', code): site(f, m.start(), m.group(1).split('\\')[-1], m.group(1), 'pub')
                for m in re.finditer(r'([A-Z]\w+)::class\s*=>\s*\[([^\]]*)\]', code):
                    if 'listen' in code[max(0, m.start() - 400):m.start()]:
                        for h in re.findall(r'([A-Z]\w+)::class', m.group(2)): site(f, m.start(), m.group(1), m.group(1), 'sub', h)
        # job-style publishers: name.delay(...), SomeJob.perform_later(...)
        known = set(types)
        for f in self.files:
            if not re.search(r'\.(delay|apply_async|perform_later|perform_async|perform_in|s|si)\s*\(', f.code): continue
            for m in re.finditer(r'\b([A-Za-z_]\w*)\.(delay|apply_async|perform_later|perform_async|perform_in)\s*\(', f.code):
                nm = m.group(1)
                if nm in known or re.search(r'(Job|Worker|Task|Mailer)$', nm): site(f, m.start(), nm, 'task', 'pub')
        # weakly shaped names count when something publishes them and something else subscribes
        for name, w in weak.items():
            if w['pub'] and w['sub'] and name.lower() not in self.EV_NOISE and name not in ignore:
                for role in ('pub', 'sub'):
                    for f, pos, h in w[role]: site(f, pos, name, name, role, h)
                if name in types and types[name]['expr'] == name: types[name]['expr'] = None
        # registries: an object keyed by event type, or an enum of event names
        regfile = prof.get('registry'); regfiles = set()
        for f in self.files:
            if not (f.p == regfile or re.search(r'event|topic|signal|registry|schema', f.p, re.I)): continue
            if self.kind[f.i] == 'ui' and f.p != regfile: continue
            for m in re.finditer(r'(?:(["\'])([a-z][\w-]*(?:[.:][\w-]+)+)\1|\[\s*([A-Z][\w.]+)\s*\])\s*:\s*\{', f.code):
                body = balanced(f.code, m.end() - 1, '{', '}', 1500)
                if not re.search(r'\b(label|description|desc|source|schema|title|payload|version)\s*:', body): continue
                name = m.group(2) or self.const(m.group(3))
                if not name or not shaped(name, True): continue
                g = lambda key: (re.search(r'\b%s\s*:\s*(["\'`])((?:\\.|(?!\1).)*)\1' % key, body, re.S) or [None, None, ''])[2]
                t = types.setdefault(name, {'type': name, 'expr': None, 'refs': {}, 'reg': None})
                if m.group(3): t['expr'] = m.group(3)
                t['reg'] = (f.p, line_of(f.code, m.start()), squeeze(g('label') or g('title'), 80), squeeze(g('description') or g('desc'), 240), g('source')); regfiles.add(f.p)
        strict = re.compile(r'^[a-z][a-z0-9]*(?:[._:\-][a-z0-9_]+)+$')
        for cname, (d, f) in self.cobj.items():
            if not re.search(r'(Events?|EventTypes?|EventNames?|Topics?|Signals?)$|^(EVENTS?|TOPICS?)$|_(EVENTS?|EVENT_TYPES?|TOPICS?)$', cname) or self.kind[f.i] == 'ui': continue
            vals = [(k, v) for k, v in d.items() if strict.match(v) and v not in ignore and v.lower() not in self.EV_NOISE]
            if len(vals) < 2 or len(vals) < len(d) * 0.8: continue
            for k, v in vals:
                t = types.setdefault(v, {'type': v, 'expr': None, 'refs': {}, 'reg': None})
                if not t['expr']: t['expr'] = f'{cname}.{k}'
                if not t['reg']:
                    km = re.search(r'\b%s\b\s*[:=]' % re.escape(k), f.code); t['reg'] = (f.p, line_of(f.code, km.start()) if km else 1, '', '', ''); regfiles.add(f.p)
        if not types:
            self.events = {'types': [], 'subscriptions': [], 'consumers': []}; self.events_cfg = {}; return
        # every file that names a type, tagged where the role is known
        lit = [t for t in types if not self.EV_CLASSY.match(t) and not re.match(r'^[a-z_]+$', t)]; cls = [t for t in types if t not in lit]
        rx_lit = re.compile(r'["\'`](%s)["\'`]' % '|'.join(sorted(map(re.escape, lit), key=len, reverse=True))) if lit else None
        rx_cls = re.compile(r'\b(%s)\b' % '|'.join(sorted(map(re.escape, cls), key=len, reverse=True))) if cls else None
        exprs = {t['expr']: n for n, t in types.items() if t['expr'] and re.search(r'[.:]', t['expr'])}
        rx_expr = re.compile(r'(?<![\w.])(%s)\b' % '|'.join(sorted(map(re.escape, exprs), key=len, reverse=True))) if exprs else None
        for f in self.files:
            if self.kind[f.i] == 'ui': continue
            for rx, key in ((rx_lit, None), (rx_cls, None), (rx_expr, exprs)):
                if not rx: continue
                seen = set()
                for m in rx.finditer(f.code):
                    name = key[m.group(1)] if key else m.group(1)
                    if (name, f.p) in seen: continue
                    seen.add((name, f.p)); t = types[name]
                    if not any(p == f.p for p, _ in t['refs']) and len(t['refs']) < 60: t['refs'][(f.p, line_of(f.code, m.start()))] = set()
        human = lambda s_: (lambda w: (w[:1].upper() + w[1:]) if w else s_)(re.sub(r'\s+', ' ', re.sub(r'([a-z0-9])([A-Z])', r'\1 \2', re.sub(r'[._:\-/]+', ' ', s_))).strip().lower())
        out = []
        for name, t in types.items():
            reg = t['reg']; ps = pubs.get(name, []); ss = subs.get(name, [])
            if not reg and not ps and not ss: continue
            if reg: t['refs'].setdefault((reg[0], reg[1]), set()).add('registry')
            first = reg or ((ps[0][0].p, ps[0][1]) if ps else (ss[0][0].p, ss[0][1]))
            src = (reg[4] if reg and len(reg) > 4 and reg[4] else None) or (self.kind[ps[0][0].i] if ps else 'unknown')
            e = {'type': name, 'expr': t['expr'] if t['expr'] not in ('task', name) else None, 'resolved': 1, 'label': (reg[2] if reg and reg[2] else human(name)), 'desc': reg[3] if reg else '', 'src': src,
                 'p': first[0], 'line': first[1], 'refs': [{'p': p, 'l': l, 'tags': sorted(tags)} for (p, l), tags in sorted(t['refs'].items())]}
            if not re.search(r'[.:/]', name):
                w = re.findall(r'[A-Z]?[a-z0-9]+|[A-Z]+(?![a-z])', name); e['fam'] = (w[0] if w else name).lower()
            out.append(e)
        # one subscription per function that registers listeners; one consumer per module that holds handlers
        groups = collections.OrderedDict(); mods = collections.OrderedDict(); names = {e['type'] for e in out}
        for name in types:
            if name not in names: continue
            for f, ln, h, col in subs.get(name, []):
                fn = next((n for l, n in reversed(f.funcs) if l <= ln), '') if col > 0 else ''
                g = groups.setdefault((f.p, fn), {'fn': fn or '(module level)', 'types': [], 'actions': [], 'p': f.p, 'l': ln, 'top': not fn})
                if name not in g['types']: g['types'].append(name)
                if h and h not in g['actions']: g['actions'].append(h)
                g['l'] = min(g['l'], ln)
                c = mods.setdefault(f.p, {'p': f.p, 'keys': [], 'actions': [], 'events': [], 'required': []})
                for a in ([h] if h else ([fn] if fn else [])):
                    if a not in c['actions']: c['actions'].append(a)
        for p, c in mods.items():
            f = self.by[p]; c['keys'] = [d['n'] for d in f.decls if d['k'] == 'c' and '.' not in d['n']][:4] or [re.sub(r'\.\w+$', '', os.path.basename(p))]
            c['events'] = [e['type'] for e in out if any(r['p'] == p for r in e['refs'])]; c['actions'] = c['actions'][:12]
        boot = re.compile(r'init|setup|register|bootstrap|start|configure|subscribe|listen|boot|main|create_?app|ready|wire|attach|bind|constructor|onModuleInit|onApplicationBootstrap', re.I)
        subs_out = []
        for (p, fn), g in groups.items():
            base = re.sub(r'\.\w+$', '', os.path.basename(p))
            subs_out.append({'fn': g['fn'], 'name': f'{human(fn)} ({base})' if fn else f'{human(base)}, module level', 'types': sorted(g['types']), 'enabled': 'true', 'actions': g['actions'][:8],
                             'onboarding': 1 if g['top'] or boot.search(fn) else 0, 'p': p, 'l': g['l']})
        self.events = {'types': out, 'subscriptions': subs_out, 'consumers': list(mods.values())}
        reg1 = regfile or ''
        self.events_cfg = {'publishTag': ptag, 'publishCall': 'publish call', 'registry': reg1,
                           'lede': 'Who emits each event type, the bus it travels on, and who listens. Read from ' + (f'`{os.path.basename(reg1)}`, ' if reg1 else '') + 'the publish and subscribe calls the scanner found in the code.',
                           'srcText': 'Grouped by the kind of code that publishes them' + (f', or by the source written in `{os.path.basename(reg1)}`.' if reg1 else '.')}

    # ---- exports and their notes
    IMPORT_LINE = re.compile(r'^\s*(import\b|from\b.*\bimport\b|export\b.*\bfrom\b|using\b|use\b|#\s*include|require|const\s+\{?[\w\s,{}:$]*\}?\s*=\s*require|package\b)')
    BARREL = re.compile(r'(^|/)(index\.\w+|__init__\.py|mod\.rs)$')

    def code_scan(self):
        by = collections.defaultdict(list)
        for (a, b), dyn in self.edges.items(): by[b].append(a)
        files = self.files; rn = len(self.root) + 1 if self.root else 0; short = lambda p: p[rn:] if rn and p.startswith(self.root + '/') else p
        rts = collections.defaultdict(list)
        for r in self.route_list: rts[r['file']].append(r)
        raw_calls = collections.defaultdict(list)
        for r in self.routes: raw_calls[r['file']].append(r)
        rails = {}
        for r in self.routes:
            if r.get('ctrl') and r.get('act'): rails.setdefault((r['ctrl'].split('/')[-1], r['act']), r)
        final_at = {(r['file'], r['line'], r['m']): r for r in self.route_list}
        subs_by_handler = collections.defaultdict(list)
        for s_ in self.events.get('subscriptions', []):
            for a in s_['actions'] + [s_['fn']]: subs_by_handler[(s_['p'], a.split('.')[-1])].append(s_['types'][0] if s_['types'] else '')
        wordrx = {}
        def where(g, ident):
            rx = wordrx.get(ident)
            if rx is None: rx = wordrx[ident] = re.compile(r'(?<![\w$])%s(?![\w$])' % re.escape(ident))
            for m in rx.finditer(g.code):
                ln = line_of(g.code, m.start()); text = g.lines[ln - 1] if ln - 1 < len(g.lines) else ''
                if self.IMPORT_LINE.match(text): continue
                k = bisect.bisect_right(g.funcs, (ln, '￿')) - 1
                if k >= 0 and ln - g.funcs[k][0] < 400: return g.funcs[k][1]
                return ''
            return None
        out = []; ndoc = nder = 0
        for f in files:
            imps = list(dict.fromkeys(by.get(f.i, [])))
            wider = list(imps)
            for g in imps:                                   # callers that reach it through a barrel file
                if self.BARREL.search(files[g].p): wider.extend(x for x in by.get(g, []) if x != f.i)
            wider = list(dict.fromkeys(wider)); seen = set(); decls = []
            for d in sorted(f.decls, key=lambda d: d['l']):
                if (d['n'], d['l']) in seen: continue
                seen.add((d['n'], d['l'])); decls.append(d)
            for d in decls[:160]:
                s_, cb, bc = parse_notes(d['doc']); cpairs = []
                if cb: ndoc += 1
                elif d['k'] in ('f', 'c'):
                    ident = re.split(r'\.|::', d['n'])[-1]; callers = []; cpairs = []
                    for gi in wider:
                        g = files[gi]
                        if ident == 'default' or ident in g.tokens:
                            fn = where(g, ident) if ident != 'default' else ''
                            if fn is None: continue
                            callers.append(short(g.p) + (f' {fn.split(".")[-1]}()' if fn else '')); cpairs.append([gi, fn.split('.')[-1] if fn else ''])
                            if len(callers) >= 40: break
                    if callers:
                        cb = ', '.join(callers[:3]) + (f' and {len(callers) - 3} more file{"s" if len(callers) - 3 != 1 else ""}' if len(callers) > 3 else '') + '.'
                    else:
                        hit = next((r for r in rts.get(f.p, []) if 0 <= d['l'] - r['line'] <= 14), None) if d['k'] == 'f' else None
                        if not hit and d['k'] == 'f':
                            raw = next((r for r in raw_calls.get(f.p, []) if re.search(r'(?<![\w$])%s(?![\w$])' % re.escape(ident), r.get('call') or '')), None)
                            hit = next((r for r in rts.get(f.p, []) if raw and r['line'] == raw['line']), None)
                        if not hit and f.lang == 'rb' and f.p.endswith('_controller.rb'):
                            raw = rails.get((os.path.basename(f.p)[:-len('_controller.rb')], ident))
                            hit = next((r for r in self.route_list if raw and r['file'] == raw['file'] and r['line'] == raw['line']), None)
                        if hit: cb = f"The router: {hit['m']} {hit['path']}."
                        elif subs_by_handler.get((f.p, ident)): cb = f"The event bus, on {subs_by_handler[(f.p, ident)][0]}."
                        elif self.kind[f.i] == 'entry' and ident in ('main', 'Main', 'start', 'bootstrap', 'run'): cb = 'The process entry point.'
                        if not cb and d['k'] == 'f' and re.match(r'^[\w$]+$', ident):      # used only inside its own file
                            own = [k + 1 for k, ln in enumerate((f.code or '').split('\n')) if k + 1 != d['l'] and re.search(r'(?<![\w$.])%s\s*\(' % re.escape(ident), ln) and not re.match(r'\s*(?:export\s+)?(?:async\s+)?(?:def|function)\s', ln)]
                            if own: cb = f"This file only, {'line' if len(own) == 1 else 'lines'} {', '.join(map(str, own[:3]))}{' and more' if len(own) > 3 else ''}."
                    if cb: nder += 1; cb = squeeze(cb, 280)
                row = {'n': d['n'], 'k': d['k'], 'p': f.p, 'l': d['l'], 's': s_, 'cb': cb, 'bc': bc}
                if cpairs: row['cl'] = cpairs[:8]; row['cn'] = len(cpairs)     # who calls it, as [file index, function]
                out.append(row)
        self.code = out; self.cb_doc = ndoc; self.cb_derived = nder

    # ---- put the snapshot together
    def assemble(self, meta, branch):
        files = self.files; prof = self.profile; n = len(files)
        for r in self.route_list:                        # a file that defines routes is a route file, whatever its folder is called
            i = self.by[r['file']].i
            if self.kind[i] in ('other', 'domain', 'util'): self.kind[i] = 'routes'
        edges = sorted([a, b, dyn] for (a, b), dyn in self.edges.items())
        dep = C.dependents(n, edges)
        nodes = [{'p': f.p, 'g': self.kind[f.i], 'a': self.area[f.i], 'loc': f.loc, 'ext': sorted(self.pk.get(f.i, ())), 'sl': self.slice[f.i], 'd': dep[f.i]} for f in files]
        extc = collections.Counter(x for nd in nodes for x in nd['ext'])
        ecos_used = collections.Counter(self.pkeco[x] for x in extc); langs = [l for l, _ in self.langs.most_common()]
        eco_key = {ECOS[l][0]: l for l in reversed(langs)}
        default_eco = ecos_used.most_common(1)[0][0] if ecos_used else (ECOS[langs[0]][0] if langs else 'npm')
        dl = eco_key.get(default_eco, langs[0] if langs else 'js')
        kinds_present = set(self.kind); order = (prof.get('kinds', {}) or {}).get('order') or self.KIND_ORDER
        kinds = [k for k in order if k in kinds_present] + sorted(k for k in kinds_present if k not in order and k != 'other')
        langtxt = ', '.join(LANG_NAME[l] for l in langs[:3])
        gname = (prof.get('guard', {}) or {}).get('name', 'permission check')
        doc_mode = self.cb_doc > self.cb_derived
        rl = collections.Counter(self.by[r['file']].lang for r in self.route_list)
        fw = {'js': 'Express-style routers, NestJS controllers and Next.js route files', 'py': 'Flask and FastAPI decorators and Django URL patterns', 'java': 'Spring and JAX-RS annotations', 'kt': 'Spring annotations',
              'cs': 'ASP.NET attributes and minimal APIs', 'go': 'Go HTTP routers', 'rb': 'Rails routes', 'php': 'Laravel and Symfony routes', 'rs': 'Rust web routers'}
        fwtxt = '; '.join(fw[l] for l, _ in rl.most_common(2)) or 'the route definitions it recognises'
        cfg = {
            'name': self.args.name or prof.get('name') or (meta['web'].rsplit('/', 1)[-1] if meta['web'] else os.path.basename(os.path.abspath(self.repo))),
            'branch': branch, 'root': self.root, 'host': host_cfg(meta['web']), 'kinds': kinds,
            'layerRules': prof.get('layerRules') or [{'to': 'routes', 'notFrom': ['routes', 'entry']}, {'from': 'data-access', 'to': ['routes', 'middleware', 'ui']}],
            'layerText': prof.get('layerText') or 'A file that is neither a route nor an entry point importing a route file, or a data-access file importing a route, middleware or UI file.',
            'layerShort': prof.get('layerShort') or 'into routes, middleware or UI',
            'layerNote': prof.get('layerNote') or 'A red outline marks imports that point back into `routes`, or from `data-access` into `routes`, `middleware` or `ui`.',
            'sliceText': 'Slices are inferred from names: a feature folder, plus the route, data-access and other files whose names start with the same word.',
            'modulesLede': f"The import graph of {'`' + self.root + '/`' if self.root else 'the scanned code'} ({langtxt}), tests excluded. Static and dynamic imports that resolve to a file in the snapshot count as edges.",
            'guard': {'name': gname, 'enforced': (prof.get('guard', {}) or {}).get('enforcedText') or 'the check names a specific permission, role, scope or policy',
                      'fileHow': (prof.get('guard', {}) or {}).get('fileHow') or 'Set once for the whole router, controller or file, not on the route itself.'},
            'proxy': self.proxy_cfg, 'owner': getattr(self, 'owner_cfg', {'name': 'Owner', 'source': ''}),
            'notes': {'cb': 'Called by', 'bc': 'Business case',
                      'cbHow': 'A function whose doc comment does not say who calls it.' if doc_mode else 'An exported function or class that no other file in the snapshot calls by name, and whose doc comment names no caller.',
                      'none': 'This export has no doc comment, and the scanner found no file that calls it. It is worth a look.'},
            'routes': {'client': 'A client sends', 'lede': f'Every HTTP route the scanner found. One square is one route: see who owns it, which {gname} guards it, and where none was found.',
                       'how': f'Routes are read from {fwtxt}, joined to the prefix of whatever mounts the file. "Via constant" means the route passes a constant, shown here as its value. "Router-wide" means the check is set once for the whole router, '
                              'controller or file. "Not found here" can mean the route checks access another way, so read the route before concluding it is open.'
                              + (f" Owners come from {self.owner_cfg['source']}." if getattr(self, 'owner_cfg', {}).get('source') else ' The owning feature is inferred from the feature slice, or the name, of the route file.' if getattr(self, 'owner_cfg', {}).get('derived') else '')},
            'events': self.events_cfg,
            'pkg': {'default': default_eco, 'ecos': {ECOS[l][0]: ECOS[l][1] for l in langs}, 'stdNames': sorted(self.pkstd & set(extc)), 'notPkg': [], 'labels': ECOS[dl][2] if len(ecos_used) <= 1 else {'third': 'Third-party', 'std': 'Standard library', 'thirdPhrase': 'third-party', 'stdPhrase': 'from a standard library'}},
        }
        C.deep_merge(cfg, prof.get('cfg', {}) or {})
        modules = {'nodes': nodes, 'edges': edges, 'ext': [[k, v] for k, v in extc.most_common()]}
        if len(ecos_used) > 1: modules['eco'] = {x: self.pkeco[x] for x in extc}
        snap = {'meta': meta, 'cfg': cfg, 'flows': [],
                'routes': {'list': self.route_list, 'mounts': self.mount_list, 'unmounted': sorted(set(self.unmounted)), 'viteKeys': self.vite_keys},
                'events': self.events, 'modules': modules, 'code': self.code}
        snap['scan'] = {'version': 1, 'repo': os.path.abspath(self.repo), 'when': datetime.datetime.now().isoformat(timespec='seconds'), 'tracked': self.tracked, 'languages': dict(self.langs), 'skipped': dict(self.skipped), 'tests': len(self.tests),
                        'unresolved_imports': dict(self.unresolved), 'cb_from_doc': self.cb_doc, 'cb_derived': self.cb_derived, 'notes': self.notes, 'kinds': dict(collections.Counter(self.kind)),
                        'slices': len(set(self.slice)), 'route_langs': dict(rl)}
        return snap


def main():
    ap = argparse.ArgumentParser(description='Scan a repository into the machine-made part of a Pathfinder snapshot.')
    ap.add_argument('--repo', required=True); ap.add_argument('--out'); ap.add_argument('--include', action='append'); ap.add_argument('--exclude', action='append')
    ap.add_argument('--max-files', type=int, default=6000); ap.add_argument('--auto-scope', action='store_true', help='over the limit, keep the largest top-level folders that fit instead of stopping')
    ap.add_argument('--name'); ap.add_argument('--keep-tests', action='store_true'); ap.add_argument('--profile')
    args = ap.parse_args()
    repo = os.path.abspath(args.repo)
    if not os.path.isdir(repo): sys.exit(f'Not a folder: {repo}')
    old = os.path.join(repo, '.reviewplane'); new = os.path.join(repo, '.pathfinder')      # a folder made under the skill's earlier name is still used
    out = os.path.abspath(args.out or (old if os.path.isdir(old) and not os.path.isdir(new) else new)); os.makedirs(out, exist_ok=True)
    ppath = args.profile or os.path.join(out, 'profile.json'); profile = {}
    if os.path.exists(ppath):
        try: profile = json.load(open(ppath, encoding='utf-8'))
        except ValueError as e: sys.exit(f'{ppath} is not valid JSON: {e}')
    t0 = time.time(); s = Scan(repo, profile, args)
    s.discover(); s.parse(); s.resolve(); s.classify(); s.constants(); s.go_func_prefixes(); s.routes_scan(); s.events_scan(); s.code_scan()
    meta, branch = git_meta(repo)
    if not meta['sha']:
        h = hashlib.sha1(''.join(f'{f.p}:{f.loc};' for f in s.files).encode()).hexdigest(); meta['sha'] = h; meta['short'] = h[:8]
        s.note('The folder is not a git work tree: the snapshot id is a hash of the file list, and file links are switched off unless profile.json sets cfg.host.')
    snap = s.assemble(meta, branch)
    json.dump(snap, open(os.path.join(out, 'scan.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print(f'Scanned {len(s.files)} files in {time.time() - t0:.1f}s -> {os.path.join(out, "scan.json")}')
    print(C.coverage_report(snap, brief=True))
    print(f'\nNext: python3 {os.path.join(os.path.dirname(os.path.abspath(__file__)), "build_page.py")} --dir {out}   (it prints what is still thin and writes the worklist)')


if __name__ == '__main__':
    main()
