# 책·영화가 바뀐 달(2026-12-05): 책이 옮겨 가면 시험 결과도 따라 옮김 / 책이 코스에서 빠지면 지난 책 기록으로 보관하고 다시 엶 /
# 영화만 바뀌면 재시험 알림 → 재시험을 고르면 예전 결과 보관 + 누적 기록에 지난 회차로 남음, 그대로를 고르면 다시 묻지 않음
import json, urllib.request
from playwright.sync_api import sync_playwright
API = 'http://localhost:8000'; WEB = 'http://localhost:8080'; PW = 'testpass1234'; res = []; errs = []
def ok(n, c, x=''): res.append(bool(c)); print(('PASS ' if c else 'FAIL ') + n + (' — ' + str(x)[:260] if x != '' and not c else ''))
def api(op, tok=None, **kw):
    h = {'content-type': 'application/json'}
    if tok: h['x-session'] = tok
    r = urllib.request.Request(API, data=json.dumps({'op': op, **kw}).encode(), headers=h, method='POST')
    try: return json.loads(urllib.request.urlopen(r).read())
    except urllib.error.HTTPError as e: return json.loads(e.read())
code = lambda r: (r.get('error') or {}).get('code')
def user(uid, nick, grade='중3', birth='2010-03'):
    r = api('auth.login', id=uid, pw=PW)
    if 'result' in r:
        if uid == 'kotang77': return r['result']['session']
        api('auth.withdraw', r['result']['session']['token'], pw=PW)
    r = api('auth.signup', id=uid, pw=PW, email=uid + '@ex.com', agreeTerms=True, agreePrivacy=True, birth=birth, grade=grade, nick=nick, gender='여자')
    return r['result']['session'] if 'result' in r else api('auth.login', id=uid, pw=PW)['result']['session']
T = user('kotang77', '관리자', '아빠', '1980-01')['token']
OLD = 1763600000000  # 2025-11 무렵(영화가 바뀌기 전)
def seed(uid, keys):
    for k, title in keys:
        api('db.set', T, path=f'evals/{uid}_{k}', data={'title': title, 'total': 72, 'uid': uid, 'key': k})
    tok = api('auth.login', id=uid, pw=PW)['result']['session']['token']
    for k, title in keys: api('db.set', tok, path=f'orauds/{uid}_{k}_0_1', data={'uid': uid, 'b64': 'AAAA'}); api('db.set', tok, path=f'orals/{uid}_{k}_a', data={'ans': [{'text': '답'}], 'uid': uid, 'key': k})
    done = {}
    for k, _ in keys: done.update({k + ':book': 1, k + ':m1': 1, k + ':m2': 1})
    r = api('db.set', tok, path='progress/' + uid, merge=True, data={'done': done, 'evDone': {k: 1 for k, _ in keys}, 'orDone': {k: 1 for k, _ in keys},
        'qs': {k: {'v': 3, 'shown': ['q']} for k, _ in keys}, 'picks': {k: 0 for k, _ in keys},
        'evalLog': [{'key': k, 'title': t, 'm': 'x', 'total': 72, 'at': OLD} for k, t in keys], 'oralLog': [{'key': k, 'title': t, 'm': 'x', 'total': 66, 't1': 66, 'at': OLD + 5} for k, t in keys],
        'errs': [{'k': k, 'id': 'e'} for k, _ in keys]})
    return tok
