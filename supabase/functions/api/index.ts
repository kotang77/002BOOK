// 002BOOK 서버 API (Supabase Edge Function)
// 배포: supabase functions deploy api --no-verify-jwt
import {
  ADMIN_ID, cors, env, escHtml, fail, HttpErr, mailShell, pbkdf2, randHex, randToken, safeEq, sb, sendMail, sha256hex, SITE, tempPassword,
} from './lib.ts';
import { canRead, canWrite, Ctx, famPairOk, redact, Row, sanitize } from './rules.ts';
import { sampleAI } from './ai.ts';
import { payConfirm, payPlans, payReady } from './pay.ts';
import { addSub, pushTo, removeSub, vapid } from './push.ts';
import { checkKey, oralOp } from './oral.ts';
import { bookOp } from './books.ts';
import { artOp, picsOp } from './media.ts';
import { ottOp } from './ott.ts';

const SESSION_DAYS = 60;
const PBKDF2_ITER = 120000;
const MAX_DOC = 2_500_000;
const ID_RE = /^[a-z0-9_-]{3,20}$/;
const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const GUARDIAN_AGE = 14;

/* ================================================================
 * 세션
 * ================================================================ */
async function getCtx(req: Request): Promise<Ctx> {
  const t = req.headers.get('x-session');
  if (!t) return { uid: null, admin: false };
  const { data } = await sb.from('sessions').select('uid, expires_at').eq('token_hash', await sha256hex(t)).maybeSingle();
  if (!data || new Date(data.expires_at) < new Date()) return { uid: null, admin: false };
  return { uid: data.uid, admin: await isAdm(data.uid) };
}
/* 관리자: 최고 관리자(ADMIN_ID) + 최고 관리자가 추가한 관리자(sys/admins, 서버만 읽음). 30초 동안 기억한다 */
let ADM: { at: number; ids: Set<string> } | null = null;
async function adminIds(fresh = false) {
  if (!fresh && ADM && Date.now() - ADM.at < 30000) return ADM.ids;
  const r = await readRow('sys/admins');
  ADM = { at: Date.now(), ids: new Set<string>([ADMIN_ID, ...(((r?.data?.ids as string[]) ?? []).map(String))]) };
  return ADM.ids;
}
async function isAdm(uid: string | null) { return !!uid && (uid === ADMIN_ID || (await adminIds()).has(uid)); }
const needOwner = (ctx: Ctx) => { need(ctx); if (ctx.uid !== ADMIN_ID) fail('forbidden', '최고 관리자만 할 수 있어요.', 403); };
const need = (ctx: Ctx) => { if (!ctx.uid) fail('unauthenticated', '다시 로그인해 주세요.', 401); return ctx.uid!; };
const needAdmin = (ctx: Ctx) => { need(ctx); if (!ctx.admin) fail('forbidden', '관리자만 할 수 있어요.', 403); };

async function newSession(uid: string, ua: string | null) {
  const token = randToken();
  await sb.from('sessions').insert({
    token_hash: await sha256hex(token), uid, user_agent: (ua ?? '').slice(0, 200),
    expires_at: new Date(Date.now() + SESSION_DAYS * 864e5).toISOString(),
  });
  return { token, uid, admin: await isAdm(uid), owner: uid === ADMIN_ID };
}

/* ================================================================
 * 문서 도우미
 * ================================================================ */
const norm = (p: string) => String(p ?? '').replace(/^\/+|\/+$/g, '');
function splitPath(p: string) {
  const path = norm(p); const segs = path.split('/');
  if (segs.length < 2 || segs.length % 2 || segs.some((s) => !s || s.length > 300)) fail('bad_path', '잘못된 경로예요.');
  return { path, parent: segs.slice(0, -1).join('/'), id: segs[segs.length - 1] };
}
async function readRow(path: string): Promise<Row | null> {
  const { data } = await sb.from('docs').select('*').eq('path', path).maybeSingle();
  return (data as Row) ?? null;
}
async function writeRow(path: string, data: Record<string, unknown>, owner: string | null, prev: Row | null) {
  const s = JSON.stringify(data);
  if (s.length > MAX_DOC) fail('too_large', '저장할 내용이 너무 커요. 사진 크기를 줄여 주세요.', 413);
  const { parent, id } = splitPath(path);
  const row = { path, parent, id, data, owner: prev?.owner ?? owner, version: (prev?.version ?? 0) + 1, updated_at: new Date().toISOString() };
  const { error } = await sb.from('docs').upsert(row);
  if (error) fail('db_error', '저장하지 못했어요.', 500, error.message);
  return { version: row.version, updated_at: row.updated_at };
}
const isObj = (v: unknown): v is Record<string, unknown> => !!v && typeof v === 'object' && !Array.isArray(v);
function deepMerge(a: Record<string, unknown>, b: Record<string, unknown>) {
  const o: Record<string, unknown> = { ...a };
  for (const k of Object.keys(b)) o[k] = isObj(o[k]) && isObj(b[k]) ? deepMerge(o[k] as Record<string, unknown>, b[k] as Record<string, unknown>) : b[k];
  return o;
}
function applyUpdate(a: Record<string, unknown>, upd: Record<string, unknown>) {
  const o = structuredClone(a);
  for (const [k, v] of Object.entries(upd)) {
    const ks = k.split('.'); let cur = o as Record<string, unknown>;
    for (let i = 0; i < ks.length - 1; i++) { if (!isObj(cur[ks[i]])) cur[ks[i]] = {}; cur = cur[ks[i]] as Record<string, unknown>; }
    if (v === null && ks.length > 1) delete cur[ks[ks.length - 1]]; else cur[ks[ks.length - 1]] = v;
  }
  return o;
}
const getField = (d: Record<string, unknown>, f: string) => f.split('.').reduce<unknown>((o, k) => (isObj(o) ? (o as Record<string, unknown>)[k] : undefined), d);
function test(v: unknown, op: string, x: unknown) {
  switch (op) {
    case '==': return v === x; case '!=': return v !== x;
    case '<': return (v as number) < (x as number); case '<=': return (v as number) <= (x as number);
    case '>': return (v as number) > (x as number); case '>=': return (v as number) >= (x as number);
    case 'in': return Array.isArray(x) && x.includes(v); case 'not-in': return Array.isArray(x) && !x.includes(v);
    case 'array-contains': return Array.isArray(v) && v.includes(x);
    case 'array-contains-any': return Array.isArray(v) && Array.isArray(x) && x.some((y) => v.includes(y));
    default: return false;
  }
}
const outRow = (r: Row) => ({ id: r.id, data: r.data, version: r.version, updated_at: r.updated_at });

/* ================================================================
 * 플랜 (유료·정지) — config/plans 문서
 * ================================================================ */
async function plans() {
  const r = await readRow('config/plans');
  const d = (r?.data ?? {}) as { paid?: Record<string, { at: number; until?: number }>; blocked?: Record<string, unknown> };
  return { row: r, paid: d.paid ?? {}, blocked: d.blocked ?? {} };
}
async function isPaid(uid: string) {
  if (await isAdm(uid)) return true;
  const p = await plans(); const e = p.paid[uid];
  if (!e) return false;
  if (e.until && e.until < Date.now()) {       // 이용 기간이 끝나면 자동으로 무료회원
    const paid = { ...p.paid }; delete paid[uid];
    await writeRow('config/plans', { ...(p.row?.data ?? {}), paid }, ADMIN_ID, p.row);
    const s = await readRow('subs/' + uid);
    if (s) await writeRow('subs/' + uid, { ...s.data, status: 'ended', endedAt: Date.now() }, uid, s);
    return false;
  }
  return true;
}

/* ================================================================
 * 계정
 * ================================================================ */
async function hashNew(pw: string) { const salt = randHex(16); return { pw_salt: salt, pw_hash: await pbkdf2(pw, salt, PBKDF2_ITER), pw_algo: 'pbkdf2' }; }
async function checkPw(acc: { pw_hash: string; pw_salt: string; pw_algo: string }, pw: string) {
  return safeEq(await pbkdf2(pw, acc.pw_salt, PBKDF2_ITER), acc.pw_hash);
}
async function account(id: string) {
  const { data } = await sb.from('accounts').select('*').eq('id', id).maybeSingle();
  return data;
}
function ageFrom(birth: string) {
  const m = /^(\d{4})-(\d{2})$/.exec(String(birth ?? ''));
  if (!m) return null;
  const y = +m[1], mo = +m[2], now = new Date(Date.now() + 9 * 3600e3);
  let a = now.getUTCFullYear() - y; if (now.getUTCMonth() + 1 < mo) a--;
  return a >= 0 && a < 120 ? a : null;
}
async function guardianMail(id: string, nick: string, gName: string, gEmail: string) {
  const token = randToken();
  const { data: acc } = await sb.from('accounts').select('guardian_consent').eq('id', id).single();
  await sb.from('accounts').update({ guardian_consent: { ...(acc?.guardian_consent ?? {}), status: 'pending', name: gName, email: gEmail, token_hash: await sha256hex(token), requested_at: Date.now() } }).eq('id', id);
  const link = `${SITE}/guardian.html?t=${encodeURIComponent(token)}`;
  await sendMail(gEmail, '[002BOOK] 자녀 회원가입 동의 요청', mailShell('보호자 동의 요청',
    `<p>${escHtml(gName)} 님, 안녕하세요.</p><p>자녀(닉네임 <b>${escHtml(nick)}</b>, 아이디 <b>${escHtml(id)}</b>)가 002BOOK 가입을 신청했어요.
     만 14세 미만 아동의 개인정보 수집에는 「개인정보 보호법」 제22조의2에 따라 법정대리인의 동의가 필요해요.</p>
     <p>수집 항목: 아이디, 닉네임, 이메일, 거주지역(시·도), 학년, 성별, 출생 연월, 독서·논술·구술 기록<br>이용 목적: 독서·영화 학습 서비스와 AI 첨삭 제공<br>보관 기간: 회원 탈퇴 시까지 (탈퇴 즉시 삭제)</p>
     <p><a href="${SITE}/privacy.html" style="color:#8A5024">개인정보처리방침 전문 보기</a></p>
     <p style="margin:22px 0"><a href="${link}" style="background:#3E2F26;color:#FBF6EC;padding:10px 18px;border-radius:8px;text-decoration:none">동의 내용 확인하기</a></p>
     <p style="font-size:13px;color:#6F6155">링크를 열면 동의 내용을 확인하고 [동의] 또는 [동의하지 않음]을 고를 수 있어요. 링크는 7일 동안 쓸 수 있어요.</p>
     <p style="font-size:13px;color:#6F6155">동의하지 않으시면 이 메일을 무시해 주세요. 7일 뒤 신청이 자동으로 지워져요.</p>`));
}

