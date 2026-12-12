export type Lang = 'en' | 'ja';
export type DeckLang = Lang | 'mixed';
export type TargetLang = Lang | 'zh';
export type Category = 'basic' | 'anime' | 'drama' | 'real_life' | 'custom';
export type SourceType = 'text' | 'anime' | 'drama' | 'real_life' | 'ai';
export type Rating = 1 | 2 | 3 | 4;
export type Context = 'daily' | 'business' | 'casual';
export type PermissionKey =
  | 'vocab.read'
  | 'vocab.write'
  | 'review.use'
  | 'ai.translate'
  | 'ai.vision'
  | 'ai.correct'
  | 'ai.story'
  | 'packs.import'
  | 'admin.access';

type Json = null | boolean | string | number | Json[] | { [key: string]: Json };
type Meta = Record<string, Json>;

export interface Health {
  status: string;
  version: string;
  db_words: number;
  db_decks: number;
  llm_configured: boolean;
  auth_enabled?: boolean;
}

export interface UserMe {
  id: number;
  phone: string;
  display_name: string;
  role_id: string;
  role_name: string;
  permissions: PermissionKey[];
  daily_ai_quota: number;
  ai_used_today: number;
  is_active: boolean;
  personal_deck_id: string;
  created_at: string;
}

export interface PermissionDef {
  key: PermissionKey;
  label: string;
  group: string;
  description: string;
}

export interface RoleDetail {
  id: string;
  name: string;
  description: string;
  permissions: PermissionKey[];
  daily_ai_quota: number;
  is_system: boolean;
  user_count: number;
}

export interface RoleCreate {
  id: string;
  name: string;
  description?: string;
  permissions: PermissionKey[];
  daily_ai_quota: number;
}

export interface RolePatch {
  name?: string;
  description?: string;
  permissions?: PermissionKey[];
  daily_ai_quota?: number;
}

export interface AdminUserDetail {
  id: number;
  phone: string;
  display_name: string;
  role_id: string;
  role_name: string;
  role_permissions: PermissionKey[];
  permissions_override: PermissionKey[] | null;
  effective_permissions: PermissionKey[];
  role_daily_ai_quota: number;
  daily_ai_quota_override: number | null;
  effective_daily_ai_quota: number;
  ai_used_today: number;
  is_active: boolean;
  created_at: string;
  last_login_at: string | null;
}

export interface AdminUserCreate {
  phone: string;
  password: string;
  display_name?: string;
  role_id?: string;
  permissions_override?: PermissionKey[] | null;
  daily_ai_quota_override?: number | null;
}

export interface AdminUserPatch {
  display_name?: string;
  role_id?: string;
  permissions_override?: PermissionKey[] | null;
  daily_ai_quota_override?: number | null;
  is_active?: boolean;
  password?: string;
}

export interface EpisodeCue {
  start_ms: number; end_ms: number; sentence: string; translation_zh: string; words: string[];
}
export interface SceneTerm { word_id: number; example_id: number; text: string; reading: string }
export interface ScenePage {
  items: { example: Example; words: SceneTerm[] }[]; total: number; limit: number; offset: number;
}

export interface DailyScene {
  study_date: string; expires_in: number; deck_id: string; deck_name: string;
  word: string; example_id: number; duration_ms: number; audio_kind: 'original' | 'narration';
}

export interface LearningEpisode {
  lessons?: { id: number; title: string }[];
  id: string; title: string; video: string; poster: string; captions: string; cue_style?: 'dialogue' | 'narration'; caption_revision?: string; caption_scope?: 'full' | 'verified'; japanese_captions?: string; chinese_captions?: string; duration_ms: number;
  source_url: string; license_url: string; credits_url: string; attribution: string; cues: EpisodeCue[];
}

