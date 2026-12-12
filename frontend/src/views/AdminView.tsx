import { Check, CheckCircle2, KeyRound, Plus, Save, ShieldCheck, Sliders, Trash2, UserCheck, UserPlus, Users, UserX } from 'lucide-react';
import { useCallback, useEffect, useMemo, useState } from 'react';
import type { FormEvent } from 'react';
import { admin, errorMessage } from '../lib/api';
import type { AdminUserDetail, PermissionDef, PermissionKey, RoleDetail } from '../lib/api';
import { useApp } from '../lib/settings';
import { useLoad } from '../lib/ui';
import { Empty, ErrorNotice, Loading, Modal } from '../components/Ui';
import { RoomHeading } from '../rooms/RoomHeading';
import { Pixel } from '../rooms/Pixel';

type AdminTab = 'users' | 'roles';

function formatQuota(quota: number) {
  if (quota < 0) return '不限';
  if (quota === 0) return '0（未开通）';
  return `${quota} 次/天`;
}

function formatDate(value: string | null) {
  if (!value) return '从未登录';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' });
}

function PermissionGrid({
  catalog,
  selected,
  disabled,
  onToggle,
}: {
  catalog: PermissionDef[];
  selected: PermissionKey[];
  disabled?: boolean;
  onToggle: (key: PermissionKey) => void;
}) {
  const groups = useMemo(() => {
    const map = new Map<string, PermissionDef[]>();
    for (const item of catalog) {
      const list = map.get(item.group) ?? [];
      list.push(item);
      map.set(item.group, list);
    }
    return [...map.entries()];
  }, [catalog]);

  return (
    <div className="perm-groups">
      {groups.map(([group, items]) => (
        <div className="perm-group" key={group}>
          <div className="perm-group-title">{group}</div>
          <div className="perm-list">
            {items.map(perm => {
              const checked = selected.includes(perm.key);
              return (
                <label className={`perm-chip ${checked ? 'checked' : ''} ${disabled ? 'disabled' : ''}`} key={perm.key}>
                  <input
                    type="checkbox"
                    checked={checked}
                    disabled={disabled}
                    onChange={() => onToggle(perm.key)}
                  />
                  <span className="perm-box">{checked && <Check size={12} strokeWidth={3} />}</span>
                  <span className="perm-text">
                    <strong>{perm.label}</strong>
                    <small>{perm.description}</small>
                  </span>
                </label>
              );
            })}
          </div>
        </div>
      ))}
    </div>
  );
}

function CreateUserModal({
  roles,
  onClose,
  onCreated,
}: {
  roles: RoleDetail[];
  onClose: () => void;
  onCreated: () => void;
}) {
  const [phone, setPhone] = useState('');
  const [password, setPassword] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [roleId, setRoleId] = useState('user');
  const [quotaStr, setQuotaStr] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError('');
    try {
      const quotaVal = quotaStr.trim() === '' ? null : Number(quotaStr.trim());
      if (quotaVal !== null && (!Number.isInteger(quotaVal) || quotaVal < -1)) {
        throw new Error('独立额度请填写 -1（不限）或 ≥ 0 的整数，留空则跟随角色默认。');
      }
      await admin.users.create({
        phone: phone.trim(),
        password,
        display_name: displayName.trim(),
        role_id: roleId,
        daily_ai_quota_override: quotaVal,
      });
      onCreated();
      onClose();
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title="新增用户" onClose={onClose} busy={busy}>
      <form className="form-stack" onSubmit={submit}>
        <div className="form-row">
          <label>手机号<input value={phone} onChange={e => setPhone(e.target.value)} placeholder="11 位手机号" required /></label>
          <label>昵称<input value={displayName} onChange={e => setDisplayName(e.target.value)} placeholder="选填" /></label>
        </div>
        <div className="form-row">
          <label>初始密码<input type="password" value={password} onChange={e => setPassword(e.target.value)} placeholder="至少 6 位" minLength={6} required /></label>
          <label>
            分配角色
            <select value={roleId} onChange={e => setRoleId(e.target.value)}>
              {roles.map(role => <option key={role.id} value={role.id}>{role.name} ({role.id})</option>)}
            </select>
          </label>
        </div>
        <label>
          独立 AI 每日额度（留空跟随角色默认，-1 表示不限）
          <input type="number" min={-1} value={quotaStr} onChange={e => setQuotaStr(e.target.value)} placeholder="留空 = 跟随角色" />
        </label>
        {error && <ErrorNotice message={error} />}
        <div className="form-actions">
          <button type="button" className="btn" onClick={onClose} disabled={busy}>取消</button>
          <button className="btn primary" disabled={busy}>{busy ? '正在创建…' : '创建用户'}</button>
        </div>
      </form>
    </Modal>
  );
}

