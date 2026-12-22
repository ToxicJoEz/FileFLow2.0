// Resolves with the Python bridge once its functions are really there.
// pywebview creates `window.pywebview` a moment before it fills in `.api`, so checking
// for `window.pywebview` alone could hand back an empty object at startup. The saved
// sign-in then looked missing and the app showed the login screen on every launch.
let bridge = null;

const isReady = () => Boolean(window.pywebview?.api && typeof window.pywebview.api.get_auth_token === 'function');

export const getPy = () => {
  if (bridge) return bridge;
  bridge = new Promise((resolve) => {
    if (isReady()) {
      resolve(window.pywebview.api);
      return;
    }
    let timer = null;
    const finish = () => {
      if (!isReady()) return;
      window.removeEventListener('pywebviewready', finish);
      clearInterval(timer);
      resolve(window.pywebview.api);
    };
    window.addEventListener('pywebviewready', finish);
    // Backstop in case the ready event fired before we started listening.
    timer = setInterval(finish, 50);
  });
  return bridge;
};
