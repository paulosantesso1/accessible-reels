(() => {
  if (globalThis.__accessibleInstagramInstalled) return;
  globalThis.__accessibleInstagramInstalled = true;
  const transport = globalThis.__accessibleTransport;
  const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
  const clean = value => String(value || "").replace(/\s+/g, " ").trim();
  let queue = Promise.resolve();
  let commentsVideo = null;
  let preferredVolume = null;
  let preferredMuted = null;
  const watched = new WeakSet();
  const applying = new WeakSet();
  const audioKeys = {volume: "accessibleReelsInstagramVolume", muted: "accessibleReelsInstagramMuted"};

  function publishAudio() {
    document.dispatchEvent(new CustomEvent("accessible-reels-volume-preference", {
      detail: JSON.stringify({volume: preferredVolume, muted: preferredMuted})
    }));
  }
  function applyAudio(video) {
    if (preferredVolume === null || applying.has(video)) return;
    applying.add(video);
    try {
      if (Math.abs(video.volume - preferredVolume) > 0.005) video.volume = preferredVolume;
      if (preferredMuted !== null && video.muted !== preferredMuted) video.muted = preferredMuted;
    } finally { applying.delete(video); }
  }
  function stabilizeAudio() {
    for (const video of document.querySelectorAll("video")) {
      if (!watched.has(video)) {
        watched.add(video);
        for (const name of ["volumechange", "play", "playing", "loadedmetadata", "canplay"]) {
          video.addEventListener(name, () => applyAudio(video));
        }
      }
      applyAudio(video);
    }
  }
  const audioReady = transport.storage.local.get(Object.values(audioKeys)).then(values => {
    if (Number.isFinite(values[audioKeys.volume])) preferredVolume = Math.max(0, Math.min(1, values[audioKeys.volume]));
    if (typeof values[audioKeys.muted] === "boolean") preferredMuted = values[audioKeys.muted];
  }).catch(() => {}).finally(() => { publishAudio(); stabilizeAudio(); });
  new MutationObserver(stabilizeAudio).observe(document, {childList: true, subtree: true});
  setInterval(stabilizeAudio, 250);

  function visible(element) {
    if (!element || !element.isConnected) return false;
    const rect = element.getBoundingClientRect();
    const style = getComputedStyle(element);
    return rect.width > 0 && rect.height > 0 && style.display !== "none" &&
      style.visibility !== "hidden" && Number(style.opacity || 1) > 0;
  }
  function activeVideo() {
    const candidates = [...document.querySelectorAll("video")].filter(visible).map(video => {
      const r = video.getBoundingClientRect();
      return {video, area: Math.max(0, Math.min(r.right, innerWidth) - Math.max(r.left, 0)) *
        Math.max(0, Math.min(r.bottom, innerHeight) - Math.max(r.top, 0))};
    }).filter(item => item.area > 0);
    candidates.sort((a, b) => b.area - a.area);
    return candidates[0]?.video || null;
  }
  let initialPlaybackReleased = false;
  let userPaused = false;
  // O Instagram começa a tocar assim que a primeira fonte aparece e depois
  // troca para a definitiva, reiniciando o vídeo. Até a liberação, qualquer
  // play antes da hora é desfeito logo no evento.
  for (const name of ["play", "playing"]) {
    document.addEventListener(name, event => {
      if (!initialPlaybackReleased && event.target instanceof HTMLVideoElement) event.target.pause();
    }, true);
  }
  // Logo depois de abrir um Reel, o Instagram costuma trocar o player e o
  // vídeo recomeça do zero. Isso acontece de duas formas: o elemento <video>
  // sai do documento e outro assume a tela, ou o mesmo elemento recebe uma
  // fonte nova (o elemento continua conectado, mas o tempo volta a zero).
  // Nos primeiros segundos, em qualquer um dos dois casos e no mesmo Reel, o
  // vídeo retoma de onde o anterior parou.
  function keepPositionAcrossPlayerSwap(first) {
    const deadline = Date.now() + 15000;
    const reelPath = () => location.pathname.replace(/^\/reels?\//, "");
    let path = reelPath();
    let tracked = first, source = first.currentSrc, position = 0;
    const resume = video => {
      if (position > 1 && video.currentTime < position) video.currentTime = position;
      applyAudio(video);
      if (!userPaused) {
        if (video.paused) video.play().catch(() => {});
        const ensurePlay = () => {
          if (!userPaused && video.paused) video.play().catch(() => {});
        };
        video.addEventListener("canplay", ensurePlay, {once: true});
        video.addEventListener("seeked", ensurePlay, {once: true});
      }
    };
    const timer = setInterval(() => {
      if (Date.now() > deadline) { clearInterval(timer); return; }
      // Outro Reel (próximo/anterior): o elemento ou a fonte nova são de outro
      // vídeo e não podem herdar a posição deste.
      if (!path && reelPath()) {
        path = reelPath();
      } else if (path && reelPath() !== path) {
        clearInterval(timer);
        return;
      }
      if (!tracked.isConnected) {
        const next = activeVideo();
        if (!next || next === tracked) return;
        if (next.readyState < HTMLMediaElement.HAVE_METADATA) return;
        resume(next);
        tracked = next;
        source = next.currentSrc;
        position = Math.max(position, next.currentTime || 0);
        return;
      }
      const current = tracked.currentSrc;
      // Sem fonte: a troca está em andamento. Espera a nova ficar pronta.
      if (!current) return;
      if (current !== source) {
        if (tracked.readyState < HTMLMediaElement.HAVE_METADATA) return;
        resume(tracked);
        source = current;
      }
      position = Math.max(position, tracked.currentTime || 0);
    }, 50);
  }
  function startInitialPlaybackWhenReady() {
    const deadline = Date.now() + 12000;
    const isRealInstagram = ["instagram.com", "www.instagram.com"].includes(location.hostname);
    const settleTimeout = isRealInstagram ? 2200 : 750;
    let firstSeenSource = null;
    let firstSeenVideo = null;
    let firstSeenAt = null;

    const release = video => {
      if (initialPlaybackReleased) return;
      initialPlaybackReleased = true;
      if (!video) return;
      applyAudio(video);
      video.play().catch(() => {});
      keepPositionAcrossPlayerSwap(video);
    };

    const probe = () => {
      if (initialPlaybackReleased) return;
      const video = activeVideo();
      if (!video || !video.currentSrc) {
        if (Date.now() < deadline) setTimeout(probe, 100);
        else release(video);
        return;
      }
      if (!firstSeenSource) {
        firstSeenSource = video.currentSrc;
        firstSeenVideo = video;
        firstSeenAt = Date.now();
        video.pause();
      }

      const current = activeVideo();
      const currentSrc = current?.currentSrc;
      // Detect if Instagram has already swapped to the definitive player or source:
      const swapped = Boolean((firstSeenSource && currentSrc && currentSrc !== firstSeenSource) ||
                              (firstSeenVideo && current && current !== firstSeenVideo));

      if (swapped) {
        // The swap happened! Release as soon as the definitive source has data.
        if (current && current.readyState >= HTMLMediaElement.HAVE_FUTURE_DATA) {
          release(current);
        } else if (Date.now() < deadline) {
          setTimeout(probe, 100);
        } else {
          release(current);
        }
        return;
      }

      // No swap yet: wait for the stabilization window.
      if (Date.now() - firstSeenAt < settleTimeout) {
        if (current) current.pause();
        setTimeout(probe, 100);
        return;
      }

      // Stabilization window passed without a swap: release current video when ready.
      if (current && current.readyState >= HTMLMediaElement.HAVE_FUTURE_DATA) {
        release(current);
      } else if (Date.now() < deadline) {
        setTimeout(probe, 100);
      } else {
        release(current);
      }
    };
    probe();
  }
  setTimeout(startInitialPlaybackWhenReady, 0);
  function reelRoot(video = activeVideo()) {
    let root = video;
    for (let p = video?.parentElement; p && p !== document.body; p = p.parentElement) {
      if ([...p.querySelectorAll("video")].some(item => item !== video)) break;
      // Never include the global sidebar, or a dialog belonging to another action.
      if (p.matches("main, [role=main]") || p.querySelector("nav")) break;
      root = p;
    }
    return root;
  }
  function label(element) {
    return clean(element.getAttribute("aria-label") || element.getAttribute("title") ||
      element.querySelector("svg[aria-label],img[alt]")?.getAttribute("aria-label") ||
      element.querySelector("img[alt]")?.getAttribute("alt") || element.textContent);
  }
  function buttonNamed(root, pattern) {
    if (!root) return null;
    const candidates = [...root.querySelectorAll("button,[role=button],svg[aria-label]")]
      .filter(el => visible(el) && pattern.test(label(el)))
      .map(el => el.closest("button,[role=button]") || el);
    // Nested role=button wrappers exist around Save. Prefer the actual inner button.
    return candidates.find(el => !candidates.some(other => other !== el && el.contains(other))) || null;
  }
  function followState(element) {
    if (!element) return null;
    const value = clean([
      element.getAttribute("aria-label"), element.getAttribute("title"), element.textContent
    ].filter(Boolean).join(" ")).toLowerCase();
    if (/deixar de seguir|parar de seguir|\bunfollow\b|\bseguindo\b|\bfollowing\b/.test(value)) return true;
    if (/\bseguir\b|\bfollow\b/.test(value)) {
      return element.getAttribute("aria-pressed") === "true";
    }
    return null;
  }
  function followButton(root) {
    return [...root.querySelectorAll("button, [role='button']")]
      .find(element => visible(element) && followState(element) !== null) || null;
  }
  async function click(element) {
    if (!visible(element) || element.disabled || element.getAttribute("aria-disabled") === "true") {
      throw new Error("O controle não está disponível no Instagram.");
    }
    element.scrollIntoView({block: "nearest", inline: "nearest"});
    await sleep(80);
    const rect = element.getBoundingClientRect();
    const hit = document.elementFromPoint(rect.left + rect.width / 2, rect.top + rect.height / 2);
    if (!hit || (hit !== element && !element.contains(hit))) {
      throw new Error("Outro painel está cobrindo o controle. Feche-o no Instagram antes de continuar.");
    }
    const result = await transport.runtime.sendMessage({
      type: "accessible-reels-trusted-click", x: rect.left + rect.width / 2, y: rect.top + rect.height / 2
    });
    if (!result?.ok) throw new Error(result?.error || "O navegador recusou o clique.");
  }
  // Best-effort: Instagram's own player already advances on a real
  // ArrowDown/ArrowUp key press, independent of whatever nav-button markup
  // or preloaded Reels are present -- try that before the click/scroll
  // fallback, which depends on markup that can change. Never throws.
  async function trustedKeyPress(key) {
    try {
      await transport.runtime.sendMessage({type: "accessible-reels-trusted-key", key});
    } catch (_) {}
  }
  async function waitFor(read, message, timeout = 5000) {
    const deadline = Date.now() + timeout;
    do {
      const value = read();
      if (value) return value;
      await sleep(150);
    } while (Date.now() < deadline);
    throw new Error(typeof message === "function" ? message() : message);
  }
  // A page without video does not mean logged out: Instagram shows some right after the login.
  function noVideoMessage() {
    return document.querySelector("input[type=password], a[href*='/accounts/login']")
      ? "Faça login no Instagram. Use F6 para ir à página."
      : "Esta página do Instagram não tem vídeo. Use Ctrl+2 para ir aos Reels.";
  }
  function canonicalLink(value) {
    try {
      const url = new URL(value, location.href);
      const match = url.pathname.match(/^\/(reels?|p)\/([\w-]+)\/?$/);
      if (url.protocol !== "https:" || !["www.instagram.com", "instagram.com"].includes(url.hostname) ||
          url.username || url.password || url.port || !match || match[2] === "audio") return "";
      return `https://www.instagram.com/${match[1] === "p" ? "p" : "reel"}/${match[2]}/`;
    } catch (_error) { return ""; }
  }
  function snapshot() {
    const video = activeVideo();
    if (!video) throw new Error("Abra um Reel no Instagram antes de usar os controles.");
    const root = reelRoot(video);
    const anchors = [...root.querySelectorAll("a[href]")];
    const profile = anchors.find(a => /^\/[\w.]+\/reels\/?$/.test(new URL(a.href).pathname)) ||
      anchors.find(a => /^\/[\w.]+\/$/.test(new URL(a.href).pathname) && !/^\/(?:reels|explore|direct|accounts)\//.test(new URL(a.href).pathname));
    const author = profile ? `@${new URL(profile.href).pathname.split("/")[1]}` : "Autor não encontrado";
    const group = video.closest('[role="group"]') || root;
    const captions = [...group.querySelectorAll("button,[role=button]")].filter(el =>
      !el.contains(video) && !el.querySelector("button,[role=button],svg") &&
      !el.getAttribute("aria-label") && clean(el.textContent) &&
      !/^(seguir|seguindo|follow|following|\d[\d.,\s]*|mais|more)$/i.test(clean(el.textContent)));
    const description = clean(captions[0]?.textContent).replace(/\s*…?\s*(mais|more)$/i, "").replace(/\s*…$/, "") ||
      clean(root.querySelector("h1")?.textContent) || "Descrição não encontrada";
    const link = anchors.map(a => canonicalLink(a.href)).find(Boolean) || canonicalLink(location.href);
    let profile_url = "";
    if (profile) {
        let username = new URL(profile.href).pathname.split("/")[1];
        if (username) profile_url = `https://www.instagram.com/${username}/reels/`;
    }

    return {author, description, link, profile_url};
  }
  // Without a session, Comentar opens a prompt to sign up that also talks about
  // comments. It has no comment, no field and no "Comentários" heading.
  function isLoginPrompt(dialog) {
    if (dialog.querySelector("time, input, textarea, [contenteditable=true]")) return false;
    if (/(^|\n)\s*(comentários|comments)\s*(\n|$)/i.test(dialog.innerText)) return false;
    return Boolean(buttonNamed(dialog, /^(entrar|log ?in|cadastre-se|sign up)$/i));
  }
  function loginPrompt() {
    return [...document.querySelectorAll('[role="dialog"]')].find(el => visible(el) && isLoginPrompt(el));
  }
  function commentDialog() {
    return [...document.querySelectorAll('[role="dialog"], section[role="region"]')].find(el => visible(el) &&
      !isLoginPrompt(el) &&
      (/coment/i.test(el.innerText) || /coment|comment/i.test(el.getAttribute("aria-label") || "") ||
       el.querySelector('input[placeholder*="coment" i], textarea[placeholder*="coment" i], [aria-label*="coment" i]')));
  }
  function commentScrollContainer(dialog) {
    if (!dialog) return null;
    const candidates = [dialog, ...dialog.querySelectorAll("ul, div, section")];
    for (const el of candidates) {
      if (!visible(el)) continue;
      if (el.scrollHeight > el.clientHeight + 20) {
        const style = getComputedStyle(el);
        if (/(auto|scroll)/.test(style.overflowY)) return el;
      }
    }
    const firstTime = dialog.querySelector("time");
    for (let p = firstTime?.parentElement; p && p !== dialog; p = p.parentElement) {
      if (p.scrollHeight > p.clientHeight + 20) return p;
    }
    for (const el of candidates) {
      if (visible(el) && el.scrollHeight > el.clientHeight + 20) return el;
    }
    return dialog;
  }
  // When and how liked, as the row shows it. The app only compares them to
  // order the list, and leaves out what the page did not show.
  function commentExtras(row, time, text) {
    const extras = {};
    const when = time?.getAttribute("datetime") || clean(time?.innerText || "");
    // The counter is an element of its own after the text. Reading the whole
    // row would take "1000 likes" written inside a comment for its like count.
    let likes = "";
    for (const element of row.querySelectorAll("*")) {
      if (element.childElementCount) continue;
      const match = clean(element.innerText || "").match(/^(\d[\d.,]*\s*(?:mil|mi|k|m)?)\s*(?:curtidas?|likes?)$/i);
      if (match) likes = match[1];
    }
    if (when) extras.time = when;
    if (likes) extras.likes = likes.trim();
    return extras;
  }
  // Controls and counters inside a comment row, which are not what the person wrote.
  const ROW_CONTROL_TEXT = /^(responder|reply|ver tradução|see translation|ocultar respostas|hide replies|curtir|like|editado|edited|autor|author|fixado|pinned)$/i;
  const ROW_LIKES_TEXT = /^\d[\d.,]*\s*(?:mil|mi|k|m)?\s*(?:curtidas?|likes?)$/i;
  // "author: text", as the other networks list a comment. The relative time
  // ("1 min" becomes "2 min") and the like count change between two reads, and
  // the text must stay the same to find the comment again when answering it.
  // An emoji Instagram draws as an image is read from its alt text. Other images,
  // such as the author's picture, stay out.
  const EMOJI_ALT = /^[^\p{L}\p{N}\s]{1,16}$/u;
  // The element that lays out a piece of text: pieces in the same one are one run
  // of text ("Oi ", "@bia", ", tudo bem?") and are joined as written.
  function textBlock(node) {
    for (let element = node.parentElement; element; element = element.parentElement) {
      if (!/^inline/.test(getComputedStyle(element).display)) return element;
    }
    return null;
  }
  function commentText(row) {
    const authorLink = row.querySelector("a[href]");
    const parts = [];
    const walker = document.createTreeWalker(row, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const emoji = node.nodeType === Node.ELEMENT_NODE;
      if (emoji && !(node.tagName === "IMG" && EMOJI_ALT.test(node.alt || ""))) continue;
      const element = emoji ? node : node.parentElement;
      if (!element || element.closest("time, button, [role=button], script, style")) continue;
      const raw = emoji ? node.alt : node.textContent;
      const value = clean(raw);
      if (!value || ROW_CONTROL_TEXT.test(value) || ROW_LIKES_TEXT.test(value)) continue;
      // The author's name stays a piece of its own, so it can be told from the text.
      const author = Boolean(authorLink?.contains(element));
      const block = textBlock(node);
      const last = parts[parts.length - 1];
      if (last && !last.author && !author && last.block === block) last.raw += raw;
      else parts.push({raw, block, author});
    }
    const pieces = parts.map(part => clean(part.raw)).filter(Boolean);
    const author = clean(authorLink?.textContent || "");
    if (author && pieces[0] === author && pieces.length > 1) return `${author}: ${clean(pieces.slice(1).join(" "))}`;
    return clean(pieces.join(" "));
  }
  // A reply sits inside the item of the comment it answers, after that comment's
  // own time, or one list deeper than the comments.
  function isReplyRow(row, dialog) {
    let lists = 0;
    for (let p = row.parentElement; p && p !== dialog; p = p.parentElement) {
      if (p.matches("ul, [role=list]")) lists += 1;
      if (p.matches("li, [role=listitem]")) {
        const first = p.querySelector("time");
        if (first && !row.contains(first)) return true;
      }
    }
    return lists > 1;
  }
  let nextCommentId = 0;
  function commentRow(row, time, dialog) {
    let text = commentText(row);
    if (!text) return null;
    if (isReplyRow(row, dialog)) text = `[Resposta] ${text}`;
    // Ids never repeat, so a list read earlier can not point at another comment.
    let id = row.getAttribute("data-accessible-reels-comment-id");
    if (!id) {
      id = `accessible-reels-comment-${++nextCommentId}`;
      row.setAttribute("data-accessible-reels-comment-id", id);
    }
    return {id, text, ...commentExtras(row, time, text)};
  }
  function commentRows(dialog) {
    if (!dialog) return [];
    const rows = [];
    const seenTexts = new Set();
    for (const time of dialog.querySelectorAll("time")) {
      let row = time;
      for (let p = time.parentElement; p && p !== dialog; p = p.parentElement) {
        if (p.querySelectorAll("time").length > 1 || p.querySelector("input,textarea")) break;
        row = p;
      }
      const item = commentRow(row, time, dialog);
      if (item && !seenTexts.has(item.text)) {
        seenTexts.add(item.text);
        rows.push(item);
      }
    }
    if (rows.length < 2) {
      const candidates = dialog.querySelectorAll("ul > li, ul > div > li, [role='listitem']");
      for (const element of candidates) {
        if (element.querySelector("input, textarea")) continue;
        const item = commentRow(element, element.querySelector("time"), dialog);
        if (item && item.text.length > 2 && !seenTexts.has(item.text) && !/^(comentários|comments)$/i.test(item.text)) {
          seenTexts.add(item.text);
          rows.push(item);
        }
      }
    }
    return rows;
  }
  // Adds one pass of rows, read in the page's order, to the ones kept so far, so
  // replies opened later stay under the comment they answer, not at the end. Opening
  // the replies can move a comment's time into a smaller element, so a row with
  // the same text is the same comment.
  function mergeCommentRows(kept, rows) {
    let previous = null;
    rows.forEach((row, index) => {
      const at = kept.findIndex(item => item.id === row.id || item.text === row.text);
      if (at !== -1) {
        kept[at] = row;
      } else if (previous !== null) {
        kept.splice(kept.findIndex(item => item.id === previous) + 1, 0, row);
      } else {
        const same = (a, b) => a.id === b.id || a.text === b.text;
        const next = rows.slice(index + 1).find(item => kept.some(other => same(other, item)));
        const before = next ? kept.findIndex(item => same(item, next)) : -1;
        kept.splice(before === -1 ? kept.length : before, 0, row);
      }
      previous = row.id;
    });
    return kept;
  }
  function cleanCommentText(value) {
    return clean(value).replace(/^\[resposta\]\s*/i, "");
  }
  // The comment to answer is the one with exactly the text the person chose: the
  // panel is built again between reading and publishing, so an id alone could
  // point at another comment.
  function findCommentRow(rows, identifier, text) {
    const wanted = cleanCommentText(text || "");
    if (!wanted) return null;
    const same = row => cleanCommentText(row.text) === wanted;
    return rows.find(row => row.id === identifier && same(row)) || rows.find(same) || null;
  }
  // Brings the end of the list into view, where Instagram loads more comments.
  function scrollCommentList(dialog) {
    // The last comment first: shown after the end, it would pull the list back
    // from the space below it, which must be in view for more to load.
    const times = dialog.querySelectorAll("time");
    if (times.length) {
      try { times[times.length - 1].scrollIntoView({block: "end", behavior: "instant"}); } catch (_) {}
    }
    const container = commentScrollContainer(dialog);
    if (container && container.scrollHeight > container.clientHeight) {
      container.scrollTop = container.scrollHeight;
      container.dispatchEvent(new Event('scroll', {bubbles: true}));
    }
    for (const el of dialog.querySelectorAll("div, ul, section")) {
      if (el.scrollHeight > el.clientHeight + 20) {
        el.scrollTop = el.scrollHeight;
        el.dispatchEvent(new Event('scroll', {bubbles: true}));
      }
    }
  }
  // Reopened comments start again from the first ones, so a comment further
  // down only shows up after scrolling the list as when it was read.
  async function findCommentScrolling(dialog, find) {
    let known = 0, stale = 0;
    for (const deadline = Date.now() + 18000; ; ) {
      const rows = commentRows(dialog);
      const found = find(rows);
      stale = rows.length > known ? 0 : stale + 1;
      known = Math.max(known, rows.length);
      if (found || stale >= 6 || Date.now() >= deadline) return found || null;
      scrollCommentList(dialog);
      await sleep(500);
    }
  }
  async function closeComments() {
    const dialog = commentDialog();
    if (dialog) {
      let button = buttonNamed(dialog, /^(fechar|close|voltar|back)\b/i);
      if (!button) {
        button = [...dialog.querySelectorAll("button, [role=button], svg[aria-label]")].find(el =>
          visible(el) && /fechar|close|dismiss/i.test(label(el)));
      }
      if (!button) throw new Error("Não foi possível localizar Fechar comentários.");
      await click(button);
      await waitFor(() => !commentDialog(), "O Instagram não fechou os comentários.", 2000);
    }
    commentsVideo = null;
  }
  // An empty list says nothing by itself: the Reel may have no comments, have
  // them turned off, or the panel may not have loaded them. The counter beside
  // Comentar and the notice in the panel tell which.
  const NO_COMMENTS_NOTICE = /nenhum coment[aá]rio|no comments yet|seja (o|a) primeir[oa]|be the first/i;
  const COMMENTS_OFF_NOTICE = /coment[aá]rios (est[aã]o|foram) (desativad|limitad|restrit)|comment(s|ing) (on this post )?(has|have|are|is) (been )?(turned off|limited|disabled)/i;
  function countValue(text) {
    const match = clean(text).match(/^(\d[\d.,]*)\s*(mil|mi|k|m)?$/i);
    if (!match) return null;
    const number = parseFloat(match[1].replace(/\.(?=\d{3}(\D|$))/g, "").replace(",", "."));
    return Number.isFinite(number) ? {value: number, text: clean(text)} : null;
  }
  function commentButton(video) {
    const root = reelRoot(video);
    return buttonNamed(root, /^(comentar|comment|comentários|comments)(\s+.*)?$/i) ||
      [...root.querySelectorAll("button, [role=button], svg[aria-label]")].find(el => visible(el) && /coment/i.test(label(el))) || null;
  }
  // The number Instagram writes right beside Comentar, in the same action column.
  function shownCommentCount(button) {
    const holder = button?.parentElement;
    if (!holder) return null;
    // A holder with other actions could hand over the like count instead.
    const others = [...holder.querySelectorAll("button, [role=button]")]
      .filter(element => !button.contains(element) && !element.contains(button));
    if (others.length) return null;
    for (const element of holder.querySelectorAll("span, div")) {
      if (element.childElementCount || button.contains(element)) continue;
      const count = countValue(element.textContent);
      if (count) return count;
    }
    return null;
  }
  function emptyComments(dialog, count) {
    const text = dialog?.innerText || "";
    if (COMMENTS_OFF_NOTICE.test(text)) throw new Error("Os comentários deste Reel estão desativados.");
    if (count && count.value > 0) {
      throw new Error(`O Instagram mostra ${count.text} comentários neste Reel, mas eles não carregaram. ` +
        "Tente de novo ou confira pela página com F6.");
    }
    return {comments: [], empty: NO_COMMENTS_NOTICE.test(text) || count?.value === 0 ? "none" : "unknown"};
  }
  async function openComments(video) {
    let dialog = commentDialog();
    if (!dialog) {
      const button = commentButton(video);
      if (!button) throw new Error("Não foi possível localizar Comentar neste Reel.");
      await click(button);
      const opened = await waitFor(() => commentDialog() || loginPrompt(),
        "O Instagram não abriu os comentários.", 7000);
      if (isLoginPrompt(opened)) {
        const close = buttonNamed(opened, /^(fechar|close)$/i);
        if (close) try { await click(close); } catch (_) {}
        throw new Error("O Instagram pediu login para mostrar os comentários. Use F6 para entrar na sua conta.");
      }
      dialog = opened;
    }
    commentsVideo = {video, source: video.currentSrc, link: snapshot().link};
    const waitDeadline = Date.now() + 5000;
    while (Date.now() < waitDeadline) {
      // The first panel is a placeholder that Instagram soon replaces with the real one.
      dialog = commentDialog() || dialog;
      if (commentRows(dialog).length > 0) break;
      const text = dialog.innerText || "";
      if (/nenhum coment|no comments|seja o primeiro|be the first/i.test(text)) break;
      const statusEl = dialog.querySelector('[role="status"], [role="progressbar"], svg[aria-label*="carregando" i], svg[aria-label*="loading" i]');
      if (!statusEl && Date.now() > waitDeadline - 3500) break;
      await sleep(150);
    }
    return dialog;
  }
  // The field starts as an <input> and becomes a contenteditable once it has the
  // focus or a reply starts, so it is looked up again instead of being kept.
  function commentField(dialog) {
    return [...dialog.querySelectorAll("input, textarea, [contenteditable=true]")].find(el => visible(el) &&
      /coment|comment/i.test(el.placeholder || el.getAttribute("aria-label") || el.getAttribute("aria-placeholder") || "")) || null;
  }
  function fieldText(field) {
    return String((field?.isContentEditable ? field.innerText : field?.value) || "").replace(/\u00a0/g, " ");
  }
  // Instagram puts back a mention erased from its editor, and keeps it when the
  // comments are reopened: only the button beside "Respondendo a" cancels the reply.
  async function clearMention(dialog, field) {
    if (field.isContentEditable) {
      const notice = [...dialog.querySelectorAll("*")].find(el => !el.childElementCount && visible(el) &&
        /^(respondendo a|replying to)\b/i.test(clean(el.textContent)));
      for (let area = notice?.parentElement; area && area !== dialog; area = area.parentElement) {
        const cancel = buttonNamed(area, /^(fechar|close|cancelar|cancel)\b/i);
        if (cancel) return click(cancel);
      }
      return;
    }
    const prototype = field.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(prototype, "value").set.call(field, "");
    field.dispatchEvent(new InputEvent("input", {bubbles: true, inputType: "deleteContentBackward"}));
  }
  // Clicks the field and returns the one left in its place, focused and with the caret at the end.
  async function enterCommentField(dialog) {
    await click(commentField(dialog));
    let field = commentField(dialog);
    for (let steady = 0; steady < 4; ) {
      await sleep(100);
      const current = commentField(dialog);
      steady = current && current === field ? steady + 1 : 0;
      field = current;
      if (!dialog.isConnected) break;
    }
    if (!field) throw new Error("Não foi possível localizar o campo de comentário.");
    field.focus();
    if (field.isContentEditable) {
      getSelection().selectAllChildren(field);
      getSelection().collapseToEnd();
    } else {
      field.setSelectionRange(field.value.length, field.value.length);
    }
    return field;
  }
  async function replyToComment(dialog, identifier, text) {
    const target = await findCommentScrolling(dialog, rows => findCommentRow(rows, String(identifier || ""), text));
    if (!target) throw new Error("O comentário selecionado não está mais disponível.");
    const element = document.querySelector(`[data-accessible-reels-comment-id="${CSS.escape(target.id)}"]`);
    let reply = buttonNamed(element, /^(responder|reply)\b/i);
    if (!reply && element) {
      reply = [...element.querySelectorAll("button, [role=button], svg[aria-label]")].find(el =>
        visible(el) && /\b(responder|reply)\b/i.test(label(el)));
    }
    // Only a control named Responder: any other one (the author, Ver tradução)
    // would leave the main field in use and the answer would become a comment.
    if (!reply) throw new Error("Não foi possível localizar Responder neste comentário.");
    await click(reply);
    return clean(element.innerText);
  }
  const NOT_INTERESTED = /^(não tenho interesse|não me interessa|não estou interessado|not interested|ocultar anúncio|hide ad)\b/i;
  function findNotInterestedItem() {
    const matches = [...document.querySelectorAll("[role=menuitem], button, [role=button], li, a")]
      .filter(el => visible(el) && NOT_INTERESTED.test(clean(el.getAttribute("aria-label") || el.textContent)));
    return matches.find(el => !matches.some(other => other !== el && el.contains(other))) || null;
  }
  // The platform may move on by itself after a mark; only ask for a skip when the same Reel is still there.
  async function afterMark(video, link, extra = {}) {
    const deadline = Date.now() + 1500;
    while (Date.now() < deadline) {
      await sleep(150);
      if (activeVideo() !== video || snapshot().link !== link) return extra;
    }
    return {...extra, advance: true};
  }
  async function markNotInterested() {
    const video = activeVideo();
    if (!video) throw new Error("Não foi possível localizar o Reel atual.");
    try {
      let item = findNotInterestedItem();
      if (!item) {
        const more = buttonNamed(reelRoot(video), /^(mais|more|mais opções|more options|opções|options)$/i);
        if (!more) throw new Error("Não foi possível localizar o menu Mais no Reel atual.");
        await click(more);
        item = await waitFor(findNotInterestedItem,
          "Este Reel não oferece a opção Não tenho interesse. Use F6 para acessar a página.", 3000);
      }
      const isAd = /^(ocultar anúncio|hide ad)/i.test(clean(item.getAttribute("aria-label") || item.textContent));
      const link = snapshot().link;
      await click(item);
      await waitFor(() => !item.isConnected || !visible(item),
        "O Instagram não confirmou a marcação. Confira na página (F6).", 3000);
      return afterMark(video, link, isAd ? {ad: true} : {});
    } catch (error) {
      error.details = {controls: [...reelRoot(video).querySelectorAll("button,[role=button],svg[aria-label]")]
        .filter(visible).slice(0, 60).map(el => `${el.tagName.toLowerCase()}|${label(el)}`),
        popups: [...document.querySelectorAll("[role=menu],[role=dialog]")].filter(visible)
          .map(el => clean(el.textContent).slice(0, 120))};
      document.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true}));
      throw error;
    }
  }
  async function toggleSocial(pattern, undoPattern, name) {
    const video = activeVideo();
    const button = buttonNamed(reelRoot(video), pattern);
    if (!button) throw new Error(`Não foi possível localizar ${name} no Reel atual.`);
    const before = undoPattern.test(label(button));
    await click(button);
    const state = () => {
      if (activeVideo() !== video) throw new Error("O Reel mudou durante o comando; confira o estado antes de repetir.");
      const current = buttonNamed(reelRoot(video), pattern);
      return current && undoPattern.test(label(current)) !== before;
    };
    await waitFor(state, `O Instagram não confirmou ${name}; confira o estado antes de repetir.`, 3500);
    await sleep(700);
    if (!state()) throw new Error(`O Instagram reverteu ${name}.`);
    return {state: !before};
  }
  function collectSearchResults(max = 50) {
    const results = [];
    const seen = new Set();
    // Search cards can be mounted outside <main> while Instagram replaces the
    // page shell. canonicalLink below keeps this broad selector restricted to
    // actual Instagram posts and Reels.
    for (const anchor of document.querySelectorAll('a[href]')) {
      const url = canonicalLink(anchor.href);
      if (!url || seen.has(url)) continue;
      seen.add(url);
      const image = anchor.querySelector("img");
      const description = clean(image?.alt || anchor.getAttribute("aria-label") || anchor.textContent);
      results.push({url, author: "Instagram", description: description && !/^reel$/i.test(description) ?
        description : `Resultado ${results.length + 1}; abra para ler autor e descrição`});
      if (results.length >= max) break;
    }
    return {results};
  }
  async function searchStep(argument) {
    if (/\/accounts\//.test(location.pathname)) throw new Error(noVideoMessage());
    const step = await globalThis.__accessibleSearchStep({
      ...argument,
      // Cards already read keep their number; only new ones are counted on.
      read: offset => collectSearchResults(Infinity).results
        .filter(item => !globalThis.__accessibleSearch.items.has(item.url))
        .map((item, index) => ({...item, description: item.description.replace(
          /^Resultado \d+; abra/, `Resultado ${offset + index + 1}; abra`)})),
      advance: () => window.scrollTo(0, document.documentElement.scrollHeight)
    });
    const state = globalThis.__accessibleSearch;
    if (!state.enriched && step.results.length) {
      state.enriched = true;
      step.results = await enrichSearchResults(step.results);
      for (const item of step.results) state.items.set(item.url, item);
    }
    return step;
  }
  function resultMetadata(html) {
    const document = new DOMParser().parseFromString(html, "text/html");
    const value = document.querySelector('meta[property="og:description"]')?.getAttribute("content") || "";
    // Instagram's public description is usually: "likes - author on date:
    // \"caption\"" (with localized variants for "on").
    const match = value.match(/-\s+(.+?)\s+(?:no|em|on)\s+.+?:\s*["“]([\s\S]*?)["”](?:\.|$)/i);
    if (!match) return null;
    const author = clean(match[1]).replace(/^@/, "");
    const description = clean(match[2].split(/\n|\.{3}/)[0]);
    return {author: author ? `@${author}` : "Instagram", description};
  }
  async function enrichSearchResults(results) {
    // Test pages and login shells have no Instagram origin to query. The
    // visible card data remains the safe fallback in those contexts.
    if (!/(^|\.)instagram\.com$/i.test(location.hostname) &&
        globalThis.__accessibleInstagramEnableMetadataTest !== true) return results;
    const enriched = [...results];
    const inspect = async index => {
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), 3000);
      try {
        const response = await fetch(enriched[index].url, {
          credentials: "same-origin", signal: controller.signal,
        });
        if (!response.ok) return;
        const metadata = resultMetadata(await response.text());
        if (metadata?.description) enriched[index] = {...enriched[index], ...metadata};
      } catch (_error) {
        // A card without metadata remains available to open.
      } finally {
        clearTimeout(timer);
      }
    };
    // Limit background requests and run small batches so search stays prompt.
    for (let index = 0; index < Math.min(enriched.length, 6); index += 3) {
      await Promise.all([...Array(Math.min(3, enriched.length - index))].map((_, offset) => inspect(index + offset)));
    }
    return enriched;
  }
  async function execute(action, argument) {
    await audioReady;
    if (action === "diagnostics") return {message: `Instagram conectado; ${document.querySelectorAll("video").length} vídeo(s); Reel ativo ${activeVideo() ? "sim" : "não"}.`};
    if (action === "search_step") return searchStep(argument);
    if (action === "collect_search_results") {
      const deadline = Date.now() + 12000;
      const collected = new Map();
      let firstResultAt = 0;
      let lastGrowthAt = 0;
      let profileScrolls = 0;
      const collectingProfile = argument === "profile";
      const requiredSearchScrolls = 8;
      do {
        const result = collectSearchResults();
        const before = collected.size;
        for (const item of result.results) collected.set(item.url, item);
        const now = Date.now();
        if (collected.size && !firstResultAt) firstResultAt = now;
        if (collected.size > before) lastGrowthAt = now;
        // Once cards start arriving, allow a short settling period for the
        // current batch instead of waiting for an arbitrary 50 results.
        const settledSearch = firstResultAt && profileScrolls >= requiredSearchScrolls && now - lastGrowthAt >= 1200;
        const settledProfile = firstResultAt && profileScrolls >= 5 && now - lastGrowthAt >= 1200;
        if (collected.size >= 50 || (collectingProfile ? settledProfile : settledSearch)) {
          return {results: await enrichSearchResults([...collected.values()])};
        }
        if (collected.size) {
          window.scrollBy(0, window.innerHeight);
          profileScrolls += 1;
        }
        if (/\/accounts\//.test(location.pathname)) throw new Error(noVideoMessage());
        await sleep(300);
      } while (Date.now() < deadline);
      return {results: await enrichSearchResults([...collected.values()])};
    }
    if (action === "close_comments") { await closeComments(); return {}; }
    const video = await waitFor(activeVideo, noVideoMessage);
    if (action === "seek") {
      if (![-30, -15, 15, 30].includes(argument)) throw new Error("Intervalo inválido.");
      if (!Number.isFinite(video.duration) || video.duration <= 0) {
        throw new Error("Este vídeo ainda não permite avançar ou voltar no tempo.");
      }
      video.currentTime = Math.max(0, Math.min(video.duration, video.currentTime + argument));
      return {position: video.currentTime};
    }
    if (["author", "description", "refresh_info", "copy_link", "download_link"].includes(action)) {
      const info = snapshot();
      if (action === "author") {
        let followStatus = " (Não foi possível verificar se você segue)";
        const root = reelRoot(video);
        const state = followState(followButton(root));
        if (state === true) followStatus = " (Você já segue)";
        else if (state === false) followStatus = " (Não segue)";
        info.author += followStatus;
      }
      if (action === "download_link") return {...info, media_url: video.currentSrc || video.src || ""};
      if (action === "copy_link" && !info.link) throw new Error("Não foi possível identificar o link do Reel atual.");
      return info;
    }
    if (action === "next" || action === "previous") {
      userPaused = false;
      await closeComments();
      const before = video.currentSrc;
      const triggerNav = async () => {
        const nav = buttonNamed(document, action === "next" ?
          /^(navegar para o próximo reel|go to next reel|next reel)$/i :
          /^(navegar para o reel anterior|go to previous reel|previous reel)$/i);
        if (nav) {
          await click(nav);
          return true;
        }
        // Instagram removes the arrow buttons in the narrower layout used by
        // the embedded WebView. Move to the adjacent loaded Reel instead.
        const currentRect = video.getBoundingClientRect();
        const candidates = [...document.querySelectorAll("video")]
          .filter(item => item !== video && visible(item))
          .map(item => ({item, rect: item.getBoundingClientRect()}))
          .filter(({rect}) => action === "next" ? rect.top > currentRect.top + 20 : rect.top < currentRect.top - 20)
          .sort((a, b) => action === "next" ? a.rect.top - b.rect.top : b.rect.top - a.rect.top);
        if (!candidates.length) return false;
        candidates[0].item.scrollIntoView({block: "center", inline: "nearest"});
        return true;
      };
      const moved = () => {const active = activeVideo(); return active && (active !== video || active.currentSrc !== before);};
      // Try a real key press first -- Instagram's own player already
      // advances on ArrowDown/ArrowUp, independent of whichever nav-button
      // markup is in the DOM at the moment (that markup is what the
      // click/scroll fallback above depends on).
      await trustedKeyPress(action === "next" ? "ArrowDown" : "ArrowUp");
      let triedNav = false;
      const deadline = Date.now() + 4000;
      while (Date.now() < deadline && !moved()) {
        if (!triedNav && Date.now() >= deadline - 2500) {
          triedNav = true;
          if (!await triggerNav()) {
            throw new Error(action === "next" ?
              "Não há um próximo Reel carregado." : "Você está no primeiro Reel carregado.");
          }
          continue;
        }
        await sleep(150);
      }
      if (!moved()) {
        throw new Error("O Instagram não mudou de Reel; você pode estar no início ou fim da lista.");
      }
      // Espera o feed parar de rolar antes de ler os detalhes; o Reel seguinte
      // já cobre a maior parte da tela enquanto a rolagem ainda anima.
      let previous = null, steady = 0;
      const settleBy = Date.now() + 3000;
      while (Date.now() < settleBy && steady < 3) {
        await sleep(150);
        const active = activeVideo();
        const state = active && {active, top: Math.round(active.getBoundingClientRect().top),
          source: active.currentSrc};
        steady = state && previous && state.active === previous.active &&
          state.top === previous.top && state.source === previous.source ? steady + 1 : 0;
        previous = state;
      }
      stabilizeAudio();
      return snapshot();
    }
    if (action === "toggle" || action === "play") {
      // O play automático depois de abrir um link chega antes do vídeo estar
      // pronto; deixa a rotina de início decidir o momento em vez de tocar já.
      if (action === "play" && !initialPlaybackReleased) {
        const limit = Date.now() + 13000;
        while (!initialPlaybackReleased && Date.now() < limit) await sleep(100);
      }
      initialPlaybackReleased = true;
      if (video.paused) {
        userPaused = false;
        applyAudio(video);
        await Promise.race([video.play(), sleep(3000).then(() => { throw new Error("Reprodução não confirmada. Interaja uma vez com o Reel no navegador."); })]);
      } else if (action === "toggle") {
        userPaused = true;
        video.pause();
      }
      return {paused: video.paused};
    }
    if (["volume_up", "volume_down", "toggle_mute"].includes(action)) {
      if (preferredVolume === null) preferredVolume = video.volume;
      if (action === "toggle_mute") {
        preferredMuted = !(preferredMuted ?? (video.muted || video.volume === 0));
        if (!preferredMuted && preferredVolume === 0) preferredVolume = 0.05;
      } else {
        // Instagram can start muted with video.volume still at 1. Adjust from
        // audible silence, not the hidden full-volume value, before unmuting.
        const base = video.muted || preferredMuted === true || video.volume === 0 ? 0 : preferredVolume;
        const percent = Math.round(base * 100) + (action === "volume_up" ? 5 : -5);
        preferredVolume = Math.max(0, Math.min(100, percent)) / 100;
        preferredMuted = false;
      }
      publishAudio();
      stabilizeAudio();
      await transport.storage.local.set({[audioKeys.volume]: preferredVolume, [audioKeys.muted]: preferredMuted});
      return {volume: preferredVolume, muted: preferredMuted};
    }
    if (action === "speed_up" || action === "speed_down") {
      const speeds = [0.25, 0.5, 0.75, 1, 1.25, 1.5, 1.75, 2];
      const current = Number.isFinite(video.playbackRate) ? video.playbackRate : 1;
      const index = speeds.findIndex(speed => speed >= current - 0.001);
      const base = index === -1 ? speeds.length - 1 : index;
      const next = Math.max(0, Math.min(speeds.length - 1,
        base + (action === "speed_up" ? (speeds[base] <= current + 0.001 ? 1 : 0) : -1)));
      video.playbackRate = speeds[next];
      return {playbackRate: video.playbackRate};
    }

    if (action === "toggle_follow") {
      const video = activeVideo();
      if (!video) throw new Error("Não foi possível localizar o vídeo atual.");
      const root = reelRoot(video);
      let btn = followButton(root);
      if (!btn) throw new Error("Botão de Seguir não encontrado. Pode ser seu próprio vídeo.");

      const beforeIsFollowing = followState(btn);
      if (beforeIsFollowing === null) {
        throw new Error("Não foi possível verificar o estado do botão Seguir. Use F6 para confirmar na página.");
      }
      await click(btn);
      
      const deadline = Date.now() + 3500;
      let afterIsFollowing = beforeIsFollowing;
      while (Date.now() < deadline) {
        await sleep(150);
        const currentButton = followButton(root);
        if (!currentButton || !currentButton.isConnected || !visible(currentButton)) {
            // Se o botão sumiu e não seguíamos, é porque começamos a seguir.
            if (!beforeIsFollowing) afterIsFollowing = true;
        } else {
            btn = currentButton;
            const state = followState(btn);
            if (state !== null) afterIsFollowing = state;
        }
        
        if (afterIsFollowing !== beforeIsFollowing) break;
      }
      if (afterIsFollowing === beforeIsFollowing) {
        throw new Error("A rede não confirmou a alteração de seguimento. Tente novamente.");
      }
      return { state: afterIsFollowing };
    }
    if (action === "not_interested") return markNotInterested();
    if (action === "toggle_like") return toggleSocial(/^(curtir|descurtir|like|unlike)$/i, /^(descurtir|unlike)$/i, "a curtida");
    if (action === "toggle_favorite") return toggleSocial(/^(salvar|remover|remover dos salvos|save|unsave|remove)$/i, /^(remover|remover dos salvos|unsave|remove)$/i, "Salvar");
    if (action === "comments") {
      try {
        // Read before opening, while the counter is beside Comentar.
        const count = commentDialog() ? null : shownCommentCount(commentButton(video));
        const dialog = await openComments(video);
        const accumulated = mergeCommentRows([], commentRows(dialog));
        let lastCount = accumulated.length;
        let staleCount = 0;
        // The application accepts ten clicks for this command and one each is
        // needed to open and close the panel; one more would only time out.
        let expansionsLeft = 8;
        const expanded = new WeakSet();
        const deadline = Date.now() + 18000;
        while (Date.now() < deadline && staleCount < 6) {
          // More comments, and the replies Instagram keeps behind "Ver respostas (3)".
          const moreBtn = expansionsLeft > 0 && [...dialog.querySelectorAll("button, [role=button], svg[aria-label]")]
            .map(el => el.closest("button, [role=button]") || el).find(el => !expanded.has(el) && visible(el) &&
              /carregar mais|load more|mais coment|view more|ver mais|anteriores|ver (todas as )?(\d+ )?respostas|view (all )?(\d+ )?repl/i.test(label(el)) &&
              !/ocultar|hide/i.test(label(el)));
          if (moreBtn) {
            expansionsLeft -= 1;
            expanded.add(moreBtn);
            try { await click(moreBtn); } catch (_) {}
            await sleep(600);
          }
          scrollCommentList(dialog);
          await sleep(500);
          mergeCommentRows(accumulated, commentRows(dialog));
          if (accumulated.length > lastCount) {
            lastCount = accumulated.length;
            staleCount = 0;
          } else {
            staleCount++;
          }
        }
        return accumulated.length ? {comments: accumulated} : emptyComments(dialog, count);
      } finally {
        await closeComments();
      }
    }
    if (action === "reply_comment") {
      const dialog = await openComments(video);
      const identifier = typeof argument === "object" ? argument.replyTo || argument.id : argument;
      const text = typeof argument === "object" ? argument.replyText || argument.text : "";
      return {replyTo: await replyToComment(dialog, identifier, text)};
    }
    if (action === "post_comment") {
      const text = String(typeof argument === "object" ? argument.text : argument || "").trim();
      if (!text) throw new Error("Digite um comentário antes de publicar.");
      // The mention Instagram filled for a reply that was not sent; it would block the next comment.
      let leftoverMention = null;
      try {
        const dialog = await openComments(video);
        const replyTo = typeof argument === "object" ? argument.replyTo : "";
        if (replyTo) await replyToComment(dialog, replyTo, argument.replyText);
        const sameReel = () => commentsVideo && commentsVideo.video === activeVideo() &&
          commentsVideo.source === video.currentSrc && commentsVideo.link === snapshot().link;
        if (!sameReel()) throw new Error("O Reel mudou. O comentário não foi enviado.");
        await waitFor(() => commentField(dialog), "Não foi possível localizar o campo de comentário.", 2000);
        // Responder fills the field with "@author " shortly after the click.
        if (replyTo) {
          for (const limit = Date.now() + 2500; Date.now() < limit && !fieldText(commentField(dialog)).trim(); ) await sleep(100);
        }
        let prefix = fieldText(commentField(dialog));
        if (prefix.trim() && !(replyTo && /^@[\w.]+\s*$/.test(prefix))) {
          throw new Error("Há um comentário não enviado no navegador. Revise-o antes de publicar pela interface.");
        }
        // Responder writes the author's mention in the field; without it the field
        // is still the one for new comments and the answer would not be a reply.
        if (replyTo && !prefix.trim()) {
          throw new Error("A caixa de resposta do Instagram não abriu. Nada foi enviado.");
        }
        if (replyTo && prefix) {
          leftoverMention = {dialog, prefix};
          if (!prefix.endsWith(" ")) prefix += " ";
        }
        // DevTools Input.insertText types in the focused element, after the mention.
        await enterCommentField(dialog);
        const typed = await transport.runtime.sendMessage({type: "accessible-reels-trusted-text", text});
        if (!typed?.ok) throw new Error(typed?.error || "Não foi possível digitar o comentário.");

        const norm = s => String(s || "").replace(/\u00a0/g, " ").replace(/\s+/g, " ").trim();
        const cleanText = norm(text);
        const cleanPrefix = norm(prefix);
        const textAccepted = () => {
          const current = norm(fieldText(commentField(dialog)));
          if (!current || !cleanText) return false;
          if (cleanPrefix) {
            return current === norm(`${cleanPrefix} ${cleanText}`) ||
                   current === norm(prefix + text) ||
                   (current.includes(cleanText) && current.includes(cleanPrefix));
          }
          return current === cleanText || current.includes(cleanText);
        };
        await waitFor(textAccepted, "O Instagram não aceitou o texto digitado. Nada foi enviado.", 3000);
        const post = await waitFor(() => {
          let button = buttonNamed(dialog, /^(publicar|postar|post|enviar|send)\b/i);
          if (!button) {
            button = [...dialog.querySelectorAll("button[type='submit'], [role=button][type='submit']")].find(visible);
          }
          const editor = commentField(dialog);
          if (!button && editor) {
            const formOrArea = editor.closest("form") || editor.parentElement;
            if (formOrArea) {
              button = [...formOrArea.querySelectorAll("button, [role=button]")].find(el =>
                visible(el) && !/emoji|gif|figurinha|sticker|audio|voice/i.test(label(el)) &&
                !el.disabled && el.getAttribute("aria-disabled") !== "true");
            }
          }
          return button && !button.disabled && button.getAttribute("aria-disabled") !== "true" ? button : null;
        }, "Não foi possível localizar Publicar comentário.", 3000);
        if (!sameReel()) throw new Error("O Reel mudou. O comentário não foi enviado.");
        // Someone else's comment with the same words is not this one: the text must
        // appear once more than it did before Publicar.
        // Counted on the rows themselves, not on commentRows, which keeps one row per
        // text: the same words published twice must count twice. A row holding
        // another row with the words (a comment and its replies) is not counted.
        // The panel may be drawn again after Publicar, so the one on screen counts.
        const withText = () => {
          const shown = commentDialog() || dialog;
          commentRows(shown);
          const rows = [...shown.querySelectorAll("[data-accessible-reels-comment-id]")]
            .filter(row => norm(commentText(row)).includes(cleanText));
          return rows.filter(row => !rows.some(other => other !== row && row.contains(other))).length;
        };
        const before = withText();
        await click(post);
        // Instagram swaps the field after publishing, so the one on screen must be empty.
        await waitFor(() => sameReel() && !norm(fieldText(commentField(commentDialog() || dialog))) &&
          withText() > before,
          "O envio não foi confirmado. Confira no Instagram antes de tentar novamente.", 8000);
        leftoverMention = null;
        return {};
      } catch (error) {
        // Only the untouched mention is removed; anything typed stays for the person to review.
        const leftover = leftoverMention;
        const norm = s => String(s || "").replace(/\u00a0/g, " ").replace(/\s+/g, " ").trim();
        const field = leftover && commentField(leftover.dialog);
        if (field && norm(fieldText(field)) === norm(leftover.prefix)) {
          // The first error is the one to report.
          try { await clearMention(leftover.dialog, field); } catch (_) {}
        }
        throw error;
      } finally {
        // A failed close must not turn a comment already published into an error.
        try { await closeComments(); } catch (_) {}
      }
    }
    throw new Error("Comando desconhecido recebido pela extensão do Instagram.");
  }
  function enqueue(action, argument) {
    const result = queue.then(() => execute(action, argument));
    queue = result.catch(() => {});
    return result;
  }
  function announce(message) {
    let status = document.getElementById("accessible-instagram-status");
    if (!status) {
      status = document.createElement("div");
      status.id = "accessible-instagram-status";
      status.setAttribute("role", "status");
      status.setAttribute("aria-live", "assertive");
      status.setAttribute("aria-atomic", "true");
      Object.assign(status.style, {position: "fixed", width: "1px", height: "1px", overflow: "hidden", clipPath: "inset(50%)"});
      (document.body || document.documentElement).appendChild(status);
    }
    status.textContent = "";
    setTimeout(() => { status.textContent = message; }, 0);
  }
  function shortcutAction(event) {
    if (event.repeat || event.ctrlKey || event.metaKey || event.getModifierState?.("AltGraph")) return null;
    const key = event.key.toLowerCase();
    if (event.altKey && event.shiftKey) return ({arrowup: "volume_up", arrowdown: "volume_down", m: "toggle_mute", c: "comments"})[key];
    if (event.altKey) return ({arrowdown: "next", arrowup: "previous", p: "toggle", a: "author", d: "description", c: "copy_link", f12: "diagnostics", e: "search_page"})[key];
    if (event.shiftKey) return null;
    return ({f5: "refresh_info"})[key];
  }
  // The Player reads the position of this video outside the command queue.
  globalThis.__accessibleActiveVideo = activeVideo;
  globalThis.__accessibleLikeState = () => {
    const video = activeVideo();
    const button = video && buttonNamed(reelRoot(video), /^(curtir|descurtir|like|unlike)$/i);
    return button ? /^(descurtir|unlike)$/i.test(label(button)) : null;
  };
  globalThis.__accessibleFavoriteState = () => {
    const video = activeVideo();
    const button = video && buttonNamed(reelRoot(video), /^(salvar|remover|remover dos salvos|save|unsave|remove)$/i);
    return button ? /^(remover|remover dos salvos|unsave|remove)$/i.test(label(button)) : null;
  };
  transport.runtime.onMessage.addListener((message, _sender, sendResponse) => {
    if (message?.type !== "accessible-reels-command" || message.platform !== "instagram") return false;
    enqueue(message.action, message.argument).then(result => sendResponse({ok: true, ...result}))
      .catch(error => sendResponse({ok: false, error: error.message || "Falha no Instagram.", details: error.details}));
    return true;
  });
})();