function CreateRoleModal({
  catalog,
  onClose,
  onCreated,
}: {
  catalog: PermissionDef[];
  onClose: () => void;
  onCreated: () => void;
}) {
  const [id, setId] = useState('');
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [quota, setQuota] = useState('20');
  const [perms, setPerms] = useState<PermissionKey[]>(['vocab.read', 'vocab.write', 'review.use', 'ai.translate']);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  function togglePerm(key: PermissionKey) {
    setPerms(list => (list.includes(key) ? list.filter(k => k !== key) : [...list, key]));
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const cleanedId = id.trim().toLowerCase();
    if (!/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(cleanedId)) {
      setError('角色标识仅支持小写字母、数字和连字符，例如 vip 或 member。');
      return;
    }
    const parsedQuota = Number(quota.trim());
    if (!Number.isInteger(parsedQuota) || parsedQuota < -1) {
      setError('每日 AI 额度需为 -1（不限）或 ≥ 0 的整数。');
      return;
    }
    setBusy(true);
    setError('');
    try {
      await admin.roles.create({
        id: cleanedId,
        name: name.trim(),
        description: description.trim(),
        permissions: perms,
        daily_ai_quota: parsedQuota,
      });
      onCreated();
      onClose();
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title="新建角色" onClose={onClose} busy={busy}>
      <form className="form-stack" onSubmit={submit}>
        <div className="form-row">
          <label>角色名称<input value={name} onChange={e => setName(e.target.value)} placeholder="如：VIP 学习者" required /></label>
          <label>角色标识<input value={id} onChange={e => setId(e.target.value)} placeholder="如：vip" required spellCheck={false} /></label>
        </div>
        <div className="form-row">
          <label>说明<input value={description} onChange={e => setDescription(e.target.value)} placeholder="该角色的适用人群" /></label>
          <label>默认每日 AI 额度（-1=不限）<input type="number" min={-1} value={quota} onChange={e => setQuota(e.target.value)} required /></label>
        </div>
        <div>
          <p className="field-caption">勾选该角色可用的功能权限</p>
          <PermissionGrid catalog={catalog} selected={perms} onToggle={togglePerm} />
        </div>
        {error && <ErrorNotice message={error} />}
        <div className="form-actions">
          <button type="button" className="btn" onClick={onClose} disabled={busy}>取消</button>
          <button className="btn primary" disabled={busy}>{busy ? '正在创建…' : '创建角色'}</button>
        </div>
      </form>
    </Modal>
  );
}

function UserRowCard({
  user,
  roles,
  catalog,
  isSelf,
  onSaved,
}: {
  user: AdminUserDetail;
  roles: RoleDetail[];
  catalog: PermissionDef[];
  isSelf: boolean;
  onSaved: (msg: string) => void;
}) {
  const [roleId, setRoleId] = useState(user.role_id);
  const [quotaStr, setQuotaStr] = useState(user.daily_ai_quota_override === null ? '' : String(user.daily_ai_quota_override));
  const [customPermsEnabled, setCustomPermsEnabled] = useState(user.permissions_override !== null);
  const [customPerms, setCustomPerms] = useState<PermissionKey[]>(user.permissions_override ?? user.effective_permissions);
  const [expanded, setExpanded] = useState(false);
  const [resetPwd, setResetPwd] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    setRoleId(user.role_id);
    setQuotaStr(user.daily_ai_quota_override === null ? '' : String(user.daily_ai_quota_override));
    setCustomPermsEnabled(user.permissions_override !== null);
    setCustomPerms(user.permissions_override ?? user.effective_permissions);
  }, [user]);

  const isRoleAdmin = roleId === 'admin';
  const dirty =
    roleId !== user.role_id ||
    quotaStr !== (user.daily_ai_quota_override === null ? '' : String(user.daily_ai_quota_override)) ||
    customPermsEnabled !== (user.permissions_override !== null) ||
    (customPermsEnabled && JSON.stringify([...customPerms].sort()) !== JSON.stringify([...(user.permissions_override ?? [])].sort())) ||
    resetPwd.trim().length > 0;

  async function saveChanges() {
    setBusy(true);
    setError('');
    try {
      const quotaVal = quotaStr.trim() === '' ? null : Number(quotaStr.trim());
      if (quotaVal !== null && (!Number.isInteger(quotaVal) || quotaVal < -1)) {
        throw new Error('额度请填写 -1（不限）或 ≥ 0 的整数，留空跟随角色默认。');
      }
      const patch: Parameters<typeof admin.users.patch>[1] = {
        role_id: roleId,
        daily_ai_quota_override: isRoleAdmin ? null : quotaVal,
        permissions_override: isRoleAdmin ? null : customPermsEnabled ? customPerms : null,
      };
      if (resetPwd.trim()) {
        if (resetPwd.trim().length < 6) throw new Error('新密码至少需要 6 位。');
        patch.password = resetPwd.trim();
      }
      await admin.users.patch(user.id, patch);
      setResetPwd('');
      onSaved(`已更新用户 ${user.phone} 的配置`);
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setBusy(false);
    }
  }

  async function toggleActive() {
    setBusy(true);
    setError('');
    try {
      await admin.users.patch(user.id, { is_active: !user.is_active });
      onSaved(user.is_active ? `已停用 ${user.phone}` : `已重新启用 ${user.phone}`);
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setBusy(false);
    }
  }

  const quotaPct = user.effective_daily_ai_quota > 0
    ? Math.min(100, Math.round((user.ai_used_today / user.effective_daily_ai_quota) * 100))
    : 0;

  return (
    <article className={`card admin-user-card ${!user.is_active ? 'user-disabled' : ''}`}>
      <div className="admin-user-top">
        <div className="admin-user-identity">
          <div className={`user-avatar ${user.role_id === 'admin' ? 'avatar-admin' : ''}`}>
            {user.role_id === 'admin' ? <ShieldCheck size={18} /> : <Users size={17} />}
          </div>
          <div>
            <div className="inline-wrap">
              <strong className="user-phone">{user.phone}</strong>
              {user.display_name && <span className="muted">{user.display_name}</span>}
              {isSelf && <span className="badge lang-en">当前账号</span>}
              <span className={`badge ${user.is_active ? 'scene-real_life' : 'scene-drama'}`}>
                {user.is_active ? '正常' : '已停用'}
              </span>
              {user.permissions_override !== null && <span className="badge scene-ai">单独权限</span>}
            </div>
            <p className="muted small-copy">
              注册于 {formatDate(user.created_at)} · 最近登录 {formatDate(user.last_login_at)} · 生效权限 {user.effective_permissions.length} 项
            </p>
          </div>
        </div>

        <div className="admin-user-controls">
          <label className="compact-field">
            <span>所属角色</span>
            <select
              className="field"
              value={roleId}
              disabled={busy || isSelf}
              onChange={e => {
                const nextRole = e.target.value;
                setRoleId(nextRole);
                const found = roles.find(r => r.id === nextRole);
                if (found && !customPermsEnabled) setCustomPerms(found.permissions);
              }}
            >
              {roles.map(role => <option key={role.id} value={role.id}>{role.name}</option>)}
            </select>
          </label>

          <label className="compact-field">
            <span>独立额度（留空={formatQuota(roles.find(r => r.id === roleId)?.daily_ai_quota ?? user.role_daily_ai_quota)}）</span>
            <input
              className="field quota-input"
              type="number"
              min={-1}
              placeholder="跟随角色"
              value={isRoleAdmin ? '-1' : quotaStr}
              disabled={busy || isRoleAdmin}
              onChange={e => setQuotaStr(e.target.value)}
            />
          </label>

          <div className="quota-meter">
            <div className="inline-wrap">
              <span className="small-copy muted">今日 AI</span>
              <strong className="small-copy">
                {user.ai_used_today} / {formatQuota(user.effective_daily_ai_quota)}
              </strong>
            </div>
            {user.effective_daily_ai_quota > 0 && (
              <div className="meter-track"><div className="meter-fill" style={{ width: `${quotaPct}%` }} /></div>
            )}
          </div>
        </div>
      </div>

      <div className="admin-user-actions">
        <button type="button" className="btn small" onClick={() => setExpanded(!expanded)}>
          <Sliders size={14} />{expanded ? '收起高级设置' : '勾选单独权限 / 改密'}
        </button>
        {!isSelf && (
          <button type="button" className="btn small" disabled={busy} onClick={() => void toggleActive()}>
            {user.is_active ? <><UserX size={14} />停用</> : <><UserCheck size={14} />启用</>}
          </button>
        )}
        <button type="button" className="btn small primary" disabled={busy || !dirty} onClick={() => void saveChanges()}>
          <Save size={14} />{busy ? '保存中…' : '保存更改'}
        </button>
      </div>

      {expanded && (
        <div className="admin-user-drawer stack">
          <div className="section-row">
            <label className="switch-label">
              <input
                type="checkbox"
                checked={customPermsEnabled}
                disabled={isRoleAdmin || isSelf}
                onChange={e => {
                  setCustomPermsEnabled(e.target.checked);
                  if (e.target.checked && user.permissions_override === null) {
                    const roleObj = roles.find(r => r.id === roleId);
                    setCustomPerms(roleObj ? roleObj.permissions : user.effective_permissions);
                  }
                }}
              />
              <span className="switch-track" />
              覆盖角色权限（为该用户单独勾选）
            </label>
            <label className="inline-wrap pwd-reset">
              <KeyRound size={14} className="muted" />
              <input
                className="field"
                type="password"
                placeholder="重置新密码（选填，≥6位）"
                value={resetPwd}
                onChange={e => setResetPwd(e.target.value)}
              />
            </label>
          </div>

          <PermissionGrid
            catalog={catalog}
            selected={isRoleAdmin ? catalog.map(c => c.key) : customPermsEnabled ? customPerms : (roles.find(r => r.id === roleId)?.permissions ?? [])}
            disabled={isRoleAdmin || !customPermsEnabled || isSelf}
            onToggle={key => setCustomPerms(list => (list.includes(key) ? list.filter(k => k !== key) : [...list, key]))}
          />
        </div>
      )}

      {error && <ErrorNotice message={error} />}
    </article>
  );
}

