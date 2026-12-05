# 오늘의 한 문장 시험 (12-03): 독서 탭 카드 → 따라 쓰기 시트 → 저장·연속 기록 → 기록하기·글쓰기·부모 화면 연결
import json, os, time, urllib.request
from playwright.sync_api import sync_playwright
API = 'http://localhost:8000'; WEB = 'http://localhost:8080'
OUT = os.environ.get('OUT', '/tmp/oraltest/') + 'daily/'; os.makedirs(OUT, exist_ok=True)
res = []; errs = []
def ok(n, c, x=''): res.append(bool(c)); print(('PASS ' if c else 'FAIL ') + n + (' — ' + str(x)[:200] if x != '' else ''))
def api(op, tok=None, **kw):
    h = {'content-type': 'application/json'}
    if tok: h['x-session'] = tok
    r = urllib.request.Request(API, data=json.dumps({'op': op, **kw}).encode(), headers=h, method='POST')
    try: return json.loads(urllib.request.urlopen(r).read())
    except urllib.error.HTTPError as e: return json.loads(e.read())
PW = 'testpass1234'
def mk(uid, grade='중1', birth='2010-01'):
    r = api('auth.login', id=uid, pw=PW)
    if 'result' in r: api('auth.withdraw', r['result']['session']['token'], pw=PW)
    r = api('auth.signup', id=uid, pw=PW, email=uid + '@ex.com', agreeTerms=True, agreePrivacy=True, birth=birth, grade=grade, nick=uid, gender='여')
    return r['result']['session'] if 'result' in r else api('auth.login', id=uid, pw=PW)['result']['session']
