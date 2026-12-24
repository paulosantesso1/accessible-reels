from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        yield browser
        browser.close()


@pytest.fixture
def page(browser):
    page = browser.new_page(viewport={"width": 900, "height": 700})
    page.set_content('''
      <base href="https://www.youtube.com/shorts/test-video">
      <style>video { display:block; width:500px; height:650px }</style>
      <video id="active"></video>
    ''')
    page.evaluate('''() => {
      window.ytStorage = {accessibleReelsYouTubeVolume: 0.35, accessibleReelsYouTubeMuted: false};
      window.dispatchedKeys = [];
      window.__accessibleTransport = {
        storage: {local: {
          get: async () => window.ytStorage,
          set: async values => Object.assign(window.ytStorage, values)
        }},
        runtime: {
          onMessage: {addListener: handler => window.ytListener = handler},
          sendMessage: async ({type, key}) => {
            if (type === 'accessible-reels-trusted-key') {
              window.dispatchedKeys.push(key);
              document.dispatchEvent(new KeyboardEvent('keydown', {key, bubbles: true, cancelable: true}));
              document.dispatchEvent(new KeyboardEvent('keyup', {key, bubbles: true, cancelable: true}));
            }
            return {ok: true};
          }
        }
      };
      window.ytCommand = (action, argument) => new Promise(resolve =>
        window.ytListener({type:'accessible-reels-command', platform:'youtube', action, argument}, {}, resolve));
    }''')
    page.evaluate(Path("ui/web_scripts/audio_guard.js").read_text(encoding="utf-8"))
    page.evaluate(Path("ui/web_scripts/youtube.js").read_text(encoding="utf-8"))
    yield page
    page.close()


def command(page, action):
    return page.evaluate("action => window.ytCommand(action)", action)


@pytest.mark.parametrize("action, key", [("next", "ArrowDown"), ("previous", "ArrowUp")])
def test_youtube_navigation_uses_native_key_press_before_any_button(page, action, key):
    # No navigation button at all: only a real key press (which the mocked
    # transport turns into a genuine keydown/keyup) can advance this Short,
    # mirroring how YouTube's own player reacts to arrow keys regardless of
    # whatever nav-button markup it currently ships.
    page.evaluate("""key => {
      document.addEventListener('keydown', event => {
        if (event.key === key) document.querySelector('video').setAttribute('src', 'next.mp4');
      });
    }""", key)
    result = command(page, action)
    assert result['ok'] is True
    assert page.evaluate("window.dispatchedKeys") == [key]


@pytest.mark.parametrize("action, selector", [
    ("next", "navigation-button-down"), ("previous", "navigation-button-up"),
])
def test_youtube_navigation_falls_back_to_the_nav_button(page, action, selector):
    # No keydown listener responds here, so the key press is a no-op and the
    # existing button-click fallback must still take over.
    page.evaluate("""selector => {
      const button = document.createElement('button');
      button.id = selector;
      button.onclick = () => document.querySelector('video').setAttribute('src', 'next.mp4');
      document.body.append(button);
    }""", selector)
    result = command(page, action)
    assert result['ok'] is True


def test_youtube_audio_preference_is_saved_and_reapplied(page):
    assert page.locator("#active").evaluate("video => video.volume") == pytest.approx(0.35)
    assert command(page, "volume_up") == {"ok": True, "volume": 0.4, "muted": False}
    assert page.evaluate("window.ytStorage") == {
        "accessibleReelsYouTubeVolume": pytest.approx(0.4),
        "accessibleReelsYouTubeMuted": False,
    }

    page.evaluate('''() => {
      const video = document.querySelector('#active');
      video.volume = 1;
      video.muted = true;
    }''')
    assert page.locator("#active").evaluate("video => video.volume") == pytest.approx(0.4)
    assert page.locator("#active").evaluate("video => video.muted") is False


def test_youtube_search_collects_shorts_from_current_card_layout(page):
    page.evaluate('''() => {
      document.body.innerHTML = `
        <ytm-shorts-lockup-view-model>
          <a href="https://www.youtube.com/shorts/AbCdEfGhI_j"><img></a>
          <h3><a href="https://www.youtube.com/shorts/AbCdEfGhI_j" title="Curiosidade histórica">Curiosidade histórica</a></h3>
        </ytm-shorts-lockup-view-model>`;
    }''')
    result = command(page, "collect_search_results")
    assert result['ok'] is True
    assert result['results'] == [{
        'url': 'https://www.youtube.com/shorts/AbCdEfGhI_j',
        'author': '',
        'description': 'Curiosidade histórica',
    }]