function RoleCard({
  role,
  catalog,
  onSaved,
}: {
  role: RoleDetail;
  catalog: PermissionDef[];
  onSaved: (msg: string) => void;
}) {
  const [name, setName] = useState(role.name);
  const [description, setDescription] = useState(role.description);
  const [quota, setQuota] = useState(String(role.daily_ai_quota));
  const [perms, setPerms] = useState<PermissionKey[]>(role.permissions);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    setName(role.name);
    setDescription(role.description);
    setQuota(String(role.daily_ai_quota));
    setPerms(role.permissions);
  }, [role]);

  const isAdminRole = role.id === 'admin';
  const dirty =
    name !== role.name ||
    description !== role.description ||
    quota !== String(role.daily_ai_quota) ||
    JSON.stringify([...perms].sort()) !== JSON.stringify([...role.permissions].sort());

  async function save() {
    const parsedQuota = Number(quota.trim());
    if (!Number.isInteger(parsedQuota) || parsedQuota < -1) {
      setError('每日 AI 额度请填写 -1（不限）或 ≥ 0 的整数。');
      return;
    }
    setBusy(true);
    setError('');
    try {
      await admin.roles.patch(role.id, {
        name: name.trim(),
        description: description.trim(),
        permissions: isAdminRole ? catalog.map(c => c.key) : perms,
        daily_ai_quota: isAdminRole ? -1 : parsedQuota,
      });
      onSaved(`角色「${name.trim()}」权限与额度已保存`);
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    setBusy(true);
    setError('');
    try {
      await admin.roles.delete(role.id);
      onSaved(`已删除自定义角色「${role.name}」`);
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setBusy(false);
    }
  }

  return (
    <article className="card role-card stack">
      <div className="section-row">
        <div className="inline-wrap">
          <div className={`deck-icon ${isAdminRole ? '' : 'role-icon-alt'}`}>
            <Pixel name={isAdminRole ? 'crown' : 'sprout'} size={27} />
          </div>
          <div>
            <div className="inline-wrap">
              <h3>{role.name}</h3>
              <code className="role-slug">{role.id}</code>
              {role.is_system && <span className="badge neutral">系统角色</span>}
              <span className="badge lang-en">{role.user_count} 人</span>
            </div>
            <p className="muted small-copy">默认 AI 额度：{formatQuota(role.daily_ai_quota)} · 已开通 {role.permissions.length} 项权限</p>
          </div>
        </div>

        <div className="inline-wrap">
          {!role.is_system && (
            <button type="button" className="btn small delete-btn" disabled={busy || role.user_count > 0} title={role.user_count > 0 ? '该角色下仍有用户' : '删除角色'} onClick={() => void remove()}>
              <Trash2 size={14} />删除
            </button>
          )}
          <button type="button" className="btn small primary" disabled={busy || !dirty} onClick={() => void save()}>
            <Save size={14} />{busy ? '保存中…' : '保存角色'}
          </button>
        </div>
      </div>

      <div className="role-meta-grid">
        <label className="compact-field">
          <span>显示名称</span>
          <input className="field" value={name} onChange={e => setName(e.target.value)} disabled={busy} />
        </label>
        <label className="compact-field">
          <span>角色说明</span>
          <input className="field" value={description} onChange={e => setDescription(e.target.value)} placeholder="简短描述此角色" disabled={busy} />
        </label>
        <label className="compact-field">
          <span>默认每日 AI 额度（-1=不限，0=禁用）</span>
          <input className="field" type="number" min={-1} value={isAdminRole ? '-1' : quota} onChange={e => setQuota(e.target.value)} disabled={busy || isAdminRole} />
        </label>
      </div>

      <PermissionGrid
        catalog={catalog}
        selected={isAdminRole ? catalog.map(c => c.key) : perms}
        disabled={busy || isAdminRole}
        onToggle={key => setPerms(list => (list.includes(key) ? list.filter(k => k !== key) : [...list, key]))}
      />

      {isAdminRole && <p className="muted small-copy">管理员默认拥有全部功能权限且 AI 额度不受限制。</p>}
      {error && <ErrorNotice message={error} />}
    </article>
  );
}

