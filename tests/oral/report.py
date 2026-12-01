# 신고·차단 시험 (12-01): 서버 규칙(신고는 관리자만 읽음·원문 확인·차단하면 메시지/엽서/친구 요청 못 보냄)과
# 화면 흐름(서평 줄 '신고' → 사유 고르기 → 보내기+차단 → 서평 숨김 → 설정 차단 목록에서 풀기 → 관리자 신고함 처리)
import json, os, sys, time, urllib.request
from playwright.sync_api import sync_playwright
API = 'http://localhost:8000'; WEB = 'http://localhost:8080'
OUT = os.environ.get('OUT', '/tmp/oraltest/') + 'report/'; os.makedirs(OUT, exist_ok=True)
res = []; errs = []
def ok(n, c, x=''): res.append(bool(c)); print(('PASS ' if c else 'FAIL ') + n + (' — ' + str(x)[:200] if x != '' else ''))
def api(op, tok=None, **kw):
    h = {'content-type': 'application/json'}
    if tok: h['x-session'] = tok
    r = urllib.request.Request(API, data=json.dumps({'op': op, **kw}).encode(), headers=h, method='POST')
    try: return json.loads(urllib.request.urlopen(r).read())
    except urllib.error.HTTPError as e: return json.loads(e.read())
code = lambda r: (r.get('error') or {}).get('code')
PW = 'testpass1234'
def mk(uid, grade='중1', birth='2010-01', keep=False):
    r = api('auth.login', id=uid, pw=PW)
    if 'result' in r:
        if keep: return r['result']['session']
        api('auth.withdraw', r['result']['session']['token'], pw=PW)
    r = api('auth.signup', id=uid, pw=PW, email=uid + '@ex.com', agreeTerms=True, agreePrivacy=True, birth=birth, grade=grade, nick=uid, gender='여')
    return r['result']['session'] if 'result' in r else api('auth.login', id=uid, pw=PW)['result']['session']
own = mk('kotang77', '아빠', '1980-01', keep=True)
sa, sb_, sc = mk('rpa1'), mk('rpb1'), mk('rpc1')
A, B, C, ADM = sa['token'], sb_['token'], sc['token'], own['token']
for t, u in [(A, 'rpa1'), (B, 'rpb1'), (C, 'rpc1')]: api('db.update', t, path='members/' + u, data={'safeAck': 1})   # 라운지 안전 안내는 lounge.py에서 시험
for p in [x.get('path') or 'reports/' + x.get('id', '') for x in (api('db.query', ADM, collection='reports').get('result') or [])]: api('db.delete', ADM, path=p if p.startswith('reports/') else 'reports/' + p)
pid = '__'.join(sorted(['rpa1', 'rpb1']))
FR = {'a': 'rpa1', 'b': 'rpb1', 'from': 'rpb1', 'to': 'rpa1', 'status': 'pending', 'at': 1}
api('db.set', B, path='friends/' + pid, data=FR); r = api('db.update', A, path='friends/' + pid, data={'status': 'accepted'}); ok('친구 맺기', 'result' in r, r)
HID = 'rpbook1'
r = api('db.set', B, path=f'reviews/{HID}_rpb1', data={'hid': HID, 'title': '시험 책', 'type': '책', 'stars': 4, 'text': '신고 시험용 서평이에요', 'nick': 'rpb1', 'uid': 'rpb1', 'at': 1}); ok('B가 서평 씀', 'result' in r, r)
M1 = f'msgs/{pid}_100_aaaa'
r = api('db.set', B, path=M1, data={'pair': pid, 'from': 'rpb1', 'to': 'rpa1', 'fromNick': 'rpb1', 'text': '나쁜 말 시험', 'at': 100}); ok('B가 A에게 메시지', 'result' in r, r)