def test_youtube_automatic_play_does_not_pause_an_autoplaying_short(page):
    page.evaluate('''() => {
      const video = document.querySelector('#active');
      let paused = false;
      Object.defineProperty(video, 'paused', {get: () => paused});
      video.play = async () => { paused = false; };
      video.pause = () => { paused = true; };
    }''')
    assert command(page, 'play') == {'ok': True, 'paused': False}
    assert command(page, 'toggle') == {'ok': True, 'paused': True}


def test_youtube_profile_is_canonicalized_from_channel_shorts_link(page):
    page.evaluate('''() => {
      document.body.innerHTML = `
        <div style="width:500px;height:650px">
          <video id="active"></video>
          <a href="/@canal/shorts">@canal</a>
        </div>`;
    }''')

    result = command(page, 'refresh_info')

    assert result['ok'] is True
    assert result['profile_url'] == 'https://www.youtube.com/@canal/shorts'


def test_youtube_follow_status_is_unknown_without_an_explicit_control(page):
    page.evaluate('''() => {
      document.body.innerHTML = `
        <div style="width:500px;height:650px">
          <video id="active"></video><ytd-channel-name>@canal</ytd-channel-name>
        </div>`;
    }''')

    result = command(page, 'author')

    assert result['ok'] is True
    assert result['author'] == '@canal (Não foi possível verificar se você segue)'


def test_youtube_follow_uses_explicit_accessible_state(page):
    page.evaluate('''() => {
      document.body.innerHTML = `
        <ytd-reel-video-renderer style="display:block;width:500px;height:650px">
          <video id="active"></video><ytd-channel-name>@canal</ytd-channel-name>
          <div id="subscribe-button"><button aria-label="Inscrever-se em @canal" aria-pressed="false"
            onclick="this.setAttribute('aria-pressed', this.getAttribute('aria-pressed') === 'false' ? 'true' : 'false')"></button></div>
        </ytd-reel-video-renderer>`;
    }''')

    assert command(page, 'author')['author'].endswith('(Não segue)')
    assert command(page, 'toggle_follow') == {'ok': True, 'state': True}
    assert command(page, 'author')['author'].endswith('(Você já segue)')
    assert command(page, 'toggle_follow') == {'ok': True, 'state': False}


def add_shorts_menu(page, items):
    page.evaluate('''items => {
      const video = document.querySelector('#active');
      const renderer = document.createElement('ytd-reel-video-renderer');
      video.replaceWith(renderer);
      const menu = document.createElement('ytd-menu-renderer');
      const more = document.createElement('button');
      more.setAttribute('aria-label', 'Mais ações');
      more.style.cssText = 'width:40px;height:30px';
      more.onclick = () => {
        const popup = document.createElement('div');
        popup.style.cssText = 'position:fixed;left:600px;top:100px;width:250px';
        for (const text of items) {
          const item = document.createElement('tp-yt-paper-item');
          item.style.cssText = 'display:block;width:240px;height:30px';
          item.textContent = text;
          item.onclick = () => { window.pressed = text; popup.remove(); };
          popup.append(item);
        }
        document.body.append(popup);
      };
      menu.append(more);
      renderer.append(video, menu);
    }''', items)


def test_youtube_not_interested_uses_the_shorts_menu(page):
    add_shorts_menu(page, ["Descrição", "Não tenho interesse", "Denunciar"])
    assert command(page, "not_interested") == {"ok": True, "advance": True}
    assert page.evaluate("window.pressed") == "Não tenho interesse"


def test_youtube_not_interested_reports_a_menu_without_the_option(page):
    add_shorts_menu(page, ["Descrição", "Denunciar"])
    result = command(page, "not_interested")
    assert result["ok"] is False and "Não tenho interesse" in result["error"]
    assert page.evaluate("window.pressed") is None


