# 관람등급 배지·보호자 안내(만 15세 미만)와 관리자 재방문 지표 시험 (12-01)
import json, os, time, urllib.request
from playwright.sync_api import sync_playwright
API = 'http://localhost:8000'; WEB = 'http://localhost:8080'
OUT = os.environ.get('OUT', '/tmp/oraltest/') + 'rate/'; os.makedirs(OUT, exist_ok=True)
res = []; errs = []
def ok(n, c, x=''): res.append(bool(c)); print(('PASS ' if c else 'FAIL ') + n + (' — ' + str(x)[:200] if x != '' else ''))
def api(op, tok=None, **kw):
    h = {'content-type': 'application/json'}
    if tok: h['x-session'] = tok
    r = urllib.request.Request(API, data=json.dumps({'op': op, **kw}).encode(), headers=h, method='POST')
    try: return json.loads(urllib.request.urlopen(r).read())
    except urllib.error.HTTPError as e: return json.loads(e.read())
PW = 'testpass1234'
def mk(uid, grade='중1', birth='2010-01', keep=False):
    r = api('auth.login', id=uid, pw=PW)
    if 'result' in r:
        if keep: return r['result']['session']
        api('auth.withdraw', r['result']['session']['token'], pw=PW)
    r = api('auth.signup', id=uid, pw=PW, email=uid + '@ex.com', agreeTerms=True, agreePrivacy=True, birth=birth, grade=grade, nick=uid, gender='여')
    return r['result']['session'] if 'result' in r else api('auth.login', id=uid, pw=PW)['result']['session']
own = mk('kotang77', '아빠', '1980-01', keep=True)
young, older = mk('rtyoung1', '중1', '2012-06'), mk('rtolder1', '중1', '2010-01')
ROW = "n=>{const w=[...document.querySelectorAll('.wk')].find(x=>x.textContent.includes(n));if(!w)return null;const b=w.querySelector('.rtb'),p=w.querySelector('.wk-rt');return [b?b.textContent:'',b?b.className:'',p?p.textContent:'']}"
with sync_playwright() as p:
    b = p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox'])
    def page(sess, vp={'width': 390, 'height': 844}):
        ctx = b.new_context(viewport=vp, locale='ko-KR', service_workers='block', device_scale_factor=2); pg = ctx.new_page()
        pg.route('**/cdnjs.cloudflare.com/**', lambda rt: rt.fulfill(body='', content_type='application/javascript'))
        pg.on('pageerror', lambda e: errs.append(str(e)[:200]))
        pg.goto(WEB + '/'); pg.evaluate("s=>localStorage.setItem('002.session',JSON.stringify(s))", sess); pg.goto(WEB + '/'); pg.wait_for_selector('.who', timeout=20000); time.sleep(1)
        return ctx, pg
    def month(pg, i): pg.evaluate("i=>document.querySelector('[data-act=month][data-i=\"'+i+'\"]').click()", i); time.sleep(1)
    # 만 14세: 15세 영화에 보호자 안내
    ctx, pg = page(young); month(pg, 4)
    r = pg.evaluate(ROW, '미드나잇'); ok('15세 미만: 15세 영화 배지', r and r[0] == '15세' and 'r15' in r[1], r)
    ok('15세 미만: 부모님과 함께 관람 안내', r and '15세 이상 관람가' in r[2] and '부모님과 함께' in r[2], r)
    r = pg.evaluate(ROW, '빅 아이즈'); ok('15세 미만: 12세 영화는 배지만', r and r[0] == '12세' and r[2] == '', r)
    ok('책 줄에는 등급 없음', pg.evaluate("[...document.querySelectorAll('.wk')].filter(x=>/^책/.test(x.querySelector('small').textContent)).every(x=>!x.querySelector('.rtb')&&!x.querySelector('.wk-rt'))"))
    ok('휴대폰: 영화 줄이 화면 폭 안', pg.evaluate("[...document.querySelectorAll('.wk,.wk *')].every(e=>e.getBoundingClientRect().right<=innerWidth+1)"))
    pg.screenshot(path=OUT + 'young.png')
    pg.evaluate("[...document.querySelectorAll('.wk')].find(x=>x.textContent.includes('미드나잇')).querySelector('[data-act=info]').click()"); time.sleep(.8)
    ok('작품 정보 창에 관람등급', '15세 이상 관람가' in pg.evaluate("document.querySelector('#layer2').innerText"))
    pg.evaluate("document.querySelector('#layer2 [data-act=close2]').click()"); time.sleep(.4); pg.evaluate("document.querySelector('[data-act=close1]').click()"); time.sleep(.5)
    month(pg, 6)
    r = pg.evaluate(ROW, '러브레터'); ok('등급을 확인하지 못한 영화: 등급 확인 + 부모님과 확인 안내', r and r[0] == '등급 확인' and '부모님과 확인' in r[2], r)
    ctx.close()
    m = (api('db.get', young['token'], path='members/rtyoung1').get('result') or {}); m = m.get('data', m)
    ok('방문한 날짜 기록', isinstance(m.get('visits'), list) and len(m['visits']) == 1 and m['visits'][0][:4] == time.strftime('%Y'), m.get('visits'))
    ok('다른 회원에게는 방문 날짜가 안 보임', 'visits' not in json.dumps(api('db.get', older['token'], path='members/rtyoung1')))
    # 만 16세: 안내 없음
    ctx, pg = page(older); month(pg, 4)
    r = pg.evaluate(ROW, '미드나잇'); ok('15세 이상: 배지만 있고 안내 없음', r and r[0] == '15세' and r[2] == '', r)
    ctx.close()
    # 관리자 재방문 지표
    api('db.update', own['token'], path='members/rtolder1', data={'at': int(time.time() * 1000) - 10 * 864e5})
    for mode, vp in [('mobile', {'width': 390, 'height': 844}), ('desktop', {'width': 1280, 'height': 860})]:
        ctx, pg = page(own, vp)
        pg.get_by_role('button', name='관리', exact=True).first.click(); time.sleep(1.8)
        t = pg.evaluate("(document.querySelector('#ad-ret')||{}).innerText||''")
        ok(f'{mode}: 재방문·활동 지표 카드 5개', pg.evaluate("document.querySelectorAll('#ad-ret .ad-mt').length") == 5 and '첫 글 제출' in t and '4주 뒤 재방문' in t and '목표 60%' in t and '목표 40%' in t, t[:160])
        ok(f'{mode}: 가입 10일 된 회원이 1주 뒤 재방문에 잡힘', '1주 뒤 재방문' in t and '가입한 지 7일 넘은' in t and '100%' in t, t[:300])
        ok(f'{mode}: 28일 넘은 회원이 없으면 —', '가입한 지 28일 넘은 회원이 아직 없어요' in t)
        n1 = pg.evaluate("document.querySelector('#ad-ret').innerText")
        pg.evaluate("document.querySelector('#ad-ret [data-act=admret][data-v=\"1\"]').click()"); time.sleep(.5)
        ok(f'{mode}: 전체로 바꾸기', pg.evaluate("document.querySelector('#ad-ret [data-act=admret][data-v=\"1\"]').getAttribute('aria-pressed')") == 'true')
        ok(f'{mode}: 가로 넘침 없음', pg.evaluate("document.documentElement.scrollWidth<=innerWidth+1"))
        pg.locator('#ad-ret').screenshot(path=OUT + f'{mode}_ret.png'); ctx.close()
    b.close()
ok('페이지 오류 없음', not errs, errs)
print(f'{sum(res)}/{len(res)}'); raise SystemExit(0 if all(res) else 1)
