// Retain only video metadata from TikTok feed responses, never account data,
// whether TikTok accepted a social action (path, action and outcome only), and
// how many videos each list has sent and whether it has more.
(() => {
  if (window.__accessibleMediaItems) return;
  const items = new Map();
  window.__accessibleMediaItems = items;
  const commits = [];
  window.__accessibleCommits = commits;
  const recordCommit = (value, body) => {
    const url = new URL(value, location.href);
    // Following sends "action_type", or nothing in the address; its answer is
    // kept anyway, so a refusal can be told apart from a click that sent nothing.
    const follow = url.pathname.includes('/commit/follow/');
    // Publishing a comment or a reply sends no action either; its answer tells a
    // comment TikTok accepted from one it refused, whatever the page shows.
    const comment = url.pathname.includes('/comment/publish');
    const action = url.searchParams.get('action') ?? (follow ? url.searchParams.get('action_type') : null);
    if (action === null && !follow && !comment) return;
    const entry = {path: url.pathname, action, ok: body?.status_code === 0, at: Date.now()};
    // A refusal is explained to the user in TikTok's own words.
    if ((follow || comment) && !entry.ok && typeof body?.status_msg === 'string') entry.message = body.status_msg.slice(0, 160);
    // What TikTok says the relation became: an accepted request can still leave it unchanged.
    if (follow && Number.isInteger(body?.follow_status)) entry.follow_status = body.follow_status;
    commits.push(entry);
    while (commits.length > 20) commits.shift();
  };
  const lists = new Map();
  window.__accessibleLists = lists;
  const recordList = (value, body) => {
    if (!body || typeof body.hasMore !== 'boolean') return;
    const path = new URL(value, location.href).pathname;
    const sent = Array.isArray(body.itemList) ? body.itemList.length : 0;
    lists.set(path, {count: (lists.get(path)?.count || 0) + sent, more: body.hasMore});
  };
  const remember = root => {
    const queue = [root];
    let budget = 20000;
    while (queue.length && budget-- > 0) {
      const value = queue.pop();
      if (!value || typeof value !== 'object') continue;
      const id = String(value.id || value.itemId || value.aweme_id || '');
      if (/^\d+$/.test(id) && value.video) {
        items.set(id, {id, video: value.video});
        while (items.size > 100) items.delete(items.keys().next().value);
      } else queue.push(...Object.values(value));
    }
  };
  const relevant = value => {
    try {
      const url = new URL(value, location.href);
      return ['www.tiktok.com', 'tiktok.com'].includes(url.hostname) && url.pathname.startsWith('/api/');
    } catch (_) { return false; }
  };
  const originalFetch = window.fetch;
  window.fetch = async function(...args) {
    const response = await originalFetch.apply(this, args);
    const url = response.url || args[0]?.url || args[0];
    if (relevant(url)) {
      response.clone().json().then(body => { recordList(url, body); remember(body); recordCommit(url, body); }).catch(() => {});
    }
    return response;
  };
  const open = XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.open = function(method, url, ...args) {
    if (relevant(url)) this.addEventListener('load', () => {
      try {
        const body = this.responseType === 'json' ? this.response : JSON.parse(this.responseText);
        recordList(url, body);
        remember(body);
        recordCommit(url, body);
      } catch (_) {}
    }, {once: true});
    return open.call(this, method, url, ...args);
  };
})();
