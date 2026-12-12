import { ArrowRight, Headphones, Lock, Phone, UserRound } from 'lucide-react';
import { useState } from 'react';
import type { FormEvent } from 'react';
import { auth, errorMessage } from '../lib/api';
import type { UserMe } from '../lib/api';
import { ErrorNotice } from '../components/Ui';
import { studyHash } from '../lib/studyLinks';
import { GuestScene } from '../components/GuestScene';

export default function AuthView({ onAuthenticated }: { onAuthenticated: (user: UserMe) => void }) {
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [phone, setPhone] = useState('');
  const [password, setPassword] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [continueWord, setContinueWord] = useState('');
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
        <header className="auth-showcase">
          <div className="auth-brand">
            <span className="brand-icon"><img src="/bit.svg" alt="" width="40" height="40" /></span>
            <div>
              <strong>Kotobit</strong>
              <small>言葉 × Bit · 英日语境学习室</small>
            </div>
            <button type="button" className="text-btn auth-mobile-login" onClick={() => document.getElementById('auth-phone')?.focus()}>{mode === 'login' ? '前往登录' : '前往注册'}</button>
          </div>
          <div className="auth-hero-copy">
            <p className="guest-label"><Headphones size={16}/> 英语电影 · 日语动画</p>
            <h1>听懂台词，<br/>记住单词。</h1>
            <p className="auth-lead">听段原声，猜猜词义。</p>
          </div>
        </header>

          <GuestScene onContinue={(deck, word) => {
            setContinueWord(word);
            const target = studyHash(deck, word);
            const focusPhone = () => document.getElementById('auth-phone')?.focus();
            if (window.location.hash === target) focusPhone();
            else {
              window.addEventListener('hashchange', focusPhone, { once: true });
              window.location.hash = target;
            }
          }} />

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
                {continueWord ? `进入账号后打开「${continueWord}」词卡。` : mode === 'login'
                  ? '登录后继续背词，收集旅行明信片。'
                  : '注册后默认分配为「普通用户」，由管理员为你配置功能权限与 AI 额度。'}
              </p>
            </div>

            <label>
              <span><Phone size={14} /> 手机号</span>
              <input
                id="auth-phone"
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