# 신고
r = api('report.send', None, kind='review', target='rpb1', reason='기타'); ok('로그인 없으면 신고 거절', 'error' in r, r)
r = api('report.send', A, kind='review', target='rpb1', ref=f'reviews/{HID}_rpb1', reason='욕설·괴롭힘', note='설명', snap='가짜 내용', where='서평'); ok('서평 신고', (r.get('result') or {}).get('ok') is True, r)
r = api('report.send', A, kind='msg', target='rpb1', ref=M1, reason='부적절한 내용', snap='x'); ok('메시지 신고', 'result' in r, r)
r = api('report.send', C, kind='msg', target='rpb1', ref=M1, reason='기타', snap='남이 지어낸 내용'); ok('못 읽는 글은 원문 확인 없이 접수', 'result' in r, r)
r = api('report.send', A, kind='ai', reason='사실과 달라요', where='글쓰기 첨삭', snap='AI 답 일부'); ok('AI 답 신고(대상 회원 없음)', 'result' in r, r)
ok('사유 없으면 거절', code(api('report.send', A, kind='review', target='rpb1', reason='')) == 'bad_request')
ok('종류가 이상하면 거절', code(api('report.send', A, kind='zzz', target='rpb1', reason='기타')) == 'bad_request')
ok('나를 신고할 수 없음', code(api('report.send', A, kind='user', target='rpa1', reason='기타')) == 'bad_request')
ok('없는 회원 신고 거절', code(api('report.send', A, kind='user', target='nobody_zz', reason='기타')) == 'not_found')
ok('회원은 신고 목록을 못 읽음', (api('db.query', A, collection='reports').get('result') or []) == [])
ok('신고 대상도 못 읽음', (api('db.query', B, collection='reports').get('result') or []) == [])
ok('회원이 신고 문서를 직접 못 씀', 'result' not in api('db.set', A, path='reports/rpa1_1', data={'by': 'rpa1', 'status': 'new'}))
L = [x.get('data', x) for x in (api('db.query', ADM, collection='reports').get('result') or [])]
rv = next((x for x in L if x.get('kind') == 'review'), {}); mg = [x for x in L if x.get('kind') == 'msg']
ok('관리자는 신고 4건을 읽음', len(L) == 4, len(L))
ok('서평 신고: 서버가 원문을 읽어 저장(신고자가 보낸 내용 대신)', rv.get('verified') is True and '신고 시험용 서평' in rv.get('snap', '') and rv.get('status') == 'new' and rv.get('byNick') == 'rpa1' and rv.get('targetNick') == 'rpb1', rv)
ok('메시지 신고: 받은 사람은 원문 확인, 남은 미확인', sorted(x.get('verified') for x in mg) == [False, True] and any('나쁜 말 시험' in x.get('snap', '') for x in mg), mg)
al = [x.get('data', x) for x in (api('db.query', ADM, collection='alerts').get('result') or [])]
ok('관리자에게 새 신고 알림', any('새 신고' in str(x.get('title')) for x in al), len(al))
r = api('db.update', ADM, path='reports/' + rv['id'], data={'status': 'done', 'doneAt': 5, 'doneBy': 'kotang77'}); ok('관리자가 처리 완료 표시', 'result' in r, r)
r = api('db.delete', ADM, path=M1); ok('관리자가 신고된 메시지를 지움', 'result' in r, r)

# 차단
ok('남의 이름으로 차단 못 함', 'result' not in api('db.set', A, path='blocks/rpb1_rpa1', data={'by': 'rpb1', 'target': 'rpa1', 'at': 1}))
ok('나를 차단할 수 없음', 'result' not in api('db.set', A, path='blocks/rpa1_rpa1', data={'by': 'rpa1', 'target': 'rpa1', 'at': 1}))
r = api('db.set', A, path='blocks/rpa1_rpb1', data={'by': 'rpa1', 'target': 'rpb1', 'nick': 'rpb1', 'at': 1}); ok('A가 B를 차단', 'result' in r, r)
ok('차단 목록은 본인만 봄', len(api('db.query', A, collection='blocks', query={'where': [['by', '==', 'rpa1']]}).get('result') or []) == 1 and (api('db.query', B, collection='blocks').get('result') or []) == [])
ok('차단당한 사람은 차단 문서를 못 읽음', api('db.get', B, path='blocks/rpa1_rpb1').get('result') is None)
r = api('db.set', B, path=f'msgs/{pid}_200_bbbb', data={'pair': pid, 'from': 'rpb1', 'to': 'rpa1', 'fromNick': 'rpb1', 'text': '또 보냄', 'at': 200}); ok('차단당하면 메시지를 못 보냄', code(r) == 'permission_denied', r)
r = api('db.set', B, path='msgs/post_rpblk', data={'id': 'post_rpblk', 'kind': 'post', 'pair': pid, 'from': 'rpb1', 'to': 'rpa1', 'fromNick': 'rpb1', 'toNick': 'rpa1', 'design': 'kraft', 'text': '엽서', 'at': 1000, 'openedAt': 0}); ok('차단당하면 엽서도 못 보냄', code(r) == 'permission_denied', r)
api('db.delete', A, path='friends/' + pid)
r = api('db.set', B, path='friends/' + pid, data=FR); ok('차단당하면 친구 요청 못 보냄', code(r) == 'permission_denied', r)
r = api('db.set', A, path='friends/' + pid, data={**FR, 'from': 'rpa1', 'to': 'rpb1'}); ok('차단한 쪽도 풀기 전에는 친구 요청 못 보냄', code(r) == 'permission_denied', r)
r = api('db.delete', A, path='blocks/rpa1_rpb1'); ok('차단 풀기', 'result' in r, r)
r = api('db.set', B, path='friends/' + pid, data=FR); ok('풀면 다시 친구 요청 가능', 'result' in r, r)
api('db.update', A, path='friends/' + pid, data={'status': 'accepted'})