def test_youtube_not_interested_accepts_a_follow_up_panel_asking_for_a_reason(page):
    add_shorts_menu(page, ["Descrição", "Não tenho interesse", "Denunciar"])
    page.evaluate('''() => new MutationObserver(records => {
      for (const record of records) for (const node of record.addedNodes) {
        node.querySelectorAll?.('tp-yt-paper-item').forEach(item => {
          item.onclick = () => {
            const panel = document.createElement('div');
            panel.setAttribute('role', 'dialog');
            panel.style.cssText = 'position:fixed;left:300px;top:300px;width:200px;height:100px';
            panel.textContent = 'Irrelevante Chato Outro';
            document.body.append(panel);
          };
        });
      }
    }).observe(document.body, {childList: true})''')
    assert command(page, "not_interested") == {"ok": True, "follow_up": True, "advance": True}


def test_youtube_not_interested_closes_the_reason_panel_and_asks_to_skip(page):
    add_shorts_menu(page, ["Descrição", "Não tenho interesse"])
    page.evaluate('''() => new MutationObserver(records => {
      for (const record of records) for (const node of record.addedNodes) {
        node.querySelectorAll?.('tp-yt-paper-item').forEach(item => {
          item.onclick = () => {
            const panel = document.createElement('div');
            panel.setAttribute('role', 'dialog');
            panel.style.cssText = 'position:fixed;left:300px;top:300px;width:200px;height:100px';
            panel.innerHTML = 'Irrelevante Chato <button style="width:60px;height:20px">Fechar</button>';
            panel.querySelector('button').onclick = () => panel.remove();
            document.body.append(panel);
          };
        });
      }
    }).observe(document.body, {childList: true})''')
    assert command(page, "not_interested") == {"ok": True, "advance": True}
    assert page.evaluate("document.querySelector('[role=dialog]')") is None


def test_youtube_not_interested_does_not_skip_when_the_short_already_changed(page):
    add_shorts_menu(page, ["Não tenho interesse"])
    page.evaluate('''() => {
      new MutationObserver(records => {
        for (const record of records) for (const node of record.addedNodes) {
          node.querySelectorAll?.('tp-yt-paper-item').forEach(item => {
            item.onclick = () => {
              const next = document.createElement('video');
              next.id = 'next';
              document.querySelector('#active').replaceWith(next);
              item.parentElement.remove();
            };
          });
        }
      }).observe(document.body, {childList: true});
    }''')
    assert command(page, "not_interested") == {"ok": True}


YOUTUBE_COMMENT_PANEL = '''
  <style>
    #yt-panel { position:fixed; right:0; top:0; width:330px; background:white; display:block; }
    #yt-panel[visibility="ENGAGEMENT_PANEL_VISIBILITY_HIDDEN"] { display:none; }
    #yt-panel div, #yt-panel button, ytd-comment-thread-renderer { display:block; min-height:24px; width:300px; }
    #comments-button { position:fixed; left:520px; top:600px; }
  </style>
  <ytd-button-renderer id="comments-button"><button
    onclick="document.getElementById('yt-panel').setAttribute('visibility', 'ENGAGEMENT_PANEL_VISIBILITY_EXPANDED')">Comentários</button></ytd-button-renderer>
  <ytd-engagement-panel-section-list-renderer id="yt-panel" visibility="ENGAGEMENT_PANEL_VISIBILITY_HIDDEN">
    <div id="visibility-button"><button
      onclick="document.getElementById('yt-panel').setAttribute('visibility', 'ENGAGEMENT_PANEL_VISIBILITY_HIDDEN')">Fechar</button></div>
    <div id="simplebox-placeholder"
      onclick="this.style.display = 'none'; document.getElementById('yt-editor').style.display = 'block'">Adicione um comentário...</div>
    <div id="yt-editor" style="display:none">
      <div id="contenteditable-root" contenteditable="true"
        oninput="document.querySelector('#submit-button button').disabled = !this.innerText.trim()"></div>
      <ytd-button-renderer id="submit-button"><button disabled onclick="
        const editor = document.getElementById('contenteditable-root');
        const thread = document.createElement('ytd-comment-thread-renderer');
        const text = document.createElement('span');
        text.id = 'content-text';
        text.textContent = editor.innerText;
        thread.append(text);
        document.getElementById('yt-threads').prepend(thread);
        editor.textContent = '';
        this.disabled = true;
        window.published = (window.published || 0) + 1;">Comentar</button></ytd-button-renderer>
    </div>
    <div id="yt-threads"></div>
  </ytd-engagement-panel-section-list-renderer>
'''


