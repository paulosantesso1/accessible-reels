(() => {
    // Suporte ao Kwai: play/pausa, autor, descrição, volume, avançar/voltar,
    // busca, perfil do autor e leitura de comentários.
    // As respostas seguem os campos que ui/app_frame.py lê em _result:
    // paused, author, description, link, profile_url, volume (fração 0-1),
    // muted, position, results e comments.
    // O site do Kwai não curte, não segue e não publica comentários: esses
    // botões só abrem a janela "entre na conta ou baixe o app", mesmo com
    // login (conferido no código do site em dezembro de 2026).
    if (globalThis.__accessibleReelsInstalled) return;
    globalThis.__accessibleReelsInstalled = true;
    const transport = globalThis.__accessibleTransport;
    const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

    // Descobre o vídeo em destaque na tela (o de maior área visível).
    function activeVideo() {
        const videos = [...document.querySelectorAll('video')];
        const w = Math.max(document.documentElement.clientWidth, innerWidth || 0);
        const h = Math.max(document.documentElement.clientHeight, innerHeight || 0);
        let best = null, maxArea = 0;
        for (const v of videos) {
            const r = v.getBoundingClientRect();
            const vx = Math.max(0, Math.min(r.right, w) - Math.max(r.left, 0));
            const vy = Math.max(0, Math.min(r.bottom, h) - Math.max(r.top, 0));
            const area = vx * vy;
            if (area > maxArea) { maxArea = area; best = v; }
        }
        return best;
    }

    // Procura um texto perto do vídeo (autor, descrição) subindo pelos contêineres.
    function textNear(video, selectors) {
        let node = video;
        for (let i = 0; i < 7 && node; i++) {
            for (const sel of selectors) {
                const el = node.querySelector && node.querySelector(sel);
                if (el && el.textContent && el.textContent.trim()) return el.textContent.trim();
            }
            node = node.parentElement;
        }
        return '';
    }

    const clean = (text) => String(text || '').replace(/\s+/g, ' ').trim();

    // O Kwai tem dois layouts (conferidos no site em dezembro de 2026):
    // - feed (/): cada vídeo é um .video-card cujo id é o id do vídeo; a rolagem
    //   fica em .foryou-content e só um card por vez tem <video>.  O Kwai só
    //   troca esse vídeo quando a rolagem para, e muitas vezes deixa tocando um
    //   card que já saiu da tela, então avançar e voltar não acompanham;
    // - página de vídeo (/@autor/video/<id>): carrossel vertical (Swiper) de
    //   .swiper-slide; setas do teclado trocam um vídeo por vez, a URL acompanha
    //   e mais vídeos são carregados sozinhos.  Por isso o feed só escolhe o
    //   primeiro vídeo e o app segue no carrossel (ver leaveFeed).
    const feedCard = (video) => video && video.closest('.video-card');
    const slideOf = (video) => video && video.closest('.swiper-slide');

    // Os componentes Vue do Kwai guardam a legenda inteira; o texto na tela
    // pode vir cortado com "…".  Fica só como complemento do DOM.
    function vueProp(element, name) {
        let component = element && element.__vue__;
        for (let i = 0; i < 4 && component; i++) {
            const value = component.$props && component.$props[name];
            if (value !== undefined && value !== null) return value;
            component = component.$parent;
        }
        return undefined;
    }

    function textWithoutToggle(element) {
        if (!element) return '';
        const copy = element.cloneNode(true);
        copy.querySelectorAll('.more').forEach((toggle) => toggle.remove());
        return clean(copy.textContent);
    }

    const validHandle = (handle) => /^[\w.-]+$/.test(handle || '');

    // O Kwai abre o vídeo pelo id; o @ só precisa existir.
    function linkFor(handle, id) {
        return `https://www.kwai.com/@${validHandle(handle) ? handle : 'kwai'}/video/${id}`;
    }

    function videoLink(card) {
        if (!card || !/^\d+$/.test(card.id || '')) return location.href;
        return linkFor((vueProp(card, 'item') || {}).kwai_id, card.id);
    }

    // Dados do vídeo guardados pelo Kwai (autor, legenda, contagens).
    function itemOf(video) {
        const card = feedCard(video);
        if (card) return vueProp(card, 'item') || {};
        const slide = slideOf(video);
        return (slide && vueProp(slide.querySelector('.action'), 'item')) || {};
    }

    // Legendas do perfil chegam com entidades HTML ("Epis&oacute;dio").
    function decodeEntities(text) {
        const value = String(text || '');
        if (!value.includes('&')) return value;
        return new DOMParser().parseFromString(value, 'text/html').documentElement.textContent || '';
    }

    // Autor, descrição e link do vídeo em destaque, nos campos que o app lê
    // (os mesmos devolvidos pelo YouTube e pelo TikTok).
    function details(video) {
        let author = '', description = '', link = location.href;
        const card = feedCard(video);
        const slide = slideOf(video);
        if (card) {
            author = clean(card.querySelector('.name')?.textContent);
            description = clean(card.querySelector('.content-convert')?.textContent);
            link = videoLink(card);
        } else if (slide) {
            author = clean(slide.querySelector('.name-detail')?.textContent);
            const descriptionBox = slide.querySelector('.author-desc');
            const full = vueProp(descriptionBox, 'descript');
            description = typeof full === 'string' ? clean(full) : textWithoutToggle(descriptionBox);
        }
        if (!author) author = textNear(video, ['a[href*="/@"]', '[class*="author" i]', '[class*="nick" i]', '[class*="name" i]']);
        if (!card && !slide && !description) {
            description = textNear(video, ['[class*="desc" i]', '[class*="caption" i]', '[class*="title" i]']);
        }
        // Muitos autores publicam só "..." como legenda.
        if (/^[.…\s]*$/.test(description)) description = '';
        const result = {
            author: clean(author) || 'Autor não encontrado',
            description: clean(description) || 'Vídeo sem descrição.',
            link
        };
        const handle = itemOf(video).kwai_id;
        if (validHandle(handle)) result.profile_url = `https://www.kwai.com/@${handle}`;
        return result;
    }

    // Busca (/discover/<termo>) e perfil (/@autor) mostram os vídeos de jeitos
    // diferentes: a busca usa os mesmos .video-card do feed; o perfil guarda a
    // lista inteira em feedsData.  Os dois carregam mais ao rolar.
    function resultFor(item, id) {
        id = String(item.photo_id_str || id || '');
        if (!/^\d+$/.test(id)) return null;
        const description = clean(decodeEntities(item.caption));
        return {
            url: linkFor(item.kwai_id, id),
            author: clean(decodeEntities(item.user_name)) || (validHandle(item.kwai_id) ? '@' + item.kwai_id : ''),
            description: /^[.…\s]*$/.test(description) ? '' : description
        };
    }

    function listedResults() {
        const profile = document.querySelector('.video-boxs');
        const feeds = profile && vueProp(profile, 'feedsData');
        if (Array.isArray(feeds)) {
            return feeds.map((item) => item && resultFor(item)).filter(Boolean);
        }
        return [...document.querySelectorAll('.video-card')].map((card) => {
            const item = vueProp(card, 'item');
            if (item) return resultFor(item, card.id);
            // Sem os dados do componente, lê o que o cartão mostra.
            return resultFor({
                user_name: card.querySelector('.name')?.textContent,
                caption: card.querySelector('.content-convert')?.textContent
            }, card.id);
        }).filter(Boolean);
    }

    function loadMoreResults() {
        const scroller = document.getElementById('search-content') || document.querySelector('.foryou-content');
        if (scroller) {
            scroller.scrollTop = scroller.scrollHeight;
            scroller.dispatchEvent(new Event('scroll'));
        } else {
            window.scrollTo(0, document.documentElement.scrollHeight);
        }
    }

    async function collectResults() {
        // Cada rolagem traz uns 10 vídeos a mais.
        const wantedScrolls = 2;
        const deadline = Date.now() + 12000;
        const collected = new Map();
        let scrolls = 0, lastGrowth = 0;
        while (Date.now() < deadline) {
            const before = collected.size;
            for (const result of listedResults()) {
                if (!collected.has(result.url)) collected.set(result.url, result);
            }
            if (collected.size > before) lastGrowth = Date.now();
            if (collected.size >= 50) break;
            if (collected.size && scrolls >= wantedScrolls && Date.now() - lastGrowth >= 1500) break;
            if (collected.size) {
                loadMoreResults();
                scrolls += 1;
            }
            await sleep(400);
        }
        return { results: [...collected.values()].slice(0, 50) };
    }

    // Comentários: a gaveta da página de vídeo guarda a lista em commentsList
    // ({commentId, userName, content}).
    function listedComments(slide) {
        const box = slide.querySelector('.content-comment');
        const list = box && vueProp(box, 'commentsList');
        if (Array.isArray(list)) {
            return list.map((comment, index) => ({
                id: String(comment.commentId || `kwai-comment-${index + 1}`),
                author: clean(decodeEntities(comment.userName)),
                text: clean(decodeEntities(comment.content)),
                // Date and likes, if the list carries them. The field names were not
                // checked on the site, which returns an empty list today.
                time: comment.timestamp ?? comment.createTime ?? comment.time ?? '',
                likes: comment.likedCount ?? comment.likeCount ?? comment.likeCnt ?? ''
            }));
        }
        return [...slide.querySelectorAll('.content-comment .comment-list')].map((row, index) => ({
            id: `kwai-comment-${index + 1}`,
            author: clean(row.querySelector('.comment-name .name-detail')?.textContent),
            text: clean(row.querySelector('.comment-data')?.textContent)
        }));
    }

    function commentScroller(slide) {
        for (let node = slide.querySelector('.content-comment'); node && node !== slide; node = node.parentElement) {
            if (node.scrollHeight > node.clientHeight + 20) return node;
        }
        return null;
    }

    async function readComments(video) {
        const slide = slideOf(video);
        if (!slide) throw new Error('Abra um vídeo do Kwai para ler os comentários.');
        if (slide.querySelector('.video-draw.comment-nowidth')) {
            slide.querySelectorAll('.video-action .common')[1]?.click();
        }
        const comments = new Map();
        const deadline = Date.now() + 8000;
        let lastGrowth = Date.now();
        while (Date.now() < deadline && Date.now() - lastGrowth < 2500 && comments.size < 200) {
            const before = comments.size;
            for (const comment of listedComments(slide)) {
                if (comment.text && !comments.has(comment.id)) comments.set(comment.id, comment);
            }
            if (comments.size > before) lastGrowth = Date.now();
            const scroller = commentScroller(slide);
            if (scroller) {
                scroller.scrollTop = scroller.scrollHeight;
                scroller.dispatchEvent(new Event('scroll'));
            }
            await sleep(300);
        }
        // Conferido logado e deslogado: o site devolve a lista vazia e só
        // oferece baixar o app, mesmo em vídeos com centenas de comentários.
        if (!comments.size && Number(itemOf(video).comment_count) > 0) {
            throw new Error('O site do Kwai não mostrou os comentários deste vídeo; ' +
                'hoje eles só aparecem no aplicativo do Kwai no celular.');
        }
        return {
            // The counter says zero: the empty list is the video's, not the page's.
            ...(!comments.size && Number(itemOf(video).comment_count) === 0 ? {empty: 'none'} : {}),
            comments: [...comments.values()].map((comment) => {
                const row = {
                    id: comment.id,
                    text: comment.author ? `${comment.author}: ${comment.text}` : comment.text
                };
                if (comment.time !== undefined && comment.time !== '') row.time = comment.time;
                if (comment.likes !== undefined && comment.likes !== '') row.likes = comment.likes;
                return row;
            })
        };
    }

    // Ações que o site do Kwai não faz (ver o comentário no início).
    const APP_ONLY = {
        toggle_like: 'curtir vídeos',
        toggle_follow: 'seguir perfis',
        post_comment: 'publicar comentários',
        toggle_favorite: 'salvar vídeos'
    };

    async function waitForNewVideo(previous, previousPath) {
        const deadline = Date.now() + 3000;
        const changed = (video) => video && video !== previous &&
            (previousPath === undefined || location.pathname !== previousPath);
        let video = activeVideo();
        while (!changed(video) && Date.now() < deadline) {
            await sleep(150);
            video = activeVideo();
        }
        return video;
    }

    async function move(video, direction) {
        const slide = slideOf(video);
        if (slide) {
            // A URL passa a ser a do novo vídeo pouco depois da troca de slide;
            // esperar por ela mantém o link devolvido em sincronia.
            const path = location.pathname;
            const key = direction > 0 ? 'ArrowDown' : 'ArrowUp';
            document.dispatchEvent(new KeyboardEvent('keydown', {
                key, code: key, keyCode: direction > 0 ? 40 : 38, bubbles: true
            }));
            return waitForNewVideo(video, path);
        }
        const cards = [...document.querySelectorAll('.video-card')];
        if (cards.length) {
            const current = cards.indexOf(feedCard(video));
            const target = cards[current + direction];
            if (!target) {
                throw new Error(direction > 0
                    ? 'Não há mais vídeos carregados. Tente de novo em instantes.'
                    : 'Este é o primeiro vídeo.');
            }
            target.scrollIntoView({ block: 'start' });
            return waitForNewVideo(video);
        }
        window.scrollBy(0, direction * (window.innerHeight || 600));
        return waitForNewVideo(video);
    }

    async function leaveFeed() {
        if (location.pathname !== '/') return;
        const deadline = Date.now() + 15000;
        while (Date.now() < deadline) {
            const card = [...document.querySelectorAll('.video-card')].find((item) => /^\d+$/.test(item.id));
            if (card) {
                location.replace(videoLink(card));
                return;
            }
            await sleep(250);
        }
    }

    async function execute(action, argument) {
        let video = activeVideo();

        if (action === 'play' || action === 'toggle') {
            if (action === 'play') {
                // Um link recém-aberto ainda pode estar montando o player.
                const deadline = Date.now() + 8000;
                while (!video && Date.now() < deadline) {
                    await sleep(150);
                    video = activeVideo();
                }
            }
            if (!video) throw new Error('Vídeo não encontrado.');
            if (video.paused) await video.play().catch(() => {});
            else if (action === 'toggle') video.pause();
            return { paused: video.paused };
        }
        if (action === 'author' || action === 'description') {
            if (!video) throw new Error('Vídeo não encontrado.');
            return details(video);
        }
        if (action === 'refresh_info') {
            return video ? details(video) : {};
        }
        if (action === 'next' || action === 'previous') {
            video = await move(video, action === 'next' ? 1 : -1);
            return video ? details(video) : {};
        }
        if (action === 'volume_up' || action === 'volume_down') {
            if (!video) throw new Error('Vídeo não encontrado.');
            const base = video.muted ? 0 : video.volume;
            const step = action === 'volume_up' ? 5 : -5;
            video.volume = Math.max(0, Math.min(100, Math.round(base * 100) + step)) / 100;
            video.muted = video.volume === 0;
            // O app espera o volume como fração (0 a 1) e converte para porcentagem.
            return { volume: video.volume, muted: video.muted };
        }
        if (action === 'toggle_mute') {
            if (!video) throw new Error('Vídeo não encontrado.');
            video.muted = !video.muted;
            return { muted: video.muted };
        }
        if (action === 'seek') {
            if (!video) throw new Error('Vídeo não encontrado.');
            const secs = Number(argument);
            if (!Number.isFinite(secs)) throw new Error('Intervalo inválido.');
            if (!Number.isFinite(video.duration) || video.duration <= 0) {
                throw new Error('Este vídeo ainda não permite avançar ou voltar no tempo.');
            }
            video.currentTime = Math.max(0, Math.min(video.duration, video.currentTime + secs));
            return { position: video.currentTime };
        }
        if (action === 'copy_link') { return { link: video ? details(video).link : location.href }; }
        if (action === 'collect_search_results') return collectResults();
        if (action === 'search_step') {
            return globalThis.__accessibleSearchStep({ ...argument, read: listedResults, advance: loadMoreResults });
        }
        if (action === 'comments') {
            if (!video) throw new Error('Vídeo não encontrado.');
            return readComments(video);
        }
        if (action === 'close_comments') return {};
        if (APP_ONLY[action]) {
            throw new Error(`O site do Kwai não permite ${APP_ONLY[action]}; isso só funciona no aplicativo do Kwai no celular.`);
        }

        throw new Error('Esta ação não está disponível no Kwai.');
    }

    // O Player lê a posição deste vídeo fora da fila de comandos.
    globalThis.__accessibleActiveVideo = activeVideo;
    transport.runtime.onMessage.addListener((message, _sender, sendResponse) => {
        execute(message.action, message.argument)
            .then((result) => sendResponse({ ok: true, ...result }))
            .catch((error) => sendResponse({ ok: false, error: error.message }));
        return true;
    });
    leaveFeed();
})();
