# 관리자 유튜브 마크 시험: 관리자는 모든 달에 마크를 보고, 영상이 없는 달은 회색 마크를 눌러 주소를 바로 연결한다. 학생은 영상 없는 달에 마크가 없다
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
PW = 'testpass1234'
def user(uid, birth, grade, gender, nick):
    r = api('auth.login', id=uid, pw=PW)
    if 'result' in r:
        if uid != 'kotang77': api('auth.withdraw', r['result']['session']['token'], pw=PW)
        else: return r['result']['session']
    r = api('auth.signup', id=uid, pw=PW, email=uid + '@ex.com', agreeTerms=True, agreePrivacy=True, birth=birth, grade=grade, nick=nick, gender=gender)
    return r['result']['session'] if 'result' in r else api('auth.login', id=uid, pw=PW)['result']['session']
own = user('kotang77', '1980-01', '아빠', '남자', '관리자')
stu = user('vid_s1', '2012-03', '중1', '여자', '하늘')
api('db.set', own['token'], path='config/videos', data={'map': {'가족': 'https://youtu.be/WS5FeQ_vUCk'}, 'at': 1})
def run(sess, cb):
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox'])
        ctx = b.new_context(viewport={'width': 390, 'height': 844}, locale='ko-KR', service_workers='block'); ctx.add_init_script('window.__002TEST=o=>{Object.assign(window,o)}'); pg = ctx.new_page()
        pg.route('**/cdnjs.cloudflare.com/**', lambda rt: rt.fulfill(body='', content_type='application/javascript'))
        pg.on('pageerror', lambda e: errs.append(str(e)[:200]))
        pg.goto(WEB + '/'); pg.evaluate("s=>localStorage.setItem('002.session',JSON.stringify(s))", sess); pg.goto(WEB + '/'); pg.wait_for_selector('.who', timeout=20000); time.sleep(2.5)
        cb(pg, lambda x: pg.evaluate(x)); b.close()
def adm(pg, J):
    n = J("document.querySelectorAll('.cvmain').length")
    red = J("document.querySelectorAll('.cvmain .ytm:not(.off)').length"); grey = J("document.querySelectorAll('.cvmain .ytm.off').length")
    ok('관리자: 모든 달에 마크(빨강+회색)', n > 0 and red + grey == n, (n, red, grey))
    ok('관리자: 영상 걸린 달은 빨간 마크', red >= 1, red)
    i = J("(()=>{const e=document.querySelector('.cvmain .ytm.off');return e?+e.dataset.i:-1})()")
    J("document.querySelector('.cvmain .ytm.off').click()"); time.sleep(.5)
    ok('회색 마크 → 영상 연결 창', J("!!document.querySelector('#vl-url')"))
    pg.screenshot(path='/tmp/vidlink.png')
    J("document.querySelector('#vl-url').value='아무 글'"); J("document.querySelector('[data-act=vidlinksave]').click()"); time.sleep(.5)
    ok('유튜브 주소가 아니면 저장 안 함', J("!!document.querySelector('#vl-url')"))
    J("document.querySelector('#vl-url').value='https://youtu.be/SIuQ6hA9jkI'"); J("document.querySelector('[data-act=vidlinksave]').click()"); time.sleep(1.2)
    m = api('db.get', own['token'], path='config/videos')['result']['data']['map']
    ok('저장: 그 키워드에 주소, 기존 주소 유지', 'https://youtu.be/SIuQ6hA9jkI' in m.values() and m.get('가족') == 'https://youtu.be/WS5FeQ_vUCk', m)
    ok('저장 후 그 달 마크가 빨강', J(f"!!document.querySelector('.cv[data-i=\"{i}\"] .ytm:not(.off)')") or J(f"(()=>{{const e=[...document.querySelectorAll('.cvmain .ytm:not(.off)')];return e.length>={red+1}}})()"))
    ok('빨간 마크는 유튜브로 열림', J("(()=>{const a=document.querySelector('.cvmain a.ytm');return !!a&&/youtube\\.com\\/watch\\?v=/.test(a.href)&&a.target==='_blank'})()"))
def st(pg, J):
    ok('학생: 회색 마크 없음', J("document.querySelectorAll('.ytm.off').length") == 0)
run(own, adm); run(stu, st)
api('db.set', own['token'], path='config/videos', data={'map': {}, 'at': 2})
ok('화면 오류 없음', not errs, errs)
print(f"{sum(res)}/{len(res)}"); sys.exit(0 if all(res) else 1)
