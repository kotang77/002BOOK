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
U = 'planv01'
r = api('auth.login', id=U, pw='testpass1234')
if 'result' in r: api('auth.withdraw', r['result']['session']['token'], pw='testpass1234')
s = api('auth.signup', id=U, pw='testpass1234', email=U + '@ex.com', agreeTerms=True, agreePrivacy=True, birth='2010-01', grade='중1', nick=U, gender='여')['result']['session']
sv = {k: {'fun': 4, 'diff': 3, 'again': 4} for k in ['b0:book', 'b0:m1', 'b0:m2', 'b1:book', 'b1:m1', 'b1:m2']}
api('db.set', s['token'], path='progress/' + U, data={'done': {k: 1 for k in sv}, 'survey': sv, 'notes': {}, 'qs': {}, 'evalLog': [], 'drafts': {}, 'picks': {}})
def prog(): return api('db.get', s['token'], path='progress/' + U)['result']['data']
def wait(f, n=60):
    for _ in range(n):
        try:
            if f(): return True
        except Exception: pass
        time.sleep(.25)
    return False
TTS = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'flow.py'), encoding='utf-8').read().split("TTS='''")[1].split("'''")[0]
# 화면의 AI 호출을 가로채는 가짜 응답. window.__calls에 보낸 지시문을 모은다
STUB = r"""
window.__calls=[];window.__mode={};
const EV=(o)=>Object.assign({offTopic:false,praise:'잘했어요',progress:'좋아졌어요',unreadable:[],scores:{'작품 이해와 활용':4,'주장과 근거':3,'구성':3,'표현':4,'어문 규범':2,'생각의 깊이':3},process:{plan:'충실',note:'계획을 따랐어요'},scoreWhy:{},comment:'',paragraphs:'',paraReview:[],strengths:['a'],improvements:['띄어쓰기를 고쳐요'],tags:['띄어쓰기'],cumulative:'',marks:[],teacher:'좋아요',models:[]},o);
const __raw=async(p,o)=>{window.__calls.push(p);const it=items()[0];
  if(p.includes('후보 주제어'))return window.__mode.nometa?{x:1}:{works:[{id:'책',summary:'주인공이 가족과 부딪치며 스스로 서는 법을 배운다. 가족의 의미를 묻는다.',entities:['가나다라','마바사']},{id:'영화 ①',summary:'아버지가 가족을 지키려고 애쓴다. 가족의 의미와 희생을 보여 준다.',entities:['아자차카']},{id:'영화 ②',summary:'주인공이 가족과 함께하는 삶에서 가족의 의미를 깨닫는다.',entities:['타파하하']}],themes:['가족의 의미','어른의 책임']};
  if(p.includes('정확히 3개를 출제'))return [{q:'「'+PX.tt(it.book)+'」과 「'+PX.tt(it.m1)+'」에서 가족의 의미를 비교하고 논하시오. (800자 내외)',from:['책','영화 ①']},{q:'두 작품의 주인공이 공동체를 대하는 태도를 비교하고 논하시오. (800자 내외)',from:['책','영화 ②']},{q:'「'+PX.tt(it.book)+'」, 「'+PX.tt(it.m1)+'」, 「'+PX.tt(it.m2)+'」을 관통하는 가족의 의미를 논하시오. (1000자 내외)',from:['책','영화 ①','영화 ②']}];
  if(p.includes('근거가 약하다'))return [{n:2,q:'「'+PX.tt(it.book)+'」과 「'+PX.tt(it.m2)+'」의 주인공이 가족의 의미를 깨닫는 과정을 비교하고 논하시오. (800자 내외)'}];
  if(p.includes('검증에 실패'))return p.includes('"ok"')?[{id:(p.match(/id:(e\d+)/)||[])[1],ok:true}]:[...p.matchAll(/id:(e\d+)/g)].map(m=>({id:m[1],recur:true}));
  if(p.includes('20년 넘게')){
    if(p.includes('[1차 오류 해소 판정]')){const ids=[...p.matchAll(/id:(e\d+)/g)].map(m=>m[1]);return EV({transcript:window.__t2,spelling:[],sentences:[],fixed:ids.slice(0,-1).map(id=>({id,ok:true}))})}
    const base={transcript:window.__t1,spelling:[{orig:'됬다고',fix:'되었다고',why:''},{orig:'줄수있다',fix:'줄 수 있다',why:''}],sentences:[{orig:'그래서 가족은 중요하다 왜냐하면 가족이 없으면 힘들기 때문에 가족은 소중하다.',grade:'고침',type:'긴 문장',why:'',fix:'가족은 중요하다.'},{orig:'나는 어른이 됬다고 생각한다.',grade:'잘함',why:'',fix:''}]};
    if(p.includes('[지속 오류 확인]')){const ids=[...p.matchAll(/id:(e\d+)/g)].map(m=>m[1]);base.spelling=[{orig:'갈수있다',fix:'갈 수 있다',why:''}];base.sentences=[];base.recur=ids.slice(0,1).map(id=>({id,recur:false}))}
    return EV(base)}
  return {}};
/* 첨삭은 서버가 채점·저장한다: 가짜 AI 답을 서버에 실어 보내고 서버가 저장한 기록을 받는다 */
S.sample.json=async(p,o)=>{const ev=await __raw(p,o);if(o&&o.grade){const r=await window.__002.server.call('ai.sample',{messages:[{role:'user',content:p}],grade:o.grade,fakeText:JSON.stringify(ev)});if(window.__drop){window.__drop=0;window.__dropped=1;throw {code:'network'}}return r.graded}return ev};0
"""
T1 = '나는 어른이 됬다고 생각한다. 주인공은 가족을 도와 줄수있다. 그래서 가족은 중요하다 왜냐하면 가족이 없으면 힘들기 때문에 가족은 소중하다.'
PAD = ' 이 책을 읽고 나는 가족과 이웃이 서로를 지키는 마음이 얼마나 큰 힘이 되는지 다시 생각하게 되었다. 영화 속 아버지도 아들을 위해 끝까지 웃음을 잃지 않았다. 두 작품은 모두 가족이 함께 견디는 힘을 보여 준다. 나도 내 가족과 이웃을 먼저 돌보는 사람이 되고 싶다. 작은 실천이 쌓이면 공동체가 단단해진다고 믿는다. 물론 가족이 늘 옳은 것은 아니어서 서로 부딪칠 때도 있다. 그럴 때일수록 먼저 이야기를 듣고 마음을 헤아리는 태도가 필요하다. 그래서 나는 앞으로 일주일에 한 번 가족과 저녁을 먹으며 서로의 하루를 나누겠다.'
T1 += PAD
T2 = '나는 어른이 되었다고 생각한다. 주인공은 가족을 도와 줄수있다. 가족은 중요하다. 가족이 없으면 힘들기 때문이다.' + PAD
with sync_playwright() as p:
    b = p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox'])
    ctx = b.new_context(viewport={'width': 390, 'height': 844}, locale='ko-KR', service_workers='block'); ctx.add_init_script(TTS); ctx.add_init_script('window.__002TEST=o=>{Object.assign(window,o)}'); pg = ctx.new_page()
    pg.route('**/cdnjs.cloudflare.com/**', lambda rt: rt.fulfill(body='', content_type='application/javascript'))
    pg.on('pageerror', lambda e: errs.append(str(e)[:200]))
    pg.goto(WEB + '/'); pg.evaluate("s=>localStorage.setItem('002.session',JSON.stringify(s))", s); pg.goto(WEB + '/'); pg.wait_for_selector('.who', timeout=20000); time.sleep(1)
    J = lambda x, *a: pg.evaluate(x, *a)
    J(STUB); J("([a,b])=>{window.__t1=a;window.__t2=b}", [T1, T2])
    # 시험 고정: 1번 달은 '가족' 주제(순례주택), 2번 달은 '비전'(누가 내 치즈를…) — 계획표 순서가 바뀌어도 같은 조건으로 시험
    J("()=>{const c=S.course,a=c.findIndex(x=>/순례주택/.test(x.book)),b=c.findIndex(x=>/치즈/.test(x.book));const A=c[a],B=c[b];c.splice(0,0);const r=c.filter((x,i)=>i!==a&&i!==b);S.course=[Object.assign({},A,{g:'중1',m:'3월'}),Object.assign({},B,{g:'중1',m:'4월'})].concat(r);render()}")
    J("document.querySelector('[data-act=month][data-i=\"0\"]').click()"); time.sleep(.8)
    J("document.querySelector('[data-act=stab][data-v=essay]').click()")
    ok('질문 3개 생성', wait(lambda: len(prog().get('qs', {}).get('b0', {}).get('shown', [])) == 3))
    ok('계획 전에는 칩이 버튼이 아님', J("!document.querySelector('.esub button')"))
    J("()=>{S.essayDraft.i=0;S.essayDraft.q=0;const P=prepOf(0);P.qDone=true;P.roadDone=true;P.road={claim:'낡은 것을 버려야 용기가 생긴다는 데 찬성한다',r1:'허는 빈 창고를 떠나 새 치즈를 찾았다',r2:'칼은 집을 떠나며 모험을 시작했다',counter:''};render()}"); time.sleep(.4)
    ok('쓰기 단계에서 계획 칩이 버튼', J("(()=>{const b=document.querySelector('.esub button[data-act=esplanv]');return !!b&&/계획/.test(b.textContent)&&b.getAttribute('aria-expanded')==='false'})()"))
    ok('누르기 전에는 계획이 접혀 있음', J("!document.querySelector('#es-planv')"))
    J("document.querySelector('.esub button[data-act=esplanv]').click()"); time.sleep(.3)
    ok('누르면 내 계획이 칩 아래에 펼쳐짐', J("(()=>{const e=document.querySelector('#es-planv');return !!e&&e.getBoundingClientRect().height>60&&/새 치즈를 찾았다/.test(e.textContent)&&document.querySelector('.esub button').getAttribute('aria-expanded')==='true'})()"))
    ok('칩 누르기 좋은 크기(36px 이상)', J("document.querySelector('.esub button').getBoundingClientRect().height>=36"))
    pg.screenshot(path='/tmp/planv.png')
    J("document.querySelector('.esub button[data-act=esplanv]').click()"); time.sleep(.3)
    ok('다시 누르면 접힘', J("!document.querySelector('#es-planv')"))
    ok('화면 오류 없음', not errs, errs)
    b.close()
print(f"{sum(res)}/{len(res)}"); sys.exit(0 if all(res) else 1)
