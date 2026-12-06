// 11-30 따라 읽기 건너뛰기: 3번 실패 전에는 거부, 그 뒤에는 skip으로 기록하고 숙고 잠금 시작
import { oralOp, OralIO } from '../../supabase/functions/api/oral.ts';
const db = new Map<string, Record<string, unknown>>();
const io: OralIO = {
  read: async (p) => db.has(p) ? { path: p, data: structuredClone(db.get(p)!), owner: 'u', version: 1 } : null,
  write: async (p, d) => { db.set(p, structuredClone(d)); },
};
const M = '저는 허가 가장 기억에 남습니다 두려움을 이겨 내고 스스로 움직였기 때문입니다';
db.set('orals/u_b0', { answers: [0, 1, 2].map((n) => ({ no: n + 1, q: 'q', text: 't', model: M })), scores: {}, at: 1 });
db.set('oralst/u_b0', { uid: 'u', key: 'b0', st: [2, 2, 2], sh: [null, null, null], ans2: [null, null, null], tries: [0, 0, 0], think: 180, thinkMin: 60, at: 1 });
let pass = 0, all = 0;
const ok = (name: string, c: boolean, info: unknown = '') => { all++; if (c) pass++; console.log((c ? 'PASS ' : 'FAIL ') + name + (c ? '' : ' — ' + JSON.stringify(info))); };
const tryOp = async (op: string, b: Record<string, unknown>) => { try { return { r: await oralOp(op, 'u', { key: 'b0', ...b }, io) as Record<string, unknown> }; } catch (e) { return { e: (e as { code?: string }).code }; } };
ok('시도 전 건너뛰기 거부', (await tryOp('oral.shadowSkip', { n: 0 })).e === 'bad_state');
for (let k = 0; k < 2; k++) await tryOp('oral.shadow', { n: 0, text: '전혀 다른 말 오늘 날씨가 좋네요 점심은 김밥', sec: 5 });
ok('2번 실패 뒤에도 거부', (await tryOp('oral.shadowSkip', { n: 0 })).e === 'bad_state');
const f3 = await tryOp('oral.shadow', { n: 0, text: '김밥 김밥 김밥 날씨 날씨', sec: 1 });
ok('3번째 실패는 횟수 알려 줌', f3.r?.ok === false && f3.r?.tries === 3 && f3.r?.skipAt === 3, f3);
const sk = await tryOp('oral.shadowSkip', { n: 0 });
ok('3번 실패 뒤 건너뛰기', sk.r?.ok === true && sk.r?.skip === true && typeof sk.r?.at === 'number', sk);
const st = db.get('oralst/u_b0') as { st: number[]; sh: Record<string, unknown>[] };
ok('상태: 생각하기로 넘어감, skip 기록', st.st[0] === 3 && st.sh[0]?.skip === true && st.sh[0]?.acc === null, st);
ok('다른 질문은 그대로', st.st[1] === 2 && !st.sh[1]);
ok('건너뛴 뒤 다시 건너뛰기 거부', (await tryOp('oral.shadowSkip', { n: 0 })).e === 'bad_state');
const tk = await tryOp('oral.thinkDone', { n: 0 });
ok('건너뛰어도 최소 생각 시간 잠금 유지', tk.e === 'think_lock', tk);
const good = await tryOp('oral.shadow', { n: 1, text: M, sec: 20 });
ok('정상 따라 읽기는 그대로 통과', good.r?.ok === true && (good.r?.acc as number) >= 50, good);
// 12-06: 받아 적은 글자가 전혀 없으면(음성 인식 불가) 한 번 실패한 뒤 바로 건너뛸 수 있다
const e1 = await tryOp('oral.shadow', { n: 2, text: '', sec: 1 });
ok('글자 없는 실패는 skipAt 1', e1.r?.ok === false && e1.r?.tries === 1 && e1.r?.skipAt === 1, e1);
const sk2 = await tryOp('oral.shadowSkip', { n: 2 });
ok('글자 없는 실패 1번 뒤 건너뛰기', sk2.r?.ok === true && sk2.r?.skip === true, sk2);
console.log(`${pass}/${all}`); if (pass !== all) Deno.exit(1);