const WELCOME = `한 권의 책과 두 편의 영화, 아이와 함께 읽는 시간

시작 · 두 아들과 초등학교 4학년부터 고등학교 1학년까지 함께 독서 수업을 했습니다
지금 · 그 두 아들이 이제 어엿한 대학생이 되었습니다
이유 · 막내딸이 중학생이 되며, 독서수업을 더 체계적이고 효율적으로 이어 가려고 만들었습니다
함께 · 같은 책을 읽고 같은 영화를 보며 나눈 시간들이 아이에게는 훌륭한 밑거름, 부모에게는 아름다운 추억이 되기를
기록 · 자라며 만난 좋은 책의 아름다운 구절을 모으고, 이어지는 영화로 생각의 힘을 차곡차곡 정리합니다

행복한 사람으로 자라기를 바라며 · 영원이북 드림`;
async function signup(req: Request, b: Record<string, unknown>) {
  const id = String(b.id ?? '').trim().toLowerCase();
  const pw = String(b.pw ?? '');
  const email = String(b.email ?? '').trim().slice(0, 120);
  if (!ID_RE.test(id)) fail('bad_id', '아이디는 영문 소문자와 숫자로 3~20자여야 해요.');
  if (pw.length < 8) fail('weak_password', '비밀번호는 8자 이상이어야 해요.');
  if (!EMAIL_RE.test(email)) fail('bad_email', '이메일 주소를 정확히 적어 주세요.');
  if (!b.agreeTerms || !b.agreePrivacy) fail('need_agree', '이용약관과 개인정보 수집·이용에 동의해 주세요.');
  const age = ageFrom(String(b.birth ?? ''));
  if (age === null) fail('bad_birth', '태어난 연도와 월을 골라 주세요.');
  const minor = age! < GUARDIAN_AGE;
  const gName = String(b.guardianName ?? '').trim().slice(0, 30), gEmail = String(b.guardianEmail ?? '').trim().slice(0, 120);
  if (minor && (!gName || !EMAIL_RE.test(gEmail))) fail('need_guardian', '만 14세 미만은 보호자 이름과 이메일이 필요해요.');
  if (minor && gEmail.toLowerCase() === email.toLowerCase()) fail('need_guardian', '보호자 이메일은 본인 이메일과 달라야 해요.');
  if (await account(id) || await readRow('members/' + id)) fail('id_taken', '이미 있는 아이디예요. 다른 아이디를 써 주세요.');
  const { data: dupe } = await sb.from('accounts').select('id').ilike('email', email).maybeSingle();
  if (dupe) fail('email_taken', '이미 가입한 이메일이에요. 아이디 찾기를 이용해 주세요.');

  const h = await hashNew(pw);
  const { error } = await sb.from('accounts').insert({ id, email, ...h, guardian_consent: minor ? { status: 'pending' } : null });
  if (error) fail('id_taken', '이미 있는 아이디예요. 다른 아이디를 써 주세요.');
  const str = (k: string, n: number) => String(b[k] ?? '').trim().slice(0, n);
  const member = {
    id, nick: str('nick', 12) || id, region: str('region', 10), grade: str('grade', 6) || '중1', gradeEtc: str('gradeEtc', 10), gender: str('gender', 4),
    bio: str('bio', 40), buddy: str('buddy', 10), buddyAv: str('buddyAv', 20), buddyImg: String(b.buddyImg ?? '').slice(0, 60000),
    email, birth: String(b.birth), mode: 'base', prefs: {}, pub: {}, at: Date.now(), agreedAt: Date.now(), policyVersion: env('POLICY_VERSION', '2026-12-01'),
    marketing: !minor && !!b.agreeMarketing, aiNoticeAt: Date.now(), theme: b.theme === 'sky' ? 'sky' : 'cream',
  };
  await writeRow('members/' + id, member, id, null);
  // 11-29 사용자 지시: 가입하면 '002BOOK 이야기'를 첫 알림으로 한 번 보낸다(앱 알림 창에 보임)
  try { await writeRow('alerts/' + id + '_welcome', { to: id, from: '002book', fromNick: '영원이북', title: '002BOOK 이야기', text: WELCOME, at: Date.now() }, ADMIN_ID, null); } catch { /* 알림이 실패해도 가입은 그대로 */ }
  if (minor) {
    await guardianMail(id, member.nick, gName, gEmail);
    return { pending: 'guardian', member: null, session: null };
  }
  return { member, session: await newSession(id, req.headers.get('user-agent')) };
}

/* ---------- 횟수 제한 (11-29): sys/rl_… 문서에 창(window) 안의 횟수를 센다. sys는 서버만 읽고 쓴다 ---------- */
const DAY = 864e5, LOGIN_MAX = 5, LOGIN_LOCK = 15 * 60e3, MAIL_MAX = 5;
const rlPath = async (key: string) => 'sys/rl_' + (await sha256hex(key)).slice(0, 32);
async function rlPeek(key: string, max: number, win: number) { const r = await readRow(await rlPath(key)); const d = (r?.data ?? {}) as { n?: number; t?: number }; return !!d.t && Date.now() - d.t <= win && (d.n ?? 0) >= max; }
async function rlHit(key: string, max: number, win: number): Promise<boolean> {
  const path = await rlPath(key); const r = await readRow(path); const d = (r?.data ?? {}) as { n?: number; t?: number }; const now = Date.now();
  const fresh = !d.t || now - d.t > win;
  if (!fresh && (d.n ?? 0) >= max) return false;
  await writeRow(path, { n: fresh ? 1 : (d.n ?? 0) + 1, t: fresh ? now : d.t }, ADMIN_ID, r); return true;
}
async function rlClear(key: string) { await sb.from('docs').delete().eq('path', await rlPath(key)); }
/** 메일 종류별 하루 5통(받는 계정·주소 기준). 넘으면 보내지 않는다 */
async function mailOk(kind: string, who: string) { if (!(await rlHit('mail:' + kind + ':' + who.toLowerCase(), MAIL_MAX, DAY))) fail('rate_limited', '오늘은 이 메일을 더 보낼 수 없어요. 내일 다시 해 주세요.', 429); }

async function login(req: Request, b: Record<string, unknown>) {
  const id = String(b.id ?? '').trim().toLowerCase(), pw = String(b.pw ?? '');
  const acc = await account(id);
  if (!acc) fail('no_user', '없는 아이디예요. 아이디를 다시 확인해 주세요.');
  // 비밀번호를 5번 틀리면 15분 동안 잠근다(맞는 비밀번호도 받지 않음)
  if (await rlPeek('login:' + id, LOGIN_MAX, LOGIN_LOCK)) fail('locked', '비밀번호를 5번 틀려 15분 동안 로그인할 수 없어요. 잠시 뒤 다시 하거나 비밀번호 찾기를 이용해 주세요.', 429);
  if (!(await checkPw(acc, pw))) { await rlHit('login:' + id, LOGIN_MAX, LOGIN_LOCK); fail('bad_password', '비밀번호가 맞지 않아요.'); }
  await rlClear('login:' + id);
  if (acc.guardian_consent?.status === 'pending') fail('guardian_pending', '보호자 동의를 기다리고 있어요. 보호자 이메일의 승인 버튼을 눌러 주세요.');
  const p = await plans();
  if (acc.blocked || (id !== ADMIN_ID && p.blocked[id])) fail('blocked', '이용이 정지된 계정이에요. 관리자에게 문의해 주세요.');
  const m = await readRow('members/' + id);
  const member = { ...(m?.data ?? { id, nick: id }), mustChange: acc.must_change };
  delete (member as Record<string, unknown>).pw; delete (member as Record<string, unknown>).salt;
  await isPaid(id);
  return { member, session: await newSession(id, req.headers.get('user-agent')) };
}

/* ================================================================
 * 구글로 가입·로그인 (Google Identity Services ID 토큰)
 * - 앱이 받은 ID 토큰(JWT)을 구글 tokeninfo로 확인한다: 받는 쪽(aud)이 우리 클라이언트 ID인지, 발급자, 만료, 이메일 확인 여부
 * - 구글 계정 ↔ 회원 연결은 sys/google_<sub>, sys/guser_<uid> 에 둔다 (회원은 읽지 못함)
 * - 구글로 처음 온 사람은 추가 정보(아이디·닉네임·학년·태어난 연월·동의)를 받아 가입한다. 만 14세 미만 보호자 동의는 일반 가입과 같다
 * ================================================================ */
