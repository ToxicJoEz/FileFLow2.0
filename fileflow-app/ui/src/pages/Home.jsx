import PageHeading from '../components/PageHeading';
import React, { useEffect, useState } from 'react';
import { motion, LayoutGroup, useReducedMotion } from 'framer-motion';
import { Home as HomeIcon } from 'lucide-react';
import { useAuthStore } from '../store/useAuthStore';
import { markTiming } from '../utils/frameTiming';
import { useRememberedShape } from '../utils/skeletonShape';
import { useFeaturedPost, useMyStatistics, useHomeHistory } from '../hooks/queries';
import { ActivityCard, useOnline } from '../components/home/HomeSections';
import { HomeSearch, LiveSearch, ProTip } from '../components/home/HomeHero';
import { JumpBackIn, NewsCard, QuickAccess } from '../components/home/HomePanels';

/*
 * Home (redesigned 2026-12-04)
 *   Greeting -> search hero (search type, words, where; also a Ctrl+K command bar) with the live
 *   search and a pro tip -> Latest from FileFlow | Your activity (half each) -> quick access ->
 *   "Jump back in" (local history, full width). Narrow windows stack.
 * Data comes from the TanStack Query cache, so coming back to Home shows everything at once.
 */

// The page is built (hidden) while the greeting plays, then each section fades up in turn.
// Opacity and transform strings only, so the compositor runs these and they stay smooth.
const INTRO_HOLD_MS = 2600;
const CONTENT_EASE = [0.22, 1, 0.36, 1];

const containerVariants = {
  hidden: {},
  visible: (delay = 0) => ({ transition: { delayChildren: delay, staggerChildren: 0.08 } }),
};

const itemVariants = {
  hidden: { opacity: 0, transform: 'translateY(18px)' },
  visible: {
    opacity: 1,
    transform: 'translateY(0px)',
    transition: { duration: 0.65, ease: CONTENT_EASE },
    // Leave no transform behind: it would trap pop-ups positioned against the window.
    transitionEnd: { transform: 'none' },
  },
};

