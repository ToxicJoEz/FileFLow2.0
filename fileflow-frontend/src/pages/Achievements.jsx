import React, { useMemo, useState } from 'react';
import { AchievementBadge, EmptyStart, Icon, PillSwitch } from '../components/dashboard/LiveBits';
import { useLiveStats } from '../hooks/useLiveStats';
import { ACHIEVEMENT_GROUPS, RANKS, RARITY, evaluateAchievements } from '../utils/statsFormat';

const FILTERS = [
  { key: 'all', label: 'All' }, { key: 'earned', label: 'Earned', icon: 'CircleCheck' }, { key: 'locked', label: 'Locked', icon: 'Lock' },
  { key: 'rare', label: 'Rare and up', icon: 'Gem' },
];

export default function Achievements() {
  const { stats, activity, ready, loading } = useLiveStats();
  const [filter, setFilter] = useState('all');
  const ach = useMemo(() => evaluateAchievements(stats, activity), [stats, activity]);
  const keep = item => filter === 'all' || (filter === 'earned' && item.earned) || (filter === 'locked' && !item.earned)
    || (filter === 'rare' && item.rarity !== 'common');
  const rankProgress = ach.next ? ((ach.earned - ach.rank.at) / Math.max(1, ach.next.at - ach.rank.at)) * 100 : 100;

  return (
    <div className="wd-page">
      <header className="wd-heading">
        <div>
          <h1>Achievements</h1>
          <p className="wd-lead">Earned automatically from your real FileFlow totals. Streaks count the last 90 days.</p>
        </div>
        <div className="wd-heading__actions"><PillSwitch id="wd-ach" label="Filter" items={FILTERS} value={filter} onChange={setFilter} /></div>
      </header>

      <section className="wd-hero wd-hero--rank" aria-label="Your rank">
        <div className="wd-hero__text">
          <span className="wd-eyebrow">Your rank</span>
          <p className="wd-hero__headline"><strong className={!ready && loading ? 'wd-shimmer' : ''}>{ach.rank.name}</strong></p>
          <p className="wd-hero__sentence"><b>{ach.earned}</b> of <b>{ach.total}</b> achievements earned{ach.next ? <>, <b>{ach.next.at - ach.earned}</b> more to reach {ach.next.name}.</> : '.'}</p>
          <div className="wd-ranks">
            <div className="wd-progress wd-progress--big"><span style={{ width: `${rankProgress}%` }} /></div>
            <ol>
              {RANKS.map(rank => <li key={rank.name} className={rank.name === ach.rank.name ? 'is-current' : ach.earned >= rank.at ? 'is-done' : ''}>{rank.name}<small>{rank.at}</small></li>)}
            </ol>
          </div>
        </div>
        <div className="wd-rarities">
          {Object.entries(RARITY).map(([key, label]) => (
            <div key={key} className={`wd-rarities__item wd-rarity--${key}`}><strong>{ach.byRarity[key]}</strong><span>{label}</span></div>
          ))}
        </div>
      </section>

      {ready && ach.earned === 0 && <EmptyStart title="No achievements yet" text="Search or edit PDFs in the desktop app while signed in, or join the community, and your first badges unlock here." />}

      {ACHIEVEMENT_GROUPS.map(group => {
        const items = ach.list.filter(item => item.group === group.key);
        const shown = items.filter(keep);
        if (!shown.length) return null;
        return (
          <section key={group.key} className="wd-ach-group">
            <h2><Icon name={group.icon} />{group.title}<span className="wd-chip">{items.filter(i => i.earned).length} / {items.length} earned</span></h2>
            <div className="wd-badges">{shown.map(item => <AchievementBadge key={item.id} item={item} />)}</div>
          </section>
        );
      })}
    </div>
  );
}