A = user('chg_a', '가람'); B = user('chg_b', '나래')
ta = seed('chg_a', [('b24', '공중그네'), ('b1', '누가 내 치즈를 옮겼을까?'), ('b25', '금난새와 떠나는 클래식 여행')])
tb = seed('chg_b', [('b24', '공중그네')])
ok('맞춤형 칸은 재시험 거절', code(api('test.retake', ta, key='c0')) == 'bad_request')
ok('기록 없는 달 재시험 거절', code(api('test.retake', ta, key='b30')) == 'not_found')
ok('로그인 없이는 거절', code(api('test.move', None, **{'from': 'b1', 'to': 'b0'})) == 'unauthenticated')
ok('기록이 있는 칸으로는 못 옮김', code(api('test.move', ta, **{'from': 'b1', 'to': 'b24'})) == 'conflict')
get = lambda tok, path: (api('db.get', tok, path=path).get('result') or {})
doc = lambda tok, path: (lambda r: (r.get('data') if isinstance(r, dict) and 'data' in r else r) if r and r.get('exists', True) else None)(get(tok, path))
def has(tok, path): r = get(tok, path); return bool(r) and r.get('exists', True) is not False and bool(r.get('data', r))
with sync_playwright() as p:
    b = p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox'])
    def page(sess):
        pg = b.new_page(viewport={'width': 390, 'height': 844}); pg.on('pageerror', lambda e: errs.append(str(e)[:200]))
        pg.route(lambda u: not u.startswith('http://localhost'), lambda r: r.abort())
        pg.goto(WEB + '/', wait_until='domcontentloaded'); pg.evaluate("s=>localStorage.setItem('002.session',JSON.stringify(s))", sess)
        pg.goto(WEB + '/', wait_until='domcontentloaded'); return pg
    sa = api('auth.login', id='chg_a', pw=PW)['result']['session']
    pg = page(sa); pg.wait_for_selector('#chgask', timeout=30000)
    P = doc(ta, 'progress/chg_a') or {}
    keys = [x['key'] for x in P.get('evalLog', [])]
    ok('책이 옮겨 간 달: 누적 기록이 책 칸(b0)으로', 'b0' in keys and 'b1' not in keys, keys)
    ok('책이 옮겨 간 달: 첨삭·말하기·녹음 문서도 이동', has(T, 'evals/chg_a_b0') and has(T, 'orals/chg_a_b0_a') and not has(T, 'orals/chg_a_b1_a') and has(ta, 'orauds/chg_a_b0_0_1') and not has(T, 'evals/chg_a_b1'))
    ok('책이 옮겨 간 달: 진도·질문도 이동', P.get('done', {}).get('b0:book') == 1 and 'b1:book' not in P.get('done', {}) and 'b0' in P.get('qs', {}) and P.get('evDone', {}).get('b0') == 1, P.get('done'))
    old25 = [x for x in P.get('evalLog', []) if str(x.get('key', '')).startswith('b25@')]
    ok('코스에서 빠진 책: 지난 회차로 누적 기록에 남음', len(old25) == 1 and old25[0].get('old') == 1 and old25[0].get('title', '').startswith('금난새'), keys)
    ok('코스에서 빠진 책: 그 달은 다시 열림', not has(T, 'evals/chg_a_b25') and 'b25' not in P.get('evDone', {}) and 'b25' not in P.get('qs', {}))
    ar = api('db.query', T, collection='archive', where=[['uid', '==', 'chg_a']]).get('result') or {}
    arl = ar if isinstance(ar, list) else ar.get('docs', [])
    ok('코스에서 빠진 책: 보관본 생성(글쓰기·말하기)', len([x for x in arl if (x.get('data') or x).get('key') == 'b25']) == 2, str(ar)[:200])
    txt = pg.inner_text('#chgask')
    ok('영화 변경 알림: 예전 영화 → 새 영화', '스윙걸즈' in txt and '스쿨 오브 락' in txt and '공중그네' in txt, txt)
    ok('알림 종에 점 표시', pg.locator('.bell .dot').count() > 0)
    pg.click('#chgask [data-act=chgyes]'); pg.wait_for_selector('#chgask', state='detached', timeout=15000); pg.wait_for_timeout(1500)
    P = doc(ta, 'progress/chg_a') or {}
    k2 = [x['key'] for x in P.get('evalLog', [])]; o2 = [x['key'] for x in P.get('oralLog', [])]
    ok('재시험: 예전 결과는 지난 회차로 누적 기록에 남음', any(k.startswith('b24@') for k in k2) and any(k.startswith('b24@') for k in o2) and 'b24' not in k2, k2)
    ok('재시험: 그 달 시험이 다시 열림', not has(T, 'evals/chg_a_b24') and not has(T, 'orals/chg_a_b24_a') and 'b24' not in P.get('evDone', {}) and 'b24' not in P.get('orDone', {}))
    ok('재시험: 바뀐 영화만 다시 보기', 'b24:m2' not in P.get('done', {}) and P['done'].get('b24:m1') == 1 and P['done'].get('b24:book') == 1, P.get('done'))
    ar = api('db.query', T, collection='archive', where=[['uid', '==', 'chg_a']]).get('result') or {}
    arl = ar if isinstance(ar, list) else ar.get('docs', [])
    ok('재시험: 예전 결과 보관본', len([x for x in arl if (x.get('data') or x).get('key') == 'b24']) == 2)
    # 새로 본 시험이 쌓이면 두 번의 시험이 함께 남는다
    api('db.set', ta, path='progress/chg_a', merge=True, data={'evalLog': P['evalLog'] + [{'key': 'b24', 'title': '공중그네', 'm': 'x', 'total': 80, 'at': OLD + 9e9}], 'rv': P.get('rv')})
    pg.reload(wait_until='domcontentloaded'); pg.wait_for_selector('.bell', timeout=30000); pg.wait_for_timeout(6000)
    P = doc(ta, 'progress/chg_a') or {}
    ok('재시험 뒤: 시험 2개가 누적 기록에 존재', len([x for x in P.get('evalLog', []) if str(x.get('key', '')).split('@')[0] == 'b24']) == 2)
    ok('재시험 뒤: 다시 묻지 않음', pg.locator('#chgask').count() == 0)
    pg.close()
    sb = api('auth.login', id='chg_b', pw=PW)['result']['session']
    pg = page(sb); pg.wait_for_selector('#chgask', timeout=30000)
    pg.evaluate("document.getElementById('chgask').style.display='none'")
    pg.click('.bell'); pg.wait_for_timeout(400)
    ok('알림 목록에도 영화 변경 안내', pg.locator('.ntc-chg').count() == 1)
    pg.click('[data-act=close1]'); pg.wait_for_timeout(300)
    pg.evaluate("document.getElementById('chgask').style.display=''")
    pg.click('#chgask [data-act=chgno]'); pg.wait_for_selector('#chgask', state='detached', timeout=8000); pg.wait_for_timeout(1500)
    P = doc(tb, 'progress/chg_b') or {}
    ok('그대로: 결과 유지', has(T, 'evals/chg_b_b24') and [x['key'] for x in P.get('evalLog', [])] == ['b24'] and P.get('chgSeen', {}).get('b24'), P.get('chgSeen'))
    pg.reload(wait_until='domcontentloaded'); pg.wait_for_selector('.bell', timeout=30000); pg.wait_for_timeout(6000)
    ok('그대로: 다시 묻지 않음', pg.locator('#chgask').count() == 0)
    b.close()
ok('화면 오류 없음', not errs, errs)
print(f'{sum(res)}/{len(res)}')
raise SystemExit(0 if all(res) else 1)
