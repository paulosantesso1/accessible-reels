(() => {
  if (window !== top || globalThis.__accessibleTransport) return;
  let listener;
  let commandToken = null;
  let clickId = 0;
  const waiting = new Map();
  const key = 'accessible-reels-audio';
  // Every network starts audible at the same volume until the person chooses one.
  const audioDefaults = {};
  for (const network of ['', 'Instagram', 'YouTube']) {
    audioDefaults[`accessibleReels${network}Volume`] = 0.5;
    audioDefaults[`accessibleReels${network}Muted`] = false;
  }
  globalThis.__accessibleTransport = {
    storage: {local: {
      get: async () => {
        let saved = {};
        try { saved = JSON.parse(localStorage.getItem(key) || '{}'); } catch (_) {}
        return {...audioDefaults, ...saved};
      },
      set: async values => {
        let previous = {};
        try { previous = JSON.parse(localStorage.getItem(key) || '{}'); } catch (_) {}
        localStorage.setItem(key, JSON.stringify({...previous, ...values}));
      }
    }},
    runtime: {
      onMessage: {addListener: fn => { listener = fn; }},
      sendMessage: message => {
        const kind = {
          'accessible-reels-trusted-click': 'click',
          'accessible-reels-trusted-key': 'key',
          'accessible-reels-trusted-text': 'text',
        }[message.type];
        if (!kind || !commandToken) {
          return Promise.resolve({ok:false, error:'Nenhum comando do aplicativo em execução.'});
        }
        return new Promise(resolve => {
          const id = ++clickId;
          const timeout = setTimeout(() => { waiting.delete(id); resolve({ok:false, error:'O aplicativo não respondeu a tempo.'}); }, 5000);
          waiting.set(id, result => { clearTimeout(timeout); resolve(result); });
          let payload;
          if (kind === 'click') {
            payload = {type:'click', token:commandToken, id, x:message.x, y:message.y, follow_diagnostic: message.follow_diagnostic};
          } else if (kind === 'key') {
            payload = {type:'key', token:commandToken, id, key:message.key};
          } else {
            payload = {type:'text', token:commandToken, id, text:message.text};
          }
          window.reelsHost.postMessage(JSON.stringify(payload));
        });
      }
    }
  };
  globalThis.__accessibleClickDone = (id, result) => {
    waiting.get(id)?.(result);
    waiting.delete(id);
  };
  globalThis.__accessibleIsReady = () => typeof listener === 'function';
  globalThis.__accessibleRun = async (action, argument, token, platform) => {
    if (commandToken) return {ok:false, error:'Aguarde o comando anterior.'};
    if (!listener) return {ok:false, error:'Os controles ainda estão carregando.'};
    commandToken = token;
    try {
      return await new Promise(resolve => listener({type:'accessible-reels-command',platform,action,argument}, {}, resolve));
    } finally { commandToken = null; }
  };
  // One short step of a search: read the cards on the page, then ask for more.
  // The page stays open between steps and after the limit, so a higher limit
  // goes on from where the last one stopped.
  globalThis.__accessibleSearchStep = async ({read, advance, limit, resume}) => {
    const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
    const state = globalThis.__accessibleSearch ||= {items: new Map(), idle: 0, started: Date.now()};
    if (resume) state.idle = 0;
    const before = state.items.size;
    const absorb = () => {
      for (const item of read(state.items.size)) if (!state.items.has(item.url)) state.items.set(item.url, item);
    };
    absorb();
    while (!state.items.size && Date.now() - state.started < 12000) { await sleep(250); absorb(); }
    state.idle = state.items.size > before ? 0 : state.idle + 1;
    const done = !state.items.size || state.items.size >= limit || state.idle >= 8;
    if (!done) { advance(); await sleep(700); }
    return {results: [...state.items.values()].slice(0, limit), done};
  };
  // Read-only and outside the command queue: the Player's sliders ask for it
  // when they take the focus, and that must never hold back a real command.
  globalThis.__accessiblePosition = () => {
    const video = globalThis.__accessibleActiveVideo?.();
    if (!video) return null;
    const state = {position: video.currentTime, duration: Number.isFinite(video.duration) ? video.duration : null,
                   paused: video.paused, volume: video.muted ? 0 : video.volume};
    // Whether the video is liked or saved, when the page shows it: the Player's
    // buttons are then named for what they will do instead of for both.
    for (const [key, read] of [['liked', '__accessibleLikeState'], ['favorited', '__accessibleFavoriteState'],
                               ['following', '__accessibleFollowState']]) {
      try {
        const value = globalThis[read]?.();
        if (typeof value === 'boolean') state[key] = value;
      } catch (_error) {
      }
    }
    try {
      const shown = globalThis.__accessibleHasFollowButton?.();
      if (typeof shown === 'boolean') state.follow_button = shown;
    } catch (_error) {
    }
    return state;
  };
  globalThis.__accessibleSetActive = active => {
    globalThis.__accessibleNetworkActive = Boolean(active);
    if (!active) document.querySelectorAll('video,audio').forEach(v => v.pause());
  };
  globalThis.__accessibleNetworkActive = true;
  // A page opened only to list videos must not play one. The tab's storage tells
  // the next document before it can start anything; the app confirms it on load.
  let quiet = false;
  try { quiet = sessionStorage.getItem('accessible-reels-quiet') === '1'; } catch (_) {}
  globalThis.__accessibleSetQuiet = value => {
    quiet = Boolean(value);
    if (quiet) document.querySelectorAll('video,audio').forEach(v => v.pause());
  };
  document.addEventListener('play', event => {
    if ((quiet || !globalThis.__accessibleNetworkActive) && event.target instanceof HTMLMediaElement) event.target.pause();
  }, true);
})();
(() => {
    // Prevent the web page from stealing our Alt shortcuts!
    window.addEventListener('keydown', (e) => {
        if (e.altKey && ['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'p', 'P', 'a', 'A', 'd', 'D', 'c', 'C', 'e', 'E', 'l', 'L', 'f', 'F', 's', 'S', 'm', 'M'].includes(e.key)) {
            // Stop propagation so YouTube/TikTok don't receive it and play sounds/block it
            e.stopImmediatePropagation();
        }
    }, true);
})();
