(() => {
    // Primeira versão do suporte ao Kwai. Implementa o básico (play/pausa, autor,
    // descrição, volume, avançar/voltar) com seletores genéricos; curtir, seguir,
    // comentar e buscar ainda serão ajustados com teste no app real.
    // As respostas seguem os campos que ui/app_frame.py lê em _result:
    // paused, author, description, link, volume (fração 0-1), muted e position.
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

    function videoLink(card) {
        if (!card || !/^\d+$/.test(card.id || '')) return location.href;
        // O Kwai abre o vídeo pelo id; o @ só precisa existir.
        const item = vueProp(card, 'item') || {};
        const handle = /^[\w.-]+$/.test(item.kwai_id || '') ? item.kwai_id : 'kwai';
        return `https://www.kwai.com/@${handle}/video/${card.id}`;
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
        return {
            author: clean(author) || 'Autor não encontrado',
            description: clean(description) || 'Vídeo sem descrição.',
            link
        };
    }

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

        throw new Error('Esta ação ainda não está disponível no Kwai (primeira versão do suporte).');
    }

    transport.runtime.onMessage.addListener((message, _sender, sendResponse) => {
        execute(message.action, message.argument)
            .then((result) => sendResponse({ ok: true, ...result }))
            .catch((error) => sendResponse({ ok: false, error: error.message }));
        return true;
    });
    leaveFeed();
})();