# 화면
with sync_playwright() as p:
    b = p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox'])
    for mode, vp in [('mobile', {'width': 390, 'height': 844}), ('desktop', {'width': 1280, 'height': 860})]:
        api('db.delete', A, path='blocks/rpa1_rpb1')
        if 'result' not in api('db.get', A, path='friends/' + pid) or not api('db.get', A, path='friends/' + pid).get('result'):
            api('db.set', B, path='friends/' + pid, data=FR); api('db.update', A, path='friends/' + pid, data={'status': 'accepted'})
        ctx = b.new_context(viewport=vp, locale='ko-KR', service_workers='block', device_scale_factor=2); pg = ctx.new_page()
        pg.route('**/cdnjs.cloudflare.com/**', lambda rt: rt.fulfill(body='', content_type='application/javascript'))
        pg.on('pageerror', lambda e: errs.append(str(e)[:200]))
        pg.goto(WEB + '/'); pg.evaluate("s=>localStorage.setItem('002.session',JSON.stringify(s))", sa); pg.goto(WEB + '/'); pg.wait_for_selector('.who', timeout=20000); time.sleep(1)
        J = pg.evaluate
        # 라운지 → 친구 대화창: 제목 줄 ⋯ 메뉴
        pg.get_by_role('button', name='라운지').first.click(); time.sleep(1.5)
        pg.evaluate("[...document.querySelectorAll('[data-act=frtab]')].find(x=>x.dataset.v==='club').click()"); time.sleep(.8)
        ok(f'{mode}: 회원 찾기 줄에 ⋯', J("!!document.querySelector('.frr[data-k*=\"rpb1\"] .rpmore')"))
        J("document.querySelector('.frr[data-k*=\"rpb1\"] .rpmore').scrollIntoView({block:'center'})"); time.sleep(.3)   # 회원이 많으면 줄이 화면 아래에 있다
        J("document.querySelector('.frr[data-k*=\"rpb1\"] .rpmore').click()"); time.sleep(.3)
        ok(f'{mode}: ⋯ 메뉴(신고하기·차단하기)', J("(document.querySelector('.rpm')||{}).innerText||''").replace('\n', '|') == '신고하기|이 회원 차단하기')
        ok(f'{mode}: 메뉴가 화면 안', J("(()=>{const r=document.querySelector('.rpm').getBoundingClientRect();return r.left>=0&&r.right<=innerWidth&&r.bottom<=innerHeight})()"))
        pg.screenshot(path=OUT + f'{mode}_menu.png')
        J("document.querySelector('.rpm [data-act=rpt]').click()"); time.sleep(.4)
        ok(f'{mode}: 신고 시트 열림·사유 5개·보내기 꺼짐', J("document.querySelectorAll('#rpt .rp-c').length===5 && document.querySelector('#rpt [data-act=rpsend]').disabled"))
        J("document.querySelector('#rpt #rp-note').value='시험 설명'")
        J("document.querySelector('#rpt .rp-c').click()"); time.sleep(.2)
        ok(f'{mode}: 사유를 골라도 적던 설명 유지·보내기 켜짐', J("document.querySelector('#rpt #rp-note').value==='시험 설명' && !document.querySelector('#rpt [data-act=rpsend]').disabled && document.querySelector('#rpt .rp-c').getAttribute('aria-pressed')==='true'"))
        J("document.querySelector('#rpt #rp-blk').click()"); pg.screenshot(path=OUT + f'{mode}_sheet.png')
        ok(f'{mode}: 시트가 화면 폭 안', J("document.querySelector('#rpt .rp').getBoundingClientRect().width<=innerWidth && document.documentElement.scrollWidth<=innerWidth+1"))
        J("document.querySelector('#rpt [data-act=rpsend]').click()"); time.sleep(1.5)
        ok(f'{mode}: 보낸 뒤 안내', '신고를 보냈어요' in J("document.querySelector('#rpt').innerText"))
        J("document.querySelector('#rpt [data-act=rpclose]').click()"); time.sleep(.5)
        ok(f'{mode}: 함께 차단 → 회원 찾기에서 빠짐', J("!document.querySelector('.frr[data-k*=\"rpb1\"]') && !document.querySelector('#rpt')"))
        ok(f'{mode}: 서버에 차단·친구 끊김', bool(api('db.get', A, path='blocks/rpa1_rpb1').get('result')) and not api('db.get', A, path='friends/' + pid).get('result'))
        # 설정 → 차단한 회원 → 풀기
        J("document.querySelector('[data-act=profile]').click()"); time.sleep(.8)
        J("document.querySelector('[data-act=blklist]').click()"); time.sleep(.4)
        ok(f'{mode}: 차단한 회원 목록', 'rpb1' in J("document.querySelector('#rpt').innerText") and J("document.querySelectorAll('#rpt .rp-row').length") == 1)
        pg.screenshot(path=OUT + f'{mode}_blocks.png')
        J("document.querySelector('#rpt [data-act=unblk]').click()"); time.sleep(1)
        ok(f'{mode}: 차단 풀기', '차단한 회원이 없어요' in J("document.querySelector('#rpt').innerText") and not api('db.get', A, path='blocks/rpa1_rpb1').get('result'))
        pg.keyboard.press('Escape'); time.sleep(.3); ok(f'{mode}: Esc로 닫힘', J("!document.querySelector('#rpt')"))
        ctx.close()
    # 관리자 신고함
    ctx = b.new_context(viewport={'width': 390, 'height': 844}, locale='ko-KR', service_workers='block', device_scale_factor=2); pg = ctx.new_page()
    pg.route('**/cdnjs.cloudflare.com/**', lambda rt: rt.fulfill(body='', content_type='application/javascript'))
    pg.on('pageerror', lambda e: errs.append(str(e)[:200]))
    pg.goto(WEB + '/'); pg.evaluate("s=>localStorage.setItem('002.session',JSON.stringify(s))", own); pg.goto(WEB + '/'); pg.wait_for_selector('.who', timeout=20000); time.sleep(1)
    pg.evaluate("(document.querySelector('nav.nav [data-v=admin]')||document.querySelector('[data-act=view][data-v=admin]')).click()"); time.sleep(1.5)   # 첫 화면이 비전보드 등이어도 관리로
    w0 = pg.evaluate("document.documentElement.scrollWidth")
    try: pg.wait_for_selector('#ads-reports .ad-sh', timeout=20000)   # 회원이 많으면 관리 화면이 늦게 뜬다
    except Exception: print('DBG errs', errs[:3], pg.evaluate("document.querySelector('main').innerText.slice(0,300)"))
    pg.evaluate("document.querySelector('#ads-reports .ad-sh').click()"); time.sleep(1.2)
    t = pg.evaluate("document.querySelector('#ads-reports').innerText")
    n0 = pg.evaluate("document.querySelectorAll('#ads-reports .ad-rp').length")
    ok('관리자: 신고함에 새 신고 카드', n0 >= 4 and '새 신고' in t and '신고한 회원 rpa1' in t, t[:200])
    ok('관리자: 신고함 배지', pg.evaluate("(document.querySelector('#ads-reports .ad-badge')||{}).textContent") == str(n0))
    pg.locator('#ads-reports').screenshot(path=OUT + 'admin.png')
    pg.evaluate("document.querySelector('#ads-reports [data-act=admrpdone]').click()"); time.sleep(1)
    ok('관리자: 처리 완료하면 새 신고에서 빠짐', pg.evaluate("document.querySelectorAll('#ads-reports .ad-rp').length") == n0 - 1)
    ok('관리자 화면: 휴대폰 가로 넘침 없음(겨울 전구 줄 포함)', w0 <= 391, w0)
    ok('관리자: 신고함을 열어도 화면 폭이 늘지 않음', pg.evaluate("document.documentElement.scrollWidth") <= w0 and pg.evaluate("[...document.querySelectorAll('#ads-reports *')].every(e=>e.getBoundingClientRect().right<=innerWidth+1)"))
    ctx.close(); b.close()
ok('페이지 오류 없음', not errs, errs)
print(f'{sum(res)}/{len(res)}'); raise SystemExit(0 if all(res) else 1)
