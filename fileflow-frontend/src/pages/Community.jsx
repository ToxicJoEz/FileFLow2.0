import React, { useState, useEffect } from 'react';
import PageHead, { HeadFact } from '../components/PageHead';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { motion, AnimatePresence } from 'framer-motion';
import { Lightbulb, Bug, Rocket, HelpCircle, ArrowUp, MessageSquare, X, Pin } from 'lucide-react';
import { toast } from 'react-toastify';
import { useAuthStore } from '../store/useAuthStore';
import * as communityService from '../services/community.service';
import SkeletonCards from '../components/Skeleton';
import PillTabs from '../components/PillTabs';
import EmptyState from '../components/EmptyState';
import { avatarUrl } from '../utils/avatarUrl';
import NewThreadModal from '../components/NewThreadModal';

export const categoryConfig = {
  tips: { icon: <Lightbulb size={18} />, name: 'Tips & Tricks', desc: 'Search techniques and workflow ideas', bg: 'var(--gold-dim)' },
  bugs: { icon: <Bug size={18} />, name: 'Bug Reports', desc: 'Found something broken? Report it here', bg: 'var(--red-dim)' },
  features: { icon: <Rocket size={18} />, name: 'Feature Requests', desc: 'What should we build next?', bg: 'var(--purple-dim)' },
  help: { icon: <HelpCircle size={18} />, name: 'Help & Support', desc: 'Installation, settings, and how-tos', bg: 'var(--green-dim)' },
};