type GClaims = { sub: string; email: string; name: string };
async function googleClaims(cred: unknown): Promise<GClaims> {
  const t = String(cred ?? '');
  if (!t || t.length > 4096) fail('bad_google', '구글 로그인 정보를 받지 못했어요. 다시 눌러 주세요.');
  const ids = env('GOOGLE_CLIENT_ID').split(',').map((x) => x.trim()).filter(Boolean);
  let c: Record<string, unknown> | null = null;
  const fake = env('FAKE_GOOGLE');
  if (fake) c = (JSON.parse(fake) as Record<string, Record<string, unknown>>)[t] ?? null;
  else {
    if (!ids.length) fail('google_not_configured', '구글 로그인이 아직 설정되지 않았어요.', 503);
    try {
      const r = await fetch('https://oauth2.googleapis.com/tokeninfo?id_token=' + encodeURIComponent(t), { signal: AbortSignal.timeout(7000) });
      c = r.ok ? await r.json() : null;
    } catch { fail('google_unavailable', '구글 확인이 잠시 안 돼요. 조금 뒤 다시 해 주세요.', 502); }
  }
  if (!c) fail('bad_google', '구글 로그인을 확인하지 못했어요. 다시 눌러 주세요.', 401);
  const aud = String(c!.aud ?? ''), iss = String(c!.iss ?? 'accounts.google.com'), exp = Number(c!.exp ?? 0);
  if (!fake && !ids.includes(aud)) fail('bad_google', '다른 서비스용 구글 로그인이에요.', 401);
  if (!/^(https:\/\/)?accounts\.google\.com$/.test(iss)) fail('bad_google', '구글 로그인을 확인하지 못했어요.', 401);
  if (exp && exp * 1000 < Date.now()) fail('google_expired', '구글 로그인 시간이 지났어요. 구글 버튼을 다시 눌러 주세요.', 401);
  if (String(c!.email_verified) !== 'true') fail('bad_google', '이메일 확인이 끝난 구글 계정만 쓸 수 있어요.', 401);
  const sub = String(c!.sub ?? ''), email = String(c!.email ?? '').trim().slice(0, 120);
  if (!/^\d{5,40}$|^[A-Za-z0-9_-]{2,40}$/.test(sub) || !EMAIL_RE.test(email)) fail('bad_google', '구글 계정 정보를 읽지 못했어요.', 401);
  return { sub, email, name: String(c!.name ?? '').trim().slice(0, 12) };
}
async function googleLinkWrite(uid: string, g: GClaims, own: boolean) {
  await writeRow('sys/google_' + g.sub, { uid, email: g.email, at: Date.now() }, null, await readRow('sys/google_' + g.sub));
  await writeRow('sys/guser_' + uid, { sub: g.sub, email: g.email, at: Date.now() }, null, await readRow('sys/guser_' + uid));
  const m = await readRow('members/' + uid);
  if (m) await writeRow('members/' + uid, { ...m.data, google: true, ...(own ? { gOnly: true } : {}) }, uid, m);
}
async function googleAuth(req: Request, b: Record<string, unknown>) {
  const g = await googleClaims(b.credential);
  const link = await readRow('sys/google_' + g.sub);
  if (link) {
    const uid = String(link.data.uid ?? ''); const acc = await account(uid);
    if (acc) {
      if (acc.guardian_consent?.status === 'pending') fail('guardian_pending', '보호자 동의를 기다리고 있어요. 보호자 이메일의 승인 버튼을 눌러 주세요.');
      const p = await plans();
      if (acc.blocked || (uid !== ADMIN_ID && p.blocked[uid])) fail('blocked', '이용이 정지된 계정이에요. 관리자에게 문의해 주세요.');
      const m = await readRow('members/' + uid);
      const member = { ...(m?.data ?? { id: uid, nick: uid }), mustChange: false };
      await isPaid(uid);
      return { member, session: await newSession(uid, req.headers.get('user-agent')) };
    }
    await sb.from('docs').delete().eq('path', 'sys/google_' + g.sub);   // 지워진 회원과의 연결은 정리
  }
  if (!b.signup) {
    const hint = g.email.split('@')[0].toLowerCase().replace(/[^a-z0-9_-]/g, '').slice(0, 20);
    return { needSignup: true, email: g.email, name: g.name, idHint: hint.length >= 3 ? hint : '' };
  }
  // 구글 가입: 비밀번호 대신 아무도 모르는 임의 값을 저장한다(아이디·비밀번호 로그인은 '비밀번호 찾기'로 따로 정할 때만)
  let r: Record<string, unknown>;
  try { r = await signup(req, { ...b, email: g.email, pw: randToken() }); }
  catch (e) {
    if (e instanceof HttpErr && e.code === 'email_taken') fail('email_taken', '이 구글 이메일로 이미 가입한 아이디가 있어요. 그 아이디로 로그인한 뒤 내 정보에서 구글 계정을 연결해 주세요.');
    throw e;
  }
  const uid = String(b.id ?? '').trim().toLowerCase();
  await googleLinkWrite(uid, g, true);
  if (r.member) (r.member as Record<string, unknown>).google = true, (r.member as Record<string, unknown>).gOnly = true;
  return r;
}
async function googleUnlinkAll(uid: string) {
  const u = await readRow('sys/guser_' + uid);
  if (u) await sb.from('docs').delete().in('path', ['sys/google_' + String(u.data.sub ?? ''), 'sys/guser_' + uid]);
}

async function resetPw(b: Record<string, unknown>) {
  const id = String(b.id ?? '').trim().toLowerCase(), email = String(b.email ?? '').trim().toLowerCase();
  const acc = await account(id);
  // 아이디가 없어도 같은 답을 줘서 회원 여부를 알 수 없게 한다
  if (acc && acc.email && acc.email.toLowerCase() === email) {
    await mailOk('reset', id);
    const tmp = tempPassword();
    await sb.from('accounts').update({ ...(await hashNew(tmp)), must_change: true, updated_at: new Date().toISOString() }).eq('id', id);
    await sb.from('sessions').delete().eq('uid', id); await rlClear('login:' + id);
    await sendMail(acc.email, '[002BOOK] 임시 비밀번호 안내', mailShell('임시 비밀번호',
      `<p>${escHtml(id)} 님의 임시 비밀번호는 아래와 같아요.</p><p style="font-size:22px;letter-spacing:.08em;font-weight:700">${tmp}</p>
       <p>로그인한 뒤 위쪽의 아이디를 눌러 새 비밀번호로 바꿔 주세요.</p>`));
  }
  return { ok: true };
}

/* ================================================================
 * 시험 리셋·재시험 (관리자)
 * - what: essay(논술 1·2차) | oral(구술 1·2차, 진행 상태, 녹음) | both
 * - keep=true(재시험 부여): 지우기 전에 평가 결과를 archive/<아이디>_<키>_<종류>_<시각>에 보관해 회원·관리자가 볼 수 있게 한다
 * - keep=false(리셋): 보관하지 않고 지운다
 * - 진도 문서에서 그 달의 완료 표시·기록을 빼고 rv를 올려, 열려 있던 예전 화면이 덮어쓰지 못하게 한다
 * 특허 구현부(오류 프로파일 계산, 구술 잠금·성장 점수 산식)는 건드리지 않고, 그 달의 기록만 지운다
 * ================================================================ */
