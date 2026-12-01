# 가족 정책 시험 (12-01): 보호자의 자녀 라운지 켜기·끄기(서버 강제)와 학생 첫 라운지 안전 안내
import json, os, time, urllib.request
from playwright.sync_api import sync_playwright
API = 'http://localhost:8000'; WEB = 'http://localhost:8080'
OUT = os.environ.get('OUT', '/tmp/oraltest/') + 'lounge/'; os.makedirs(OUT, exist_ok=True)
res = []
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
P_, K_, F_, G_ = mk('lgpa1', '엄마', '1980-01'), mk('lgka1'), mk('lgkb1'), mk('lgkc1')
P, K, F, G = P_['token'], K_['token'], F_['token'], G_['token']
FAM = 'family/lgpa1__lgka1'
api('db.set', P, path=FAM, data={'parent': 'lgpa1', 'child': 'lgka1', 'parentNick': 'lgpa1', 'childNick': 'lgka1', 'status': 'pending', 'at': 1})
r = api('db.update', K, path=FAM, data={'status': 'accepted', 'acceptedAt': 2}); ok('가족 맺기', 'result' in r, r)
pid = '__'.join(sorted(['lgka1', 'lgkb1']))
api('db.set', F, path='friends/' + pid, data={'a': 'lgka1', 'b': 'lgkb1', 'from': 'lgkb1', 'to': 'lgka1', 'status': 'pending', 'at': 1})
r = api('db.update', K, path='friends/' + pid, data={'status': 'accepted'}); ok('친구 맺기(라운지 켜짐)', 'result' in r, r)

ok('자녀는 라운지 설정을 못 바꿈', 'result' not in api('db.update', K, path=FAM, data={'lounge': False}))
r = api('db.update', P, path=FAM, data={'lounge': False, 'loungeAt': 3}); ok('보호자가 라운지 끄기', 'result' in r, r)
ok('꺼진 뒤 자녀가 다시 켜지 못함', 'result' not in api('db.update', K, path=FAM, data={'lounge': True}))
now = int(time.time() * 1000)
msg = lambda to, i, **e: {'pair': '__'.join(sorted(['lgka1', to])), 'from': 'lgka1', 'to': to, 'fromNick': 'lgka1', 'text': '안녕', 'at': now + i, **e}
ok('꺼짐: 친구에게 메시지 못 보냄', 'result' not in api('db.set', K, path=f'msgs/{pid}_{now}_a', data=msg('lgkb1', 0)))
ok('꺼짐: 친구에게 엽서 못 보냄', 'result' not in api('db.set', K, path=f'msgs/post_lgka1_{now}_b', data=msg('lgkb1', 1, kind='post', design='kraft', deliverAt=now + 999999, openedAt=0)))
r = api('db.set', K, path=f'msgs/post_lgka1_{now}_c', data=msg('lgpa1', 2, kind='post', design='kraft', deliverAt=now + 999999, openedAt=0)); ok('꺼짐: 부모님께 엽서는 보냄', 'result' in r, r)
r = api('db.set', K, path=f'msgs/post_lgka1_{now}_d', data=msg('lgka1', 3, kind='post', design='kraft', deliverAt=now + 999999, openedAt=0)); ok('꺼짐: 나에게 엽서는 보냄', 'result' in r, r)
pid2 = '__'.join(sorted(['lgka1', 'lgkc1']))
ok('꺼짐: 친구 요청 못 보냄', 'result' not in api('db.set', K, path='friends/' + pid2, data={'a': pid2.split('__')[0], 'b': pid2.split('__')[1], 'from': 'lgka1', 'to': 'lgkc1', 'status': 'pending', 'at': 1}))
ok('꺼짐: 독서모임 개설 신청 못 함', 'result' not in api('db.set', K, path='clubs/lgka1_x1', data={'name': '모임', 'owner': 'lgka1', 'cap': 5, 'topic': 't', 'plan': 'p', 'status': 'pending', 'n': 1, 'at': 1}))
r = api('db.set', F, path=f'msgs/{pid}_{now}_e', data={'pair': pid, 'from': 'lgkb1', 'to': 'lgka1', 'fromNick': 'lgkb1', 'text': '다른 학생 메시지', 'at': now}); ok('다른 학생은 영향 없음', 'result' in r, r)
ok('꺼짐: 친구 끊기는 가능', 'result' in api('db.delete', K, path='friends/' + pid))