export interface DeckCreate { id: string; name: string; description?: string; lang?: DeckLang; cover_image?: string; meta?: Meta }
export interface Deck extends Required<DeckCreate> {
  category: Category;
  created_at: string;
  updated_at: string;
  word_count: number;
  due_count: number;
  is_public?: boolean;
}
export interface ExampleCreate {
  sentence: string; translation_zh: string; source_type?: SourceType; reading_sentence?: string;
  source_title?: string; source_meta?: Meta; external_key?: string;
}
export interface Example extends Required<ExampleCreate> {
  id: number; word_id: number; lang: Lang; created_at: string; media_id: string | null;
  audio_url: string | null; image_url: string | null; video_url: string | null; duration_ms: number | null; mime_audio: string | null;
}
export interface WordInput {
  lang: Lang; text: string; meaning_zh: string; reading?: string; pitch_or_pos?: string; meaning_en?: string;
  register_tag?: string; notes?: string; tags?: string[];
}
export type WordPatch = Partial<WordInput>;
export interface WordCreate extends WordInput { deck_id?: string | null; example?: ExampleCreate | null }
export interface MnemonicConfusable { word: string; diff: string }
export interface Mnemonic {
  hook: string;
  breakdown: string;
  confusable: MnemonicConfusable[];
  tip: string;
}
export interface MnemonicResponse { word_id: number; cached: boolean; mnemonic: Mnemonic }
export interface QuizDistractor { word_id: number; text: string; reading: string; meaning_zh: string }