async function resetTest(ctx: Ctx, b: Record<string, unknown>) {
  needAdmin(ctx);
  const id = String(b.id ?? '').trim().toLowerCase(); const key = checkKey(b.key);
  const what = String(b.what ?? 'both'); const keep = !!b.keep;
  if (!['essay', 'oral', 'both'].includes(what)) fail('bad_request', '무엇을 다시 열지 골라 주세요.');
  if (!(await account(id))) fail('no_user', '회원을 찾지 못했어요.');
  return resetCore(id, key, what, keep, ctx.uid, '');
}
/* relog(회원 재시험·책 교체 보관): 누적 기록(evalLog·oralLog·errs)을 지우지 않고 키를 '<키>@<시각>'으로 바꿔 지난 회차로 남긴다 → 재시험을 보면 시험이 2개 존재하고 누적 관리된다 */
async function resetCore(id: string, key: string, what: string, keep: boolean, by: string, relog: string) {
  const ctx = { uid: by };
  const at = Date.now(); const done: string[] = [];
  const kinds = what === 'both' ? ['essay', 'oral'] : [what];
  for (const kind of kinds) {
    const paths = kind === 'essay' ? [`evals/${id}_${key}`, `evals/${id}_${key}_r2`] : [`orals/${id}_${key}`, `orals/${id}_${key}_r2`, `orals/${id}_${key}_a`, `oralst/${id}_${key}`];
    const rows = (await Promise.all(paths.map(readRow))).filter(Boolean) as Row[];
    if (!rows.length) continue;
    if (keep) {
      const docs: Record<string, unknown> = {}; for (const r of rows) docs[r.path] = r.data;
      const meta = { uid: id, key, kind, at, by: ctx.uid, title: String(rows[0].data.title ?? ''), m: `${rows[0].data.g ?? ''} ${rows[0].data.m ?? ''}`.trim(), total: rows.find((r) => /_r2$/.test(r.path))?.data.total ?? rows[0].data.total ?? null };
      try { await writeRow(`archive/${id}_${key}_${kind}_${at}`, { ...meta, docs }, id, null); }
      catch { await writeRow(`archive/${id}_${key}_${kind}_${at}`, { ...meta, docs: {}, trimmed: true }, id, null); }
    }
    if (kind === 'essay') {
      const title = String(rows.find((r) => r.path === `evals/${id}_${key}`)?.data.title ?? '');
      if (title) await sb.from('docs').delete().eq('parent', 'essays').eq('data->>uid', id).eq('data->>book', title);
    } else {
      const pre = `${id}_${key}_`;
      const { data } = await sb.from('docs').select('path, id').eq('parent', 'orauds').like('id', pre.replace(/_/g, '\\_') + '%');
      const ap = (data ?? []).filter((r: { id: string }) => r.id.startsWith(pre)).map((r: { path: string }) => r.path); if (ap.length) await sb.from('docs').delete().in('path', ap);
    }
    await sb.from('docs').delete().in('path', paths);
    done.push(kind);
  }
  const pr = await readRow('progress/' + id);
  if (pr) {
    const P = { ...pr.data } as Record<string, unknown>;
    const omit = (o: unknown, ...ks: string[]) => { const x = { ...((o as Record<string, unknown>) ?? {}) }; for (const k of ks) delete x[k]; return x; };
    const drop = (a: unknown, f: (x: Record<string, unknown>) => boolean) => (Array.isArray(a) ? a : []).filter((x) => !f((x ?? {}) as Record<string, unknown>));
    const old = (a: unknown, f: string) => (Array.isArray(a) ? a : []).map((x) => (x && (x as Record<string, unknown>)[f] === key) ? { ...(x as Record<string, unknown>), [f]: key + '@' + at, old: 1 } : x);
    if (kinds.includes('essay')) {
      P.evDone = omit(P.evDone, key); P.evalLog = relog ? old(P.evalLog, 'key') : drop(P.evalLog, (x) => x.key === key);
      P.errs = relog ? old(P.errs, 'k') : drop(P.errs, (x) => x.k === key); P.wtime = omit(P.wtime, key, 'r2:' + key);
    }
    if (kinds.includes('oral')) { P.orDone = omit(P.orDone, key); P.oralLog = relog ? old(P.oralLog, 'key') : drop(P.oralLog, (x) => x.key === key); P.oqs = omit(P.oqs, key); }
    if (relog) { P.qs = omit(P.qs, key); P.picks = omit(P.picks, key); P.drafts = omit(P.drafts, key); P.drafts2 = omit(P.drafts2, key); P.sig = omit(P.sig, key); P.chgSeen = omit(P.chgSeen, key); }
    P.rv = Number(P.rv ?? 0) + 1;
    P.testResets = [...(Array.isArray(P.testResets) ? P.testResets : []), { key, what, keep, at, by: ctx.uid, ...(relog ? { why: relog } : {}) }].slice(-50);
    await writeRow('progress/' + id, P, id, pr);
  }
  return { ok: true, done, keep, rv: pr ? Number(pr.data.rv ?? 0) + 1 : 0 };
}

/* ================================================================
 * 책·영화가 바뀐 달 (2026-12-05 사용자 지시)
 * - test.retake: 본인이 그 달의 글쓰기·말하기 결과를 보관(archive)하고 다시 연다. 영화가 바뀌어 재시험을 고른 경우(why=movie)와
 *   예전 책이 코스에서 빠진 경우(why=book). 한 달에 3번까지. 누적 기록은 지난 회차로 남는다(relog)
 * - test.move: 책이 다른 칸으로 옮겨 갔을 때 그 달의 시험 결과·진도를 책이 있는 칸으로 옮긴다. 옮겨 갈 칸에 시험 기록이 없을 때만
 * 기본코스(b) 칸만 다룬다. 특허 구현부(평가·잠금·점수 산식)는 건드리지 않는다
 * ================================================================ */
async function retakeTest(ctx: Ctx, b: Record<string, unknown>) {
  const id = need(ctx); const key = checkKey(b.key); const why = b.why === 'book' ? 'book' : 'movie';
  if (key[0] !== 'b') fail('bad_request', '기본코스의 달만 다시 볼 수 있어요.');
  const pr = await readRow('progress/' + id);
  const mine = (Array.isArray(pr?.data.testResets) ? pr!.data.testResets as Record<string, unknown>[] : []).filter((x) => x && x.key === key && x.by === id);
  if (mine.length >= 3) fail('too_many', '이 달은 더 다시 볼 수 없어요. 관리자에게 문의해 주세요.');
  const r = await resetCore(id, key, 'both', true, id, why);
  if (!r.done.length) fail('not_found', '이 달에는 보관할 시험 기록이 없어요.');
  return r;
}
async function moveTest(ctx: Ctx, b: Record<string, unknown>) {
  const id = need(ctx); const from = checkKey(b.from); const to = checkKey(b.to);
  if (from[0] !== 'b' || to[0] !== 'b' || from === to) fail('bad_request', '잘못된 요청이에요.');
  const sfx = ['', '_r2', '_a'];
  const paths = (k: string) => [...sfx.slice(0, 2).map((x) => `evals/${id}_${k}${x}`), ...sfx.map((x) => `orals/${id}_${k}${x}`), `oralst/${id}_${k}`];
  if ((await Promise.all(paths(to).map(readRow))).some(Boolean)) fail('conflict', '옮겨 갈 달에 이미 시험 기록이 있어요.');
  const src = paths(from), dst = paths(to); let n = 0;
  for (let i = 0; i < src.length; i++) {
    const r = await readRow(src[i]); if (!r) continue;
    const d = { ...r.data } as Record<string, unknown>; if (d.key === from) d.key = to;
    await writeRow(dst[i], d, id, null); n++;
  }
  const pre = `${id}_${from}_`;
  const { data: au } = await sb.from('docs').select('path, id, data').eq('parent', 'orauds').like('id', pre.replace(/_/g, '\\_') + '%');
  for (const r of (au ?? []) as { path: string; id: string; data: Record<string, unknown> }[]) {
    if (!r.id.startsWith(pre)) continue;
    await writeRow(`orauds/${id}_${to}_${r.id.slice(pre.length)}`, { ...r.data, ...(r.data.key === from ? { key: to } : {}) }, id, null);
    await sb.from('docs').delete().eq('path', r.path);
  }
  await sb.from('docs').delete().in('path', src);
  const pr = await readRow('progress/' + id);
  if (pr) {
    const P = { ...pr.data } as Record<string, unknown>;
    const nm = (k: string) => k === from ? to : k.startsWith(from + ':') ? to + k.slice(from.length) : k === 'r2:' + from ? 'r2:' + to : '';
    for (const f of Object.keys(P)) {
      const v = P[f];
      if (Array.isArray(v)) P[f] = v.map((x) => { if (!x || typeof x !== 'object') return x; const y = { ...(x as Record<string, unknown>) }; if (y.key === from) y.key = to; if (y.k === from) y.k = to; return y; });
      else if (v && typeof v === 'object') {
        const o = { ...(v as Record<string, unknown>) }; let ch = false;
        for (const k of Object.keys(o)) { const t = nm(k); if (t) { o[t] = o[k]; delete o[k]; ch = true; } }
        if (ch) P[f] = o;
      }
    }
    P.rv = Number(P.rv ?? 0) + 1;
    P.testMoves = [...(Array.isArray(P.testMoves) ? P.testMoves : []), { from, to, at: Date.now() }].slice(-50);
    await writeRow('progress/' + id, P, id, pr);
  }
  return { ok: true, moved: n, rv: pr ? Number(pr.data.rv ?? 0) + 1 : 0 };
}

async function deleteAll(id: string) {
  // 회원이 만든 모든 문서와 회원이 관련된 공유 문서를 지운다
  const del = (q: ReturnType<typeof sb.from>) => q;
  await sb.from('docs').delete().in('path', ['members/' + id, 'progress/' + id, 'custom/' + id, 'dykeys/' + id, 'subs/' + id, 'resets/' + id, 'pushsubs/' + id]);
  for (const col of ['evals', 'orals', 'oralst', 'orauds', 'qimgs', 'diaries', 'works', 'essays', 'reviews', 'archive']) {
    const { data } = await sb.from('docs').select('path, id').eq('parent', col);
    const mine = (data ?? []).filter((r: { id: string }) => (col === 'essays' || col === 'reviews') ? r.id.endsWith('_' + id) : r.id.startsWith(id + '_'));
    for (let i = 0; i < mine.length; i += 100) await sb.from('docs').delete().in('path', mine.slice(i, i + 100).map((r: { path: string }) => r.path));
  }
  for (const col of ['reviews', 'essays', 'diaries', 'works', 'workimgs']) await sb.from('docs').delete().eq('parent', col).eq('data->>uid', id);
  for (const [col, f] of [['friends', 'from'], ['friends', 'to'], ['friends', 'a'], ['friends', 'b'], ['msgs', 'from'], ['msgs', 'to'], ['family', 'parent'], ['family', 'child'], ['alerts', 'from'], ['alerts', 'to']]) {
    await sb.from('docs').delete().eq('parent', col).eq(`data->>${f}`, id);
  }
  await sb.from('docs').delete().eq('owner', id).in('parent', ['workimgs']);
  const p = await plans();
  if (p.paid[id] || p.blocked[id]) {
    const paid = { ...p.paid }, blocked = { ...p.blocked }; delete paid[id]; delete blocked[id];
    await writeRow('config/plans', { ...(p.row?.data ?? {}), paid, blocked }, ADMIN_ID, p.row);
  }
  await sb.storage.from('uploads').list(id).then(async ({ data }) => { if (data?.length) await sb.storage.from('uploads').remove(data.map((f) => `${id}/${f.name}`)); });
  await sb.from('ai_usage').delete().eq('uid', id);
  await googleUnlinkAll(id);
  { const a = await readRow('sys/admins'); const ids = ((a?.data?.ids as string[]) ?? []);
    if (ids.includes(id)) { await writeRow('sys/admins', { ...a!.data, ids: ids.filter((x) => x !== id) }, null, a); ADM = null; } }
  await sb.from('accounts').delete().eq('id', id); // sessions는 cascade로 함께 삭제
  void del;
}

