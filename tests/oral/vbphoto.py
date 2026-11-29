# 비전보드(2026-11-29): 요약 문장이 비면 대신 보이고 AI로 다시 받아 저장 / 깨진 공개 사진은 그림 칸으로 바뀌고 주소를 bad로 기록 /
# 꿈 문장에 '세바시'·'1위'가 있으면 Figma로 만든 기본 사진 / 읽은 책 추가하기 창에는 육각형 독서가 없다(내 서재와 중복)
import json, sys, time, urllib.request
from playwright.sync_api import sync_playwright
API = 'http://localhost:8000'; WEB = 'http://localhost:8080'; PW = 'testpass1234'; res = []; errs = []
def ok(n, c, x=''): res.append(bool(c)); print(('PASS ' if c else 'FAIL ') + n + ('' if c else f' — {x}'))
def api(op, tok=None, **kw):
    h = {'content-type': 'application/json'}
    if tok: h['x-session'] = tok
    r = urllib.request.Request(API, data=json.dumps({'op': op, **kw}).encode(), headers=h, method='POST')
    try: return json.loads(urllib.request.urlopen(r).read())
    except urllib.error.HTTPError as e: return json.loads(e.read())
U = 'vbphoto01'
r = api('auth.login', id=U, pw=PW)
if 'result' in r: api('auth.withdraw', r['result']['session']['token'], pw=PW)
s = api('auth.signup', id=U, pw=PW, email=U + '@ex.com', agreeTerms=True, agreePrivacy=True, birth='1980-01', grade='엄마', nick=U, gender='여')['result']['session']
V = {'a': {'dream': '백억 부자', 'want': '세바시 출연', 'place': '가족과 하와이 살기'}, 'none': {}, 'when': {}, 'dday': '', 'img': {}, 'ir': {},
     'cus': [{'id': 'c1', 'sec': 'big', 'text': '영원이북 구글 플레이 스토어 다운로드 1위'}],
     'pub': {'place': {'u': WEB + '/nope-broken.jpg', 'by': 'x', 'lic': 'CC0'}},
     'board': {'title': '나의 꿈 지도', 'statement': '', 'words': [], 'pledge': '다짐', 'items': [{'k': 'dream', 'head': '백억 부자'}, {'k': 'want', 'head': '세바시 출연'}, {'k': 'place', 'head': '가족과 하와이 살기'}, {'k': 'c1', 'head': '다운로드 1위'}]}, 'at': 0}
w = api('db.set', s['token'], path='progress/' + U, data={'vision': V}, merge=True)
ok('보드 저장', 'result' in w, w)
with sync_playwright() as p:
    b = p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox'])
    pg = b.new_page(viewport={'width': 390, 'height': 844}); pg.on('pageerror', lambda e: errs.append(str(e)[:200]))
    pg.route(lambda u: not u.startswith('http://localhost'), lambda r: r.abort())
    pg.goto(WEB + '/', wait_until='domcontentloaded'); pg.evaluate("s=>localStorage.setItem('002.session',JSON.stringify(s))", s)
    pg.goto(WEB + '/', wait_until='domcontentloaded'); pg.wait_for_selector('.vban2', timeout=30000)
    cap = ''
    pg.wait_for_function("(document.querySelector('.vban2 .vbct')||{}).textContent", timeout=10000)
    ok('요약 문장: 비어도 다짐 첫 문장으로 보임', '다짐' in pg.evaluate("document.querySelector('.vban2 .vbct').textContent"))
    for _ in range(30):
        cap = pg.evaluate("(document.querySelector('.vban2 .vbct')||{}).textContent||''")
        if '세계를 누비는 나' in cap: break
        pg.wait_for_timeout(500)
    ok('요약 문장: AI로 다시 써서 보임', '백억 부자가 되어 가족과 세계를 누비는 나' in cap, cap)
    pv = {}
    for _ in range(40):  # time.sleep은 route 처리를 멈추게 하니 wait_for_timeout으로 기다린다
        pg.wait_for_timeout(500); pr = api('db.get', s['token'], path='progress/' + U).get('result') or {}
        pv = (pr.get('data') or pr).get('vision', {})
        if pv.get('board', {}).get('statement') and (pv.get('pub', {}).get('place', {}).get('bad')): break
    ok('요약 문장 저장됨', pv.get('board', {}).get('statement') == '백억 부자가 되어 가족과 세계를 누비는 나', pv.get('board'))
    ok('깨진 공개 사진 주소를 bad로 기록', WEB + '/nope-broken.jpg' in (pv.get('pub', {}).get('place', {}).get('bad') or []), pv.get('pub'))
    srcs = pg.evaluate("[...document.querySelectorAll('.vban2 img')].map(i=>i.getAttribute('src'))")
    ok('깨진 사진이 화면에 남지 않음', not any('nope-broken' in x for x in srcs), srcs)
    ok('세바시·1위 꿈에 기본 사진', any('art/vb/stage-talk.jpg' in x for x in srcs) and any('art/vb/app-rank1.jpg' in x for x in srcs), srcs)
    ok('기본 사진이 실제로 열림', pg.evaluate("[...document.querySelectorAll('.vban2 img[src*=\"art/vb/\"]')].every(i=>i.complete&&i.naturalWidth>0)"))
    pg.screenshot(path='/tmp/vbphoto_home.png', clip={'x': 0, 'y': 0, 'width': 390, 'height': 460})
    pg.evaluate("document.querySelector('[data-act=view][data-v=me]').click()"); pg.wait_for_timeout(1000)
    pg.evaluate("document.querySelector('[data-act=mybooks]').click()"); pg.wait_for_selector('form[data-form=mybook]', timeout=10000); pg.wait_for_timeout(500)
    t = pg.evaluate("document.querySelector('form[data-form=mybook]').closest('.panel').innerText")
    ok('읽은 책 창: 육각형 독서 없음', not pg.evaluate("!!document.querySelector('form[data-form=mybook]').closest('.panel').querySelector('.axr')") and '고른 읽기' not in t and '국립중앙도서관 분류(KDC)를 먼저' not in t, t[:300])
    ok('읽은 책 창: 추가 양식 그대로', '읽은 책 추가하기' in t)
    ok('읽은 책 창: 책장 없이 사진으로 책 추가하기부터', '꿈을 그리는 서재' not in t and t.strip().replace('읽은 책 추가하기','',1).strip().startswith('사진으로 책 추가하기'), t[:80])
    pg.screenshot(path='/tmp/vbphoto_books.png')
    pg.evaluate("document.querySelector('[data-act=close1]').click()"); pg.wait_for_timeout(500)
    ok('내 서재 육각형은 그대로', pg.evaluate("!!document.querySelector('.hxme .hxb svg')"))
    ok('화면 오류 없음', not errs, errs)
    b.close()
r = api('auth.login', id=U, pw=PW)
if 'result' in r: api('auth.withdraw', r['result']['session']['token'], pw=PW)
print(f'{sum(res)}/{len(res)}'); sys.exit(0 if all(res) else 1)