export interface ReviewState { state: number; stability: number; difficulty: number; reps: number; lapses: number; last_review_at: string | null; due_at: string }
export interface Word extends Required<WordInput> {
  dictionary_credit?: DictionaryCredit | null;
  is_public: boolean;
  id: number; created_at: string; updated_at: string; deck_ids: string[]; examples: Example[]; review_state: ReviewState;
  mnemonic?: Mnemonic | null;
}
export interface MistakeWord extends Word { wrong_count: number; last_wrong_at: string | null }
export type MistakeScope = 'all' | 'recent' | 'due';
export interface WordPage { items: Word[]; total: number; limit: number; offset: number }
export interface ReviewCard extends Word { interval_previews: Record<Rating, string> }
export interface QuizVideoCue {
  youtube_id?: string | null; bvid?: string | null; title: string; source_url: string; start: number; end: number; kind?: 'spoken' | 'onscreen' | null;
}
export interface QuizCard extends ReviewCard { distractors: QuizDistractor[]; video_cue?: QuizVideoCue | null }
export interface ReviewResult extends ReviewState { word_id: number; interval_previews: Record<Rating, string> }
export interface ReviewStats { today_reviewed: number; due_count: number; mastered_count: number; streak: number }
export interface Token { surface: string; reading: string; lemma: string; pos: string; is_word: boolean; has_kanji: boolean }
export interface Speech { audio_url: string; voice: string; cached: boolean }
export interface VocabItem { lang: Lang; text: string; reading: string; pitch_or_pos: string; meaning_zh: string; register_tag: string; example_sentence: string; example_translation_zh: string }
export type TranslationStyle = 'natural' | 'literal';
export interface TranslationOptions { context: string; style: TranslationStyle }
export interface Translation { source_lang: string; target_lang: string; translation: string; notes: string; vocab: VocabItem[] }
export interface ImageTranslation { detected_lang: string; original_text: string; translation: string; notes: string; vocab: VocabItem[] }
export interface Correction {
  original: string; corrected: string; is_natural: boolean; summary: string;
  issues: { original_part: string; corrected_part: string; reason: string }[];
  alternatives: { style: string; sentence: string; translation_zh: string }[];
}
export interface MicroStory { title: string; lang: Lang; story: string; translation_zh: string; used_words: string[] }
export type ReadingStyle = 'dialogue' | 'anime_dialogue' | 'story' | 'daily_article';
export type ReadingLength = 'short' | 'medium' | 'long' | 'extra_long';
export type ReadingSourceKind = 'ai' | 'curated' | 'custom';
export type ReadingQuestionType = 'cloze' | 'vocab_context' | 'comprehension' | 'true_false';
export type MasteryStatus = 'mastered' | 'learning' | 'new';
export interface WordSummary {
  id: number;
  lang: Lang;
  text: string;
  reading: string;
  pitch_or_pos: string;
  meaning_zh: string;
}
export type DictionaryId = 'zhwiktionary' | 'ecdict';
export interface DictionaryCredit { attribution: string; url: string; license: string; license_url: string; dataset: string }
export interface DictionaryEntry {
  source_id: DictionaryId; id: number; lang: Lang; headword: string; reading: string;
  senses: { pos: string; gloss: string }[]; credit: DictionaryCredit; fingerprint: string;
  match: 'headword' | 'form' | 'lemma' | 'reading'; different_reading?: boolean;
}
export interface WordLookupResult {
  dictionary_entries?: DictionaryEntry[];
  found: boolean;
  word: Word | null;
  in_saved_deck: boolean;
  candidates: WordSummary[];
}
export interface MasteryBatchResponse {
  statuses: Record<string, MasteryStatus>;
  word_ids: Record<string, number>;
}
export interface SaveWordResult {
  word_id: number;
  saved: boolean;
  deck_id: string;
}
export interface DeckProgress {
  deck_id: string;
  name: string;
  lang: DeckLang;
  category: Category;
  total_words: number;
  mastered_count: number;
  learning_count: number;
  new_count: number;
  due_count: number;
  estimated_days_left?: number | null;
}
export interface StudyPlanDetail {
  active_deck_id: string;
  daily_new_goal: number;
  daily_review_goal: number;
  today_reviewed: number;
  today_new_learned: number;
  due_count: number;
  active_deck: DeckProgress | null;
}
export interface Postcard { day: string; count: number; ids: number[] }
interface ReviewForecast {
  due_now: number; next_due_at: string | null;
  days: { day: string; ja: number; en: number }[];
}
export interface StudyJournal {
  forecast: ReviewForecast;
  book_forecast: ReviewForecast | null;
  study_date: string; expires_in: number; plan: StudyPlanDetail; next_count: number;
  week: number[]; streak: number; cards: Postcard[]; card_count: number; recovery_ids: number[];
}
export interface ReviewHeatmapDay { date: string; count: number }
export interface ReviewAnalytics {
  through_date: string;
  heatmap: ReviewHeatmapDay[];
  deck_progress: DeckProgress[];
  totals: {
    total_mastered: number;
    total_learning: number;
    total_mistakes: number;
    total_reviews_period: number;
    streak: number;
    retention_rate: number;
  };
}
export interface ReadingSegment {
  index: number;
  start_ms?: number | null;
  end_ms?: number | null;
  speaker: string;
  voice_gender: 'female' | 'male';
  text: string;
  translation_zh: string;
}
export interface ReadingQuestion {
  id: string;
  type: ReadingQuestionType;
  prompt: string;
  segment_index: number | null;
  target_word: string;
  options: string[];
  answer_index: number;
  explanation_zh: string;
}
export interface ReadingTargetWord {
  word_id: number;
  text: string;
  reading: string;
  meaning_zh: string;
}
export interface ReadingPassageSummary {
  has_episode?: boolean;
  id: number;
  user_id: number;
  lang: Lang;
  deck_id: string;
  deck_name: string;
  style: ReadingStyle;
  length?: ReadingLength;
  source_kind?: ReadingSourceKind;
  source_label?: string;
  difficulty: string;
  topic: string;
  title: string;
  title_zh: string;
  target_words: ReadingTargetWord[];
  target_word_count?: number;
  question_count: number;
  last_score: number | null;
  last_total: number | null;
  is_public: boolean;
  is_owner?: boolean;
  created_at: string;
}
export interface ReadingPassageDetail extends ReadingPassageSummary {
  quiz_revision?: number;
  episode_window?: { episode_id: string; start_ms: number; end_ms: number } | null;
  segments: ReadingSegment[];
  questions: ReadingQuestion[];
  last_answers: Record<string, number> | null;
}
export interface ReadingPage { items: ReadingPassageSummary[]; total: number }
export interface ReadingGenerateRequest {
  lang: Lang;
  deck_id?: string | null;
  selection_mode: 'smart' | 'deck_random' | 'range' | 'custom';
  word_count?: number;
  range_start?: number;
  range_end?: number;
  word_ids?: number[];
  style: ReadingStyle;
  length?: ReadingLength;
  difficulty: string;
  topic?: string;
  question_types: ReadingQuestionType[];
  question_count: number;
}
export interface ReadingQuestionGrade {
  question_id: string;
  chosen_index: number | null;
  correct_index: number;
  is_correct: boolean;
  explanation_zh: string;
}
export interface ReadingSubmitResponse {
  passage_id: number;
  score: number;
  total: number;
  results: ReadingQuestionGrade[];
}
export type AiHistoryKind = 'translate' | 'image' | 'correct';
export interface AiHistoryItem {
  id: number;
  kind: AiHistoryKind;
  input_text: string;
  target_lang: string;
  thumbnail_url: string | null;
  translation_options?: TranslationOptions;
  result: Translation | ImageTranslation | Correction;
  starred: boolean;
  created_at: string;
}
export interface AiHistoryPage { items: AiHistoryItem[]; total: number }
export interface PackReport { deck_id: string; words_upserted: number; examples_upserted: number; media_saved: number }
export interface ContentPack {
  schema: 'kotobit-pack-v1'; deck: DeckCreate & { category?: Category };
  words: (WordInput & { examples?: (ExampleCreate & { media?: { audio?: string; image?: string; video?: string; duration_ms?: number; mime_audio?: string } })[] })[];
}

