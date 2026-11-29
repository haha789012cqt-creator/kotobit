import { ArrowRight, AudioLines, BookOpen, Lock, Phone, ShieldCheck, Sparkles, UserRound, Volume2 } from 'lucide-react';
import { useState } from 'react';
import type { FormEvent } from 'react';
import { auth, errorMessage } from '../lib/api';
import type { UserMe } from '../lib/api';
import { ErrorNotice } from '../components/Ui';

export default function AuthView({ onAuthenticated }: { onAuthenticated: (user: UserMe) => void }) {
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [phone, setPhone] = useState('');
  const [password, setPassword] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const cleanedPhone = phone.trim();
    if (!/^\+?[0-9]{6,20}$/.test(cleanedPhone)) {
      setError('请输入正确的手机号（6–20 位数字）。');
      return;
    }
    if (mode === 'register' && password.length < 6) {
      setError('密码长度至少为 6 位。');
      return;
    }
    setBusy(true);
    setError('');
    try {
      const user = mode === 'login'
        ? await auth.login({ phone: cleanedPhone, password })
        : await auth.register({ phone: cleanedPhone, password, display_name: displayName.trim() });
      onAuthenticated(user);
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth-shell">
      <div className="auth-layout">
        <section className="auth-showcase">
          <div className="auth-brand">
            <span className="brand-icon"><AudioLines size={22} strokeWidth={2.2} /></span>
            <div>
              <strong>Kotobit</strong>
              <small>言葉 × Bit · 英日语境学习室</small>
            </div>
          </div>

          <div className="auth-hero-copy">
            <p className="eyebrow"><i /> BILINGUAL IMMERSION STUDIO</p>
            <h1>在真实语境里，<br />听懂、读出每一个词。</h1>
            <p className="auth-lead">
              从点击即读的英日双语词库，到动漫与现实场景例句、FSRS 科学复习与 AI 截图翻译——所有进度按账号独立保存。
            </p>
          </div>

          <div className="auth-specimen">
            <div className="specimen-card specimen-ja">
              <div className="specimen-top">
                <span className="badge lang-ja">日本語 · 动漫</span>
                <span className="specimen-pitch">[0] 名</span>
              </div>
              <div className="specimen-word" lang="ja">
                <ruby>寿<rt>じゅ</rt>命<rt>みょう</rt></ruby>
              </div>
              <p className="specimen-quote" lang="ja">「人間の寿命は短いってわかっていたのに…」</p>
              <span className="specimen-source">葬送のフリーレン · EP01</span>
            </div>

            <div className="specimen-card specimen-en">
              <div className="specimen-top">
                <span className="badge lang-en">English · Daily</span>
                <span className="specimen-pitch">/ˈfɪɡjər aʊt/</span>
              </div>
              <div className="specimen-word">figure out</div>
              <p className="specimen-quote">“We have six minutes to figure out which train she got on.”</p>
              <span className="specimen-source">点击单词或句子即可发音</span>
            </div>
          </div>

          <div className="auth-features">
            <span><Volume2 size={15} /> 全句点词发声</span>
            <span><BookOpen size={15} /> 动漫 / 现实双语境</span>
            <span><Sparkles size={15} /> AI 翻译与纠错</span>
            <span><ShieldCheck size={15} /> 独立词本与复习曲线</span>
          </div>
        </section>

        <section className="card auth-card" aria-label={mode === 'login' ? '登录' : '注册'}>
          <div className="auth-tabs" role="tablist">
            <button
              type="button"
              role="tab"
              aria-selected={mode === 'login'}
              onClick={() => { setMode('login'); setError(''); }}
            >
              手机号登录
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={mode === 'register'}
              onClick={() => { setMode('register'); setError(''); }}
            >
              新用户注册
            </button>
          </div>

          <form className="form-stack auth-form" onSubmit={submit}>
            <div className="auth-form-head">
              <h2>{mode === 'login' ? '欢迎回来' : '创建学习账号'}</h2>
              <p className="muted">
                {mode === 'login'
                  ? '输入手机号和密码进入你的个人学习空间。'
                  : '注册后默认分配为「普通用户」，由管理员为你配置功能权限与 AI 额度。'}
              </p>
            </div>

            <label>
              <span><Phone size={14} /> 手机号</span>
              <input
                type="tel"
                inputMode="tel"
                autoComplete="username"
                placeholder="请输入手机号"
                value={phone}
                onChange={event => setPhone(event.target.value)}
                required
                disabled={busy}
              />
            </label>

            {mode === 'register' && (
              <label>
                <span><UserRound size={14} /> 昵称（选填）</span>
                <input
                  type="text"
                  maxLength={60}
                  placeholder="例如：小林"
                  value={displayName}
                  onChange={event => setDisplayName(event.target.value)}
                  disabled={busy}
                />
              </label>
            )}

            <label>
              <span><Lock size={14} /> 密码</span>
              <input
                type="password"
                autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
                placeholder={mode === 'register' ? '至少 6 位字符' : '请输入密码'}
                value={password}
                onChange={event => setPassword(event.target.value)}
                required
                minLength={mode === 'register' ? 6 : 1}
                disabled={busy}
              />
            </label>

            {error && <ErrorNotice message={error} />}

            <button className="btn primary auth-submit" disabled={busy}>
              {busy ? '请稍候…' : mode === 'login' ? '登录 Kotobit' : '注册并进入'}
              <ArrowRight size={16} />
            </button>
          </form>

          <p className="auth-footnote">
            {mode === 'login' ? (
              <>还没有账号？<button type="button" className="text-btn" onClick={() => { setMode('register'); setError(''); }}>立即注册</button></>
            ) : (
              <>已有账号？<button type="button" className="text-btn" onClick={() => { setMode('login'); setError(''); }}>返回登录</button></>
            )}
          </p>
        </section>
      </div>
    </div>
  );
}
