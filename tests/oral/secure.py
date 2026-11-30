# 11-29: 로그인 잠금·메일 횟수 제한·공용 자료 쓰기 권한·논술 점수 보호·독서모임 흐름 (서버만 시험)
import json, os, time, urllib.request
API = 'http://localhost:8000'; N = [0, 0]
def ok(name, cond, info=''):
    N[1] += 1; N[0] += 1 if cond else 0; print(('PASS ' if cond else 'FAIL ') + name + ('' if cond else ' — ' + str(info)[:300]))
def api(op, tok=None, **kw):
    h = {'content-type': 'application/json'}
    if tok: h['x-session'] = tok
    r = urllib.request.Request(API, data=json.dumps({'op': op, **kw}).encode(), headers=h, method='POST')
    try: return json.loads(urllib.request.urlopen(r).read())
    except urllib.error.HTTPError as e: return json.loads(e.read())
def mk(uid, grade='중1', birth='2010-01'):
    r = api('auth.login', id=uid, pw='testpass1234')
    if 'result' not in r: r = api('auth.signup', id=uid, pw='testpass1234', email=uid + '@ex.com', agreeTerms=True, agreePrivacy=True, birth=birth, grade=grade, nick=uid, gender='여')
    return r['result']['session']['token']
U = 'sec' + str(int(time.time()) % 100000)
A = mk('kotang77', '부모', '1980-01'); S1 = mk(U + 'a'); S2 = mk(U + 'b')
code = lambda r: (r.get('error') or {}).get('code')
w = api('db.get', S1, path='alerts/' + U + 'a_welcome').get('result') or {}
ok('가입하면 002BOOK 이야기 알림 한 건', '독서수업을' in (w.get('data') or {}).get('text', '') and '시간들이' in w['data']['text'], w)
# 로그인 5회 잠금
for _ in range(5): r = api('auth.login', id=U + 'b', pw='wrong-pass')
ok('비밀번호 5번 틀림까지는 bad_password', code(r) == 'bad_password', r)
r = api('auth.login', id=U + 'b', pw='testpass1234'); ok('여섯 번째부터 잠김(맞는 비밀번호도)', code(r) == 'locked', r)
# 메일 하루 5통
rs = [api('auth.findId', email=U + 'a@ex.com') for _ in range(6)]
ok('아이디 찾기 메일 5통까지', all('result' in x for x in rs[:5]) and code(rs[5]) == 'rate_limited', rs[5])
# 공용 자료
ok('회원은 학습 자료를 못 씀', code(api('db.set', S1, path='guides/x1', data={'data': {}})) == 'permission_denied')
ok('회원은 작품 정보를 못 씀', code(api('db.set', S1, path='info/x1', data={'a': 1})) == 'permission_denied')
ok('회원은 함께 쓰는 표지를 못 씀', code(api('db.set', S1, path='covers/x1', data={'img': 'data:x', 'by': U + 'a'})) == 'permission_denied')
ok('관리자는 함께 쓰는 표지를 씀', 'result' in api('db.set', A, path='covers/x1', data={'img': 'data:x', 'by': 'kotang77'}))
ok('회원 표지는 본인 것으로 저장', 'result' in api('db.set', S1, path='covers/' + U + 'a_x2', data={'img': 'data:y', 'by': U + 'a', 'priv': True}))
c1 = [x['id'] for x in api('db.query', S1, collection='covers')['result']]; c2 = [x['id'] for x in api('db.query', mk(U + 'c'), collection='covers')['result']]
ok('내 표지는 나만 봄', U + 'a_x2' in c1 and U + 'a_x2' not in c2 and 'x1' in c2, (c1, c2))
# 논술 점수 보호
ok('회원은 첨삭 기록을 직접 못 만듦', code(api('db.set', S1, path='evals/' + U + 'a_b0', data={'total': 100})) == 'permission_denied')
EV = {'offTopic': False, 'transcript': '글', 'scores': {'작품 이해와 활용': 3, '주장과 근거': 3, '구성': 3, '표현': 3, '어문 규범': 3, '생각의 깊이': 3}, 'improvements': ['a']}
r = api('ai.sample', S1, messages=[{'role': 'user', 'content': 'x'}], grade={'key': 'b0', 'round': 1, 'meta': {'question': 'q', 'title': 't'}}, fakeText=json.dumps(EV, ensure_ascii=False))
g = (r.get('result') or {}).get('graded') or {}
ok('서버가 채점해 저장(70점)', g.get('total') == 70 and g.get('srv') == 1, r)
bad = dict(g); bad['total'] = 100
ok('점수를 고쳐 쓰면 거절', code(api('db.set', S1, path='evals/' + U + 'a_b0', data=bad)) == 'permission_denied')
good = dict(g); good['errs'] = [1]
ok('점수 밖의 기록은 덧붙일 수 있음', 'result' in api('db.set', S1, path='evals/' + U + 'a_b0', data=good))
ro = dict(g); ro['scores'] = dict(reversed(list(g['scores'].items()))); ro['levels'] = dict(reversed(list(g['levels'].items())))
ok('점수 칸 순서만 달라도 받아 줌(실서버 DB는 키 순서를 바꿈)', 'result' in api('db.set', S1, path='evals/' + U + 'a_b0', data=ro))
EVH = dict(EV); EVH['scores'] = {'작품 이해와 활용': 3.5, '주장과 근거': 2.5, '구성': 3, '표현': 2, '어문 규범': 4, '생각의 깊이': 2.5}
rh = ((api('ai.sample', S1, messages=[{'role': 'user', 'content': 'x'}], grade={'key': 'b3', 'round': 1, 'meta': {}}, fakeText=json.dumps(EVH, ensure_ascii=False)).get('result') or {}).get('graded') or {})
ok('예전 방식(단계 0.5 단위)도 읽음: 62·77, 총점 69', rh.get('levels', {}).get('주장과 근거') == 2 and rh.get('scores', {}).get('주장과 근거') == 62 and rh['scores'].get('작품 이해와 활용') == 77 and rh.get('total') == 69, (rh.get('scores'), rh.get('total')))
EVP = dict(EV); EVP['scores'] = {'작품 이해와 활용': 74, '주장과 근거': 66, '구성': 71, '표현': 58, '어문 규범': 83, '생각의 깊이': 49}
rp = ((api('ai.sample', S1, messages=[{'role': 'user', 'content': 'x'}], grade={'key': 'b4', 'round': 1, 'meta': {}}, fakeText=json.dumps(EVP, ensure_ascii=False)).get('result') or {}).get('graded') or {})
ok('1점 단위 점수: 영역 점수 그대로, 단계는 점수대, 가중 총점 68', rp.get('scores') == EVP['scores'] and rp.get('levels') == {'작품 이해와 활용': 3, '주장과 근거': 3, '구성': 3, '표현': 2, '어문 규범': 4, '생각의 깊이': 2} and rp.get('total') == 68, (rp.get('scores'), rp.get('levels'), rp.get('total')))
PA = mk(U + 'p', '엄마', '1982-01')
mp = (api('db.get', S1, path='members/' + U + 'p').get('result') or {}).get('data') or {}
ms = (api('db.get', S1, path='members/' + U + 'b').get('result') or {}).get('data') or {}
ok('다른 회원에게 성인 여부만 알림(학년은 숨김)', mp.get('adult') is True and 'grade' not in mp and 'adult' not in ms, (mp, ms))
# 독서모임
cid = U + 'a_c1'
ok('바로 승인 상태로는 못 만듦', code(api('db.set', S1, path='clubs/' + cid, data={'name': 'n', 'owner': U + 'a', 'status': 'approved'})) == 'permission_denied')
ok('개설 신청', 'result' in api('db.set', S1, path='clubs/' + cid, data={'name': '고전 읽기', 'owner': U + 'a', 'ownerNick': 'a', 'cap': 4, 'topic': 't', 'plan': 'p', 'status': 'pending', 'n': 1, 'at': 1}))
ok('심사 중 모임은 남에게 안 보임', api('db.get', S2 if False else mk(U + 'c'), path='clubs/' + cid).get('result') is None)
ok('신청자는 스스로 승인 못 함', code(api('db.update', S1, path='clubs/' + cid, data={'status': 'approved'})) == 'permission_denied')
C3 = mk(U + 'c'); mid = cid + '_' + U + 'c'
ok('승인 전에는 가입 신청 못 함', code(api('db.set', C3, path='clubmem/' + mid, data={'club': cid, 'owner': U + 'a', 'uid': U + 'c', 'nick': 'c', 'status': 'pending'})) == 'permission_denied')
ok('관리자 승인', 'result' in api('db.update', A, path='clubs/' + cid, data={'status': 'approved'}))
ok('바로 멤버로는 못 들어감', code(api('db.set', C3, path='clubmem/' + mid, data={'club': cid, 'owner': U + 'a', 'uid': U + 'c', 'nick': 'c', 'status': 'member'})) == 'permission_denied')
ok('가입 신청', 'result' in api('db.set', C3, path='clubmem/' + mid, data={'club': cid, 'owner': U + 'a', 'uid': U + 'c', 'nick': 'c', 'status': 'pending'}))
ok('신청자는 스스로 멤버가 못 됨', code(api('db.update', C3, path='clubmem/' + mid, data={'status': 'member'})) == 'permission_denied')
ok('모임 관리자가 승인', 'result' in api('db.update', S1, path='clubmem/' + mid, data={'status': 'member'}))
ok('멤버 상태 확인', api('db.get', C3, path='clubmem/' + mid)['result']['data']['status'] == 'member')
# 11-30 가족: 성인 보호자 ↔ 학생만
fa, fb = U + 'a', U + 'b'
ok('학생이 다른 학생의 부모로 가족 요청 못 함', code(api('db.set', S1, path='family/' + fa + '__' + fb, data={'parent': fa, 'child': fb, 'status': 'pending', 'at': 1})) == 'permission_denied')
ok('학생이 자기를 부모로 적은 요청을 받아도 수락 불가(만들기부터 막힘)', api('db.get', S2, path='family/' + fa + '__' + fb).get('result') is None)
P1 = mk(U + 'm', '엄마', '1980-01')
ok('엄마 → 학생 가족 요청', 'result' in api('db.set', P1, path='family/' + U + 'm__' + fb, data={'parent': U + 'm', 'child': fb, 'status': 'pending', 'at': 1}))
ok('학생이 수락', 'result' in api('db.update', S2, path='family/' + U + 'm__' + fb, data={'status': 'accepted'}))
ok('보호자는 자녀 진도를 읽음', 'result' in api('db.get', P1, path='progress/' + fb) and code(api('db.get', P1, path='progress/' + fb)) is None)
ok('엄마가 다른 엄마를 자녀로 못 맺음', code(api('db.set', P1, path='family/' + U + 'm__kotang77', data={'parent': U + 'm', 'child': 'kotang77', 'status': 'pending', 'at': 1})) == 'permission_denied')
print(f'{N[0]}/{N[1]}'); raise SystemExit(0 if N[0] == N[1] else 1)
