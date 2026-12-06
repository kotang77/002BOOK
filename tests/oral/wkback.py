# 읽기 시작·다 봤어요를 잘못 눌렀을 때 되돌리기(2026-12-06): 끝 → 읽는 중 → 시작 전으로 한 단계씩
import json, time, urllib.request
from playwright.sync_api import sync_playwright
API = 'http://localhost:8000'; WEB = 'http://localhost:8080'; PW = 'testpass1234'; res = []; errs = []
def ok(n, c, x=''): res.append(bool(c)); print(('PASS ' if c else 'FAIL ') + n + (' — ' + str(x)[:240] if x != '' and not c else ''))
def api(op, tok=None, **kw):
    h = {'content-type': 'application/json'}
    if tok: h['x-session'] = tok
    r = urllib.request.Request(API, data=json.dumps({'op': op, **kw}).encode(), headers=h, method='POST')
    try: return json.loads(urllib.request.urlopen(r).read())
    except urllib.error.HTTPError as e: return json.loads(e.read())
U = 'wkback01'; r = api('auth.login', id=U, pw=PW)
if 'result' in r: api('auth.withdraw', r['result']['session']['token'], pw=PW)
s = api('auth.signup', id=U, pw=PW, email=U + '@ex.com', agreeTerms=True, agreePrivacy=True, birth='1980-01', grade='엄마', nick='되돌이', gender='여')['result']['session']
def prog(): 
    r = api('db.get', s['token'], path='progress/' + U).get('result') or {}
    return r.get('data', r) or {}
with sync_playwright() as p:
    b = p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox'])
    pg = b.new_page(viewport={'width': 390, 'height': 844}); pg.on('pageerror', lambda e: errs.append(str(e)[:200]))
    pg.route(lambda u: not u.startswith('http://localhost'), lambda r: r.abort())
    pg.goto(WEB + '/', wait_until='domcontentloaded'); pg.evaluate("s=>localStorage.setItem('002.session',JSON.stringify(s))", s)
    pg.goto(WEB + '/', wait_until='domcontentloaded'); pg.wait_for_selector('[data-act=month]', timeout=30000); pg.wait_for_timeout(2600)
    J = pg.evaluate
    J("document.querySelector('[data-act=month][data-i=\"0\"]').click()"); pg.wait_for_selector('.wk', timeout=10000); time.sleep(.5)
    ok('시작 전에는 되돌리기 없음', J("document.querySelectorAll('.wk-u').length") == 0)
    J("document.querySelector('.wk [data-act=start][data-k=book]').click()"); pg.wait_for_timeout(2600)
    ok('읽기 시작 뒤 되돌리기 보임', J("!!document.querySelector('.wk-u[data-k=book]')") and bool((prog().get('started') or {}).get('b0:book')))
    J("document.querySelector('.wk-u[data-k=book]').click()"); pg.wait_for_timeout(2600)
    ok('되돌리기 → 시작 전', not (prog().get('started') or {}).get('b0:book') and J("!!document.querySelector('.wk [data-act=start][data-k=book]')"))
    J("document.querySelector('.wk [data-act=start][data-k=book]').click()"); pg.wait_for_timeout(2600)
    J("document.querySelector('.wk [data-act=done][data-k=book]').click()"); pg.wait_for_timeout(2600)
    P = prog(); ok('다 읽었어요 저장', bool((P.get('done') or {}).get('b0:book')))
    J("document.querySelector('.wk-u[data-k=book]').click()"); pg.wait_for_timeout(2600)
    P = prog(); ok('되돌리기 → 읽는 중(시작은 유지)', not (P.get('done') or {}).get('b0:book') and bool((P.get('started') or {}).get('b0:book')))
    ok('별점 창도 닫힘', J("!document.querySelector('#survey, .sv-sheet, [data-act=svsave]')"))
    J("document.querySelector('.wk [data-act=done][data-k=m1]').click()"); pg.wait_for_timeout(2600)
    ok('영화 다 봤어요 저장', bool((prog().get('done') or {}).get('b0:m1')))
    J("document.querySelector('.wk-u[data-k=m1]').click()"); pg.wait_for_timeout(2600)
    P = prog(); ok('영화 되돌리기 → 아직 안 봄', not (P.get('done') or {}).get('b0:m1') and not (P.get('started') or {}).get('b0:m1'))
    ok('되돌리기 버튼 누를 수 있는 크기', J("(()=>{const r=document.querySelector('.wk-u').getBoundingClientRect();return r.height>=20&&r.width>=40})()"))
    b.close()
ok('화면 오류 없음', not errs, errs)
print(f'{sum(res)}/{len(res)}')
raise SystemExit(0 if all(res) else 1)