export class ApiError extends Error {
  readonly status: number;
  constructor(status: number, message: string) { super(message); this.name = 'ApiError'; this.status = status; }
}

const errorLabels: Record<string, string> = {
  'Translation account changed': '登录账号已变更，请刷新页面，以当前账号继续。',
  'Practice account changed': '登录账号已变更，请刷新页面，以当前账号继续。',
  'Dictionary account changed': '登录账号已变更，请刷新后重新查词。',
  'Dictionary entry unavailable': '当前词典条目不可用，请重新查词。',
  'Dictionary entry changed': '词典数据已更新，请重新查词再收藏。',
  'Deck not found': '找不到这个词库。',
  'Word not found': '找不到这个词条。',
  'Deck ID already exists': '此词库标识已被使用。',
  'This deck cannot be deleted': '此词库不能删除。',
  'AI workbench is not configured': 'AI 服务尚未配置。',
  'AI gateway did not return a usable response': 'AI 服务未返回有效结果，请重试。',
  'Invalid content pack JSON or schema': '内容包的 JSON 或结构有误，请检查格式。',
  'Invalid ZIP content pack': '无法读取此 ZIP 内容包。',
  'Content pack exceeds 50 MiB': '内容包不能超过 50 MB。',
  'Invalid phone or password': '手机号或密码错误，请检查后重试。',
  'Account disabled': '该账号已被管理员停用。',
  'Not authenticated': '请先登录后再继续操作。',
  'Permission denied': '当前账号暂无此功能权限，请联系管理员开通。',
  'Daily AI quota exceeded': '今日 AI 使用额度已用完，请明天再试或联系管理员调整额度。',
  'Phone already registered': '该手机号已注册，请直接登录。',
  'Role not found': '找不到该角色。',
  'Role ID already exists': '角色标识已存在，请换一个名称。',
  'Cannot delete a system role': '系统内置角色无法删除。',
  'Role is assigned to users': '仍有用户使用此角色，请先调整用户角色后再删除。',
  'Cannot deactivate yourself or remove your own admin access': '不能停用当前管理员自己或移除自身后台权限。',
  'Cannot remove your own admin access': '不能移除当前管理员自己的后台权限。',
  'User not found': '找不到该用户。',
  'Not enough matching words in this scope': '当前语言与词库范围内可用词汇不足，请换一个词库或扩大范围。',
  'Passage not found': '找不到这篇阅读文章。',
};