def install_youtube_comments(page, accept=True):
    page.evaluate('''([panel, accept]) => {
      document.body.insertAdjacentHTML('beforeend', panel);
      window.typed = [];
      window.clicked = [];
      window.__accessibleTransport.runtime.sendMessage = async message => {
        if (message.type === 'accessible-reels-trusted-text') {
          window.typed.push(message.text);
          if (accept) document.execCommand('insertText', false, message.text);
          return {ok: true};
        }
        const hit = document.elementFromPoint(message.x, message.y);
        window.clicked.push(hit.id || hit.textContent.trim());
        hit.focus();
        hit.click();
        return {ok: true};
      };
    }''', [YOUTUBE_COMMENT_PANEL, accept])


def post(page, text):
    return page.evaluate("text => window.ytCommand('post_comment', {text})", text)


@pytest.mark.parametrize('text, shown', [
    ('Que gato 😂', 'Que gato <img alt="😂" src="data:,">'),
    ('Oi @ana, tudo bem?', 'Oi <a href="/@ana">@ana</a>, tudo bem?'),
])
def test_youtube_comment_is_confirmed_as_youtube_shows_it(page, text, shown):
    install_youtube_comments(page)
    page.evaluate('''shown => {
      document.querySelector('#submit-button button').onclick = function() {
        const thread = document.createElement('ytd-comment-thread-renderer');
        thread.innerHTML = `<span id="content-text">${shown}</span>`;
        document.getElementById('yt-threads').prepend(thread);
        document.getElementById('contenteditable-root').textContent = '';
        this.disabled = true;
      };
    }''', shown)
    assert post(page, text) == {"ok": True}


def test_youtube_details_come_from_the_player_when_the_header_is_not_there(page):
    # The Shorts page of December 2026 before its header is mounted: the tab is
    # titled "- YouTube" and only the player knows what it is playing.
    page.evaluate('''() => {
      document.title = '- YouTube';
      const player = document.createElement('div');
      player.id = 'shorts-player';
      player.className = 'html5-video-player';
      player.getVideoData = () => ({video_id: 'abc', title: ' O gato  pianista ', author: 'Canal da Ana'});
      document.body.append(player);
      player.append(document.getElementById('active'));
    }''')
    info = command(page, 'refresh_info')
    assert (info['author'], info['description']) == ('Canal da Ana', 'O gato pianista')


def test_youtube_details_wait_for_the_player_to_know_its_video(page):
    page.evaluate('''() => {
      document.title = '- YouTube';
      const player = document.createElement('div');
      player.className = 'html5-video-player';
      window.playing = {title: '', author: ''};
      player.getVideoData = () => window.playing;
      document.body.append(player);
      player.append(document.getElementById('active'));
      setTimeout(() => { window.playing = {title: 'Receita de bolo', author: 'Bia'}; }, 700);
    }''')
    info = command(page, 'refresh_info')
    assert (info['author'], info['description']) == ('Bia', 'Receita de bolo')


def test_youtube_channel_name_repeated_for_its_tooltip_is_read_once(page):
    page.evaluate('''() => {
      document.body.insertAdjacentHTML('afterbegin',
        '<div id="wrap"><ytd-channel-name><span>Movie Cortes</span> <span>Movie Cortes</span></ytd-channel-name></div>');
      document.getElementById('wrap').append(document.getElementById('active'));
    }''')
    assert command(page, 'refresh_info')['author'] == 'Movie Cortes'


def test_youtube_comments_carry_the_time_and_likes_the_page_shows(page):
    install_youtube_comments(page)
    page.evaluate('''() => {
      const add = html => {
        const thread = document.createElement('ytd-comment-thread-renderer');
        thread.innerHTML = html;
        document.getElementById('yt-threads').append(thread);
      };
      add(`<a id="author-text">@ana</a><span id="published-time-text"><a> há 2 dias (editado) </a></span>
           <span id="content-text">Primeiro</span><span id="vote-count-middle"> 1,2 mil </span>`);
      add('<a id="author-text">@bia</a><span id="content-text">Segundo</span><span id="vote-count-middle"></span>');
    }''')
    result = command(page, 'comments')
    assert result['ok'] is True
    first, second = result['comments']
    assert first == {'id': first['id'], 'text': '@ana: Primeiro', 'time': 'há 2 dias (editado)', 'likes': '1,2 mil'}
    assert second == {'id': second['id'], 'text': '@bia: Segundo'}