const diskNumber = new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 2 });

function formatBytes(bytes: number) {
  const units = ['B', 'KiB', 'MiB', 'GiB', 'TiB'];
  const power = bytes > 0 ? Math.min(units.length - 1, Math.floor(Math.log2(bytes) / 10)) : 0;
  return `${diskNumber.format(bytes / 1024 ** power)} ${units[power]}`;
}

function StoragePanel() {
  const storage = useLoad(admin.storage);
  return <section className="card storage-panel" aria-label="媒体存储">
    <div className="section-row"><h2>媒体存储</h2>
      <button type="button" className="btn small" onClick={storage.retry}>刷新容量</button>
    </div>
    {storage.error ? <ErrorNotice message={storage.error} /> : !storage.data ? <Loading /> : <>
      <dl>
        <div><dt>磁盘可用</dt><dd>{formatBytes(storage.data.free_bytes)}</dd></div>
        <div><dt>系统预留</dt><dd>{formatBytes(storage.data.reserve_bytes)}</dd></div>
        <div><dt>媒体可写</dt><dd>{formatBytes(storage.data.media_available_bytes)}</dd></div>
      </dl>
      {storage.data.media_available_bytes === 0 && <p role="status">已达到系统预留空间，新媒体写入已暂停。</p>}
    </>}
  </section>;
}