export const errorMessage = (error: unknown) => error instanceof Error ? error.message : '操作未完成，请重试。';

export async function request<Result>(path: string, init?: RequestInit): Promise<Result> {
  let response: Response;
  try { response = await fetch(`/api${path}`, { credentials: 'same-origin', ...init }); }
  catch (error) {
    if (init?.signal?.aborted) throw error;
    throw new ApiError(0, '无法连接到 Kotobit 服务，请检查连接后重试。');
  }
  if (!response.ok) {
    const body: { detail?: unknown } | null = await response.json().catch(() => null);
    const detail = body?.detail;
    const first: unknown = Array.isArray(detail) ? detail[0] : null;
    const field = first && typeof first === 'object' && 'loc' in first && Array.isArray(first.loc) ? first.loc.slice(1).join('.') : '';
    throw new ApiError(response.status, typeof detail === 'string' ? errorLabels[detail] ?? `请求未完成：${detail}`
      : response.status === 422 ? `请检查${field ? `「${field}」字段` : '输入内容'}。` : `服务请求失败（${response.status}），请重试。`);
  }
  if (response.status === 204) return undefined as Result;
  return response.json() as Promise<Result>;
}

const json = (method: 'POST' | 'PATCH', body: object, signal?: AbortSignal): RequestInit => ({
  method, body: JSON.stringify(body), headers: { 'Content-Type': 'application/json' }, signal,
});
function query(params: object = {}) {
  const values = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) if (value !== undefined && value !== '') values.set(key, String(value));
  return values.size ? `?${values}` : '';
}
type PageFilters = { limit?: number; offset?: number };
type ExampleFilters = PageFilters & { lang?: Lang; q?: string; source_type?: SourceType };
type WordFilters = ExampleFilters & { deck_id?: string; recordings?: 'voices' | 'bili' | 'season' };

export const health = (signal?: AbortSignal) => request<Health>('/health', { signal });

export const auth = {
  me: (signal?: AbortSignal) => request<UserMe>('/auth/me', { signal }),
  login: (data: { phone: string; password: string }) => request<UserMe>('/auth/login', json('POST', data)),
  register: (data: { phone: string; password: string; display_name?: string }) => request<UserMe>('/auth/register', json('POST', data)),
  logout: () => request<void>('/auth/logout', { method: 'POST' }),
};