export default function Community() {
  const [stats, setStats] = useState({ members: 0, topics: 0, replies: 0 });
  const [topics, setTopics] = useState([]);
  const [loading, setLoading] = useState(true);
  const [showNewThread, setShowNewThread] = useState(false);
  
  const [searchParams, setSearchParams] = useSearchParams();
  
  const { user, isAuthenticated } = useAuthStore();
  const navigate = useNavigate();

  const activeCategory = searchParams.get('category') || 'all';
  const activeSort = searchParams.get('sort') || 'latest';
  const page = parseInt(searchParams.get('page') || '1', 10);

  useEffect(() => {
    fetchStats();
    fetchTopics();
  }, [activeCategory, activeSort, page]);

  const fetchStats = async () => {
    try {
      const data = await communityService.getCommunityStats();
      setStats(data);
    } catch (err) {
      console.error('Error fetching stats:', err);
    }
  };

  const fetchTopics = async () => {
    setLoading(true);
    try {
      const data = await communityService.getTopics({
        category: activeCategory,
        sort: activeSort,
        page
      });
      setTopics(data.topics || []);
    } catch (err) {
      toast.error('Failed to load community topics');
    } finally {
      setLoading(false);
    }
  };

  const setCategory = (cat) => {
    const newParams = new URLSearchParams(searchParams);
    if (cat === 'all') {
      newParams.delete('category');
    } else {
      newParams.set('category', cat);
    }
    newParams.set('page', '1');
    setSearchParams(newParams);
  };

  const setSort = (sort) => {
    const newParams = new URLSearchParams(searchParams);
    if (sort === 'latest') {
      newParams.delete('sort');
    } else {
      newParams.set('sort', sort);
    }
    newParams.set('page', '1');
    setSearchParams(newParams);
  };

  const handleVote = async (e, topic) => {
    e.stopPropagation();
    if (!isAuthenticated) {
      toast.info('Please log in to vote');
      navigate('/login', { state: { from: '/community' } });
      return;
    }

    try {
      // Optimistic update
      const isVoted = topic.upvotes.includes(user._id);
      setTopics(prev => prev.map(t => {
        if (t._id === topic._id) {
          const newUpvotes = isVoted
            ? t.upvotes.filter(id => id !== user._id)
            : [...t.upvotes, user._id];
          return { ...t, upvotes: newUpvotes, upvoteCount: newUpvotes.length };
        }
        return t;
      }));

      await communityService.voteTopic(topic._id);
    } catch (err) {
      toast.error('Failed to vote');
      fetchTopics(); // revert on fail
    }
  };

  const handleCreateThread = () => {
    if (!isAuthenticated) {
      toast.info('Please log in to start a thread');
      navigate('/login', { state: { from: '/community' } });
      return;
    }
    setShowNewThread(true);
  };

  const onThreadCreated = (newTopic) => {
    setShowNewThread(false);
    toast.success('Thread created successfully');
    navigate(`/community/${newTopic._id}`);
  };

  return (
    <>
      <div className="container">
        <PageHead
          kicker="Community"
          title="Ask, share and help each other."
          lead="Tips, bug reports and votes on what we build next, from FileFlow users and the team."
          aside={(
            <>
              <HeadFact value={stats.members ?? '—'} label="Members" />
              <HeadFact value={stats.topics ?? '—'} label="Threads" />
              <HeadFact value={stats.online || 1} label="Online now" tone="live" />
            </>
          )}
        />
      </div>

      <div className="container">
        <div className="list-view" id="list-view">
          <div className="community-feed-wrapper">
            <div className="cats-grid anim-fade-up">
              <button
                type="button"
                aria-pressed={activeCategory === 'all'}
                className={`cat-card ${activeCategory === 'all' ? 'active-cat' : ''}`}
                onClick={() => setCategory('all')}
              >
                <span className="cat-icon cat-all">
                  <MessageSquare size={18} aria-hidden="true" />
                </span>
                <span className="cat-name">All Topics</span>
              </button>
              {Object.entries(categoryConfig).map(([key, conf]) => (
                <button
                  type="button"
                  key={key}
                  aria-pressed={activeCategory === key}
                  className={`cat-card ${activeCategory === key ? 'active-cat' : ''}`}
                  onClick={() => setCategory(activeCategory === key ? 'all' : key)}
                >
                  <span className={`cat-icon cat-${key}`} aria-hidden="true">{conf.icon}</span>
                  <span className="cat-name">{conf.name}</span>
                </button>
              ))}
            </div>

            <div className="comm-layout">
              <div>
                <div className="threads-hdr flex items-center justify-between">
                  <div className="flex items-center gap-3">
                    <h2>{activeCategory !== 'all' ? categoryConfig[activeCategory].name : 'All discussions'}</h2>
                    {activeCategory !== 'all' && (
                      <button 
                        className="btn-outline btn-sm" 
                        onClick={() => setCategory('all')}
                      >
                        <X size={14} aria-hidden="true" /> Show all topics
                      </button>
                    )}
                  </div>
                  <div className="flex items-center gap-3">
                    <PillTabs id="community-sort" label="Sort threads" value={activeSort} onChange={setSort}
                      items={[{ key: 'all', label: 'All' }, { key: 'latest', label: 'Latest' }, { key: 'top', label: 'Top' }]} />
                    <button className="btn-primary btn-sm" onClick={handleCreateThread}>+ New thread</button>
                  </div>
                </div>
                
                <div className="thread-list relative">
                  <AnimatePresence mode="wait">
                    <motion.div
                      key={loading ? 'loading' : `loaded-${activeCategory}-${activeSort}`}
                      initial={{ opacity: 0, y: 10 }}
                      animate={{ opacity: 1, y: 0 }}
                      exit={{ opacity: 0, y: -10 }}
                      transition={{ duration: 0.2 }}
                      className="flex flex-col gap-2 w-full"
                    >
                      {loading ? (
                        <SkeletonCards count={5} height={78} gap={8} label="Loading threads" />
                      ) : topics.length === 0 ? (
                        <EmptyState icon={<MessageSquare />} title="No threads here yet">No threads found in this category.</EmptyState>
                      ) : (
                        topics.map((topic) => (
                          <div className={`thread ${topic.isPinned ? 'pinned' : ''}`} key={topic._id} onClick={() => navigate(`/community/${topic._id}`)}>
                            <div className="thread-votes">
                              <button 
                                className={`t-vote-btn ${user && topic.upvotes.includes(user._id) ? 'voted' : ''}`} 
                                onClick={(e) => handleVote(e, topic)}
                              >
                                <ArrowUp size={10} />
                              </button>
                              <span className="t-vote-count">{topic.upvoteCount || topic.upvotes.length}</span>
                            </div>
                            <div className="thread-body">
                              <div className="thread-title">
                                {topic.isPinned && <span className="pin-icon"><Pin size={13} aria-label="Pinned" /> </span>}
                                {topic.title}
                              </div>
                              <div className="thread-excerpt">
                                {/* Simple text extraction for excerpt */}
                                {topic.content.replace(/[#_*\[\]]/g, '').substring(0, 150)}...
                              </div>
                              <div className="thread-meta">
                                <span className={`tag tag-${topic.category}`}>{categoryConfig[topic.category]?.name || topic.category}</span>
                                <div className="flex items-center gap-1.5 thread-author">
                                  <div 
                                    style={{
                                      width: '18px',
                                      height: '18px',
                                      borderRadius: '50%',
                                      background: topic.author?.hasAvatar 
                                        ? `url(${avatarUrl(topic.author._id, topic.author.avatarVersion || 0)}) center/cover no-repeat` 
                                        : (topic.author?.accentColor || 'var(--purple)'),
                                      display: 'inline-flex',
                                      alignItems: 'center',
                                      justifyContent: 'center',
                                      fontSize: '12.5px',
                                      fontWeight: 'bold',
                                      color: '#fff',
                                      flexShrink: 0
                                    }}
                                  >
                                    {!topic.author?.hasAvatar && (topic.author?.name ? topic.author.name.substring(0, 1).toUpperCase() : 'U')}
                                  </div>
                                  <span>by {topic.author?.name}</span>
                                </div>
                                <span className="thread-replies"><MessageSquare size={13} aria-hidden="true" /> {topic.replyCount || 0} replies</span>
                                <span className="thread-time">{new Date(topic.createdAt).toLocaleDateString()}</span>
                              </div>
                            </div>
                          </div>
                        ))
                      )}
                    </motion.div>
                  </AnimatePresence>
                </div>
              </div>

              {/* Sidebar */}
              <div className="comm-sidebar">
                <div className="sidebar-box">
                  <h2>Community rules</h2>
                  <div className="rule"><span className="rule-n">01</span>Be respectful and constructive</div>
                  <div className="rule"><span className="rule-n">02</span>Search before posting — avoid duplicates</div>
                  <div className="rule"><span className="rule-n">03</span>Use the right category</div>
                  <div className="rule"><span className="rule-n">04</span>No spam or self-promotion</div>
                  <div className="rule"><span className="rule-n">05</span>Bug reports need version number & OS</div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>

      {showNewThread && (
        <NewThreadModal 
          onClose={() => setShowNewThread(false)} 
          onSuccess={onThreadCreated} 
        />
      )}
    </>
  );
}
