import re
# 글쓰기 '계획' 칩 다시 보기 시험(쓰는 단계에서 칩을 눌러 내 계획을 펼치고 접는다). 가짜 서버 위에서 화면의 AI 호출만 가짜 응답으로 바꿔 흐름 전체를 돌린다
import json, os, sys, time, urllib.request
from playwright.sync_api import sync_playwright
API = 'http://localhost:8000'; WEB = 'http://localhost:8080'
res, errs = [], []
def ok(n, c, x=''): res.append(bool(c)); print(('PASS ' if c else 'FAIL ') + n + (' — ' + str(x)[:300] if x != '' else ''))
def api(op, tok=None, **kw):
    h = {'content-type': 'application/json'}
    if tok: h['x-session'] = tok
    r = urllib.request.Request(API, data=json.dumps({'op': op, **kw}).encode(), headers=h, method='POST')
    try: return json.loads(urllib.request.urlopen(r).read())
    except urllib.error.HTTPError as e: return json.loads(e.read())
U = 'tallcv01'
r = api('auth.login', id=U, pw='testpass1234')
if 'result' in r: api('auth.withdraw', r['result']['session']['token'], pw='testpass1234')
s = api('auth.signup', id=U, pw='testpass1234', email=U + '@ex.com', agreeTerms=True, agreePrivacy=True, birth='2010-01', grade='중1', nick=U, gender='여')['result']['session']
sv = {k: {'fun': 4, 'diff': 3, 'again': 4} for k in ['b0:book', 'b0:m1', 'b0:m2', 'b1:book', 'b1:m1', 'b1:m2']}
# 세로로 긴 표지(비율 0.66)를 홈 책장 첫 책에 넣어 위 글자가 잘리지 않는지 본다
IMG = """(()=>{const c=document.createElement('canvas');c.width=330;c.height=500;const g=c.getContext('2d');g.fillStyle='#244';g.fillRect(0,0,330,500);g.fillStyle='#fff';g.fillRect(0,0,330,26);g.fillStyle='#c00';g.font='bold 20px sans-serif';g.fillText('TOP LINE TOP LINE',20,20);g.fillStyle='#fff';g.fillRect(0,474,330,26);g.fillStyle='#c00';g.fillText('BOTTOM LINE',20,494);return c.toDataURL()})()"""
with sync_playwright() as p:
    b = p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox'])
    ctx = b.new_context(viewport={'width': 390, 'height': 844}, locale='ko-KR', service_workers='block'); pg = ctx.new_page()
    pg.route('**/cdnjs.cloudflare.com/**', lambda rt: rt.fulfill(body='', content_type='application/javascript'))
    pg.on('pageerror', lambda e: errs.append(str(e)[:200]))
    pg.goto(WEB + '/'); pg.evaluate("s=>localStorage.setItem('002.session',JSON.stringify(s))", s); pg.goto(WEB + '/'); pg.wait_for_selector('.who', timeout=20000); time.sleep(2)
    J = lambda x: pg.evaluate(x)
    n = J("document.querySelectorAll('.cvmain .cvimg').length")
    J("(()=>{const u=" + IMG + ";document.querySelectorAll('.cvmain .cvimg:not(.mv)').forEach((f,i)=>{if(i>1)return;let im=f.querySelector('img');if(!im){im=document.createElement('img');f.prepend(im)}im.src=u})})()")
    time.sleep(1.5)
    st = J("[...document.querySelectorAll('.cvmain .cvimg:not(.mv)')].slice(0,2).map(f=>[f.className,getComputedStyle(f.querySelector('img')).objectFit])")
    ok('홈 책장 표지 있음', n > 0, n)
    ok('긴 표지는 tall·fill', all('tall' in c and o == 'fill' for c, o in st), st)
    el = pg.query_selector('.cvmain .cvimg:not(.mv)'); el.scroll_into_view_if_needed(); time.sleep(.5)
    pg.screenshot(path='/tmp/tallcv.png', clip=dict(el.bounding_box(), x=el.bounding_box()['x']-10, y=el.bounding_box()['y']-10, width=el.bounding_box()['width']+20, height=el.bounding_box()['height']+20))
    ok('화면 오류 없음', not errs, errs)
    b.close()
print(f"{sum(res)}/{len(res)}")