/* ================================================================
 * 구술 테스트 최종 리포트: 가족으로 연결된 부모·선생님에게 메일(PDF 첨부) + 휴대폰 푸시 + 앱 알림
 * ================================================================ */
async function familyAdults(uid: string): Promise<string[]> {
  const { data } = await sb.from('docs').select('data').eq('parent', 'family').eq('data->>child', uid);
  const ids = [...new Set((data ?? []).map((r: { data: Record<string, string> }) => r.data).filter((d) => d.status === 'accepted' && d.parent && d.parent !== uid).map((d) => d.parent))];
  const ok = await Promise.all(ids.map((id) => famPairOk(id, uid)));   // 11-30: 성인 보호자에게만 리포트
  return ids.filter((_, n) => ok[n]);
}
async function oralReport(ctx: Ctx, b: Record<string, unknown>) {
  const uid = need(ctx);
  const key = String(b.key ?? '');
  if (!/^[bc]\d{1,3}$/.test(key)) fail('bad_request', '잘못된 요청이에요.');
  const ev = await readRow(`orals/${uid}_${key}_r2`);
  if (!ev) fail('not_found', '2차 말하기 평가를 먼저 마쳐 주세요.', 404);
  const ids = await familyAdults(uid);
  const mems = await Promise.all(ids.map((id) => readRow('members/' + id)));
  const to = ids.map((id, n) => ({ id, nick: String(mems[n]?.data?.nick ?? id) }));
  if (b.check) return { to: to.map((x) => x.nick) };
  if (!to.length) return { to: [], mailed: 0, pushed: 0 };
  const d = ev!.data as Record<string, unknown>;
  const sentN = Number(d.sentN ?? 0);
  if (sentN >= 5) fail('rate_limited', '이 리포트는 이미 여러 번 보냈어요.', 429);
  const pdf = String(b.pdf ?? '');
  if (!pdf.startsWith('JVBER') || pdf.length > 9_000_000) fail('bad_request', '리포트 파일이 올바르지 않아요.');
  const me = await readRow('members/' + uid);
  const nick = String(me?.data?.nick ?? uid);
  const title = String(d.title ?? ''), gm = `${d.g ?? ''} ${d.m ?? ''}`.trim();
  const t1 = Number(d.firstTotal ?? 0), t2 = Number(d.total ?? 0);
  const nItems = Object.keys((d.scores ?? {}) as Record<string, unknown>).length, up = d.up == null ? null : Number(d.up);
  const skipN = (Array.isArray(d.answers) ? d.answers as Record<string, unknown>[] : []).filter((x) => x && x.shSkip).length;   // 11-30: 따라 읽기를 건너뛴 질문 수
  const fname = String(b.filename ?? 'oral-report.pdf').replace(/[\\/:*?"<>|]/g, '').slice(0, 80) || 'oral-report.pdf';
  const accs = await Promise.all(ids.map((id) => account(id)));
  const emails = accs.map((a) => a?.email).filter((e): e is string => !!e && EMAIL_RE.test(e));
  let mailed = 0, mailErr = '';
  if (emails.length) try {
    await sendMail(emails, `[002BOOK] ${nick}의 말하기 테스트 리포트 (${gm} 「${title}」)`, mailShell('말하기 테스트 최종 리포트',
      `<p><b>${escHtml(nick)}</b> 학생이 ${escHtml(gm)} 「${escHtml(title)}」 말하기 테스트를 마쳤어요.</p>
       <table style="border-collapse:collapse;margin:10px 0;font-size:15px"><tr><td style="padding:6px 12px;border:1px solid #DCCFBB">1차 총점</td><td style="padding:6px 12px;border:1px solid #DCCFBB"><b>${t1}</b>점</td></tr>
       <tr><td style="padding:6px 12px;border:1px solid #DCCFBB">2차 총점</td><td style="padding:6px 12px;border:1px solid #DCCFBB"><b>${t2}</b>점 (${t2 - t1 >= 0 ? '+' : ''}${t2 - t1})</td></tr>
       ${up == null ? '' : `<tr><td style="padding:6px 12px;border:1px solid #DCCFBB">나아진 영역</td><td style="padding:6px 12px;border:1px solid #DCCFBB"><b>${up}</b> / ${nItems}</td></tr>`}</table>
       <p style="font-size:13px;color:#6F6155">영역마다 40~100점을 1점 단위로 매겨 배점만큼 더했어요. 70점 안팎이 '도달'(학년 기대 수준)이에요. 발음, 성량, 억양, 표정, 자신감은 평가하지 않아요.</p>
       ${skipN ? `<p style="color:#9A3B2E">마이크·음성 인식 문제로 모범 답안 따라 읽기를 ${skipN}개 질문에서 건너뛰었어요. 다음에는 마이크 상태를 함께 확인해 주세요.</p>` : ''}
       ${d.teacher ? `<p style="background:#EEF5EC;padding:10px 12px;border-radius:8px">${escHtml(d.teacher)}</p>` : ''}
       <p>1차·2차 대답 첨삭과 성장 분석은 <b>첨부한 PDF 리포트</b>에 있어요. 002BOOK에 로그인하면 자녀 화면에서 녹음도 들어 볼 수 있어요.</p>
       <p style="font-size:12px;color:#6F6155">이 리포트는 생성형 AI(Anthropic Claude)가 작성한 평가예요. 가족으로 연결된 보호자에게만 보내요.</p>`),
      [{ filename: fname, content: pdf }]);
    mailed = emails.length;
  } catch (e) { mailErr = e instanceof HttpErr ? e.code : 'mail_failed'; console.log('oral report mail failed', String(e)); }
  const at = Date.now(); let pushed = 0;
  for (const x of to) {
    const text = `${nick} 학생의 ${gm} 「${title}」 말하기 테스트: 1차 ${t1}점 → 2차 ${t2}점 (${t2 - t1 >= 0 ? '+' : ''}${t2 - t1})${up == null ? '' : `, 나아진 영역 ${up}개`}${skipN ? `, 따라 읽기 건너뜀 ${skipN}개` : ''}`;
    await writeRow(`alerts/${x.id}_${uid}_${at}_oral`, { to: x.id, from: uid, fromNick: nick, title: '말하기 테스트 리포트', text, at }, uid, null);
    pushed += await pushTo(x.id, { title: '002BOOK 말하기 테스트 리포트', body: text, url: '/', tag: 'oral-' + uid + '-' + key });
  }
  await writeRow(ev!.path, { ...d, sentN: sentN + 1, sentAt: at, sentTo: to.map((x) => x.nick) }, uid, ev);
  return { to: to.map((x) => x.nick), mailed, pushed, mailErr };
}

/* ================================================================
 * 라우터
 * ================================================================ */
async function handle(req: Request, b: Record<string, unknown>) {
  const ctx = await getCtx(req);
  switch (String(b.op)) {
    /* ---- 계정 ---- */
    case 'auth.signup': return signup(req, b);
    case 'auth.login': return login(req, b);
    case 'auth.google': return googleAuth(req, b);
    case 'auth.googleLink': {
      const uid = need(ctx); const g = await googleClaims(b.credential);
      const cur = await readRow('sys/google_' + g.sub);
      if (cur && cur.data.uid !== uid && await account(String(cur.data.uid))) fail('google_taken', '이 구글 계정은 다른 아이디에 연결돼 있어요.');
      await googleUnlinkAll(uid); await googleLinkWrite(uid, g, false);
      return { ok: true, email: g.email };
    }
    case 'auth.logout': { const t = req.headers.get('x-session'); if (t) await sb.from('sessions').delete().eq('token_hash', await sha256hex(t)); return { ok: true }; }
    case 'auth.me': { const uid = need(ctx); const acc = await account(uid); return { uid, admin: ctx.admin, owner: uid === ADMIN_ID, paid: await isPaid(uid), mustChange: !!acc?.must_change }; }
    case 'auth.verify': { const uid = need(ctx); const acc = await account(uid); if (!acc || !(await checkPw(acc, String(b.pw ?? '')))) fail('bad_password', '비밀번호가 맞지 않아요.'); return { ok: true }; }
    case 'auth.reset': return resetPw(b);
    case 'auth.guardianInfo': return guardianInfo(String(b.token ?? ''));
    case 'auth.guardianConsent': return guardianConsent(req, b);
    case 'auth.findId': {
      const email = String(b.email ?? '').trim();
      const { data } = await sb.from('accounts').select('id').ilike('email', email).maybeSingle();
      if (data) { await mailOk('findId', email); await sendMail(email, '[002BOOK] 아이디 안내', mailShell('아이디 안내', `<p>가입하신 아이디는 <b>${escHtml(data.id)}</b> 예요.</p>`)); }
      return { ok: true };
    }
    case 'auth.changePassword': {
      const uid = need(ctx); const acc = await account(uid);
      if (!acc || !(await checkPw(acc, String(b.oldPw ?? '')))) fail('bad_password', '현재 비밀번호가 맞지 않아요.');
      if (String(b.newPw ?? '').length < 8) fail('weak_password', '새 비밀번호는 8자 이상이어야 해요.');
      await sb.from('accounts').update({ ...(await hashNew(String(b.newPw))), must_change: false, updated_at: new Date().toISOString() }).eq('id', uid);
      const m = await readRow('members/' + uid); if (m) await writeRow('members/' + uid, { ...m.data, mustChange: false }, uid, m);
      return { ok: true };
    }
    case 'auth.withdraw': {
      const uid = need(ctx); if (uid === ADMIN_ID) fail('forbidden', '관리자 계정은 탈퇴할 수 없어요.');
      const acc = await account(uid);
      if (b.credential) {   // 구글로 가입한 회원은 구글로 다시 확인하고 탈퇴
        const g = await googleClaims(b.credential); const link = await readRow('sys/google_' + g.sub);
        if (!acc || !link || link.data.uid !== uid) fail('bad_google', '이 아이디에 연결된 구글 계정으로 확인해 주세요.');
      } else if (!acc || !(await checkPw(acc, String(b.pw ?? '')))) fail('bad_password', '비밀번호가 맞지 않아요.');
      await deleteAll(uid); return { ok: true };
    }
    case 'auth.guardianResend': {
      const id = String(b.id ?? '').trim().toLowerCase(); const acc = await account(id);
      if (acc && acc.guardian_consent?.status === 'pending' && acc.guardian_consent.email && (await checkPw(acc, String(b.pw ?? '')))) {
        await mailOk('guardian', id);
        const m = await readRow('members/' + id);
        await guardianMail(id, String(m?.data?.nick ?? id), acc.guardian_consent.name, acc.guardian_consent.email);
      }
      return { ok: true };
    }

    /* ---- 관리자 ---- */
    case 'admin.admins': {
      needAdmin(ctx); const ids = [...(await adminIds(true))];
      const out = [];
      for (const id of ids) { const m = await readRow('members/' + id); out.push({ id, nick: String(m?.data?.nick ?? id), owner: id === ADMIN_ID, at: Number(((await readRow('sys/admins'))?.data?.added as Record<string, number> | undefined)?.[id] ?? 0) }); }
      return { owner: ADMIN_ID, admins: out };
    }
    case 'admin.adminAdd': case 'admin.adminRemove': {
      needOwner(ctx); const id = String(b.id ?? '').trim().toLowerCase();
      if (!id || id === ADMIN_ID) fail('bad_request', '최고 관리자는 바꿀 수 없어요.');
      const row = await readRow('sys/admins'); const d = (row?.data ?? {}) as Record<string, unknown>;
      const ids = ((d.ids as string[]) ?? []).filter((x) => x !== id); const added = { ...((d.added as Record<string, number>) ?? {}) };
      if (b.op === 'admin.adminAdd') {
        const acc = await account(id); const m = await readRow('members/' + id);
        if (!acc || !m) fail('no_user', '회원을 찾지 못했어요. 아이디를 확인해 주세요.');
        if (acc.guardian_consent?.status === 'pending') fail('forbidden', '보호자 동의를 기다리는 계정은 관리자가 될 수 없어요.');
        const age = ageFrom(String(m!.data.birth ?? ''));
        if (age === null || age < 19) fail('adult_only', '관리자는 만 19세 이상 성인 회원만 될 수 있어요. 학생 개인정보를 볼 수 있기 때문이에요.');
        if (ids.length >= 20) fail('too_many', '관리자는 20명까지 둘 수 있어요.');
        ids.push(id); added[id] = Date.now();
      } else delete added[id];
      const log = [...((d.log as unknown[]) ?? []), { at: Date.now(), by: ctx.uid, id, act: b.op === 'admin.adminAdd' ? 'add' : 'remove' }].slice(-100);
      await writeRow('sys/admins', { ids, added, log }, null, row); ADM = null;
      return { ok: true, ids: [ADMIN_ID, ...ids] };
    }
    case 'admin.resetTest': return resetTest(ctx, b);
    case 'test.retake': return retakeTest(ctx, b);
    case 'test.move': return moveTest(ctx, b);
    case 'admin.setPassword': {
      needAdmin(ctx); const id = String(b.id ?? ''); const pw = String(b.pw ?? '');
      if (id !== ctx.uid && ctx.uid !== ADMIN_ID && await isAdm(id)) fail('forbidden', '다른 관리자의 비밀번호는 최고 관리자만 바꿀 수 있어요.', 403);
      if (pw.length < 8) fail('weak_password', '비밀번호는 8자 이상이어야 해요.');
      if (!(await account(id))) fail('no_user', '회원을 찾지 못했어요.');
      await sb.from('accounts').update({ ...(await hashNew(pw)), must_change: !!b.temp, updated_at: new Date().toISOString() }).eq('id', id);
      await sb.from('sessions').delete().eq('uid', id);
      return { ok: true };
    }
    case 'admin.deleteMember': {
      needAdmin(ctx); const id = String(b.id ?? '');
      if (id === ADMIN_ID || (ctx.uid !== ADMIN_ID && await isAdm(id))) fail('forbidden', '관리자는 지울 수 없어요. 최고 관리자가 먼저 관리자에서 빼 주세요.');
      await deleteAll(id); return { ok: true };
    }
    case 'admin.mail': {
      needAdmin(ctx);
      const to = (Array.isArray(b.to) ? b.to : [b.to]).map(String).filter((x) => EMAIL_RE.test(x)).slice(0, 50);
      if (!to.length) fail('bad_request', '받는 사람이 없어요.');
      await sendMail(to, '[002BOOK] ' + String(b.subject ?? '').slice(0, 100), mailShell(escHtml(b.subject), `<div style="white-space:pre-wrap">${escHtml(b.text)}</div>`));
      return { ok: true, sent: to.length };
    }
    case 'admin.usage': {
      needAdmin(ctx);
      const { data } = await sb.from('ai_usage').select('*').order('day', { ascending: false }).limit(200);
      return data ?? [];
    }

    /* ---- 문서 ---- */
    case 'db.get': {
      const { path } = splitPath(String(b.path));
      const row = await readRow(path);
      if (!(await canRead(ctx, path, row))) { if (!ctx.uid) fail('unauthenticated', '다시 로그인해 주세요.', 401); return null; }
      return row ? outRow(redact(ctx, row)) : null;
    }
    case 'db.query': {
      const col = norm(String(b.collection));
      if (!col || col.split('/').length % 2 === 0) fail('bad_path', '잘못된 경로예요.');
      if (!ctx.uid && col !== 'config') fail('unauthenticated', '다시 로그인해 주세요.', 401);
      const q = (b.query ?? {}) as { where?: [string, string, unknown][]; orderBy?: [string, string][]; limit?: number };
      let sel = sb.from('docs').select('*').eq('parent', col).limit(5000);
      for (const [f, op, v] of q.where ?? []) if (op === '==' && typeof v === 'string' && !f.includes('.')) sel = sel.eq(`data->>${f}`, v);
      const { data, error } = await sel;
      if (error) fail('db_error', '불러오지 못했어요.', 500, error.message);
      let rows = (data ?? []) as Row[];
      rows = rows.filter((r) => (q.where ?? []).every(([f, op, v]) => test(getField(r.data, f), op, v)));
      const ok: Row[] = [];
      for (const r of rows) if (await canRead(ctx, r.path, r)) ok.push(redact(ctx, r));
      for (const [f, dir] of [...(q.orderBy ?? [])].reverse()) {
        ok.sort((x, y) => { const a = getField(x.data, f) as number, c = getField(y.data, f) as number; return (a > c ? 1 : a < c ? -1 : 0) * (dir === 'desc' ? -1 : 1); });
      }
      return (q.limit ? ok.slice(0, q.limit) : ok).map(outRow);
    }
    case 'db.set': case 'db.update': {
      const uid = need(ctx); const { path } = splitPath(String(b.path));
      if (!isObj(b.data)) fail('bad_request', '저장할 내용이 없어요.');
      const prev = await readRow(path);
      if (b.op === 'db.update' && !prev) fail('not_found', '문서를 찾지 못했어요.', 404);
      const incoming = sanitize(ctx, path, b.data as Record<string, unknown>);
      const next = b.op === 'db.update' ? applyUpdate(prev!.data, incoming) : b.merge && prev ? deepMerge(prev.data, incoming) : incoming;
      // 관리자가 시험을 다시 연 뒤(rv 증가) 예전 화면이 진도를 통째로 덮어쓰지 못하게 한다
      if (path.startsWith('progress/') && prev && !ctx.admin && Number(prev.data.rv ?? 0) > Number((next as Record<string, unknown>).rv ?? 0))
        fail('stale_progress', '관리자가 학습 기록을 바꿨어요. 화면을 새로 불러올게요.', 409);
      if (path.startsWith('members/') && prev) { delete next.pw; delete next.salt; for (const k of ['id', 'birth']) if (prev.data[k] !== undefined) next[k] = prev.data[k]; }
      if (!(await canWrite(ctx, b.op === 'db.update' ? 'update' : 'set', path, prev, next))) fail('permission_denied', '이 기록을 바꿀 권한이 없어요.', 403);
      return writeRow(path, next, uid, prev);
    }
    case 'db.delete': {
      need(ctx); const { path } = splitPath(String(b.path));
      const prev = await readRow(path);
      if (!prev) return { ok: true };
      if (!(await canWrite(ctx, 'delete', path, prev, null))) fail('permission_denied', '이 기록을 지울 권한이 없어요.', 403);
      await sb.from('docs').delete().eq('path', path);
      return { ok: true };
    }

    /* ---- 신고 (12-01, 구글 플레이 사용자 제작 콘텐츠·AI 생성 콘텐츠 정책) ----
       회원이 다른 회원의 글·엽서·메시지·모임이나 AI 답을 앱 안에서 신고한다. 서버가 신고 대상을 직접 읽어(신고자가 볼 수 있는 글만) 앞부분을 함께 저장하고,
       관리자에게 알림·휴대폰 알림·메일을 보낸다. 신고 내용은 관리자만 읽는다(rules.ts reports) */
    case 'report.send': {
      const uid = need(ctx);
      const KINDS = ['user', 'msg', 'post', 'review', 'essay', 'club', 'ai'];
      const kind = String(b.kind ?? ''); if (!KINDS.includes(kind)) fail('bad_request', '신고 종류를 알 수 없어요.');
      const cut = (v: unknown, n: number) => String(v ?? '').replace(/\s+/g, ' ').trim().slice(0, n);
      const reason = cut(b.reason, 30); if (!reason) fail('bad_request', '신고 사유를 골라 주세요.');
      if (!(await rlHit('report:' + uid, Number(env('REPORT_DAILY_LIMIT', '20')), DAY))) fail('rate_limited', '오늘은 신고를 더 보낼 수 없어요. 급한 일은 help@002book.com으로 알려 주세요.', 429);
      const target = kind === 'ai' ? '' : cut(b.target, 40);
      if (kind !== 'ai' && (!target || target === uid)) fail('bad_request', '신고할 회원을 알 수 없어요.');
      let snap = cut(b.snap, 600), verified = false; const ref = cut(b.ref, 160);
      if (ref && kind !== 'ai' && /^(msgs|reviews|essays|clubs)\/[^/]+$/.test(ref)) {
        const row = await readRow(ref);
        if (row && await canRead(ctx, ref, row)) {
          const d = row.data as Record<string, unknown>;
          const own = String(d.from ?? d.uid ?? d.owner ?? row.owner ?? '');
          if (own === target) { snap = cut([d.title, d.name, d.topic, d.plan, d.question, d.text, d.essay].filter(Boolean).join(' / '), 600) || snap; verified = true; }
        }
      }
      const me = await readRow('members/' + uid); const tm = target ? await readRow('members/' + target) : null;
      if (kind !== 'ai' && !tm) fail('not_found', '신고할 회원을 찾지 못했어요.', 404);
      const at = Date.now(); const id = `${uid}_${at}`;
      const doc = { id, by: uid, byNick: String(me?.data?.nick ?? uid), kind, target, targetNick: String(tm?.data?.nick ?? target), ref, reason, note: cut(b.note, 500), where: cut(b.where, 80), snap, verified, status: 'new', at };
      await writeRow('reports/' + id, doc, uid, null);
      const KN: Record<string, string> = { user: '회원', msg: '메시지', post: '엽서', review: '서평', essay: '글쓰기', club: '독서모임', ai: 'AI 답' };
      const line = `${KN[kind]} 신고 · ${reason} · 신고한 회원 ${doc.byNick}${target ? ' → 대상 ' + doc.targetNick : ''}`;
      try { await writeRow(`alerts/${ADMIN_ID}_${id}_report`, { to: ADMIN_ID, from: '002book', fromNick: '영원이북', title: '새 신고가 들어왔어요', text: line + ' · 관리 > 신고함에서 확인해 주세요.', at }, ADMIN_ID, null); } catch { /* 알림 실패해도 신고는 저장됨 */ }
      try { await pushTo(ADMIN_ID, { title: '002BOOK 새 신고', body: line, url: '/' }); } catch { /* */ }
      try { await sendMail(env('REPORT_MAIL', 'help@002book.com'), '[002BOOK] 새 신고: ' + KN[kind] + ' · ' + reason, mailShell('새 신고', `<p>${escHtml(line)}</p>${doc.where ? `<p>위치: ${escHtml(doc.where)}</p>` : ''}${snap ? `<p style="white-space:pre-wrap;border-left:3px solid #ccc;padding-left:10px">${escHtml(snap)}</p>` : ''}${doc.note ? `<p>신고자 설명: ${escHtml(doc.note)}</p>` : ''}<p>관리자 화면의 신고함에서 처리해 주세요.</p>`)); } catch { /* 메일 실패해도 신고는 저장됨 */ }
      return { ok: true };
    }

    /* ---- 휴대폰 알림·구술 리포트 ---- */
    case 'push.key': { need(ctx); return { pub: (await vapid()).pub }; }
    case 'push.sub': {
      const uid = need(ctx);
      try { await addSub(uid, b.sub as never, String(b.ua ?? '')); } catch { fail('bad_request', '알림 정보를 저장하지 못했어요.'); }
      return { ok: true };
    }
    case 'push.unsub': { const uid = need(ctx); await removeSub(uid, b.endpoint ? String(b.endpoint) : undefined); return { ok: true }; }
    case 'push.test': { const uid = need(ctx); return { sent: await pushTo(uid, { title: '002BOOK 알림 확인', body: '이제 이 기기에서 002BOOK 알림을 받을 수 있어요.', url: '/' }) }; }
    case 'oral.state': case 'oral.save1': case 'oral.shadow': case 'oral.shadowSkip': case 'oral.thinkDone': case 'oral.ans2': case 'oral.prep2': case 'oral.finalize':
      return oralOp(String(b.op), need(ctx), b, { read: readRow, write: writeRow });
    case 'oral.report': return oralReport(ctx, b);

    /* ---- 도서 서지 (국립중앙도서관) ---- */
    case 'media.art':
      return artOp(need(ctx), b, { read: readRow, write: writeRow }, ctx.admin);
    case 'media.ott':
      return ottOp(need(ctx), b, { read: readRow, write: writeRow });
    case 'media.pics':
      return picsOp(need(ctx), b, { read: readRow, write: writeRow });
    case 'book.isbn': case 'book.find':
      return bookOp(String(b.op), need(ctx), b, { read: readRow, write: writeRow });

    /* ---- AI ---- */
    case 'ai.sample': {
      const uid = need(ctx);
      // 11-29: 첨삭 답은 옮겨 적은 글·문장 첨삭·모범 답안 2개가 들어가 4,096토큰을 넘겨 중간에 끊겼다(bad_json). 첨삭 요청은 넉넉히 준다
      const r = await sampleAI(uid, ctx.admin || await isPaid(uid), b as never, isObj(b.grade) ? { maxTokens: 12000 } : undefined);
      return isObj(b.grade) ? gradeEssay(uid, b.grade as Record<string, unknown>, r) : r;
    }

    /* ---- 결제 ---- */
    case 'pay.plans': return payPlans();
    case 'pay.ready': { const uid = need(ctx); return payReady(uid, String(b.plan ?? '')); }
    case 'pay.confirm': {
      const uid = need(ctx);
      return payConfirm(uid, b as never, async (until: number, orderId: string) => {
        const p = await plans();
        const paid = { ...p.paid, [uid]: { at: Date.now(), until, orderId } };
        await writeRow('config/plans', { ...(p.row?.data ?? {}), paid, blocked: p.blocked }, ADMIN_ID, p.row);
        const m = await readRow('members/' + uid); const s = await readRow('subs/' + uid);
        await writeRow('subs/' + uid, { ...(s?.data ?? {}), id: uid, nick: m?.data?.nick ?? uid, status: 'active', since: Date.now(), until, orderId, at: (s?.data?.at as number) ?? Date.now() }, uid, s);
      });
    }
    default: fail('bad_op', '알 수 없는 요청이에요.');
  }
}

/* ---------- 논술 첨삭을 서버가 채점·저장 (11-29) ----------
   앱이 보낸 지시문으로 AI가 쓴 첨삭(JSON)을 서버가 읽어, 영역별 수준 → 점수·총점을 지금 평가 기준(config/rubric)으로 계산해 evals에 저장한다.
   회원은 저장된 점수·수준·총점·글을 바꿀 수 없다(rules.ts). 주제에서 벗어난 글(offTopic)은 저장하지 않는다 */
const RB_P = [0, 40, 55, 70, 85, 100];
const RB_ES0: [string, number][] = [['작품 이해와 활용', 20], ['주장과 근거', 30], ['구성', 20], ['표현', 10], ['어문 규범', 10], ['생각의 깊이', 10]];
function rbLv(v: unknown) { if (v == null || v === '' || v === '보류') return 0; let x = Number(v); if (!isFinite(x) || x <= 0) return 0; if (x <= 5) return Math.max(1, Math.min(5, Math.round(x))); if (x <= 10) x *= 10; return x >= 93 ? 5 : x >= 78 ? 4 : x >= 63 ? 3 : x >= 48 ? 2 : 1; }
/* 11-29 밤: 글쓰기는 수준을 0.5 단위로 받는다(2.5 = 발전과 도달 사이). 5단계만 쓰면 영역 점수가 40·55·70·85·100뿐이라
   비슷한 글의 총점이 한두 점 차이로 몰렸다(65·65·67). 환산은 그대로 직선(25 + 15×수준): 1→40, 2→55, 2.5→62.5, 3→70 … 5→100.
   영역 점수 표시는 내림(62) → 이름은 아래 단계(발전)로 읽힌다 */
function rbLvH(v: unknown) { if (v == null || v === '' || v === '보류') return 0; const x = Number(v); if (!isFinite(x) || x <= 0) return 0; if (x <= 5) return Math.max(1, Math.min(5, Math.round(x * 2) / 2)); return rbLv(v); }
/* 11-29 밤(사용자 지시: 1점 단위로 정밀하게): AI가 영역 점수를 40~100 정수로 준다. 단계는 점수대(48·63·78·93 경계)로 정한다.
   예전 방식(단계 1~5, 0.5 단위)으로 온 값은 25+15×단계로 읽는다 */
function rbPt(v: unknown) { if (v == null || v === '' || v === '보류') return 0; let x = Number(v); if (!isFinite(x) || x <= 0) return 0; if (x <= 5) return 25 + 15 * Math.max(1, Math.min(5, Math.round(x * 2) / 2)); if (x <= 10) x *= 10; return Math.max(40, Math.min(100, Math.round(x))); }
const rbLvOf = (p: number) => p >= 93 ? 5 : p >= 78 ? 4 : p >= 63 ? 3 : p >= 48 ? 2 : 1;
function stripFence(t: string) { t = String(t || '').trim(); const m = t.match(/```(?:json)?\s*([\s\S]*?)```/i); if (m) t = m[1].trim(); const a = t.search(/[\[{]/); if (a > 0) t = t.slice(a); const z = Math.max(t.lastIndexOf('}'), t.lastIndexOf(']')); if (z >= 0) t = t.slice(0, z + 1); return t; }
async function gradeEssay(uid: string, g: Record<string, unknown>, r: { text: string; truncated: boolean; model: string; left?: number; limit?: number }) {
  const key = String(g.key ?? ''); const r2 = Number(g.round) === 2;
  if (!/^[bc]\d{1,3}$/.test(key)) fail('bad_request', '어느 달 글인지 알 수 없어요.');
  let ev: Record<string, unknown>;
  try { ev = JSON.parse(stripFence(r.text)); } catch { console.error('grade: JSON 읽기 실패', r.truncated ? '(끊김)' : '', String(r.text).length, String(r.text).slice(-120)); fail(r.truncated ? 'ai_truncated' : 'bad_json', r.truncated ? '첨삭 답이 길어 중간에 끊겼어요. 한 번 더 눌러 주세요.' : 'AI 응답을 읽지 못했어요. 다시 시도해 주세요.', 502); }
  if (!isObj(ev!)) fail('bad_json', 'AI 응답을 읽지 못했어요. 다시 시도해 주세요.', 502);
  if (ev!.offTopic === true) return { ...r, graded: ev };
  if (!isObj(ev!.scores) || typeof ev!.transcript !== 'string') { console.error('grade: 필수 칸 없음', Object.keys(ev!).join(',')); fail('bad_json_shape', 'AI 응답에 점수나 글이 빠졌어요. 다시 시도해 주세요.', 502); }
  const cfg = await readRow('config/rubric'); const ce = cfg?.data?.essay as { k: string; w: number }[] | undefined;
  const dom: [string, number][] = Array.isArray(ce) && ce.length === 6 && ce.reduce((a, x) => a + (Number(x.w) || 0), 0) === 100 ? ce.map((x) => [String(x.k), Number(x.w)]) : RB_ES0;
  const scores: Record<string, number> = {}, levels: Record<string, number> = {}; let s = 0, w = 0;
  for (const [k, wt] of dom) { const pt = rbPt((ev!.scores as Record<string, unknown>)[k]); const l = pt ? rbLvOf(Math.floor(pt)) : 0; if (!l) { console.error('grade: 영역 점수 없음', k, JSON.stringify(ev!.scores)); fail('bad_json_score', 'AI 응답에 영역 점수가 빠졌어요(' + k + '). 다시 시도해 주세요.', 502); } levels[k] = l; scores[k] = Math.floor(pt); s += wt * pt; w += wt; }
  const total = w ? Math.round(s / w) : 0; const at = Date.now();
  /* 12-06: 2차 채점은 영역마다 1차 점수(base)에서 출발한다. AI가 준 base(옛 방식 1차는 같은 기준으로 다시 매긴 값)를 같은 배점으로 합쳐 baseTotal로 남긴다.
     화면의 '1차 → 2차' 비교에 쓴다. 총점 계산·특허 구현부(PX)는 그대로다 */
  const baseKeep: Record<string, unknown> = {};
  if (r2 && isObj(ev!.base)) { const bs: Record<string, number> = {}; let s2 = 0, w2 = 0, okb = true;
    for (const [k, wt] of dom) { const pt = rbPt((ev!.base as Record<string, unknown>)[k]); if (!pt) { okb = false; break; } bs[k] = Math.floor(pt); s2 += wt * pt; w2 += wt; }
    if (okb && w2) { baseKeep.base = bs; baseKeep.baseTotal = Math.round(s2 / w2); } else delete ev!.base; }
  const meta = isObj(g.meta) ? g.meta as Record<string, unknown> : {}; const keep: Record<string, unknown> = {};
  for (const k of ['question', 'fmt', 'title', 'g', 'm', 'writeSec', 'asked', 'road']) if (meta[k] !== undefined) keep[k] = meta[k];
  const path = 'evals/' + uid + '_' + key + (r2 ? '_r2' : ''); const prev = await readRow(path);
  const first = r2 ? await readRow('evals/' + uid + '_' + key) : prev;
  if (r2 && !first) fail('bad_request', '1차 첨삭이 먼저 있어야 해요.');
  const rec: Record<string, unknown> = { ...ev!, ...keep, ...baseKeep, scores, levels, total, rb: 2, rbAt: Number(cfg?.data?.at ?? 0) || 0, at, srv: 1, uid,
    ...(r2 ? { round: 2, firstTotal: Number(first!.data.total ?? 0) } : { firstAt: Number(first?.data?.firstAt ?? first?.data?.at ?? at) }) };
  await writeRow(path, rec, uid, prev);
  return { ...r, graded: rec };
}

/* ---------- 보호자 동의 (개인정보 보호법 제22조의2, 시행령 제17조의2) ----------
 * 메일 링크는 002book.com/guardian.html(동의 내용을 보여 주는 페이지)만 연다. 메일 보안 검사기가 링크를 미리 열어도 동의되지 않도록
 * 실제 동의는 페이지의 [동의] 버튼(POST op=auth.guardianConsent)으로만 처리하고, 처리 결과를 보호자 메일로 다시 알린다. */
async function pendingByToken(token: string) {
  const { data } = await sb.from('accounts').select('id, email, created_at, guardian_consent').eq('guardian_consent->>token_hash', await sha256hex(token)).maybeSingle();
  if (!data || data.guardian_consent?.status !== 'pending') return null;
  if (Date.now() - Number(data.guardian_consent.requested_at ?? 0) > 7 * 864e5) return null;
  return data;
}

async function guardianInfo(token: string) {
  const acc = await pendingByToken(token);
  if (!acc) fail('expired', '링크가 만료되었거나 이미 처리됐어요. 자녀가 다시 가입 신청을 하면 새 메일이 가요.');
  const m = await readRow('members/' + acc!.id);
  return { id: acc!.id, nick: String(m?.data?.nick ?? acc!.id), grade: String(m?.data?.grade ?? '') };
}

async function guardianConsent(req: Request, b: Record<string, unknown>) {
  const acc = await pendingByToken(String(b.token ?? ''));
  if (!acc) fail('expired', '링크가 만료되었거나 이미 처리됐어요.');
  const gc = acc!.guardian_consent;
  if (!b.agree) {
    await sb.from('docs').delete().eq('path', 'members/' + acc!.id);
    await sb.from('accounts').delete().eq('id', acc!.id);
    await sendMail(gc.email, '[002BOOK] 가입 신청이 취소됐어요', mailShell('가입 신청 취소', `<p>동의하지 않으셔서 자녀(${escHtml(acc!.id)})의 가입 신청과 입력한 정보를 모두 삭제했어요.</p>`)).catch(() => {});
    return { message: '동의하지 않으셔서 가입 신청과 입력한 정보를 모두 삭제했어요.' };
  }
  const name = String(b.name ?? '').trim().slice(0, 30), rel = String(b.rel ?? '').slice(0, 20);
  if (!name || !rel) fail('bad_request', '보호자 이름과 관계를 적어 주세요.');
  const rec = { status: 'agreed', name, relation: rel, email: gc.email, agreed_at: Date.now(), requested_at: gc.requested_at,
    ip_hash: (await sha256hex(req.headers.get('x-forwarded-for') ?? '')).slice(0, 16), method: 'email-link+web-consent+email-notice', policy_version: env('POLICY_VERSION', '2026-12-01') };
  await sb.from('accounts').update({ guardian_consent: rec }).eq('id', acc!.id);
  await sendMail(gc.email, '[002BOOK] 보호자 동의가 확인됐어요', mailShell('보호자 동의 확인',
    `<p>${escHtml(name)} 님(${escHtml(rel)})의 동의로 자녀(아이디 <b>${escHtml(acc!.id)}</b>)의 가입이 완료됐어요. (${new Date().toLocaleString('ko-KR', { timeZone: 'Asia/Seoul' })})</p>
     <p>본인이 동의하지 않았다면 바로 ${escHtml(env('PRIVACY_CONTACT', 'help@002book.com'))} 로 알려 주세요. 자녀 정보는 언제든지 열람·정정·삭제를 요청할 수 있어요.</p>`)).catch(() => {});
  return { message: '동의가 완료됐어요. 이제 자녀가 002BOOK에 로그인할 수 있어요. 확인 메일도 보내 드렸어요.' };
}

Deno.serve(async (req) => {
  const h = cors(req);
  if (req.method === 'OPTIONS') return new Response('ok', { headers: h });
  if (req.method !== 'POST') return new Response('002BOOK API', { headers: h });
  try {
    const b = await req.json();
    const result = await handle(req, b);
    return new Response(JSON.stringify({ result: result ?? null }), { headers: { ...h, 'content-type': 'application/json' } });
  } catch (e) {
    const err = e instanceof HttpErr ? e : new HttpErr('server_error', '잠시 뒤 다시 시도해 주세요.', 500);
    if (!(e instanceof HttpErr)) console.error(e);
    return new Response(JSON.stringify({ error: { code: err.code, message: err.message } }), { status: err.status, headers: { ...h, 'content-type': 'application/json' } });
  }
});
