#!/usr/bin/env python3
"""check_page.py - open the built page in a headless browser and try every part of it.

    python3 check_page.py <pathfinder.html> [--shots <folder>] [--chrome /path/to/chrome]

Needs Playwright for Python (pip install playwright) and a Chromium or Chrome. It visits every menu item, opens a
file, a route and a table drawer, runs one walk-through step, selects a function name, and selects a building in the
city. It prints one line per check and exits 1 on a script error in the page or a failed check. A blocked web-font
request is not an error. This checks that the page works with this data; whether the data reads sensibly is still
yours to judge, so look at the screenshots with --shots.
"""
import argparse, asyncio, os, shutil, sys


async def run(a):
    try: from playwright.async_api import async_playwright
    except ImportError: sys.exit('Playwright is not installed: pip install playwright (and a Chrome or Chromium).')
    url = 'file://' + os.path.abspath(a.page) + '?debug'; bad = []; errs = []
    def ok(name, cond, detail=''):
        print(('  ok    ' if cond else '  FAIL  ') + name + (f': {detail}' if detail else ''))
        if not cond: bad.append(name)
    async with async_playwright() as p:
        exe = a.chrome or next((x for x in (shutil.which('google-chrome'), shutil.which('chromium'), shutil.which('chromium-browser')) if x), None)
        b = await p.chromium.launch(**({'executable_path': exe} if exe else {}), args=['--no-sandbox', '--use-gl=swiftshader', '--enable-unsafe-swiftshader'])
        pg = await b.new_page(viewport={'width': 1440, 'height': 900}); pg.on('pageerror', lambda e: errs.append(str(e)[:300]))
        n = 0
        async def shot(name):
            nonlocal n
            if a.shots:
                os.makedirs(a.shots, exist_ok=True); n += 1
                await pg.screenshot(path=os.path.join(a.shots, f'{n:02d}-{name}.jpg'), type='jpeg', quality=60)
        js = pg.evaluate
        await pg.goto(url); await pg.wait_for_timeout(1500)
        ok('page loads and exposes its data', await js('!!(window.__rp && __rp.D)'))
        counts = await js('({files: __rp.D.modules.nodes.length, routes: __rp.D.routes.list.length, flows: (__rp.D.flows || []).length, src: Object.keys(__rp.SRC || {}).length, tables: Object.keys((__rp.D.facts || {}).tables || {}).length})')
        print('  data  ', counts)
        before = len(errs); await pg.goto(url + '#start'); await pg.wait_for_timeout(1200)
        tabs = await js("document.querySelectorAll('#tsegs .tseg').length")
        ok('dashboard: a tour of slides', len(errs) == before and tabs >= 3 and await js("document.querySelectorAll('#tslide .stfact').length") >= 3, f'{tabs} slides'); await shot('start')
        drawn = 0
        for i in range(tabs):
            await js(f"document.querySelectorAll('#tsegs .tseg')[{i}].click()"); await pg.wait_for_timeout(380)
            drawn += 1 if await js("document.querySelectorAll('#tslide .dgn, #tslide .stkrow, #tslide .tpanel > *').length") >= 1 else 0
            if i < 14: await shot(f'slide-{i + 1}')
        ok('every slide has content', len(errs) == before and drawn == tabs, f'{drawn} of {tabs}')
        await js("document.querySelectorAll('#tsegs .tseg')[0].click()"); await pg.wait_for_timeout(300)
        await pg.keyboard.press('ArrowRight'); await pg.wait_for_timeout(350)
        second = await js("document.querySelector('#tcount').textContent"); await js("document.querySelector('#tprev').click()"); await pg.wait_for_timeout(350)
        ok('arrow keys and buttons move through the tour', second.startswith('02') and (await js("document.querySelector('#tcount').textContent")).startswith('01'), second)
        await js("document.querySelectorAll('#tsegs .tseg')[0].click()"); await pg.goto(url + '#modules'); await pg.wait_for_timeout(500); await pg.goto(url + '#start'); await pg.wait_for_timeout(600)
        ok('dashboard: the counter is right after coming back', (await js("document.querySelector('#tcount').textContent")).startswith('01'))
        secs = await js("[document.querySelectorAll('#navsub a').length, document.querySelectorAll('.tsec').length]")
        await js("[...document.querySelectorAll('#navsub a')].pop().click()"); await pg.wait_for_timeout(500)
        ok('dashboard: its sections are nested in the menu', secs[0] == secs[1] and secs[0] >= 2 and await js("(() => { const a = document.querySelector('#navsub a[aria-current=page]'); return !!a && a === [...document.querySelectorAll('#navsub a')].pop() && document.querySelector('#sttitle').textContent === a.dataset.sec; })()"), f'{secs[0]} sections')
        await js("document.querySelectorAll('#tsegs .tseg')[0].click()"); await pg.wait_for_timeout(300)
        ok('headline numbers and slides carry icons', await js("document.querySelectorAll('.stfact .sico').length") >= 3 and await js("document.querySelectorAll('#tslide .kick .sico').length") >= 1)
        wide = await js("Math.max(0, ...[...document.querySelectorAll('#stbody .sico')].map((e) => e.getBoundingClientRect().width))")
        ok('icons keep their size', wide <= 30, f'widest {wide}px')
        await js("document.querySelectorAll('#tsegs .tseg')[1].click()"); await pg.wait_for_timeout(350)
        go = await pg.query_selector('#dgstage [data-dgo]')
        if go:
            await go.dispatch_event('click'); await pg.wait_for_timeout(700); ok('a diagram box opens its target', not (await js('location.hash')).startswith('#start') or await js("document.querySelector('#drawer').classList.contains('on')"), await js('location.hash'))
            await js("document.querySelector('#dclose') && document.querySelector('#dclose').click()")
        cl = await js("(() => { const c = __rp.D.code.find((x) => x.cl && x.cl.length > 1 && __rp.SRC[x.p]); if (!c) return 0; __rp.openFn(c.p, c.l); return 1; })()")
        if cl:
            await pg.wait_for_timeout(900); ok('function sidebar draws who calls it', await js("document.querySelectorAll('#dbody .cgraph .cgn').length") >= 2 and await js("document.querySelectorAll('#dbody .codex .cxl').length") > 0); await shot('function-callers')
            await js("document.querySelector('#dclose').click()")
        themes = await js("[...document.querySelectorAll('#thememenu [data-theme]')].map((b) => b.dataset.theme)")
        applied = []
        sizes = {}  # every theme uses the one type scale (--fs-* tokens)
        for t in themes:
            await js(f"document.querySelector('#thememenu [data-theme={t}]').click()"); await pg.wait_for_timeout(350)
            if await js("document.documentElement.dataset.theme") == t and await js("getComputedStyle(document.body).backgroundColor") : applied.append(await js("getComputedStyle(document.documentElement).getPropertyValue('--bg').trim()"))
            sizes[t] = await js("['body', '.nav a', '.navh', 'main .view.on :is(h2,h3)', 'main .view.on :is(p,li)', 'button.btn'].map((s) => { const e = document.querySelector(s); return e ? getComputedStyle(e).fontSize : '' }).join(' ')")
            await shot(f'theme-{t}')
        ok('themes: the picker lists them and each one applies', len(themes) >= 4 and len(set(applied)) == len(themes) and len(errs) == before, ', '.join(themes))
        ok('themes: text sizes are the same in every theme', len(set(sizes.values())) == 1, ' | '.join(sorted(set(sizes.values()))))
        await js("document.querySelector('#thememenu [data-theme=mint]') && document.querySelector('#thememenu [data-theme=mint]').click()"); await pg.wait_for_timeout(300)
        if await js("((__rp.D.services || {}).list || []).length"):
            await pg.goto(url + '#services'); await pg.wait_for_timeout(900)
            ok('services: the map draws services and the code that calls them', await js("document.querySelectorAll('#svmap .svn.r').length") >= 1 and len(errs) == before, f"{await js('document.querySelectorAll(\"#svmap .svn.r\").length')} services"); await shot('services')
            await js("document.querySelector('#svmap .svn.r').click()"); await pg.wait_for_timeout(500)
            ok('services: a service opens its files and operations', await js("document.querySelector('#drawer').classList.contains('on')") and await js("document.querySelector('#dbody').innerText.length") > 60); await shot('service-detail')
            await js("document.querySelector('#dclose').click()")
        await pg.goto(url + '#map'); await pg.wait_for_timeout(900)
        ok('the retired code map address lands on At a glance', await js("document.querySelector('#v-control').classList.contains('on') || getComputedStyle(document.querySelector('#v-control')).display !== 'none'"), await js('location.hash'))
        for v in ['control', 'city', 'learn', 'routes', 'events', 'modules', 'packages']:      # requirements are checked separately below
            before = len(errs); await pg.goto(url + '#' + v); await pg.wait_for_timeout(2500 if v == 'city' else 900)
            text = await js("document.querySelector('main') ? document.querySelector('main').innerText.length : document.body.innerText.length")
            ok(f'view {v}', len(errs) == before and text > 80, f'{text} characters'); await shot(v)
        top = await js("(() => { const N = __rp.D.modules.nodes, c = {}; (__rp.D.code || []).forEach((x) => { if (x.k === 'f') c[x.p] = (c[x.p] || 0) + 1; }); const p = Object.keys(c).sort((a, b) => c[b] - c[a])[0] || N[0].p; return p; })()")
        await js(f'__rp.openFile({top!r})'); await pg.wait_for_timeout(500)
        ok('file drawer', top.split('/')[-1] in await js("document.querySelector('#dtitle').textContent"), top); await shot('file-drawer')
        fx = await pg.query_selector('#dbody [data-xp], #dbody [data-fx]')
        if fx:
            t0 = await js("document.querySelector('#dtitle').textContent")
            await fx.dispatch_event('mouseover'); await pg.wait_for_timeout(900)
            ok('nothing opens on hover', await js("document.querySelector('#dtitle').textContent") == t0)
            await fx.evaluate('(e) => e.click()'); await pg.wait_for_timeout(1500)
            ok('selecting a function opens its sidebar', await js("!!document.querySelector('#dbody')") and len(errs) == 0, await js("document.querySelector('#dtitle').textContent"))
            if counts['src']: ok('its code is shown', await js("document.querySelectorAll('#dbody .codex .cxl').length") > 0)
            await shot('function-sidebar')
        if counts['routes']:
            await js('__rp.openRoute(0)'); await pg.wait_for_timeout(500); ok('route drawer', await js("document.querySelector('#dbody').innerText.length") > 40); await shot('route-drawer')
        if counts['tables']:
            t = await js('Object.keys(__rp.D.facts.tables)[0]'); await js(f'__rp.openTable({t!r})'); await pg.wait_for_timeout(300)
            ok('table drawer', t in await js("document.querySelector('#dtitle').textContent"), t)
        await js("document.querySelector('#dclose') && document.querySelector('#dclose').click()")
        if counts['flows']:
            fid = await js('__rp.D.flows[0].id'); await pg.goto(url + f'#flow-{fid}-1'); await pg.wait_for_timeout(1500)
            ok('walk-through step', await js("!!document.querySelector('#step') && document.querySelector('#step').innerText.length > 40")); await shot('flow-step')
            btn = await pg.query_selector('[data-trace]')
            if btn:
                await btn.click(); await pg.wait_for_timeout(a.trace * 1000)
                ok('trace moves on by itself', '-1' not in (await js('location.hash'))[-2:] or await js('__rp.D.flows[0].steps.length') == 1, await js('location.hash')); await shot('flow-trace')
        await pg.goto(url + '#control'); await pg.wait_for_timeout(1200)
        await pg.goto('about:blank'); await pg.goto(url + '#control'); await pg.wait_for_timeout(1800)      # a fresh load, so the default view is what shows
        ok('at a glance opens as a mind map grouped by feature', await js("!!document.querySelector('#qvstage.qv-mind canvas')") and await js("document.querySelector('[data-group=feature]').getAttribute('aria-pressed')") == 'true')
        bar = "(() => { const c = document.querySelector('#v-control .zctl'), s = c.parentElement.firstElementChild; return [s.offsetWidth - c.offsetLeft - c.offsetWidth, c.offsetTop]; })()"
        ok('diagram controls rest top right inside the diagram', await js(bar) in ([10, 10], [28, 10]), str(await js(bar)))
        grip = await pg.query_selector('#v-control .zgrip')
        await grip.scroll_into_view_if_needed(); g = await grip.bounding_box(); x, y = g['x'] + g['width'] / 2, g['y'] + g['height'] / 2; home = await js(bar)
        await pg.mouse.move(x, y); await pg.mouse.down(); await pg.mouse.move(x - 150, y + 90, steps=4); await pg.mouse.up(); await pg.wait_for_timeout(200)
        moved = await js(bar); await pg.reload(); await pg.wait_for_timeout(1800)
        ok('the controls can be dragged and stay put after a reload', moved == [home[0] + 150, home[1] + 90] and await js(bar) == moved, f'{home} to {moved}')
        await pg.dblclick('#v-control .zgrip'); await pg.wait_for_timeout(200); ok('a double click puts the controls back', await js(bar) == home)
        fb = await pg.query_selector('#v-control [data-fs]')
        if fb:
            await fb.evaluate('(e) => e.click()'); await pg.wait_for_timeout(700)
            ok('a diagram opens in full screen and closes again', await js("!!(document.fullscreenElement || document.querySelector('.fswrap.fsx'))")); await shot('full-screen')
            await js("document.querySelector('.fswrap.fsx [data-fs], :fullscreen [data-fs]').click()"); await pg.wait_for_timeout(500)
            ok('full screen closes', not await js("!!(document.fullscreenElement || document.querySelector('.fswrap.fsx'))"))
        await js("document.querySelector('#v-control [data-qview=layers]').click()"); await pg.wait_for_timeout(700)
        ok('at a glance: the layers view draws tiles or chips', await js("document.querySelectorAll('#v-control .fmtile, #v-control .fmchip').length") > 0, f"{await js('document.querySelectorAll(\"#v-control .fmtile, #v-control .fmchip\").length')} items"); await shot('at-a-glance')
        if await js("!!__rp.mindFile") and counts['src']:
            await js(f'__rp.mindFile({top!r})'); await pg.wait_for_timeout(1500)
            pt = await js('__rp.mindFirstBubble()')
            if pt:
                await pg.mouse.click(pt[0], pt[1]); await pg.wait_for_timeout(1600)
                ok('clicking a function bubble opens it with code', await js("document.querySelector('#drawer').classList.contains('on') && document.querySelectorAll('#dbody .codex .cxl').length > 0"), await js("document.querySelector('#dtitle').textContent")); await shot('mindmap-function')
                await js("document.querySelector('#dclose') && document.querySelector('#dclose').click()")
        nreq = await js('(__rp.D.reqs || []).length')
        before = len(errs); await pg.goto(url + '#reqs'); await pg.wait_for_timeout(900)
        ok('view requirements', len(errs) == before and await js("document.querySelector('#reqbody').innerText.length") > 60, f'{nreq} requirements'); await shot('requirements')
        if nreq:
            rid = await js('__rp.D.reqs[0].id'); await pg.goto(url + f'#reqs/{rid}'); await pg.wait_for_timeout(1800)
            ok('requirement detail lists its rules', await js("document.querySelectorAll('#reqbody .rqrule').length") == await js('__rp.D.reqs[0].rules.length')); await shot('requirement-detail')
            if await js("Object.keys(__rp.D.docs || {}).length"):
                await pg.goto(url + '#reqs'); await pg.wait_for_timeout(1200)
                dc = await pg.query_selector('#reqbody [data-doc]')
                if dc:
                    await dc.evaluate('(e) => e.click()'); await pg.wait_for_timeout(700)
                    ok('a source document opens in the reader', await js("document.querySelector('#dbody').innerText.length") > 200 and len(errs) == before); await shot('source-document')
                    await js("document.querySelector('#dclose') && document.querySelector('#dclose').click()")
                await pg.goto(url + f'#reqs/{rid}'); await pg.wait_for_timeout(1500)
            ev = await pg.query_selector('#reqbody .rqev .fx')
            if ev:
                await ev.evaluate('(e) => e.click()'); await pg.wait_for_timeout(1500)
                ok('selecting a rule\'s code shows the rule', 'the business rule' in (await js("document.querySelector('#dbody').innerText")).lower())
                await js("document.querySelector('#dclose') && document.querySelector('#dclose').click()")
        await pg.goto(url + '#city'); await pg.wait_for_timeout(3000)
        ok('city: coloured by kind of code to begin with', await js("document.querySelector('#cyc').value") == 'kind')
        await js("document.querySelector('#cysum') && document.querySelector('#cysum').click()"); await pg.wait_for_timeout(700)
        ok('city summary: tiles, kinds of code and what stands out', await js("document.querySelectorAll('#dbody .cytiles > div').length") >= 3 and await js("document.querySelectorAll('#dbody .cykbar i').length") >= 1 and await js("document.querySelectorAll('#dbody .cyso li').length") >= 1); await shot('city-summary')
        await js("document.querySelector('#dclose').click()"); await pg.wait_for_timeout(300)
        await js(f'__rp.citySelect(__rp.nodeIdx.get({top!r}))'); await pg.wait_for_timeout(2000)
        card = await js("document.querySelector('#drawer').classList.contains('on') ? document.querySelector('#dtitle').textContent + ' ' + document.querySelector('#dbody').innerText : ''")
        ok('city: a building opens in the page sidebar', top.split('/')[-1] in card and 'Functions and classes' in card, f'{len(card)} characters'); await shot('city-building')
        ok('city: nothing is drawn inside the frame', await js("getComputedStyle(document.querySelector('#cycard')).display") == 'none')
        fn = await pg.query_selector('#dbody .cymirror [data-fx]')
        if fn:
            h0 = await js('location.hash'); await fn.click(); await pg.wait_for_timeout(1500)
            ok('city: a function opens with its code and stays in the city', (await js('location.hash')) == h0 and (not counts['src'] or await js("document.querySelectorAll('#dbody .codex .cxl').length") > 0) and await js("!!document.querySelector('#dbody [data-cyback]')"), await js("document.querySelector('#dtitle').textContent")); await shot('city-function')
            await js("document.querySelector('#dbody [data-cyback]').click()"); await pg.wait_for_timeout(500)
            ok('city: back returns to the building', await js("!!document.querySelector('#dbody .cymirror')"))
        for mode in ('test', 'data'):
            if await js(f"!!document.querySelector('#cyc option[value={mode}]')"):
                before = len(errs); await pg.select_option('#cyc', mode); await pg.wait_for_timeout(1500); ok(f'city colour: {mode}', len(errs) == before); await shot('city-' + mode)
        await b.close()
    ok('no script errors in the page', not errs, '; '.join(errs[:5]))
    print(f'{len(bad)} failed' if bad else 'All checks passed'); sys.exit(1 if bad else 0)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(); ap.add_argument('page'); ap.add_argument('--shots'); ap.add_argument('--chrome'); ap.add_argument('--trace', type=int, default=14, help='seconds to let Trace to the end run')
    asyncio.run(run(ap.parse_args()))
