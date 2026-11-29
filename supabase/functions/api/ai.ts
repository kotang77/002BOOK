// Claude 호출 (API 키는 서버 비밀값 ANTHROPIC_API_KEY 에만 있음)
import { env, fail, sb } from './lib.ts';

const MODELS: Record<string, string> = {
  quick: env('MODEL_QUICK', 'claude-haiku-5-5'),
  default: env('MODEL_DEFAULT', 'claude-sonnet-5-5'),
  complex: env('MODEL_COMPLEX', 'claude-sonnet-5-5'), // 비용을 고려해 기본은 Sonnet. Opus를 원하면 MODEL_COMPLEX=claude-opus-5-5
};
const MAX_TOKENS: Record<string, number> = { quick: 1024, default: 4096, complex: 8192 };
// 11-29 사용자 지시: 무료 한도는 하루 25회(11-29 15회로 정했다가, 한 달 치 글쓰기·말하기에 15~16회가 들어 하루에 몰아 하면 막히므로 25회로). 응답에 남은 횟수(left)를 실어 앱이 5회 남았을 때부터 알린다
// 11-29 저녁: 베타 테스트에서 한 달 치(15~16회)에 사진 읽기·다시 시도까지 하면 25회가 모자라 50회로 올림
const DAILY_FREE = Number(env('AI_DAILY_LIMIT_FREE', '50'));
const DAILY_PAID = Number(env('AI_DAILY_LIMIT_PAID', '200'));

type Msg = { role: 'user' | 'assistant'; content: string };
type Img = { media_type: string; data: string };

const SYSTEM = `너는 한국 중학생을 위한 독서·영화 인문 교육 앱 002BOOK 안에서 동작한다.
요청에 들어 있는 지시와 출력 형식을 정확히 따른다. JSON을 요구하면 설명 없이 JSON만 출력한다.
학생에게 해롭거나 나이에 맞지 않는 내용은 쓰지 않는다.`;