# 회원 구분(12-01): 아빠·엄마·선생님·학생은 늘 보이고, 학생 만 나이는 '학년·나이 공개'를 켠 경우에만
def mem(tok, uid):
    d = (api('db.get', tok, path='members/' + uid).get('result') or {}); return d.get('data', d)
mp = mem(K, 'lgpa1'); ok('다른 회원에게 엄마로 보임(태어난 연월은 안 보냄)', mp.get('role') == '엄마' and 'birth' not in mp, mp)
mb = mem(K, 'lgkb1'); ok('학생으로 보이고 나이는 숨김', mb.get('role') == '학생' and 'age' not in mb and 'birth' not in mb, mb)
api('db.update', F, path='members/lgkb1', data={'pub': {'grade': True}})
mb = mem(K, 'lgkb1'); y, mo = time.localtime()[:2]; age = y - 2010 - (1 if mo < 1 else 0)
ok('학년·나이 공개를 켜면 학년과 만 나이', mb.get('grade') == '중1' and mb.get('age') == age and 'birth' not in mb, mb)

with sync_playwright() as p:
    b = p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox'])
    def page(uid):
        c = b.new_context(viewport={'width': 390, 'height': 844}, service_workers='block')
        q = c.new_page(); q.goto(WEB + '/'); q.wait_for_selector('#li-id')
        q.fill('#li-id', uid); q.fill('#li-pw', PW); q.click('form[data-form=login] button[type=submit]')
        q.wait_for_selector('.who', timeout=15000); time.sleep(1.5)
        q.evaluate("document.querySelector('nav.nav [data-v=friends]').click()"); time.sleep(2)
        return q
    qk = page('lgka1'); J = qk.evaluate
    ok('학생 첫 라운지: 안전 안내 시트(4가지·보호자 안내)', J("!!document.querySelector('#rpt .rp-b.ok') && document.querySelectorAll('#rpt .rp-sf').length===4 && document.querySelector('#rpt').innerText.includes('부모님')"))
    ok('시트가 화면 폭 안', J("document.querySelector('#rpt .rp').getBoundingClientRect().width<=innerWidth && document.documentElement.scrollWidth<=innerWidth+1"))
    qk.screenshot(path=OUT + 'safe.png')
    ok('라운지 꺼짐 안내', '라운지가 꺼져 있어요' in qk.inner_text('main'))
    J("document.querySelector('#rpt [data-act=safeok]').click()"); time.sleep(1.2)
    ok('약속하면 시트 닫힘', J("!document.querySelector('#rpt')"))
    d = (api('db.get', K, path='members/lgka1').get('result') or {}); d = d.get('data', d)
    ok('확인 시각이 서버에 저장', (d.get('safeAck') or 0) > 0, d.get('safeAck'))
    qk.screenshot(path=OUT + 'off.png')
    qp = page('lgpa1'); JP = qp.evaluate
    ok('보호자에게는 안전 안내 안 뜸', JP("!document.querySelector('#rpt')"))
    qp.click('[data-act=frtab][data-v=fam]'); time.sleep(.8)
    ok('가족 화면: 자녀 라운지 스위치 꺼짐 표시', JP("document.querySelector('.lgsw[data-id=lgka1]').getAttribute('aria-checked')==='false'"))
    JP("document.querySelector('.lgsw[data-id=lgka1]').click()"); time.sleep(1.5)
    ok('스위치로 다시 켬', JP("document.querySelector('.lgsw[data-id=lgka1]').getAttribute('aria-checked')==='true'"))
    fd = (api('db.get', P, path=FAM).get('result') or {}); fd = fd.get('data', fd)
    ok('서버에 켜짐 저장', fd.get('lounge') is True, fd)
    ok('가족 화면 폭 안', JP("document.documentElement.scrollWidth<=innerWidth+1"))
    qp.screenshot(path=OUT + 'parent.png')
    b.close()
r = api('db.set', K, path=f'msgs/post_lgka1_{now}_f', data=msg('lgkb1', 5, kind='post', design='kraft', deliverAt=now + 999999, openedAt=0))
ok('켜진 뒤: 친구 요청은 다시 가능', 'result' in api('db.set', K, path='friends/' + pid2, data={'a': pid2.split('__')[0], 'b': pid2.split('__')[1], 'from': 'lgka1', 'to': 'lgkc1', 'status': 'pending', 'at': 1}))
print(f'\n{sum(res)}/{len(res)} 통과'); raise SystemExit(0 if all(res) else 1)