def add_player_close_button(page):
    # YouTube's player comes before the panel and keeps hidden close buttons of its own.
    page.evaluate('''() => document.body.insertAdjacentHTML('afterbegin',
      '<button aria-label="Fechar" style="display:none" onclick="window.playerClosed = true"></button>')''')


def comment_panel_state(page):
    return page.locator("#yt-panel").get_attribute("visibility")


def test_youtube_comments_load_past_the_first_page(page):
    # The list's continuation only loads once it is in view. Conversations have
    # hidden continuations of their own, which come before it in the document.
    install_youtube_comments(page)
    page.evaluate('''() => {
      const list = document.getElementById('yt-threads');
      list.style.cssText = 'height:300px; overflow-y:auto';
      const more = document.createElement('ytd-continuation-item-renderer');
      more.style.cssText = 'display:block; height:280px; margin-top:16px';
      list.append(more);
      let pages = 0;
      const load = () => {
        for (let i = 1; i <= 5; i++) {
          const thread = document.createElement('ytd-comment-thread-renderer');
          thread.style.height = '100px';
          thread.innerHTML = `<span id="content-text">Comentário ${pages * 5 + i}</span>
            <ytd-continuation-item-renderer style="display:none"></ytd-continuation-item-renderer>`;
          more.before(thread);
        }
        if (++pages === 3) more.remove();
      };
      load();
      new IntersectionObserver(entries => {
        if (entries.some(entry => entry.isIntersecting)) load();
      }, {root: list}).observe(more);
    }''')
    result = command(page, 'comments')
    assert result['ok'] is True
    assert [item['text'] for item in result['comments']] == [f'Comentário {i}' for i in range(1, 16)]


@pytest.mark.parametrize("action", ["comments", "close_comments"])
def test_youtube_comment_panel_is_closed_by_its_own_button(page, action):
    install_youtube_comments(page)
    add_player_close_button(page)
    page.click("#comments-button button")
    page.evaluate('''() => { document.getElementById('yt-threads').innerHTML =
      '<ytd-comment-thread-renderer><span id="content-text">Oi</span></ytd-comment-thread-renderer>'; }''')
    assert command(page, action)['ok'] is True
    assert comment_panel_state(page) == "ENGAGEMENT_PANEL_VISIBILITY_HIDDEN"
    assert page.evaluate("window.playerClosed") is None


def test_youtube_comment_panel_is_closed_after_publishing(page):
    install_youtube_comments(page)
    add_player_close_button(page)
    assert post(page, "Comentário novo") == {"ok": True}
    assert comment_panel_state(page) == "ENGAGEMENT_PANEL_VISIBILITY_HIDDEN"
    assert page.evaluate("window.playerClosed") is None


def test_youtube_comment_is_typed_by_the_application_and_confirmed(page):
    install_youtube_comments(page)
    assert post(page, "Comentário novo") == {"ok": True}
    assert page.evaluate("window.typed") == ["Comentário novo"]
    assert page.evaluate("window.clicked") == ["Comentários", "simplebox-placeholder", "contenteditable-root", "Comentar"]
    assert page.locator("ytd-comment-thread-renderer #content-text").inner_text() == "Comentário novo"
    assert page.get_attribute("#yt-panel", "visibility") == "ENGAGEMENT_PANEL_VISIBILITY_HIDDEN"


def test_youtube_comment_is_not_published_when_the_editor_rejects_the_text(page):
    install_youtube_comments(page, accept=False)
    result = post(page, "Comentário novo")
    assert result["ok"] is False
    assert "não aceitou o texto" in result["error"]
    assert page.evaluate("window.published") is None


def test_youtube_comment_keeps_a_draft_left_on_the_page(page):
    install_youtube_comments(page)
    page.evaluate("document.getElementById('contenteditable-root').textContent = 'Rascunho'")
    result = post(page, "Comentário novo")
    assert result["ok"] is False
    assert "rascunho" in result["error"]
    assert page.evaluate("window.typed") == []


