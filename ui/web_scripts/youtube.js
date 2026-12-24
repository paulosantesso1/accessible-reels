(() => {
    // Evita carregar múltiplas vezes e travar a página
    if (globalThis.__accessibleReelsInstalled) return;
    globalThis.__accessibleReelsInstalled = true;
    const transport = globalThis.__accessibleTransport;
    let preferredVolume = null;
    let preferredMuted = null;
    const watchedVideos = new WeakSet();
    const applyingAudio = new WeakSet();
    const audioKeys = {
        volume: "accessibleReelsYouTubeVolume",
        muted: "accessibleReelsYouTubeMuted"
    };

    // Helper para checar visibilidade (relaxado para não barrar botões ocultos do YT)
    const visible = (element) => {
        if (!element) return false;
        const rect = element.getBoundingClientRect();
        return rect.width > 0 && rect.height > 0 && getComputedStyle(element).visibility !== 'hidden';
    };

    // Descobre o vídeo principal ativo na tela
    function activeVideo() {
        const videos = [...document.querySelectorAll('video')];
        const width = Math.max(document.documentElement.clientWidth, innerWidth || 0);
        const height = Math.max(document.documentElement.clientHeight, innerHeight || 0);
        
        let bestVideo = null;
        let maxArea = 0;
        
        for (const video of videos) {
            const rect = video.getBoundingClientRect();
            const intersectionWidth = Math.max(0, Math.min(rect.right, width) - Math.max(rect.left, 0));
            const intersectionHeight = Math.max(0, Math.min(rect.bottom, height) - Math.max(rect.top, 0));
            const area = intersectionWidth * intersectionHeight;
            
            if (area > maxArea) {
                maxArea = area;
                bestVideo = video;
            }
        }
        return bestVideo;
    }

    function publishAudio() {
        document.dispatchEvent(new CustomEvent("accessible-reels-volume-preference", {
            detail: JSON.stringify({volume: preferredVolume, muted: preferredMuted})
        }));
    }

    function applyAudioPreference(video) {
        if (!video || preferredVolume === null || applyingAudio.has(video)) return;
        applyingAudio.add(video);
        try {
            if (Math.abs(video.volume - preferredVolume) > 0.005) video.volume = preferredVolume;
            if (preferredMuted !== null && video.muted !== preferredMuted) video.muted = preferredMuted;
        } finally {
            applyingAudio.delete(video);
        }
    }

    function stabilizeAudio() {
        for (const video of document.querySelectorAll("video")) {
            if (!watchedVideos.has(video)) {
                watchedVideos.add(video);
                for (const eventName of ["volumechange", "play", "playing", "loadedmetadata", "canplay"]) {
                    video.addEventListener(eventName, () => applyAudioPreference(video));
                }
            }
            applyAudioPreference(video);
        }
    }

    const audioReady = transport.storage.local.get(Object.values(audioKeys))
        .then(values => {
            if (Number.isFinite(values[audioKeys.volume])) {
                preferredVolume = Math.max(0, Math.min(1, values[audioKeys.volume]));
            }
            if (typeof values[audioKeys.muted] === "boolean") preferredMuted = values[audioKeys.muted];
        })
        .catch(() => {})
        .finally(() => {
            publishAudio();
            stabilizeAudio();
        });
    new MutationObserver(stabilizeAudio).observe(document, {childList: true, subtree: true});
    setInterval(stabilizeAudio, 250);

    function ancestorsFor(node) {
        const ancestors = [];
        let current = node;
        while (current && current.parentElement) {
            current = current.parentElement;
            ancestors.push(current);
        }
        return ancestors;
    }

    function followState(element) {
        if (!element) return null;
        const pressed = element.getAttribute('aria-pressed');
        if (pressed === 'true') return true;
        if (pressed === 'false') return false;
        const value = [
            element.getAttribute('aria-label'), element.getAttribute('title'), element.textContent
        ].filter(Boolean).join(' ').replace(/\s+/g, ' ').trim().toLowerCase();
        if (/cancelar inscri[cç][aã]o|\bunsubscribe\b|\binscrito\b|\bsubscribed\b/.test(value)) return true;
        if (/inscrever-se|\bsubscribe\b/.test(value)) return false;
        return null;
    }

    // Tira a "foto" da tela capturando os dados
    function snapshot() {
        const video = activeVideo();
        if (!video) throw new Error("Não foi possível localizar o vídeo atual.");
        
        const ancestors = ancestorsFor(video);
        
        const query = (selectors) => {
            for (const root of ancestors) {
                for (const sel of selectors) {
                    const elements = root.querySelectorAll(sel);
                    for (const el of elements) {
                        const candidate = el.getAttribute("aria-label") || el.getAttribute("alt") || el.innerText || el.textContent || "";
                        const text = candidate.replace(/\s+/g, " ").trim();
                        if (text) return text;
                    }
                }
            }
            return null;
        };

        // YouTube's own player tells the title and the channel of the video it
        // is playing. It answers before the header is mounted and whatever the
        // header looks like, so it comes first; the page is the fallback.
        let playing = {};
        try {
            playing = video.closest('.html5-video-player')?.getVideoData?.() || {};
        } catch (_error) {
        }
        const clean = value => (typeof value === 'string' ? value : '').replace(/\s+/g, ' ').trim();
        // The channel element repeats its name for a tooltip: "Canal Canal".
        const once = text => {
            const half = text ? text.slice(0, (text.length - 1) / 2) : '';
            return half && text === `${half} ${half}` ? half : text;
        };

        let author = clean(playing.author) || once(query([
            'ytd-channel-name a',
            '[id="channel-name"] a',
            'ytd-channel-name',
            '[id="channel-name"]'
        ]) || '');
        
        let description = clean(playing.title) || query([
            'ytd-reel-player-header-renderer h2.title',
            'ytd-reel-player-header-renderer .title',
            'ytd-reel-player-header-renderer yt-formatted-string[class*="title"]',
            'ytd-reel-player-header-renderer .yt-core-attributed-string',
            '[id="caption-text"]',
            '[id="video-title"]'
        ]);
        
        // Tática matadora para a descrição: o YouTube atualiza o nome da aba com o título do vídeo
        if (!description) {
            let docTitle = document.title || "";
            docTitle = docTitle.replace(/\s*-\s*YouTube$/i, "").trim();
            if (docTitle && docTitle.toLowerCase() !== "youtube") {
                description = docTitle;
            } else {
                description = "Descrição não encontrada";
            }
        }
        const channelProfile = (() => {
            for (const root of ancestors) {
                for (const anchor of root.querySelectorAll(
                    'ytd-channel-name a[href], [id="channel-name"] a[href], a[href^="/@"]'
                )) {
                    try {
                        const raw = anchor.getAttribute('href') || '';
                        const candidate = raw.startsWith('/') ? null : new URL(anchor.href, location.href);
                        const pathname = candidate ? candidate.pathname : raw;
                        const trustedHost = !candidate || candidate.hostname === 'youtube.com' ||
                            candidate.hostname.endsWith('.youtube.com');
                        const match = pathname.match(/^\/(\@[A-Za-z0-9._-]+)(?:\/shorts)?\/?$/);
                        if (trustedHost && match) {
                            return {
                                handle: match[1],
                                url: `https://www.youtube.com/${match[1]}/shorts`
                            };
                        }
                    } catch (_error) {
                    }
                }
            }
            return null;
        })();
        if (!author) author = channelProfile?.handle || "Autor não encontrado";
        const profile_url = channelProfile?.url || "";

        return { author: author, description: description, link: location.href, profile_url: profile_url };
    }

    const sleep = ms => new Promise(r => setTimeout(r, ms));

    // Best-effort: YouTube's own Shorts player already advances on a real
    // ArrowDown/ArrowUp key press, independent of whichever nav-button
    // markup is in the DOM at the moment (that markup is what the
    // click/scroll fallback below depends on). Never throws.
    async function trustedKeyPress(key) {
        try {
            await transport.runtime.sendMessage({type: "accessible-reels-trusted-key", key});
        } catch (_) {}
    }

    // Clique real pelo aplicativo: o campo de comentário do YouTube só abre e só
    // aceita digitação depois de uma interação que o navegador considere humana.
    async function trustedClick(element) {
        element.scrollIntoView({block: "center", inline: "center"});
        await sleep(80);
        const rect = element.getBoundingClientRect();
        const result = await transport.runtime.sendMessage({
            type: "accessible-reels-trusted-click",
            x: rect.left + rect.width / 2, y: rect.top + rect.height / 2
        });
        if (!result?.ok) throw new Error(result?.error || "O navegador recusou o clique.");
    }

    async function waitFor(read, message, timeout) {
        const deadline = Date.now() + timeout;
        do {
            const value = read();
            if (value) return value;
            await sleep(150);
        } while (Date.now() < deadline);
        throw new Error(message);
    }

    const cleanText = value => String(value || "").replace(/\s+/g, " ").trim();
    // YouTube draws emoji as images, in comments and in the comment box; their alt
    // text keeps a comment reading as it was typed. Other images, such as avatars, stay out.
    const EMOJI_ALT = /^[^\p{L}\p{N}\s]{1,16}$/u;
    function shownText(element) {
        if (!element) return "";
        if (![...element.querySelectorAll("img[alt]")].some(img => EMOJI_ALT.test(img.alt))) {
            return element.innerText || "";
        }
        const copy = element.cloneNode(true);
        copy.querySelectorAll("img[alt]").forEach(img => {
            if (EMOJI_ALT.test(img.alt)) img.replaceWith(img.alt);
        });
        return copy.textContent || "";
    }

    // A conversation is one ytd-comment-thread-renderer: its first comment, then
    // the replies YouTube shows in #replies once "N respostas" is opened.
    const COMMENT_ELEMENTS = "ytd-comment-thread-renderer, ytd-comment-renderer, ytd-comment-view-model";
    function isThreadHead(element) {
        // The first comment of a conversation is read through the conversation itself.
        return !element.matches("ytd-comment-thread-renderer") &&
            Boolean(element.closest("ytd-comment-thread-renderer")) && !element.closest("#replies");
    }
    function commentText(element) {
        const authorEl = element.querySelector("#author-text");
        const contentEl = element.querySelector("#content-text");
        const text = cleanText((authorEl ? authorEl.innerText.trim() + ": " : "") + (contentEl ? shownText(contentEl).trim() : ""));
        return text && element.closest("#replies") ? `[Resposta] ${text}` : text;
    }
    function cleanCommentText(value) {
        return cleanText(value).replace(/^\[resposta\]\s*/i, "");
    }
    let nextCommentId = 0;
    function commentId(element) {
        // Ids never repeat, so a list read earlier can not point at another comment.
        let id = element.getAttribute("data-accessible-reels-comment-id");
        if (!id) {
            id = `yt-comment-${++nextCommentId}`;
            element.setAttribute("data-accessible-reels-comment-id", id);
        }
        return id;
    }

    // An empty list says nothing by itself: the Short may have no comments, have
    // them turned off, or the panel may not have loaded them. The counter of the
    // comments button and the notice in the panel tell which.
    const COMMENTS_OFF_NOTICE = /coment[aá]rios (est[aã]o |foram )?desativad|comments are (turned )?off|comments (have been )?disabled/i;
    function countValue(text) {
        const match = cleanText(text).match(/^(\d[\d.,]*)\s*(mil|mi|k|m|b)?$/i);
        if (!match) return null;
        const number = parseFloat(match[1].replace(/\.(?=\d{3}(\D|$))/g, "").replace(",", "."));
        return Number.isFinite(number) ? {value: number, text: cleanText(text)} : null;
    }
    function shownCommentCount(button) {
        const holder = button?.closest("#comments-button, ytd-button-renderer") || button;
        if (!holder) return null;
        for (const element of holder.querySelectorAll("span, div, yt-formatted-string")) {
            if (element.childElementCount) continue;
            const count = countValue(element.textContent);
            if (count) return count;
        }
        const label = cleanText(button.getAttribute("aria-label") || "");
        const inLabel = label.match(/(\d[\d.,]*\s*(?:mil|mi|k|m|b)?)\s*(?:coment|comment)/i);
        return inLabel ? countValue(inLabel[1]) : null;
    }
    function emptyComments(button, count) {
        const panel = document.querySelector('ytd-engagement-panel-section-list-renderer[visibility="ENGAGEMENT_PANEL_VISIBILITY_EXPANDED"]');
        const text = `${panel?.innerText || ""}\n${button?.getAttribute("aria-label") || ""}\n${button?.innerText || ""}`;
        if (COMMENTS_OFF_NOTICE.test(text)) throw new Error("Os comentários deste Short estão desativados.");
        if (count && count.value > 0) {
            throw new Error(`O YouTube mostra ${count.text} comentários neste Short, mas eles não carregaram. ` +
                "Tente de novo ou confira pela página com F6.");
        }
        return {comments: [], empty: count?.value === 0 ? "none" : "unknown"};
    }

    function commentScrollContainer() {
        const panel = document.querySelector('ytd-engagement-panel-section-list-renderer[visibility="ENGAGEMENT_PANEL_VISIBILITY_EXPANDED"]');
        if (!panel) return null;
        const candidates = [
            panel.querySelector('#contents'),
            panel.querySelector('ytd-section-list-renderer'),
            panel.querySelector('#content'),
            panel
        ];
        for (const el of candidates) {
            if (el && el.scrollHeight > el.clientHeight + 20) return el;
        }
        const thread = panel.querySelector('ytd-comment-thread-renderer, ytd-comment-renderer');
        for (let p = thread?.parentElement; p && p !== document.body; p = p.parentElement) {
            if (p.scrollHeight > p.clientHeight + 20) return p;
        }
        return panel;
    }

    // Brings the end of the list into view, where YouTube loads more comments.
    function scrollCommentList() {
        const container = commentScrollContainer();
        if (container && container.scrollHeight > container.clientHeight) {
            container.scrollTop = container.scrollHeight;
            container.dispatchEvent(new Event('scroll', {bubbles: true}));
        }
        const panel = document.querySelector('ytd-engagement-panel-section-list-renderer[visibility="ENGAGEMENT_PANEL_VISIBILITY_EXPANDED"]');
        if (panel) {
            for (const el of panel.querySelectorAll('#contents, ytd-section-list-renderer, #content')) {
                if (el.scrollHeight > el.clientHeight + 20) {
                    el.scrollTop = el.scrollHeight;
                    el.dispatchEvent(new Event('scroll', {bubbles: true}));
                }
            }
        }
        const currentThreads = document.querySelectorAll('ytd-comment-thread-renderer, ytd-comment-renderer');
        if (currentThreads.length) {
            try { currentThreads[currentThreads.length - 1].scrollIntoView({block: "end", behavior: "instant"}); } catch (_) {}
        }
        // Each conversation has a hidden continuation of its own, before the list's
        // in the document; only the list's one, once in view, loads more comments.
        const continuation = [...(panel || document).querySelectorAll('ytd-continuation-item-renderer')]
            .find(item => visible(item) && !item.closest('ytd-comment-thread-renderer'));
        if (continuation) {
            try { continuation.scrollIntoView({block: "end", behavior: "instant"}); } catch (_) {}
        }
        return continuation;
    }

    // Reopened comments start again from the first ones, so a comment further
    // down only shows up after scrolling the list as when it was read.
    async function findCommentScrolling(find, count) {
        let known = count(), stale = 0;
        for (const deadline = Date.now() + 18000; ; ) {
            const found = find();
            if (found || stale >= 6 || Date.now() >= deadline) return found || null;
            scrollCommentList();
            await sleep(500);
            stale = count() > known ? 0 : stale + 1;
            known = Math.max(known, count());
        }
    }

    // Looks only inside the open panel: the player comes first in the document and
    // keeps hidden buttons also named "Fechar", which would take the click instead.
    function closeCommentPanel() {
        for (const panel of document.querySelectorAll(
            'ytd-engagement-panel-section-list-renderer[visibility="ENGAGEMENT_PANEL_VISIBILITY_EXPANDED"]')) {
            const close = [...panel.querySelectorAll('#visibility-button button')].find(visible) ||
                [...panel.querySelectorAll('button[aria-label], [role="button"][aria-label]')].find(element =>
                    visible(element) && /^(fechar|close)\b/i.test(element.getAttribute("aria-label")));
            if (close) close.click();
        }
    }

    async function postComment(argument) {
        const text = cleanText(argument?.text);
        if (!text) throw new Error("Digite um comentário antes de publicar.");
        const video = activeVideo();
        if (!video) throw new Error("Vídeo não encontrado.");
        const link = location.href;
        const sameShort = () => location.href === link && activeVideo() === video;
        const placeholder = () => [...document.querySelectorAll("#simplebox-placeholder")].find(visible);
        const editorIn = root => [...root.querySelectorAll('#contenteditable-root[contenteditable="true"]')].find(visible);
        const threads = () => [...document.querySelectorAll(COMMENT_ELEMENTS)].filter(visible);
        // Clicking the comments button of an open panel would close it. The panel is
        // open when it shows the placeholder, an editor the person expanded or comments.
        if (!placeholder() && !editorIn(document) && !threads().length) {
            const opener = document.querySelector(
                'ytd-button-renderer#comments-button button, ytd-button-renderer#comments-button [role="button"], ' +
                '#comments-button button, ytd-comments-entry-point-header-renderer, ' +
                '[aria-label*="coment" i], [aria-label*="comment" i]'
            );
            if (!opener) throw new Error("Não foi possível localizar o botão de comentários.");
            await trustedClick(opener);
        }
        try {
            const replyText = argument?.replyTo ? cleanCommentText(argument.replyText) : "";
            // Where the editor and its button live: the replied conversation or the whole panel.
            let area = document;
            let editor;
            if (argument?.replyTo && !replyText) throw new Error("O comentário selecionado não está mais disponível.");
            if (replyText) {
                // Exactly the "author: text" the list showed. YouTube reuses the comment
                // elements for other comments, so the id only counts with the same text.
                const same = item => !isThreadHead(item) && cleanCommentText(commentText(item)) === replyText;
                const unavailable = "O comentário selecionado não está mais disponível.";
                await waitFor(() => threads().length, unavailable, 4000);
                const comment = await findCommentScrolling(() => {
                    const items = threads();
                    return items.find(item => item.getAttribute("data-accessible-reels-comment-id") === argument.replyTo && same(item)) ||
                        items.find(same);
                }, () => threads().length);
                if (!comment) throw new Error(unavailable);
                let reply = [...comment.querySelectorAll(
                    '#reply-button-end button, #reply-button-end [role="button"], ' +
                    'ytd-button-renderer#reply-button-end button, ' +
                    '[aria-label*="responder" i], [aria-label*="reply" i]'
                )].find(visible);
                if (!reply) {
                    reply = [...comment.querySelectorAll('button, [role="button"], yt-button-shape button')].find(el =>
                        visible(el) && /^(responder|reply)\b/i.test(cleanText(el.innerText || el.getAttribute("aria-label") || "")));
                }
                if (!reply) throw new Error("Não foi possível localizar Responder neste comentário.");
                area = comment.closest("ytd-comment-thread-renderer") || comment;
                await trustedClick(reply);
                editor = await waitFor(() => editorIn(area), "O campo de resposta do YouTube não abriu.", 3000);
            } else {
                // A new comment uses the panel's own box, never a reply box left open in a conversation.
                const mainEditor = () => [...document.querySelectorAll('#contenteditable-root[contenteditable="true"]')]
                    .find(element => visible(element) && !element.closest("ytd-comment-thread-renderer"));
                editor = mainEditor();
                if (!editor) {
                    await trustedClick(await waitFor(placeholder,
                        "Não foi possível localizar o campo de comentário. Confira se a conta tem um canal no YouTube.", 4000));
                    editor = await waitFor(mainEditor, "O campo de comentário do YouTube não abriu.", 3000);
                }
            }
            // A reply may start with the mention YouTube fills in; anything else is the person's draft.
            const prefix = cleanText(shownText(editor));
            if (prefix && !(replyText && /^@\S+$/.test(prefix))) {
                throw new Error("Há um rascunho na página. Revise-o antes de publicar.");
            }
            const expected = cleanText(`${prefix} ${text}`);
            if (!sameShort()) throw new Error("O Short mudou. O comentário não foi enviado.");
            // Places the caret in the editor instead of relying on the site to move focus,
            // then after everything already there, since the click may land inside a mention.
            editor.focus();
            await trustedClick(editor);
            editor.focus();
            const caret = document.createRange();
            caret.selectNodeContents(editor);
            caret.collapse(false);
            getSelection().removeAllRanges();
            getSelection().addRange(caret);
            const typed = await transport.runtime.sendMessage({type: "accessible-reels-trusted-text", text});
            if (!typed?.ok) throw new Error(typed?.error || "Não foi possível digitar o comentário.");
            const cleanExpected = cleanText(`${prefix} ${text}`);
            const textAccepted = () => {
                const current = cleanText(shownText(editor));
                if (!current || !cleanText(text)) return false;
                if (prefix) {
                    return current === cleanExpected ||
                           (current.includes(cleanText(text)) && current.includes(cleanText(prefix)));
                }
                return current === cleanExpected || current.includes(cleanText(text));
            };
            await waitFor(textAccepted, "O YouTube não aceitou o texto digitado. Nada foi enviado.", 3000);
            const submit = await waitFor(() => {
                let button = [...area.querySelectorAll(
                    '#submit-button button, ytd-button-renderer#submit-button button, ' +
                    '#submit-button [role="button"], ytd-button-renderer[id*="submit"] button, ' +
                    'button[type="submit"]'
                )].find(visible);
                if (!button && editor) {
                    // Fallback estrutural: dentro da caixa do editor, o botão de envio habilitado (excluindo cancelar e reply-button-end)
                    const box = editor.closest('ytd-comment-box, #comment-box, ytd-comment-reply-dialog-renderer') || editor.parentElement;
                    if (box) {
                        button = [...box.querySelectorAll('button, [role="button"], yt-button-shape button')].find(el =>
                            visible(el) && !el.closest('#reply-button-end, #cancel-button') &&
                            !/cancelar|cancel/i.test(cleanText(el.innerText || el.getAttribute("aria-label") || "")) &&
                            !el.disabled && el.getAttribute("aria-disabled") !== "true");
                    }
                }
                return button && !button.disabled && button.getAttribute("aria-disabled") !== "true" ? button : null;
            }, "O botão Comentar não ficou disponível.", 3000);
            if (!sameShort()) throw new Error("O Short mudou. O comentário não foi enviado.");
            // Someone else's comment with the same words is not this one: the text must
            // appear once more than it did before Comentar.
            const withText = () => [...area.querySelectorAll(
                "ytd-comment-thread-renderer #content-text, ytd-comment-renderer #content-text, ytd-comment-view-model #content-text")]
                .filter(element => cleanText(shownText(element)).includes(text)).length;
            const before = withText();
            await trustedClick(submit);
            await waitFor(() => sameShort() && !(editor.isConnected && cleanText(shownText(editor))) &&
                withText() > before,
                "O envio não foi confirmado. Confira os comentários no YouTube antes de tentar novamente.", 6000);
            return {};
        } finally {
            closeCommentPanel();
        }
    }

    const NOT_INTERESTED = /^(não tenho interesse|não me interessa|não estou interessado|not interested)\b/i;
    function findNotInterestedItem() {
        const matches = [...document.querySelectorAll(
            "[role=menuitem], button, [role=button], li, a, tp-yt-paper-item, ytd-menu-service-item-renderer, yt-list-item-view-model")]
            .filter(el => visible(el) &&
                NOT_INTERESTED.test((el.getAttribute("aria-label") || el.textContent || "").replace(/\s+/g, " ").trim()));
        return matches.find(el => !matches.some(other => other !== el && el.contains(other))) || null;
    }
    // Text of every open menu or dialog; a change means the click moved the page to its next step.
    function openPanelsText() {
        return [...document.querySelectorAll("[role=menu], [role=dialog], tp-yt-paper-listbox, yt-dialog, tp-yt-paper-dialog")]
            .filter(visible).map(el => (el.textContent || "").replace(/\s+/g, " ").trim().slice(0, 300)).join(" ¦ ");
    }
    // Close the reason panel YouTube opens after a mark, trying a close button, Escape and the backdrop.
    async function closePanels(baseline) {
        const attempts = [
            () => {
                const button = [...document.querySelectorAll("[role=dialog] button, yt-dialog button, tp-yt-paper-dialog button, [role=dialog] [role=button]")]
                    .filter(visible).find(el => /^(fechar|close|cancelar|cancel)$/i.test((el.getAttribute("aria-label") || el.textContent || "").trim()));
                if (button) button.click();
                return Boolean(button);
            },
            () => {
                for (const target of [document.activeElement, document.body, document]) {
                    target?.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", code: "Escape", keyCode: 27, which: 27, bubbles: true}));
                }
                return true;
            },
            () => {
                const backdrop = document.querySelector("tp-yt-iron-overlay-backdrop");
                if (backdrop) backdrop.click();
                return Boolean(backdrop);
            }
        ];
        for (const attempt of attempts) {
            if (!attempt()) continue;
            await sleep(400);
            if (openPanelsText() === baseline) return true;
        }
        return openPanelsText() === baseline;
    }
    // Only ask for a skip when the same Short is still on screen after the mark.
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
        if (!video) throw new Error("Vídeo não encontrado.");
        const container = video.closest('ytd-reel-video-renderer') || video.parentElement;
        const trace = {};
        const baseline = openPanelsText();
        try {
            let item = findNotInterestedItem();
            if (!item) {
                const more = container.querySelector(
                    '#menu-button button, ytd-menu-renderer button, button[aria-label*="Mais ações" i], ' +
                    'button[aria-label*="More actions" i], button[aria-label*="Mais opções" i], button[aria-label*="More options" i]');
                if (!more) throw new Error("Botão de mais opções não encontrado na tela.");
                more.click();
                const deadline = Date.now() + 3000;
                while (!item && Date.now() < deadline) {
                    await sleep(150);
                    item = findNotInterestedItem();
                }
            }
            if (!item) throw new Error("Este vídeo não oferece a opção Não tenho interesse. Use F6 para acessar a página.");
            trace.clicked = `${item.tagName.toLowerCase()}|${(item.getAttribute("aria-label") || item.textContent || "").replace(/\s+/g, " ").trim().slice(0, 60)}`;
            trace.before = openPanelsText();
            const link = snapshot().link;
            item.click();
            const deadline = Date.now() + 3000;
            while (Date.now() < deadline) {
                await sleep(150);
                if (!item.isConnected || !visible(item)) return afterMark(video, link);
                // YouTube may keep a panel open asking for a reason after registering the choice.
                if (openPanelsText() !== trace.before) {
                    const closed = await closePanels(baseline);
                    return afterMark(video, link, closed ? {} : {follow_up: true});
                }
            }
            throw new Error("O YouTube não confirmou a marcação. Confira na página (F6).");
        } catch (error) {
            trace.after = openPanelsText();
            error.details = {trace, controls: [...container.querySelectorAll("button, [role=button], [role=menuitem]")]
                .slice(0, 60).map(el => `${el.tagName.toLowerCase()}|${el.id}|${el.getAttribute("aria-label") || ""}`),
                popups: [...document.querySelectorAll("[role=menu], [role=dialog], tp-yt-paper-listbox")]
                    .filter(visible).map(el => (el.textContent || "").replace(/\s+/g, " ").trim().slice(0, 120))};
            document.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true}));
            throw error;
        }
    }

    // Liked Shorts. The "Vídeos com Gostei" playlist mixes every liked video and
    // YouTube's own Shorts filter only covers its first ~50 items, so the whole
    // playlist is scanned: videos of up to three minutes are candidates, and a
    // HEAD request to /shorts/ID tells a real Short (200) from a regular video
    // (redirect). One short step per call; the page keeps the state, so the
    // caller can poll while the list is already in use.
    const LIBRARY_LIMIT = 500;
    const LIBRARY_SCAN_LIMIT = 6000;
    const SHORT_MAX_SECONDS = 180;
    const CLASSIFY_PER_STEP = 24;
    const CLASSIFY_PARALLEL = 6;

    function durationSeconds(text) {
        const parts = (text || "").split(":").map(Number);
        if (parts.some(Number.isNaN)) return null;
        return parts.length === 2 ? parts[0] * 60 + parts[1]
            : parts.length === 3 ? parts[0] * 3600 + parts[1] * 60 + parts[2] : null;
    }

    async function isShort(id) {
        try {
            const response = await fetch(`/shorts/${id}`, {method: "HEAD", redirect: "manual", credentials: "include"});
            if (response.status === 429) return null;
            return response.type === "basic" && response.status === 200;
        } catch (_error) {
            return null;
        }
    }

    async function libraryStep(kind) {
        if (kind !== "liked") throw new Error("Lista desconhecida.");
        let state = window.__accessibleLibrary;
        if (!state || state.kind !== kind) {
            state = window.__accessibleLibrary = {
                kind, seen: new Set(), cards: 0, order: 0, queue: [], shorts: new Map(), idle: 0, started: Date.now()
            };
        }
        const rows = () => [...document.querySelectorAll("yt-lockup-view-model, ytd-playlist-video-renderer")];
        // Timings only (no addresses or text), so the app can log where a slow listing spends its time.
        const timing = {open_ms: 0, classify_ms: 0, scroll_ms: 0, visibility: document.visibilityState};
        const stepStart = Date.now();
        // The playlist may need a moment to render; no cards at all means no access to it.
        while (!rows().length && Date.now() - state.started < 20000) await sleep(250);
        timing.open_ms = Date.now() - stepStart;
        if (!rows().length) throw new Error("Não encontrei os vídeos que você curtiu. Verifique se está logado no YouTube (F6).");
        const before = state.seen.size;
        // With nothing left to check, give the page asked for by the last call time to arrive.
        const waitStart = Date.now();
        const deadline = waitStart + 900;
        while (!state.queue.length && rows().length <= state.cards && Date.now() < deadline) await sleep(50);
        timing.scroll_ms = Date.now() - waitStart;
        for (const row of rows()) {
            const href = (row.querySelector('a[href*="watch?v="]') || {getAttribute: () => ""}).getAttribute("href") || "";
            const id = (href.match(/[?&]v=([A-Za-z0-9_-]{11})/) || [])[1];
            if (!id || state.seen.has(id)) continue;
            state.seen.add(id);
            const seconds = durationSeconds(((row.innerText || "").match(/\b\d{1,2}:\d{2}(?::\d{2})?\b/) || [""])[0]);
            const heading = row.querySelector("h3, #video-title");
            const title = (heading ? heading.innerText || heading.getAttribute("title") : "").trim();
            const index = state.order++;
            if (seconds !== null && seconds <= SHORT_MAX_SECONDS) state.queue.push({index, id, title, tries: 0});
        }
        const classifyStart = Date.now();
        const batch = state.queue.splice(0, CLASSIFY_PER_STEP);
        for (let at = 0; at < batch.length; at += CLASSIFY_PARALLEL) {
            const group = batch.slice(at, at + CLASSIFY_PARALLEL);
            const verdicts = await Promise.all(group.map(item => isShort(item.id)));
            group.forEach((item, position) => {
                if (verdicts[position] === true) {
                    state.shorts.set(item.index, {
                        url: `https://www.youtube.com/shorts/${item.id}`, author: "", description: item.title
                    });
                } else if (verdicts[position] === null && ++item.tries < 3) {
                    state.queue.push(item);
                }
            });
        }
        timing.classify_ms = Date.now() - classifyStart;
        timing.classified = batch.length;
        timing.queued = state.queue.length;
        if (state.seen.size > before || state.queue.length) state.idle = 0; else state.idle += 1;
        const done = state.shorts.size >= LIBRARY_LIMIT || state.seen.size >= LIBRARY_SCAN_LIMIT ||
            (state.idle >= 5 && !state.queue.length);
        if (!done) {
            // The playlist loads its next page when the last card reaches the viewport.
            const all = rows();
            state.cards = all.length;
            if (all.length) all[all.length - 1].scrollIntoView({block: "end"});
            window.scrollBy(0, window.innerHeight);
        }
        timing.cards = rows().length;
        const results = [...state.shorts.entries()].sort((a, b) => a[0] - b[0])
            .map(entry => entry[1]).slice(0, LIBRARY_LIMIT);
        return {results, library: kind, done, scanned: state.seen.size, timing};
    }

    function listedShorts(max = 50) {
        const results = [];
        const seen = new Set();
        // Current Shorts cards may use relative or absolute links.
        const anchors = document.querySelectorAll('a[href]');
        for (const anchor of anchors) {
            let url;
            try { url = new URL(anchor.href, location.href); } catch (e) { continue; }
            const match = url.pathname.match(/^\/shorts\/([a-zA-Z0-9_-]{11})/);
            if (!match || seen.has(match[1])) continue;
            seen.add(match[1]);
            
            const container = anchor.closest('ytd-video-renderer, ytd-reel-item-renderer, ytd-rich-item-renderer, ytd-rich-grid-media, ytd-compact-video-renderer, ytm-shorts-lockup-view-model') || anchor.parentElement;
            const titleEl = container && (container.querySelector('#video-title') || container.querySelector('.title') || container.querySelector('[id="video-title"]') || container.querySelector('h3 a[title]'));
            const authorEl = container && (container.querySelector('ytd-channel-name') || container.querySelector('.ytd-channel-name') || container.querySelector('#channel-name'));
            
            const titleStr = titleEl ? (titleEl.getAttribute('title') || titleEl.innerText || titleEl.textContent || "").trim() : "";
            const authorStr = authorEl ? (authorEl.innerText || authorEl.textContent || "").trim() : "";
            const descFallback = anchor.getAttribute('title') || anchor.getAttribute('aria-label') || "";
            
            results.push({
                url: `https://www.youtube.com/shorts/${match[1]}`,
                author: authorStr,
                description: titleStr || descFallback || "Sem título"
            });
            if (results.length >= max) break;
        }
        return results;
    }

    async function execute(action, argument) {
        if (action === "library_step") return libraryStep(argument);
        if (action === "search_step") {
            return globalThis.__accessibleSearchStep({
                ...argument,
                read: () => listedShorts(Infinity),
                advance: () => window.scrollTo(0, document.documentElement.scrollHeight)
            });
        }
        if (action === "play" || action === "toggle") {
            let video = activeVideo();
            if (action === "play") {
                const deadline = Date.now() + 8000;
                while (!video && Date.now() < deadline) {
                    await sleep(150);
                    video = activeVideo();
                }
            }
            if (!video) throw new Error("Vídeo não encontrado.");
            if (video.paused) await video.play();
            else if (action === "toggle") video.pause();
            // CORREÇÃO 1: Retorna o estado real de pausa para o Python anunciar corretamente!
            return { paused: video.paused };
        } 
        else if (action === "seek") {
            const video = activeVideo();
            if (!video) throw new Error("Vídeo não encontrado.");
            if (![-30, -15, 15, 30].includes(argument)) throw new Error("Intervalo inválido.");
            if (!Number.isFinite(video.duration) || video.duration <= 0) {
                throw new Error("Este vídeo ainda não permite avançar ou voltar no tempo.");
            }
            video.currentTime = Math.max(0, Math.min(video.duration, video.currentTime + argument));
            return { position: video.currentTime };
        }
        else if (action === "volume_up" || action === "volume_down") {
            await audioReady;
            const video = activeVideo();
            if (!video) throw new Error("Vídeo não encontrado.");
            if (preferredVolume === null) preferredVolume = video.volume;
            const silent = video.muted || preferredMuted === true || preferredVolume === 0;
            const base = silent ? 0 : preferredVolume;
            preferredVolume = Math.max(0, Math.min(100,
                Math.round(base * 100) + (action === "volume_up" ? 5 : -5))) / 100;
            preferredMuted = false;
            applyAudioPreference(video);
            publishAudio();
            await transport.storage.local.set({
                [audioKeys.volume]: preferredVolume,
                [audioKeys.muted]: preferredMuted
            });
            return { volume: preferredVolume, muted: preferredMuted };
        }
        else if (action === "toggle_mute") {
            await audioReady;
            const video = activeVideo();
            if (!video) throw new Error("Vídeo não encontrado.");
            if (preferredVolume === null) preferredVolume = video.volume;
            const effectivelyMuted = preferredMuted === null ?
                (video.muted || video.volume === 0) : preferredMuted;
            preferredMuted = !effectivelyMuted;
            if (!preferredMuted && preferredVolume === 0) preferredVolume = 0.05;
            applyAudioPreference(video);
            publishAudio();
            await transport.storage.local.set({
                [audioKeys.volume]: preferredVolume,
                [audioKeys.muted]: preferredMuted
            });
            return { muted: preferredMuted };
        }
        else if (action === "speed_up" || action === "speed_down") {
            const video = activeVideo();
            if (!video) throw new Error("Vídeo não encontrado.");
            const speeds = [0.25, 0.5, 0.75, 1, 1.25, 1.5, 1.75, 2];
            const current = Number.isFinite(video.playbackRate) ? video.playbackRate : 1;
            const index = speeds.findIndex(speed => speed >= current - 0.001);
            const base = index === -1 ? speeds.length - 1 : index;
            const next = Math.max(0, Math.min(speeds.length - 1, base + (action === "speed_up" ? (speeds[base] <= current + 0.001 ? 1 : 0) : -1)));
            video.playbackRate = speeds[next];
            return { playbackRate: video.playbackRate };
        }
        else if (action === "comments") {
            try {
                const btn = document.querySelector(
                    'ytd-button-renderer#comments-button button, ytd-button-renderer#comments-button [role="button"], ' +
                    '#comments-button button, ytd-comments-entry-point-header-renderer, ' +
                    '[aria-label*="coment" i], [aria-label*="comment" i]'
                );
                if (!btn) throw new Error("Não foi possível localizar o botão de comentários.");
                // Read before opening, while the counter is on the button.
                const count = shownCommentCount(btn);
                const expandedPanel = () => document.querySelector(
                    'ytd-engagement-panel-section-list-renderer[visibility="ENGAGEMENT_PANEL_VISIBILITY_EXPANDED"]');
                // Clicking the button of an open panel would close it (same rule as postComment).
                if (!expandedPanel()?.querySelector(`#simplebox-placeholder, ${COMMENT_ELEMENTS}`)) btn.click();
                // Comments of a collapsed panel are still in the page: only the open one counts.
                let deadline = Date.now() + 3000;
                while (Date.now() < deadline) {
                    await sleep(200);
                    if (expandedPanel()?.querySelector(COMMENT_ELEMENTS)) break;
                }
                
                // Rows in the page's order. A row seen for the first time goes right after
                // the row before it on the page, so replies opened later stay under the
                // comment they answer, not at the end.
                const extractCurrentComments = (accumulated) => {
                    let previous = null;
                    for (const item of document.querySelectorAll(COMMENT_ELEMENTS)) {
                        if (isThreadHead(item)) continue;
                        const text = commentText(item);
                        if (!text) continue;
                        const id = commentId(item);
                        const at = accumulated.findIndex(row => row.id === id);
                        if (at === -1 && accumulated.some(row => row.text === text)) {
                            previous = accumulated.find(row => row.text === text).id;
                            continue;
                        }
                        const row = {id, text};
                        // When and how liked, as shown beside the comment. The app only
                        // compares them to order the list.
                        const time = (item.querySelector('#published-time-text')?.innerText || '').replace(/\s+/g, ' ').trim();
                        const likes = (item.querySelector('#vote-count-middle')?.innerText || '').replace(/\s+/g, ' ').trim();
                        if (time) row.time = time;
                        if (likes) row.likes = likes;
                        if (at !== -1) accumulated[at] = row;
                        else if (previous !== null) accumulated.splice(accumulated.findIndex(r => r.id === previous) + 1, 0, row);
                        else accumulated.push(row);
                        previous = id;
                    }
                };
                // "N respostas" of each conversation and "Mostrar mais respostas" inside one.
                const replyExpanders = () => [...document.querySelectorAll(
                    'ytd-comment-replies-renderer #more-replies button, #more-replies button, ' +
                    'ytd-comment-replies-renderer ytd-continuation-item-renderer button'
                )].filter(visible);

                const accumulated = [];
                extractCurrentComments(accumulated);

                let lastCount = accumulated.length;
                let staleCount = 0;
                // The application accepts ten clicks for this command; the panel opens
                // and closes without them, and the margin is left unused.
                let expansionsLeft = 8;
                const expanded = new WeakSet();
                const scrollDeadline = Date.now() + 18000;
                while (Date.now() < scrollDeadline && staleCount < 6) {
                    const more = expansionsLeft > 0 && replyExpanders().find(button => !expanded.has(button));
                    if (more) {
                        expansionsLeft -= 1;
                        expanded.add(more);
                        try { await trustedClick(more); } catch (_) {}
                        await sleep(500);
                    }
                    const continuation = scrollCommentList();
                    await sleep(500);
                    extractCurrentComments(accumulated);
                    if (accumulated.length > lastCount) {
                        lastCount = accumulated.length;
                        staleCount = 0;
                    } else {
                        const spinner = continuation?.querySelector('tp-yt-paper-spinner, #spinner, [role="progressbar"]');
                        if (spinner && visible(spinner)) {
                            continue;
                        }
                        staleCount++;
                    }
                }

                return accumulated.length ? { comments: accumulated } : emptyComments(btn, count);
            } finally {
                closeCommentPanel();
            }
        }
        else if (action === "post_comment") {
            return postComment(argument);
        }
        else if (action === "close_comments") {
            closeCommentPanel();
            return {};
        }
        else if (action === "collect_search_results") {
            const deadline = Date.now() + 12000;
            const collected = new Map();
            let firstResultAt = 0;
            let lastGrowthAt = 0;
            let profileScrolls = 0;
            const collectingProfile = argument === "profile";
            const requiredSearchScrolls = 8;
            do {
                const results = listedShorts();
                const before = collected.size;
                for (const item of results) collected.set(item.url, item);
                const now = Date.now();
                if (collected.size && !firstResultAt) firstResultAt = now;
                if (collected.size > before) lastGrowthAt = now;
                const settledSearch = firstResultAt && profileScrolls >= requiredSearchScrolls && now - lastGrowthAt >= 1200;
                const settledProfile = firstResultAt && profileScrolls >= 5 && now - lastGrowthAt >= 1200;
                if (collected.size >= 50 || (collectingProfile ? settledProfile : settledSearch)) {
                    return { results: [...collected.values()] };
                }
                if (collected.size) {
                    window.scrollBy(0, window.innerHeight);
                    profileScrolls += 1;
                }
                await sleep(300);
            } while (Date.now() < deadline);
            return { results: [...collected.values()] };
        }
        else if (action === "author" || action === "description" || action === "copy_link" || action === "refresh_info" || action === "download_link") {
            if (action === "refresh_info") {
                // The automatic refresh runs as the page loads: the player can be
                // there before it knows which video it has. Reading then would
                // keep "not found" on screen for a video that does have both.
                const deadline = Date.now() + 3000;
                while (Date.now() < deadline && activeVideo() && snapshot().author === "Autor não encontrado") {
                    await sleep(150);
                }
            }
            const info = snapshot();
            if (action === "author") {
                let followStatus = " (Não foi possível verificar se você segue)";
                const videoForAuthor = activeVideo();
                if (videoForAuthor) {
                    const container = videoForAuthor.closest('ytd-reel-video-renderer') || videoForAuthor.parentElement;
                    if (container) {
                        const subBtn = container.querySelector('#subscribe-button button, ytd-subscribe-button-renderer button');
                        if (subBtn) {
                            const state = followState(subBtn);
                            if (state === true) followStatus = " (Você já segue)";
                            else if (state === false) followStatus = " (Não segue)";
                        }
                    }
                }
                info.author += followStatus;
            }
            return info;
        }
        else if (action === "diagnostics") {
            return { message: "Página do YouTube conectada." };
        }
        else if (action === "next" || action === "previous") {
            const video = activeVideo();
            const source = video ? (video.currentSrc || video.getAttribute("src")) : null;
            const link = snapshot().link;

            const isNext = action === "next";
            const btnSelectors = isNext
                ? ['#navigation-button-down button', '#navigation-button-down', '[aria-label="Próximo vídeo"]']
                : ['#navigation-button-up button', '#navigation-button-up', '[aria-label="Vídeo anterior"]'];

            const triggerNavClick = () => {
                for (const selector of btnSelectors) {
                    const btn = document.querySelector(selector);
                    if (btn) {
                        btn.click(); // CORREÇÃO 3: Retirada a trava de "visibilidade" para clicar no botão oculto do YT
                        return;
                    }
                }
                // Alternativa infalível: rola a tela se o botão não for encontrado
                window.scrollBy({ top: isNext ? window.innerHeight : -window.innerHeight, behavior: 'smooth' });
            };
            const moved = candidate => candidate && (candidate !== video ||
                (candidate.currentSrc || candidate.getAttribute("src")) !== source ||
                snapshot().link !== link);

            // Try a real key press first -- YouTube's own Shorts player
            // already advances on ArrowDown/ArrowUp, independent of the
            // nav-button markup the click/scroll fallback below depends on.
            await trustedKeyPress(isNext ? "ArrowDown" : "ArrowUp");
            let triedClick = false;
            // CORREÇÃO 4: Lógica de espera do TikTok para garantir que os dados atualizem na interface
            const deadline = Date.now() + 4500;
            while (Date.now() < deadline) {
                await sleep(150);
                const current = activeVideo();
                if (!moved(current)) {
                    if (!triedClick && Date.now() >= deadline - 3000) {
                        triedClick = true;
                        triggerNavClick();
                    }
                    continue;
                }
                // A rolagem pode ainda estar animando; espera o feed parar
                // e o DOM do YouTube renderizar os novos textos.
                let previous = null, steady = 0;
                const settleBy = deadline + 1500;
                while (Date.now() < settleBy && steady < 3) {
                    await sleep(150);
                    const active = activeVideo();
                    const state = active && {active, top: Math.round(active.getBoundingClientRect().top),
                        source: active.currentSrc || active.getAttribute("src")};
                    steady = state && previous && state.active === previous.active &&
                        state.top === previous.top && state.source === previous.source ? steady + 1 : 0;
                    previous = state;
                }
                if (moved(activeVideo())) return snapshot();
            }
            throw new Error("O YouTube não mudou de vídeo a tempo. Tente novamente ou use F6 para acessar a página.");
        }

        else if (action === "toggle_follow") {
            const video = activeVideo();
            if (!video) throw new Error("Vídeo não encontrado.");
            const container = video.closest('ytd-reel-video-renderer') || video.parentElement;
            const btn = container.querySelector('#subscribe-button button, ytd-subscribe-button-renderer button');
            if (!btn) throw new Error("Botão de Inscrever-se não encontrado na tela.");
            
            const beforeIsFollowing = followState(btn);
            if (beforeIsFollowing === null) {
                throw new Error("Não foi possível verificar o estado do botão Inscrever-se. Use F6 para confirmar na página.");
            }
            btn.click();
            
            const deadline = Date.now() + 3500;
            let afterIsFollowing = beforeIsFollowing;
            while (Date.now() < deadline) {
                await sleep(150);
                const state = followState(btn);
                if (state !== null) afterIsFollowing = state;
                
                if (afterIsFollowing !== beforeIsFollowing) break;
            }
            if (afterIsFollowing === beforeIsFollowing) {
                throw new Error("A rede não confirmou a alteração de inscrição. Tente novamente.");
            }
            return { state: afterIsFollowing };
        }
        else if (action === "toggle_like") {
            const video = activeVideo();
            if (!video) throw new Error("Vídeo não encontrado.");
            const container = video.closest('ytd-reel-video-renderer') || video.parentElement;
            
            const likeBtn = container.querySelector('#like-button button, [aria-label*="Gostei" i], [aria-label*="like" i]');
            if (likeBtn) {
                likeBtn.click();
                await sleep(200); // Aguarda o YouTube atualizar o estado do botão
                const isLiked = likeBtn.getAttribute('aria-pressed') === 'true' || likeBtn.classList.contains('style-default-active');
                // CORREÇÃO 5: Retorna o estado correto para o Python falar "Curtida adicionada"
                return { state: isLiked };
            }
            throw new Error("Botão de curtir não encontrado na tela.");
        }
        else if (action === "not_interested") {
            return markNotInterested();
        }
        else if (action === "toggle_favorite") {
            throw new Error("O YouTube Shorts não possui um botão de salvar rápido nativo na tela. Use F6 para abrir opções.");
        }
        
        throw new Error('Ação ainda não implementada no YouTube.');
    }

    // The Player reads the position of this video outside the command queue.
    globalThis.__accessibleActiveVideo = activeVideo;
    globalThis.__accessibleLikeState = () => {
        const video = activeVideo();
        const container = video && (video.closest('ytd-reel-video-renderer') || video.parentElement);
        // Only the pressed state counts: without it the page did not say.
        const pressed = container?.querySelector('#like-button button[aria-pressed]')?.getAttribute('aria-pressed');
        return pressed === 'true' ? true : pressed === 'false' ? false : null;
    };
    transport.runtime.onMessage.addListener((message, _sender, sendResponse) => {
        execute(message.action, message.argument)
            .then(result => sendResponse({ok: true, ...result}))
            .catch(error => sendResponse({ok: false, error: error.message, details: error.details}));
        return true;
    });
})();