export default function Home() {
  const user = useAuthStore(s => s.user);
  const hasSeenIntro = useAuthStore(s => s.hasSeenIntro);
  const setHasSeenIntro = useAuthStore(s => s.setHasSeenIntro);

  const hour        = new Date().getHours();
  const greeting    = hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening';
  const dateStr     = new Date().toLocaleDateString('en-US', { weekday: 'long', month: 'long', day: 'numeric' });
  const displayName = user?.name ? user.name.split(' ')[0] : 'User';

  const reduceMotion = useReducedMotion();
  // The greeting waits until the signed-in screen has been built and starts fading in.
  const screenShown = useAuthStore(s => s.shownScreen === 'signed-in');
  // Decided once: the welcome greeting plays after signing in and on each launch.
  const [introPlays] = useState(() => !hasSeenIntro && !reduceMotion);
  const [isDocked, setIsDocked] = useState(() => !introPlays);
  const online = useOnline();

  // Cached in memory per account: shown at once, re-checked quietly.
  const statsQuery = useMyStatistics();
  const stats = statsQuery.data ?? null;
  const statsLoading = statsQuery.isPending && Boolean(user);
  const statsError = statsQuery.isError && !stats;
  const featuredQuery = useFeaturedPost();
  const featuredPost = featuredQuery.data ?? null;
  const newsLoading = featuredQuery.isPending;
  const recent = useHomeHistory(6).data?.searches || [];
  // Last loaded statistics and news on this PC: the skeletons are drawn from them so nothing jumps.
  const statsShape = useRememberedShape(user?._id ? `my_statistics_${user._id}` : null, stats, Boolean(stats) && !statsLoading && !statsError);
  const newsShape = useRememberedShape('home_featured_post', featuredPost, !newsLoading);

  useEffect(() => {
    if (hasSeenIntro || reduceMotion) {
      setIsDocked(true);
      if (!hasSeenIntro) setHasSeenIntro(true);
      return undefined;
    }
    if (!screenShown) return undefined;
    markTiming('greeting-start');
    const t = setTimeout(() => {
      markTiming('greeting-dock');
      setIsDocked(true);
      setHasSeenIntro(true);
    }, INTRO_HOLD_MS);
    return () => clearTimeout(t);
  }, [hasSeenIntro, setHasSeenIntro, reduceMotion, screenShown]);

  // Sections start rising once the greeting is on its way to the heading.
  const contentDelay = introPlays ? 0.42 : 0;

  return (
    <div className={`home-wrapper hm relative w-full min-h-full${introPlays ? ' home-wrapper--intro' : ''}`}>

      {/* Intro Animation vs Docked Greeting */}
      <LayoutGroup id="home-welcome">
        {/* Phase 1 — Centered intro */}
        {!isDocked && (
          <div className="home-intro fixed inset-0 flex items-center justify-center pointer-events-none z-20">
            {/* Same type, case and colours as the docked heading, just larger, so the hand-off is seamless.
                The outer spans fade the words in; the inner ones glide into the heading (layoutId). */}
            <h1 className="home-intro__title">
              <motion.span
                className="home-intro__word"
                initial={{ opacity: 0, transform: 'translateY(16px)' }}
                animate={screenShown ? { opacity: 1, transform: 'translateY(0px)' } : { opacity: 0, transform: 'translateY(16px)' }}
                transition={{ duration: 1, delay: 0.25, ease: [0.16, 1, 0.3, 1] }}
              >
                <motion.span layoutId="greeting" className="home-intro__greeting">{greeting},</motion.span>
              </motion.span>
              <motion.span
                className="home-intro__word"
                initial={{ opacity: 0, transform: 'translateY(16px)' }}
                animate={screenShown ? { opacity: 1, transform: 'translateY(0px)' } : { opacity: 0, transform: 'translateY(16px)' }}
                transition={{ duration: 1, delay: 0.5, ease: [0.16, 1, 0.3, 1] }}
              >
                <motion.span layoutId="name" className="home-intro__name">{displayName}</motion.span>
              </motion.span>
            </h1>
          </div>
        )}

        {/* Phase 2 — Docked Header Area. While the greeting plays, an invisible copy holds
            its place so nothing below moves when the real heading arrives. */}
        <PageHeading
          key={isDocked ? 'heading' : 'heading-ghost'}
          title={displayName}
          lead={`${greeting},`}
          icon={HomeIcon}
          personalized
          ghost={!isDocked}
          meta={<time>{dateStr}</time>}
        />
        <motion.p
          className="ui-lead home-lead"
          initial={introPlays ? { opacity: 0 } : false}
          animate={{ opacity: isDocked ? 1 : 0 }}
          transition={{ duration: 0.6, delay: introPlays ? 0.35 : 0, ease: 'easeOut' }}
        >
          Search your files, pick up where you left off, or press Ctrl+K to go anywhere.
        </motion.p>
      </LayoutGroup>

      {/* Built straight away, shown when the greeting docks. */}
      <motion.div
        variants={containerVariants}
        initial={introPlays ? 'hidden' : false}
        animate={isDocked ? 'visible' : 'hidden'}
        custom={contentDelay}
        aria-hidden={!isDocked || undefined}
        inert={!isDocked || undefined}
        className="hm-content"
      >
        <motion.section variants={itemVariants} className="hm-hero" aria-label="Search your files">
          <HomeSearch recent={recent} />
          <LiveSearch />
          <ProTip />
        </motion.section>

        <div className="hm-pair">
          <motion.div variants={itemVariants}>
            <NewsCard post={featuredPost} loading={newsLoading} shape={newsShape} />
          </motion.div>
          <motion.div variants={itemVariants}>
            <ActivityCard stats={stats} loading={statsLoading} shape={statsShape} error={statsError} online={online} onRetry={() => statsQuery.refetch()} />
          </motion.div>
        </div>

        <motion.div variants={itemVariants}>
          <QuickAccess />
        </motion.div>

        <motion.div variants={itemVariants}>
          <JumpBackIn />
        </motion.div>
      </motion.div>
    </div>
  );
}