def test_youtube_comment_explains_an_account_without_a_channel(page):
    install_youtube_comments(page)
    page.evaluate("document.getElementById('simplebox-placeholder').remove()")
    result = post(page, "Comentário novo")
    assert result["ok"] is False
    assert "canal no YouTube" in result["error"]
    assert page.evaluate("window.typed") == []


def test_youtube_comment_does_not_close_a_panel_that_is_already_open(page):
    install_youtube_comments(page)
    page.evaluate("document.getElementById('yt-panel').setAttribute('visibility', 'ENGAGEMENT_PANEL_VISIBILITY_EXPANDED')")
    assert post(page, "Comentário novo") == {"ok": True}
    assert "Comentários" not in page.evaluate("window.clicked")


def test_youtube_comments_read_from_a_panel_that_is_already_open(page):
    install_youtube_comments(page)
    page.evaluate('''() => {
      const panel = document.getElementById('yt-panel');
      panel.setAttribute('visibility', 'ENGAGEMENT_PANEL_VISIBILITY_EXPANDED');
      document.getElementById('yt-threads').innerHTML =
        '<ytd-comment-thread-renderer><span id="content-text">Comentário aberto</span></ytd-comment-thread-renderer>';
      // On YouTube the comments button opens and closes the panel.
      document.querySelector('#comments-button button').onclick = () => {
        window.toggled = (window.toggled || 0) + 1;
        panel.setAttribute('visibility', panel.getAttribute('visibility').endsWith('EXPANDED')
          ? 'ENGAGEMENT_PANEL_VISIBILITY_HIDDEN' : 'ENGAGEMENT_PANEL_VISIBILITY_EXPANDED');
      };
    }''')
    result = command(page, 'comments')
    assert [item['text'] for item in result['comments']] == ['Comentário aberto']
    assert page.evaluate("window.toggled || 0") == 0


def test_youtube_empty_comment_is_refused_without_touching_the_page(page):
    install_youtube_comments(page)
    result = post(page, "   ")
    assert result["ok"] is False
    assert page.evaluate("window.clicked") == []


def test_youtube_comment_reports_a_draft_in_an_editor_already_open(page):
    install_youtube_comments(page)
    page.evaluate('''() => {
      document.getElementById('yt-panel').setAttribute('visibility', 'ENGAGEMENT_PANEL_VISIBILITY_EXPANDED');
      document.getElementById('simplebox-placeholder').style.display = 'none';
      document.getElementById('yt-editor').style.display = 'block';
      document.getElementById('contenteditable-root').textContent = 'Rascunho';
    }''')
    result = post(page, "Comentário novo")
    assert result["ok"] is False
    assert "rascunho" in result["error"]
    assert "Comentários" not in page.evaluate("window.clicked")
    assert page.locator("#contenteditable-root").inner_text() == "Rascunho"


def test_youtube_comment_uses_an_empty_editor_already_open(page):
    install_youtube_comments(page)
    page.evaluate('''() => {
      document.getElementById('yt-panel').setAttribute('visibility', 'ENGAGEMENT_PANEL_VISIBILITY_EXPANDED');
      document.getElementById('simplebox-placeholder').style.display = 'none';
      document.getElementById('yt-editor').style.display = 'block';
    }''')
    assert post(page, "Comentário novo") == {"ok": True}
    assert page.evaluate("window.clicked") == ["contenteditable-root", "Comentar"]


def add_youtube_thread(page, mention=""):
    page.evaluate('''mention => {
      const thread = document.createElement('ytd-comment-thread-renderer');
      thread.id = 'thread-ana';
      thread.innerHTML = `<ytd-comment-renderer><a id="author-text">@ana</a><span id="content-text">Primeiro comentário</span>
        <ytd-button-renderer id="reply-button-end"><button aria-label="Responder">Responder</button></ytd-button-renderer>
        </ytd-comment-renderer><div id="replies"></div>`;
      thread.querySelector('#reply-button-end button').onclick = () => {
        const box = document.createElement('div');
        box.innerHTML = `<div id="contenteditable-root" contenteditable="true" style="white-space:pre-wrap"></div>
          <ytd-button-renderer id="submit-button"><button disabled>Responder</button></ytd-button-renderer>`;
        const editor = box.querySelector('[contenteditable]'), submit = box.querySelector('button');
        editor.textContent = mention;
        editor.oninput = () => { submit.disabled = !editor.innerText.trim(); };
        submit.onclick = () => {
          const reply = document.createElement('ytd-comment-renderer');
          reply.innerHTML = '<span id="content-text"></span>';
          reply.firstChild.textContent = editor.innerText;
          thread.querySelector('#replies').append(reply);
          box.remove();
          window.replies = (window.replies || 0) + 1;
        };
        thread.append(box);
      };
      document.getElementById('yt-threads').append(thread);
      document.getElementById('yt-panel').setAttribute('visibility', 'ENGAGEMENT_PANEL_VISIBILITY_EXPANDED');
    }''', mention)