kid, par = mk('dlkid1'), mk('dlpar1', '엄마', '1980-01')
K, P = kid['token'], par['token']
api('db.set', P, path='family/dlpar1__dlkid1', data={'parent': 'dlpar1', 'child': 'dlkid1', 'parentNick': 'dlpar1', 'childNick': 'dlkid1', 'status': 'pending', 'at': 1})
api('db.update', K, path='family/dlpar1__dlkid1', data={'status': 'accepted', 'acceptedAt': 2})
S1 = '변화는 치즈를 계속 옮겨 놓는다.'
with sync_playwright() as p:
    b = p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox'])
    def page(sess, vp={'width': 390, 'height': 844}):
        ctx = b.new_context(viewport=vp, locale='ko-KR', service_workers='block'); pg = ctx.new_page()
        pg.route('**/cdnjs.cloudflare.com/**', lambda rt: rt.fulfill(body='', content_type='application/javascript'))
        pg.on('pageerror', lambda e: errs.append(str(e)[:200]))
        pg.goto(WEB + '/'); pg.evaluate("s=>localStorage.setItem('002.session',JSON.stringify(s))", sess); pg.goto(WEB + '/'); pg.wait_for_selector('.who', timeout=20000); time.sleep(1.5)
        return ctx, pg
    ctx, pg = page(kid); J = pg.evaluate
    ok('지금 할 일 카드 안에 오늘의 한 문장 줄', J("!!document.querySelector('.todo .todo-d') && document.querySelector('.todo-d').textContent.includes('따라 쓰기') && !document.querySelector('.dly')"))
    ok('합친 카드가 화면 폭 안', J("document.querySelector('.todo').getBoundingClientRect().right<=innerWidth && document.documentElement.scrollWidth<=innerWidth+1"))
    pg.screenshot(path=OUT + 'card.png')
    J("document.querySelector('.todo-d').click()"); time.sleep(.6)
    ok('따라 쓰기 시트(문장·이유·쪽·저장)', J("['#dl-s','#dl-w','#dl-p','.dl-save','#dl-ph'].every(q=>document.querySelector('#rpt '+q))"))
    pg.screenshot(path=OUT + 'sheet.png')
    J("document.querySelector('.dl-save').click()"); time.sleep(.4)
    ok('빈 문장은 저장 안 됨', J("!!document.querySelector('#rpt #dl-s')"))
    ok('한마디·페이지 칸은 누르기 전에는 숨김', J("getComputedStyle(document.querySelector('#dl-w')).display==='none' && getComputedStyle(document.querySelector('.dl-pg')).display==='none' && !document.querySelector('#rpt').textContent.includes('(선택)')"))
    J("document.querySelector('[data-act=dlymore][data-v=w]').click()"); J("document.querySelector('[data-act=dlymore][data-v=p]').click()"); time.sleep(.3)
    pg.fill('#dl-s', S1); pg.fill('#dl-w', '변화는 당연한 일이라서'); pg.fill('#dl-p', '42')
    J("document.querySelector('.dl-save').click()"); time.sleep(1.5)
    ok('저장 뒤 시트 닫힘, 카드에 오늘 문장', J("!document.querySelector('#rpt') && document.querySelector('.todo-d span.q').textContent.includes('치즈')"))
    ok('1일째 표시', J("document.querySelector('.todo-d em').textContent.includes('1일째')"), J("document.querySelector('.todo-d').innerText"))
    pg.screenshot(path=OUT + 'done.png')
    time.sleep(1.5)
    d = (api('db.get', K, path='progress/dlkid1').get('result') or {}); d = d.get('data', d); dl = d.get('daily') or {}
    L = next(iter(dl.values()), [])
    ok('서버에 저장(문장·이유·쪽·날짜)', len(L) == 1 and L[0].get('s') == S1 and L[0].get('p') == 42 and len(L[0].get('d', '')) == 10, dl)
    # 같은 날 다시 쓰면 고쳐 쓰기(1개 유지)
    J("document.querySelector('.todo-d').click()"); time.sleep(.5)
    ok('다시 열면 오늘 문장이 채워져 있고 목록 1개', J("document.querySelector('#dl-s').value.includes('치즈') && document.querySelectorAll('#rpt .dl-it').length===1"))
    pg.fill('#dl-s', S1 + ' 다시'); J("document.querySelector('.dl-save').click()"); time.sleep(1.2)
    time.sleep(1.5)
    def prog():
        d = (api('db.get', K, path='progress/dlkid1').get('result') or {}); return d.get('data', d)
    d = prog(); mk_ = next(iter(d['daily'])); L = d['daily'][mk_]
    ok('같은 날은 하루 1개로 유지(고쳐 쓰기)', len(L) == 1 and L[0]['s'].endswith('다시'), L)
    ctx.close()
    # 연속 기록: 하루 건너뛰면 끊기고, 이어지면 3일째
    day = lambda n: time.strftime('%Y-%m-%d', time.gmtime(time.time() + 9 * 3600 - n * 86400))
    ent = lambda n: {'d': day(n), 's': '지난 문장 ' + str(n), 'w': '', 'p': 0, 'at': int((time.time() - n * 86400) * 1000)}
    api('db.update', K, path='progress/dlkid1', data={'daily': {mk_: [ent(2), L[0]]}})
    ctx, pg = page(kid); J = pg.evaluate
    ok('하루 건너뛰면 1일째로 끊김', J("document.querySelector('.todo-d em').textContent.includes('1일째')"), J("document.querySelector('.todo-d').innerText"))
    ctx.close()
    api('db.update', K, path='progress/dlkid1', data={'daily': {mk_: [ent(2), ent(1), L[0]]}})
    ctx, pg = page(kid); J = pg.evaluate
    ok('사흘 이어지면 3일째', J("document.querySelector('.todo-d em').textContent.includes('3일째')"), J("document.querySelector('.todo-d').innerText"))
    # 기록하기: 모은 문장에서 고르기
    J("document.querySelector('[data-act=month][data-i=\"0\"]').click()"); time.sleep(1)
    J("(document.querySelector('[data-act=stab][data-v=note]')||document.querySelector('[data-tab=note]')).click()"); time.sleep(.8)
    ok('기록하기에 모은 문장 고르기 버튼', J("document.querySelectorAll('.dlpk button').length===3"), J("document.querySelectorAll('.dlpk button').length"))
    J("[...document.querySelectorAll('.dlpk button')].pop().click()"); time.sleep(.6)
    ok('고르면 문장 칸에 들어감', J("document.querySelector('#n-sentence').value.includes('치즈')"), J("document.querySelector('#n-sentence').value"))
    ctx.close()
    # 부모 화면
    ctx, pg = page(par); J = pg.evaluate
    J("document.querySelector('nav.nav [data-v=friends]').click()"); time.sleep(1.5)
    pg.click('[data-act=frtab][data-v=fam]'); time.sleep(.8)
    J("document.querySelector('[data-act=famkid][data-id=dlkid1]').click()"); time.sleep(2.5)
    t = J("(document.querySelector('.sheet')||document.body).innerText")
    ok('부모 화면에 자녀의 오늘의 한 문장', '오늘의 한 문장' in t and '치즈' in t, t[:200])
    ok('부모(성인) 화면에도 카드가 폭 안', J("document.documentElement.scrollWidth<=innerWidth+1"))
    ctx.close()
    # 12-03: 선생님으로 가입돼 있던 회원은 로그인하면 독서회원으로 옮겨진다
    tch = mk('dltch1', '선생님', '1980-01'); ctx, pg = page(tch); time.sleep(2)
    m = (api('db.get', tch['token'], path='members/dltch1').get('result') or {}); m = m.get('data', m)
    ok('선생님 → 독서회원으로 이동', m.get('grade') == '독서회원' and m.get('gradeWas') == '선생님', {k: m.get(k) for k in ('grade', 'gradeWas')})
    ok('오늘의 한 문장 줄이 지금 할 일 카드 안', pg.evaluate("!!document.querySelector('.todo .todo-d')"))
    # 12-03 라운지 앱 공유하기
    pg.evaluate("document.querySelector('nav.nav [data-v=friends]').click()"); time.sleep(1.5)
    if pg.evaluate("!!document.querySelector('#rpt [data-act=safeok]')"): pg.evaluate("document.querySelector('#rpt [data-act=safeok]').click()"); time.sleep(.8)
    ok('라운지에 앱 공유하기', pg.evaluate("(()=>{const b=document.querySelector('.lead .lgt1>button.apsh[data-act=appshare]');if(!b)return false;const r=b.getBoundingClientRect(),h=document.querySelector('.lead .lgt1>h2').getBoundingClientRect();return r.left>=h.right&&r.left-h.right<=16&&Math.abs((r.top+r.bottom)/2-(h.top+h.bottom)/2)<=3&&r.width<=40&&r.height<=40&&r.right<=innerWidth&&r.top>=0&&b.getAttribute('aria-label')==='앱 공유하기'&&!document.body.innerText.includes('영원이북을 함께 해요')})()"))
    pg.evaluate("document.querySelector('[data-act=appshare]').click()"); time.sleep(.8)
    t = pg.evaluate("(document.querySelector('#toast')||{}).textContent||''")
    ok('공유 창이 없으면 앱 링크 복사 안내', '복사' in t or 'play.google.com' in t, t[-120:])
    ctx.close(); b.close()
ok('화면 오류 없음', not errs, errs[:3])
print(f'\n{sum(res)}/{len(res)} 통과'); raise SystemExit(0 if all(res) else 1)