export const admin = {
  storage: (signal?: AbortSignal) => request<{ free_bytes: number; reserve_bytes: number; media_available_bytes: number }>(
    '/admin/storage', { signal },
  ),
  permissions: (signal?: AbortSignal) => request<PermissionDef[]>('/admin/permissions', { signal }),
  roles: {
    list: (signal?: AbortSignal) => request<RoleDetail[]>('/admin/roles', { signal }),
    create: (data: RoleCreate) => request<RoleDetail>('/admin/roles', json('POST', data)),
    patch: (id: string, data: RolePatch) => request<RoleDetail>(`/admin/roles/${encodeURIComponent(id)}`, json('PATCH', data)),
    delete: (id: string) => request<void>(`/admin/roles/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  },
  users: {
    list: (signal?: AbortSignal) => request<AdminUserDetail[]>('/admin/users', { signal }),
    create: (data: AdminUserCreate) => request<AdminUserDetail>('/admin/users', json('POST', data)),
    patch: (id: number, data: AdminUserPatch) => request<AdminUserDetail>(`/admin/users/${id}`, json('PATCH', data)),
  },
};

export const decks = {
  scenes: (id: string, q: string, offset: number, signal?: AbortSignal) =>
    request<ScenePage>(`/decks/${encodeURIComponent(id)}/scenes${query({ q: q || undefined, offset, limit: 12 })}`, { signal }),
  dailyScene: (signal?: AbortSignal) => request<DailyScene | null>('/decks/daily-scene', { signal }),
  guestSamples: (signal?: AbortSignal) => request<{deck: string; word: string}[]>('/decks/guest-samples', { signal }),
  episodes: (id: string, signal?: AbortSignal) =>
    request<LearningEpisode[]>(`/decks/${encodeURIComponent(id)}/episodes`, { signal }),
  list: (signal?: AbortSignal) => request<Deck[]>('/decks', { signal }),
  wordPosition: (deckId: string, text: string, lang?: Lang, signal?: AbortSignal, publicOnly?: boolean) =>
    request<{ word_id: number; position: number }>(`/decks/${encodeURIComponent(deckId)}/word-position${query({ text, lang, public_only: publicOnly })}`, { signal }),
  create: (data: DeckCreate) => request<Deck>('/decks', json('POST', data)),
  delete: (id: string) => request<void>(`/decks/${encodeURIComponent(id)}`, { method: 'DELETE' }),
};
export const words = {
  list: (filters?: WordFilters, signal?: AbortSignal) => request<WordPage>(`/words${query(filters)}`, { signal }),
  get: (id: number, signal?: AbortSignal, expected_user_id?: number) => request<Word>(`/words/${id}${query({expected_user_id})}`, { signal }),
  create: (data: WordCreate) => request<Word>('/words', json('POST', data)),
  patch: (id: number, data: WordPatch) => request<Word>(`/words/${id}`, json('PATCH', data)),
  delete: (id: number) => request<void>(`/words/${id}`, { method: 'DELETE' }),
  addExample: (id: number, data: ExampleCreate) => request<Example>(`/words/${id}/examples`, json('POST', data)),
  lookup: (params: { lang: Lang; q: string; lemma?: string; reading?: string; expected_user_id?: number }, signal?: AbortSignal) =>
    request<WordLookupResult>(`/words/lookup${query(params)}`, { signal }),
  saveDictionary: (entry: DictionaryEntry, expected_user_id: number) =>
    request<{ word_id: number; created: boolean }>('/words/dictionary/save', json('POST', {
      source_id: entry.source_id, entry_id: entry.id, fingerprint: entry.fingerprint, expected_user_id,
    })),
  masteryBatch: (data: { lang: Lang; terms: string[] }, signal?: AbortSignal) =>
    request<MasteryBatchResponse>('/words/mastery-batch', json('POST', data, signal)),
  save: (id: number, expected_user_id?: number) => request<SaveWordResult>(`/words/${id}/save${query({expected_user_id})}`, { method: 'POST' }),
  unsave: (id: number, expected_user_id?: number) => request<SaveWordResult>(`/words/${id}/save${query({expected_user_id})}`, { method: 'DELETE' }),
  related: (id: number, limit = 12, signal?: AbortSignal) =>
    request<WordSummary[]>(`/words/${id}/related${query({ limit })}`, { signal }),
};
export const searchExamples = (filters: ExampleFilters & { q: string }, signal?: AbortSignal) => request<Example[]>(`/examples/search${query(filters)}`, { signal });
export const review = {
  journal: (owner: number, signal?: AbortSignal, before?: string) =>
    request<StudyJournal>(`/review/journal${query({ expected_user_id: owner, before })}`, { signal }),
  queue: (filters?: { deck_id?: string; lang?: Lang; limit?: number }, signal?: AbortSignal) => request<ReviewCard[]>(`/review/queue${query(filters)}`, { signal }),
  quiz: (filters?: { deck_id?: string; lang?: Lang; limit?: number; word_ids?: string; due_only?: boolean; daily_plan?: boolean; video_only?: boolean; resume?: boolean; expected_user_id?: number }, signal?: AbortSignal) => request<QuizCard[]>(`/review/quiz${query(filters)}`, { signal }),
  submit: (data: { word_id: number; rating: Rating; request_id?: string; expected_user_id?: number }) => request<ReviewResult>(
    '/review/submit', json('POST', data, data.request_id ? AbortSignal.timeout(20_000) : undefined),
  ),
  stats: (signal?: AbortSignal) => request<ReviewStats>('/review/stats', { signal }),
  master: (word_id: number, expected_user_id?: number) => request<ReviewState>('/review/master', json('POST', { word_id, expected_user_id })),
  unmaster: (word_id: number, expected_user_id?: number) => request<ReviewState>('/review/unmaster', json('POST', { word_id, expected_user_id })),
  mistakes: (filters?: WordFilters & {scope?: MistakeScope; expected_user_id?: number}, signal?: AbortSignal) =>
    request<Omit<WordPage,'items'> & {items: MistakeWord[]}>(`/review/mistakes${query(filters)}`, { signal }),
  plan: {
    get: (signal?: AbortSignal) => request<StudyPlanDetail>('/review/plan', { signal }),
    patch: (data: { expected_user_id?: number; active_deck_id?: string; daily_new_goal?: number; daily_review_goal?: number }) =>
      request<StudyPlanDetail>('/review/plan', json('PATCH', data)),
  },
  analytics: (days = 90, signal?: AbortSignal) => request<ReviewAnalytics>(`/review/analytics${query({ days })}`, { signal }),
};
export const tts = {
  synthesize: (data: { text: string; lang: Lang; voice?: string | null }, signal?: AbortSignal) => request<Speech>('/tts', json('POST', data, signal)),
  voices: (signal?: AbortSignal) => request<Record<Lang, string[]>>('/tts/voices', { signal }),
};

const tokenCache = new Map<string, Promise<{ tokens: Token[] }>>();
export const nlp = {
  analyzeText(text: string, lang: Lang) {
    if (!text.trim()) return Promise.resolve({ tokens: [] as Token[] });
    const key = JSON.stringify([lang, text]);
    const cached = tokenCache.get(key);
    if (cached) { tokenCache.delete(key); tokenCache.set(key, cached); return cached; }
    const result = request<{ tokens: Token[] }>('/nlp/analyze', json('POST', { text, lang })).catch((error: unknown) => {
      if (tokenCache.get(key) === result) tokenCache.delete(key);
      throw error;
    });
    tokenCache.set(key, result);
    if (tokenCache.size > 256) tokenCache.delete(tokenCache.keys().next().value!);
    return result;
  },
};

async function resizeImage(file: File, maxSide: number, quality: number, name: string): Promise<File> {
  if (!file.size) throw new Error('图片为空，请重新选择。');
  const source = URL.createObjectURL(file);
  try {
    const image = new Image();
    image.src = source;
    try { await image.decode(); } catch { throw new Error('无法读取图片，请试试 PNG、JPEG、WebP 或 GIF。'); }
    const scale = Math.min(1, maxSide / Math.max(image.naturalWidth, image.naturalHeight));
    const canvas = document.createElement('canvas');
    canvas.width = Math.max(1, Math.round(image.naturalWidth * scale));
    canvas.height = Math.max(1, Math.round(image.naturalHeight * scale));
    const context = canvas.getContext('2d');
    if (!context) throw new Error('无法处理图片，请换一个浏览器重试。');
    context.fillStyle = '#fff';
    context.fillRect(0, 0, canvas.width, canvas.height);
    context.drawImage(image, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, 'image/jpeg', quality));
    if (!blob) throw new Error('图片压缩失败，请换一张图片重试。');
    return new File([blob], name, { type: blob.type });
  } finally { URL.revokeObjectURL(source); }
}

export async function compressImage(file: File): Promise<File> {
  return resizeImage(file, 1280, 0.9, 'screenshot.jpg');
}

export const ai = {
  translate: (data: { text: string; target_lang?: TargetLang; include_vocab?: boolean; expected_user_id?: number } & Partial<TranslationOptions>, signal?: AbortSignal) => request<Translation>('/ai/translate', json('POST', data, signal)),
  async translateImage(file: File, target_lang: TargetLang = 'zh', signal?: AbortSignal) {
    const body = new FormData();
    const compressed = await compressImage(file);
    body.set('image', compressed);
    body.set('target_lang', target_lang);
    try {
      const thumb = await resizeImage(compressed, 320, 0.72, 'thumb.jpg');
      if (thumb.size <= 280 * 1024) body.set('thumbnail', thumb);
    } catch { /* optional thumbnail */ }
    return request<ImageTranslation>('/ai/translate-image', { method: 'POST', body, signal });
  },
  correct: (data: { text: string; lang: Lang; context?: string }, signal?: AbortSignal) => request<Correction>('/ai/correct', json('POST', data, signal)),
  microStory: (data: { word_ids: number[]; lang?: Lang | null; level?: string }, signal?: AbortSignal) => request<MicroStory>('/ai/micro-story', json('POST', data, signal)),
  mnemonic: (word_id: number, force = false) => request<MnemonicResponse>('/ai/mnemonic', json('POST', { word_id, force })),
  history: {
    list: (filters?: { kind?: AiHistoryKind; q?: string; starred?: boolean; limit?: number; offset?: number }, signal?: AbortSignal) =>
      request<AiHistoryPage>(`/ai/history${query(filters)}`, { signal }),
    star: (id: number, starred: boolean) => request<AiHistoryItem>(`/ai/history/${id}`, json('PATCH', { starred })),
    remove: (id: number) => request<void>(`/ai/history/${id}`, { method: 'DELETE' }),
    clear: (includeStarred = false) => request<void>(`/ai/history${query({ include_starred: includeStarred })}`, { method: 'DELETE' }),
  },
};
export const packs = {
  importPack(file: File) {
    if (!/\.(json|zip)$/i.test(file.name)) return Promise.reject(new Error('请选择 .json 或 .zip 内容包。'));
    if (file.size > 50 * 1024 ** 2) return Promise.reject(new Error('内容包不能超过 50 MB。'));
    const body = new FormData(); body.set('file', file);
    return request<PackReport>('/packs/import', { method: 'POST', body });
  },
  exportPack: (deckId: string) => `/api/packs/export/${encodeURIComponent(deckId)}`,
};

export const reading = {
  generate: (data: ReadingGenerateRequest, signal?: AbortSignal) => request<ReadingPassageDetail>('/reading/generate', json('POST', data, signal)),
  importText: (data: { lang: Lang; title: string; title_zh?: string; text: string; source_label?: string; style?: ReadingStyle }) =>
    request<ReadingPassageDetail>('/reading/import-text', json('POST', data)),
  generateQuestions: (id: number, data: { question_types?: ReadingQuestionType[]; question_count?: number }) =>
    request<ReadingPassageDetail>(`/reading/${id}/questions`, json('POST', data)),
  list: (filters?: { lang?: Lang; deck_id?: string; scope?: 'all' | 'mine' | 'public' | 'studied'; source_kind?: ReadingSourceKind; video_only?: boolean; limit?: number; offset?: number }, signal?: AbortSignal) =>
    request<ReadingPage>(`/reading${query(filters)}`, { signal }),
  get: (id: number, signal?: AbortSignal) => request<ReadingPassageDetail>(`/reading/${id}`, { signal }),
  submit: (id: number, answers: Record<string, number>, expected_revision?: number) =>
    request<ReadingSubmitResponse>(`/reading/${id}/submit`, json('POST', { answers, expected_revision })),
  patch: (id: number, data: { is_public: boolean }) => request<ReadingPassageDetail>(`/reading/${id}`, json('PATCH', data)),
  remove: (id: number) => request<void>(`/reading/${id}`, { method: 'DELETE' }),
};