def reply(page, text, reply_text="@ana: Primeiro comentário"):
    return page.evaluate("([text, replyText]) => window.ytCommand('post_comment', {text, replyTo: 'yt-comment-1', replyText})",
                         [text, reply_text])


def test_youtube_reply_is_typed_in_the_conversation_and_confirmed(page):
    install_youtube_comments(page)
    add_youtube_thread(page)
    assert reply(page, "Concordo") == {"ok": True}
    assert page.evaluate("window.typed") == ["Concordo"]
    assert page.locator("#replies #content-text").inner_text() == "Concordo"
    # The main comment box was not used and the panel was not toggled closed first.
    assert page.evaluate("window.published") is None
    assert page.evaluate("window.clicked")[0] == "Responder"


def test_youtube_reply_keeps_the_mention_youtube_fills_in(page):
    install_youtube_comments(page)
    add_youtube_thread(page, mention="@ana ")
    assert reply(page, "Concordo") == {"ok": True}
    assert page.locator("#replies #content-text").inner_text() == "@ana Concordo"


def test_youtube_reply_keeps_a_draft_in_the_reply_box(page):
    install_youtube_comments(page)
    add_youtube_thread(page, mention="Meu rascunho")
    result = reply(page, "Concordo")
    assert result["ok"] is False
    assert "rascunho" in result["error"]
    assert page.evaluate("window.typed") == []


def test_youtube_reply_reports_a_comment_that_disappeared(page):
    install_youtube_comments(page)
    add_youtube_thread(page)
    result = reply(page, "Concordo", reply_text="@zé: apagado")
    assert result["ok"] is False
    assert "não está mais disponível" in result["error"]
    assert page.evaluate("window.typed") == []


def test_youtube_new_comment_ignores_a_reply_box_left_open(page):
    install_youtube_comments(page)
    add_youtube_thread(page, mention="@ana ")
    page.evaluate("document.querySelector('#reply-button-end button').click()")
    assert post(page, "Comentário normal") == {"ok": True}
    assert page.locator("#yt-threads > ytd-comment-thread-renderer #content-text").first.inner_text() == "Comentário normal"
    assert page.locator("#replies > *").count() == 0


def test_youtube_comments_open_the_replies_and_list_them_under_their_comment(page):
    install_youtube_comments(page)
    page.evaluate('''() => {
      const add = (html, id) => {
        const thread = document.createElement('ytd-comment-thread-renderer');
        thread.innerHTML = html;
        if (id) thread.id = id;
        document.getElementById('yt-threads').append(thread);
      };
      add(`<ytd-comment-renderer><a id="author-text">@ana</a><span id="content-text">Primeiro</span></ytd-comment-renderer>
           <div id="replies"><ytd-comment-replies-renderer><div id="more-replies"><button>1 resposta</button></div>
           </ytd-comment-replies-renderer></div>`, 'thread-ana');
      add('<ytd-comment-renderer><a id="author-text">@bia</a><span id="content-text">Segundo</span></ytd-comment-renderer>');
      document.querySelector('#more-replies button').onclick = () => {
        const reply = document.createElement('ytd-comment-renderer');
        reply.innerHTML = '<a id="author-text">@carla</a><span id="content-text">Uma resposta</span>';
        document.querySelector('#thread-ana #replies').append(reply);
        document.getElementById('more-replies').remove();
      };
    }''')
    result = command(page, 'comments')
    assert result['ok'] is True
    assert [item['text'] for item in result['comments']] == [
        '@ana: Primeiro', '[Resposta] @carla: Uma resposta', '@bia: Segundo']
    assert page.evaluate("window.clicked") == ['1 resposta']


