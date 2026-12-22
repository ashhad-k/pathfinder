#!/usr/bin/env python3
"""Film a short GIF of every view of the Django-CRM demo page, for the README.

    pip install playwright && playwright install chromium      (ffmpeg must be on the PATH)
    python3 tools/make_gifs.py [docs/django-crm.html] [docs/img] [view ...]

The clicks below name files and routes of that demo, so point it at that page.
"""
import asyncio, os, shutil, subprocess, sys, tempfile
from playwright.async_api import async_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
args = sys.argv[1:]
PAGE = os.path.abspath(args[0]) if args and args[0].endswith('.html') else os.path.join(ROOT, 'docs', 'django-crm.html')
if args and args[0].endswith('.html'): args = args[1:]
OUT = os.path.abspath(args[0]) if args and os.path.isdir(args[0]) else os.path.join(ROOT, 'docs', 'img')
if args and os.path.isdir(args[0]): args = args[1:]
U = 'file://' + PAGE + '?debug'; F = tempfile.mkdtemp(prefix='pathfinder-gif-') + '/'
W, H = 1280, 800
VF = ('tpad=stop_mode=clone:stop_duration=1.5,scale=960:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=128:stats_mode=diff[p];'
      '[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle')
async def main(only):
    async with async_playwright() as p:
        b=await p.chromium.launch(args=['--use-gl=swiftshader','--enable-unsafe-swiftshader'])
        pg=await b.new_page(viewport={'width':W,'height':H})
        state={'d':None,'k':0}
        async def start(name):
            d=F+name; shutil.rmtree(d,ignore_errors=True); os.makedirs(d); state['d']=d; state['k']=0
        async def shot(n=1, dt=110):
            for _ in range(n):
                await pg.screenshot(path=f"{state['d']}/{state['k']:04d}.jpg", type='jpeg', quality=88); state['k']+=1
                await pg.wait_for_timeout(dt)
        async def go(h, wait=900):
            await pg.goto(U+h); await pg.wait_for_timeout(wait)
        js=pg.evaluate
        async def close(): await js("document.querySelector('#dclose') && document.querySelector('#dclose').click()")
        S={}
        async def s_start():
            await go('#start/welcome',1500); await shot(8)
            for _ in range(4):
                await pg.keyboard.press('ArrowRight'); await shot(11)
            await js("document.querySelectorAll('#tsegs .tseg')[6].click()"); await shot(10)
            await js("document.querySelectorAll('#tsegs .tseg')[11].click()"); await shot(10)
        async def s_control():
            await go('#control',1600); await shot(10)
            await js("document.querySelector('#v-control [data-qview=layers]').click()"); await shot(8)
            await js("document.querySelector('#v-control .fmtile').click()"); await shot(12)
            await pg.mouse.wheel(0,300); await shot(6)
            await js("(document.querySelectorAll('#v-control .fmchip')[2] || document.querySelector('#v-control .fmchip')).click()"); await shot(16)
        async def s_city():
            await go('#city',4000); await shot(4)
            box=await (await pg.query_selector('#city3d')).bounding_box(); cx=box['x']+box['width']/2; cy=box['y']+box['height']/2
            await pg.mouse.move(cx,cy); await pg.mouse.down()
            for k in range(26):
                await pg.mouse.move(cx+k*12, cy+ (k%2)); await shot(1,60)
            await pg.mouse.up(); await shot(3)
            await js("__rp.citySelect(__rp.nodeIdx.get('backend/leads/services.py'))"); await shot(22)
        async def s_flows():
            await go('#flow-request_path-1',1500); await shot(12)
            for n in (2,3,4,5):
                await js(f"location.hash='flow-request_path-{n}'"); await shot(13)
        async def s_reqs():
            await go('#reqs',1300); await shot(10)
            await js("location.hash='reqs/roles'"); await shot(10)
            for _ in range(4):
                await pg.mouse.wheel(0,260); await shot(5)
            el=await pg.query_selector('#v-reqs [data-fx]')
            if el: await el.click(); await shot(18)
        async def s_services():
            await go('#services',1800); await shot(10)
            await pg.hover('#svmap .svn.r'); await shot(10)
            await js("document.querySelector('#svmap .svn.r').click()"); await shot(16)
        async def s_routes():
            await go('#routes',2200); await shot(12)
            await pg.mouse.wheel(0,300); await shot(8)
            await js("__rp.openRoute(40)"); await shot(18)
        async def s_events():
            await go('#events',1500); await shot(26)
            await pg.mouse.wheel(0,420); await shot(12)
        async def s_modules():
            await go('#modules',2000); await shot(22)
            await pg.mouse.wheel(0,420); await shot(12)
        async def s_packages():
            await go('#packages',2000); await shot(20)
            await pg.mouse.wheel(0,380); await shot(12)
        for name,fn in [('start',s_start),('control',s_control),('city',s_city),('flows',s_flows),('requirements',s_reqs),('routes',s_routes),('events',s_events),('services',s_services),('modules',s_modules),('packages',s_packages)]:
            if only and name not in only: continue
            await start(name); await pg.mouse.move(5,5); await close()
            try: await fn()
            except Exception as e: print(name,'ERR',e)
            gif = os.path.join(OUT, name + '.gif')
            subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-framerate', '8', '-i', state['d'] + '/%04d.jpg', '-vf', VF, '-loop', '0', gif], check=True)
            print(f"{name}: {state['k']} frames, {os.path.getsize(gif) / 1048576:.1f} MB")
        await b.close()
asyncio.run(main(args))
shutil.rmtree(F, ignore_errors=True)
