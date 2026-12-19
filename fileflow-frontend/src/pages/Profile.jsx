import React, { useMemo } from 'react';
import { Link } from 'react-router-dom';
import { Mail, MapPin } from 'lucide-react';
import { useAuthStore } from '../store/useAuthStore';
import { avatarUrl } from '../utils/avatarUrl';
import { AchievementBadge, Icon, RecentActivity } from '../components/dashboard/LiveBits';
import { useLiveStats } from '../hooks/useLiveStats';
import { compact, count, digest, editDigest, evaluateAchievements, fillDays, formatColor, formatName, percent, relative, streaks } from '../utils/statsFormat';

export default function Profile() {
  const { user } = useAuthStore();
  const { stats, activity, ready, loading, activityError } = useLiveStats();
  const pending = !ready && loading;
  const d = useMemo(() => digest(stats), [stats]);
  const e = useMemo(() => editDigest(stats?.editing), [stats]);
  const streak = useMemo(() => streaks(fillDays(activity)), [activity]);
  const ach = useMemo(() => evaluateAchievements(stats, activity), [stats, activity]);
  const community = activity?.community || {};
  const showcase = useMemo(() => {
    const earned = ach.list.filter(a => a.earned).reverse();
    const next = ach.list.filter(a => !a.earned).sort((a, b) => b.progress - a.progress);
    return [...earned, ...next].slice(0, 8);
  }, [ach]);
  const usage = d.formats.slice(0, 5);
  const usageTotal = d.formats.reduce((sum, f) => sum + f.processed, 0);
  const usageOther = usageTotal - usage.reduce((sum, f) => sum + f.processed, 0);
  const stat = (value, cls = '') => <div className={`stat-cell-n ${cls}${pending ? ' wd-shimmer' : ''}`}>{value}</div>;

  const getInitials = (name) => {
    if (!name) return 'U';
    return name.split(' ').map(n => n[0]).join('').substring(0, 2).toUpperCase();
  };

  const getJoinDate = (dateString) => {
    if (!dateString) return 'recently';
    const date = new Date(dateString);
    return date.toLocaleString('default', { month: 'short', year: 'numeric' });
  };

  return (
    <div className="profile-wrap">
      {/* Banner */}
      <div className="profile-banner" style={{ background: user?.accentColor ? `linear-gradient(135deg, ${user.accentColor}44 0%, var(--bg-1) 100%)` : undefined }}>
        <div className="banner-pattern" style={{ backgroundImage: user?.accentColor ? `linear-gradient(${user.accentColor}55 1px, transparent 1px), linear-gradient(90deg, ${user.accentColor}55 1px, transparent 1px)` : undefined }}></div>
        <div className="banner-geo" style={{ borderWidth: '0 30px 52px 30px', borderColor: `transparent transparent ${user?.accentColor || 'var(--gold)'} transparent`, opacity: user?.accentColor ? 0.3 : 0.08, top: '20px', right: '120px' }}></div>
        <div className="banner-geo" style={{ borderWidth: '0 18px 31px 18px', borderColor: `transparent transparent ${user?.accentColor || 'var(--purple-2)'} transparent`, opacity: user?.accentColor ? 0.4 : 0.12, bottom: '30px', left: '40%', animation: 'float 7s ease-in-out infinite' }}></div>
        <div className="banner-edit">
          <Link to="/dashboard/settings" className="btn-ghost btn-sm">Edit profile</Link>
        </div>
      </div>

      {/* Identity */}
      <div className="profile-identity">
        <div className="profile-av" style={{ background: user?.hasAvatar ? `url(${avatarUrl(user._id, user.avatarVersion || 0)}) center/cover no-repeat` : (user?.accentColor || 'var(--purple)'), color: user?.accentColor ? '#fff' : 'var(--bg)' }}>
          {!user?.hasAvatar && getInitials(user?.name)}
        </div>
        <div className="profile-name-block">
          <h1 className="profile-name">{user?.name || 'User'}</h1>
          <div className="profile-handle">@{user?.handle || user?.name?.toLowerCase().replace(/\s+/g, '_') || 'user'} · Member since {getJoinDate(user?.createdAt)}</div>
          <div className="profile-badges">
            <span className="tag gold">{user?.role === 'admin' ? 'Admin' : 'Free beta'}</span>
            <span className="tag">{ach.rank.name}</span>
            {streak.current > 1 && <span className="tag green">{streak.current}-day streak</span>}
          </div>
        </div>
      </div>

      {/* Stats bar */}
      <div className="stats-bar">
        <div className="stat-cell">{stat(compact(d.searches), 'gold')}<div className="stat-cell-l">Searches</div></div>
        <div className="stat-cell">{stat(compact(d.filesMatched))}<div className="stat-cell-l">Files with results</div></div>
        <div className="stat-cell">{stat(compact(e.filesChanged), 'gold')}<div className="stat-cell-l">PDFs edited</div></div>
        <div className="stat-cell">{stat(`${ach.earned}/${ach.total}`)}<div className="stat-cell-l">Achievements</div></div>
        <div className="stat-cell">{stat(count((community.topics || 0) + (community.replies || 0)))}<div className="stat-cell-l">Forum posts</div></div>
        <div className="stat-cell">{stat(streak.current, 'gold')}<div className="stat-cell-l">Day streak</div></div>
      </div>

      {/* Profile body */}
      <div className="profile-body">
        <div>
          {/* Achievements showcase */}
          <div className="section-hdr">
            <h2 style={{ display: 'flex', alignItems: 'center', gap: '8px' }}><Icon name="Award" size={18} color="var(--gold)" />Achievements</h2>
            <Link to="/dashboard/achievements">View all {ach.total} →</Link>
          </div>
          <div className="wd-badges wd-badges--profile">
            {showcase.map(item => <AchievementBadge key={item.id} item={item} />)}
          </div>

          {/* Activity feed */}
          <div className="wd-profile-recent">
            <RecentActivity events={activity?.recent} area="all" unavailable={activityError === 'not-available'} />
          </div>
        </div>

        {/* Sidebar */}
        <div>
          <div className="info-box">
            <h2>About</h2>
            <p style={{ fontSize: '13px', color: 'var(--text-2)', lineHeight: 1.6, marginBottom: '1rem' }}>
              {user?.bio || 'FileFlow user. Searching for documents efficiently.'}
            </p>
            <div className="info-row">
              <MapPin size={14} color="var(--text-4)" />
              {user?.location || 'Unknown location'}
            </div>
            <div className="info-row">
              <Mail size={14} color="var(--text-4)" />
              {user?.email || 'N/A'}
            </div>
          </div>

          <div className="info-box">
            <h2>File type usage</h2>
            {usage.length ? <>
              {usage.map(f => (
                <div key={f.format} className="usage-bar"><div className="usage-bar-top"><span style={{ color: 'var(--text-2)', fontSize: '12.5px' }}>{formatName(f.format)}</span><span style={{ color: 'var(--text-3)', fontSize: '12.5px', fontFamily: 'var(--sans)' }}>{percent(f.processed, usageTotal)}</span></div><div className="usage-track"><div className="usage-fill" style={{ width: `${(f.processed / usageTotal) * 100}%`, background: formatColor(f.format) }}></div></div></div>
              ))}
              {usageOther > 0 && <div className="usage-bar"><div className="usage-bar-top"><span style={{ color: 'var(--text-2)', fontSize: '12.5px' }}>Other</span><span style={{ color: 'var(--text-3)', fontSize: '12.5px', fontFamily: 'var(--sans)' }}>{percent(usageOther, usageTotal)}</span></div><div className="usage-track"><div className="usage-fill" style={{ width: `${(usageOther / usageTotal) * 100}%`, background: 'var(--text-3)' }}></div></div></div>}
            </> : <p className="wd-empty-inline">Appears after your first search in the app.</p>}
          </div>

          <div className="info-box">
            <h2>Forum posts</h2>
            {community.latestTopics?.length ? community.latestTopics.map(topic => (
              <Link key={topic._id} to={`/community/${topic._id}`} className="forum-post-item" style={{ display: 'block', textDecoration: 'none' }}>
                <div className="forum-post-title">{topic.title}</div>
                <div className="forum-post-meta">{count(topic.upvotes)} upvotes · {count(topic.replies)} replies · {relative(topic.createdAt)}</div>
              </Link>
            )) : <p className="wd-empty-inline">No threads yet. <Link className="wd-link" to="/community">Start one</Link></p>}
          </div>
        </div>
      </div>
    </div>
  );
}