def test_youtube_reply_ignores_an_id_that_now_marks_another_comment(page):
    install_youtube_comments(page)
    add_youtube_thread(page)
    # YouTube reused the element of the comment read before for another comment.
    page.evaluate('''() => {
      const other = document.createElement('ytd-comment-thread-renderer');
      other.setAttribute('data-accessible-reels-comment-id', 'yt-comment-1');
      other.innerHTML = '<ytd-comment-renderer><a id="author-text">@bia</a><span id="content-text">Outro</span></ytd-comment-renderer>';
      document.getElementById('yt-threads').prepend(other);
    }''')
    assert reply(page, "Concordo") == {"ok": True}
    assert page.locator("#thread-ana #replies #content-text").inner_text() == "Concordo"


def test_youtube_reply_scrolls_to_a_comment_that_is_not_loaded_yet(page):
    # Reopened comments show only the first ones; the others come with the scroll.
    install_youtube_comments(page)
    add_youtube_thread(page)
    page.evaluate('''() => {
      const list = document.getElementById('yt-threads');
      const wanted = document.getElementById('thread-ana');
      list.style.cssText = 'height:300px; overflow-y:auto';
      const more = document.createElement('ytd-continuation-item-renderer');
      more.style.cssText = 'display:block; height:280px; margin-top:16px';
      const filler = () => {
        for (let i = 0; i < 5; i++) {
          const thread = document.createElement('ytd-comment-thread-renderer');
          thread.style.height = '100px';
          thread.innerHTML = '<a id="author-text">@bia</a><span id="content-text">Outro</span>';
          list.append(thread);
        }
      };
      wanted.remove();
      filler();
      list.append(more);
      new IntersectionObserver((entries, observer) => {
        if (!entries.some(entry => entry.isIntersecting)) return;
        observer.disconnect();
        more.remove();
        filler();
        list.append(wanted);
      }, {root: list}).observe(more);
    }''')
    assert reply(page, "Concordo") == {"ok": True}
    assert page.locator("#thread-ana #replies #content-text").inner_text() == "Concordo"


def test_youtube_reply_without_the_replied_text_is_not_sent_as_a_new_comment(page):
    install_youtube_comments(page)
    add_youtube_thread(page)
    result = reply(page, "Concordo", reply_text="")
    assert result["ok"] is False
    assert "não está mais disponível" in result["error"]
    assert page.evaluate("window.typed") == []
    assert page.evaluate("window.published") is None


def test_youtube_comment_is_not_confirmed_by_someone_elses_with_the_same_text(page):
    install_youtube_comments(page)
    add_youtube_thread(page)
    page.evaluate('''() => {
      document.querySelector('#thread-ana #content-text').textContent = 'Concordo';
      // The site accepts the click and empties the field, but never lists this comment.
      document.querySelector('#submit-button button').onclick = () => {
        document.getElementById('contenteditable-root').textContent = '';
      };
    }''')
    result = post(page, "Concordo")
    assert result["ok"] is False
    assert "não foi confirmado" in result["error"]


@pytest.mark.parametrize('counter, notice, ok, expected', [
    ('1,2 mil', '', False, 'mostra 1,2 mil comentários'),
    ('0', '', True, 'none'),
    ('', 'Os comentários estão desativados.', False, 'desativados'),
    ('', '', True, 'unknown'),
])
def test_youtube_empty_comments_say_why_they_are_empty(page, counter, notice, ok, expected):
    install_youtube_comments(page)
    page.evaluate('''([counter, notice]) => {
      const button = document.querySelector('#comments-button button');
      if (counter) button.insertAdjacentHTML('beforeend', `<span>${counter}</span>`);
      document.getElementById('yt-panel').insertAdjacentHTML('beforeend', `<p>${notice}</p>`);
    }''', [counter, notice])
    result = command(page, 'comments')
    assert result['ok'] is ok, result
    if ok:
        assert (result['comments'], result['empty']) == ([], expected)
    else:
        assert expected in result['error']


def test_youtube_reply_never_goes_to_another_comment_with_the_same_id(page):
    install_youtube_comments(page)
    add_youtube_thread(page)
    page.evaluate("document.getElementById('thread-ana').setAttribute('data-accessible-reels-comment-id', 'yt-comment-1')")
    result = reply(page, "Concordo", reply_text="@zé: apagado")
    assert result["ok"] is False
    assert "não está mais disponível" in result["error"]
    assert page.evaluate("window.typed") == []