export async function sampleAI(uid: string, paid: boolean, body: { messages: Msg[]; images?: Img[]; tier?: string; json?: boolean }, opt?: { maxTokens?: number }) {
  if (env('FAKE_AI')) { // 시험용 가짜 AI. FAKE_AI_MAP(JSON: {요청에 든 글자: 응답})이 맞으면 그 응답을 쓴다
    let text = env('FAKE_AI'); const ft = (body as unknown as { fakeText?: string }).fakeText;
    try { const last = String(body.messages?.[body.messages.length - 1]?.content ?? ''); for (const [k, v] of Object.entries(JSON.parse(env('FAKE_AI_MAP') || '{}'))) if (last.includes(k)) { text = typeof v === 'string' ? v : JSON.stringify(v); break; } } catch { /* 기본 응답 */ }
    if (typeof ft === 'string') text = ft; // 시험 화면이 정한 응답(시험 서버에서만)
    const lim = Number(env('FAKE_AI_LIMIT') || 0); let left: number | undefined;
    if (lim) { const k = '__fake_' + uid; const g = globalThis as unknown as Record<string, number>; g[k] = (g[k] ?? 0) + 1; if (g[k] > lim) fail('rate_limited', `오늘 AI 사용량(${lim}회)을 다 썼어요. 내일 다시 이용해 주세요.`, 429); left = lim - g[k]; }
    return { text, truncated: false, model: 'fake', ...(left !== undefined ? { left, limit: lim } : {}) };
  }
  const key = env('ANTHROPIC_API_KEY');
  if (!key) fail('ai_not_configured', 'AI 기능이 아직 설정되지 않았어요.', 503);

  const msgs = Array.isArray(body.messages) ? body.messages.slice(-30) : [];
  if (!msgs.length || msgs[msgs.length - 1].role !== 'user') fail('bad_request', '질문이 비어 있어요.');
  const total = msgs.reduce((a, m) => a + String(m.content ?? '').length, 0);
  if (total > 120_000) fail('too_large', '보내는 글이 너무 길어요.');

  // 하루 사용량 확인
  const { data: u } = await sb.from('ai_usage').select('calls').eq('uid', uid)
    .eq('day', new Date(Date.now() + 9 * 3600e3).toISOString().slice(0, 10)).maybeSingle();
  const limit = paid ? DAILY_PAID : DAILY_FREE;
  if ((u?.calls ?? 0) >= limit) fail('rate_limited', `오늘 AI 사용량(${limit}회)을 다 썼어요. 내일 다시 이용해 주세요.`, 429);

  const tier = MODELS[body.tier ?? ''] ? body.tier! : 'default';
  const images = (body.images ?? []).slice(0, 8).filter((i) => /^image\/(png|jpe?g|webp|gif)$/.test(i.media_type) && i.data.length < 7_000_000);

  const apiMsgs = msgs.map((m, i) => {
    const last = i === msgs.length - 1;
    if (last && images.length) {
      return {
        role: 'user',
        content: [
          ...images.map((im) => ({ type: 'image', source: { type: 'base64', media_type: im.media_type.replace('jpg', 'jpeg'), data: im.data } })),
          { type: 'text', text: String(m.content) },
        ],
      };
    }
    return { role: m.role, content: String(m.content) };
  });

  // Claude 5 세대는 thinking 필드를 빼면 '미리 생각하기'가 켜져 max_tokens를 생각에 다 써 버릴 수 있다(답이 비고 느려짐).
  // 이 앱은 JSON 한 번 출력이 목적이므로 끈다. Sonnet 5.5는 between_tools, Haiku 5.5는 disabled만 받는다.
  const model = MODELS[tier];
  const thinking = /^claude-sonnet-5-5/.test(model) ? { type: 'between_tools' }
    : /^claude-(haiku-5-5|sonnet-5(?!-5)|opus-5(?!-5)|sonnet-4|opus-4|haiku-4)/.test(model) ? { type: 'disabled' } : null;
  const send = (th: unknown) => fetch('https://api.anthropic.com/v1/messages', {
    method: 'POST',
    headers: { 'x-api-key': key, 'anthropic-version': '2023-06-01', 'content-type': 'application/json' },
    body: JSON.stringify({ model, max_tokens: Math.max(MAX_TOKENS[tier], opt?.maxTokens ?? 0), system: SYSTEM, messages: apiMsgs, ...(th ? { thinking: th } : {}), ...(th && /^claude-sonnet-5-5/.test(model) ? { output_config: { effort: 'medium' } } : {}) }),
  });
  let r = await send(thinking);
  let j = await r.json().catch(() => null);
  let fb = false;
  // 모델이 이 thinking 값을 받지 않으면(400) thinking 필드 없이 한 번 더
  if (thinking && r.status === 400 && /thinking/i.test(JSON.stringify(j ?? ''))) { fb = true; r = await send(null); j = await r.json().catch(() => null); }
  // 11-29: AI 쪽이 잠깐 바쁠 때(429·529)는 회원에게 알리지 않고 서버가 기다렸다 다시 요청한다(최대 2번, 합쳐 40초 안)
  for (let n = 0; n < 2 && (r.status === 429 || r.status === 529); n++) {
    const ra = Number(r.headers.get('retry-after')); const waitMs = Math.min(20000, Math.max(3000, (isFinite(ra) && ra > 0 ? ra : 8 * (n + 1)) * 1000));
    console.warn('ai: 바쁨', r.status, '→', waitMs, 'ms 뒤 다시', model);
    await new Promise((ok) => setTimeout(ok, waitMs));
    r = await send(fb ? null : thinking); j = await r.json().catch(() => null);
  }
  if (!r.ok || !j) {
    if (r.status === 429 || r.status === 529) fail('ai_busy', 'AI가 지금 바빠요. 1분쯤 뒤에 다시 눌러 주세요.', 503);
    // 11-29: 원인을 화면에서 바로 알 수 있게 나눠 알린다(키·잔액·모델 문제는 회원이 다시 눌러도 해결되지 않는다)
    const em = String(j?.error?.message ?? ''); const et = String(j?.error?.type ?? '');
    console.error('ai: 실패', r.status, et, em.slice(0, 200), model);
    if (/credit balance|billing/i.test(em)) fail('ai_credit', 'AI 이용 잔액이 부족해 지금은 쓸 수 없어요. 관리자에게 알려 주세요.', 503);
    if (r.status === 401 || r.status === 403 || et === 'authentication_error' || et === 'permission_error') fail('ai_key', 'AI 연결 설정에 문제가 있어요. 관리자에게 알려 주세요.', 503);
    if (r.status === 404 || et === 'not_found_error') fail('ai_model', 'AI 모델 설정에 문제가 있어요. 관리자에게 알려 주세요.', 503);
    fail('ai_failed', 'AI 응답을 받지 못했어요.' + (et ? ' (' + et + ' ' + r.status + ')' : ' (' + r.status + ')'), 502);
  }
  const text = (j.content ?? []).filter((c: { type: string }) => c.type === 'text').map((c: { text: string }) => c.text).join('');
  await sb.rpc('bump_ai_usage', { p_uid: uid, p_in: j.usage?.input_tokens ?? 0, p_out: j.usage?.output_tokens ?? 0 });
  if (fb) console.warn('ai: thinking 설정 거부로 생각 없이 다시 요청함', model);
  return { text, truncated: j.stop_reason === 'max_tokens', model, left: Math.max(0, limit - (u?.calls ?? 0) - 1), limit };
}