export default function AdminView() {
  const { user: currentUser, refreshUser } = useApp();
  const [tab, setTab] = useState<AdminTab>('users');
  const [users, setUsers] = useState<AdminUserDetail[]>([]);
  const [roles, setRoles] = useState<RoleDetail[]>([]);
  const [catalog, setCatalog] = useState<PermissionDef[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [toast, setToast] = useState('');
  const [creatingUser, setCreatingUser] = useState(false);
  const [creatingRole, setCreatingRole] = useState(false);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const [u, r, p] = await Promise.all([admin.users.list(), admin.roles.list(), admin.permissions()]);
      setUsers(u);
      setRoles(r);
      setCatalog(p);
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void loadAll(); }, [loadAll]);

  function handleSaved(msg: string) {
    setToast(msg);
    void loadAll();
    refreshUser();
  }

  const totalAiToday = users.reduce((sum, u) => sum + u.ai_used_today, 0);
  const activeCount = users.filter(u => u.is_active).length;

  return (
    <div className="view-stack">
      <RoomHeading room="admin"
        title="后台管理"
        description="管理账号、角色、权限与每日 AI 额度。"
        action={
          tab === 'users' ? (
            <button className="btn primary" onClick={() => setCreatingUser(true)}><UserPlus size={16} />新增用户</button>
          ) : (
            <button className="btn primary" onClick={() => setCreatingRole(true)}><Plus size={16} />新建角色</button>
          )
        }
      />

      <div className="stats-strip">
        <div className="card stat"><div className="stat-icon"><Pixel name="heart" size={27}/></div><div><p>注册用户</p><strong>{users.length}</strong></div></div>
        <div className="card stat"><div className="stat-icon"><Pixel name="sprout" size={27}/></div><div><p>启用中</p><strong>{activeCount}</strong></div></div>
        <div className="card stat"><div className="stat-icon"><Pixel name="crown" size={27}/></div><div><p>角色数量</p><strong>{roles.length}</strong></div></div>
        <div className="card stat"><div className="stat-icon"><Pixel name="gem" size={27}/></div><div><p>今日全站 AI</p><strong>{totalAiToday}</strong></div></div>
      </div>

      <StoragePanel />

      {toast && (
        <div className="notice success-notice" role="status">
          <CheckCircle2 size={17} />
          <span>{toast}</span>
          <button className="btn small" onClick={() => setToast('')}>知道了</button>
        </div>
      )}

      <div className="card work-tabs">
        <button className="btn" aria-pressed={tab === 'users'} onClick={() => setTab('users')}>
          <Users size={16} />用户与额度管理 ({users.length})
        </button>
        <button className="btn" aria-pressed={tab === 'roles'} onClick={() => setTab('roles')}>
          <ShieldCheck size={16} />角色与权限勾选 ({roles.length})
        </button>
      </div>

      {error ? (
        <ErrorNotice message={error} retry={() => void loadAll()} />
      ) : loading ? (
        <div className="card"><Loading label="正在加载后台数据…" /></div>
      ) : tab === 'users' ? (
        <div className="stack">
          {!users.length ? (
            <div className="card"><Empty title="暂无用户" description="点击右上角新增用户，或等待用户自行注册。" /></div>
          ) : (
            users.map(item => (
              <UserRowCard
                key={item.id}
                user={item}
                roles={roles}
                catalog={catalog}
                isSelf={item.id === currentUser?.id}
                onSaved={handleSaved}
              />
            ))
          )}
        </div>
      ) : (
        <div className="stack">
          {roles.map(role => (
            <RoleCard key={role.id} role={role} catalog={catalog} onSaved={handleSaved} />
          ))}
        </div>
      )}

      {creatingUser && (
        <CreateUserModal roles={roles} onClose={() => setCreatingUser(false)} onCreated={() => handleSaved('新用户已创建')} />
      )}
      {creatingRole && (
        <CreateRoleModal catalog={catalog} onClose={() => setCreatingRole(false)} onCreated={() => handleSaved('新角色已创建')} />
      )}
    </div>
  );
}
