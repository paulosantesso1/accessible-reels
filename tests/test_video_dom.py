from __future__ import annotations

import time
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
    page = browser.new_page(viewport={"width": 800, "height": 600})
    yield page
    page.close()


def install_embedded_tiktok(page):
    page.evaluate("""() => {
      window.__accessibleTransport = {
        storage: {local: {get: async () => ({}), set: async () => {}}},
        runtime: {
          onMessage: {addListener: fn => { window.commandListener = fn; }},
          sendMessage: async ({type, x, y, key}) => {
            if (type === 'accessible-reels-trusted-key') {
              window.dispatchedKeys = (window.dispatchedKeys || []).concat(key);
              document.dispatchEvent(new KeyboardEvent('keydown', {key, bubbles: true, cancelable: true}));
              document.dispatchEvent(new KeyboardEvent('keyup', {key, bubbles: true, cancelable: true}));
              return {ok: true};
            }
            document.elementFromPoint(x, y).click();
            return {ok: true};
          }
        }
      };
      window.command = (action, argument) => new Promise(resolve =>
        window.commandListener({type: 'accessible-reels-command', action, argument}, {}, resolve));
      for (const video of document.querySelectorAll('video')) {
        video.testPaused = video.id !== 'active';
        Object.defineProperty(video, 'paused', {get: () => video.testPaused});
        video.pause = () => { video.testPaused = true; };
        video.play = async () => { video.testPaused = false; };
      }
    }""")
    page.add_script_tag(content=(
        Path(__file__).resolve().parents[1] / "ui/web_scripts/tiktok.js"
    ).read_text(encoding="utf-8"))


def load_tiktok_page(page, path_or_url, body):
    page.route("https://www.tiktok.com/**", lambda route: route.fulfill(
        status=200, content_type="text/html; charset=utf-8", body=body
    ))
    page.route("https://live.tiktok.com/**", lambda route: route.fulfill(
        status=200, content_type="text/html; charset=utf-8", body=body
    ))
    target = path_or_url if path_or_url.startswith("http") else ("https://www.tiktok.com" + path_or_url)
    page.goto(target)


def test_download_identifies_active_feed_media_without_search(page):
    page.set_content('<video id="active" style="width:600px;height:400px"></video>')
    page.evaluate("Object.defineProperty(document.querySelector('video'), 'currentSrc', {value: 'https://v.tiktokcdn.com/current.mp4'})")
    install_embedded_tiktok(page)
    result = page.evaluate("command('download_link')")
    assert result['ok'] is True
    assert result['media_url'] == 'https://v.tiktokcdn.com/current.mp4'


@pytest.mark.parametrize('state_kind', ['hydration', 'react', 'react_array'])
def test_download_resolves_blob_from_matching_feed_item(page, state_kind):
    page.set_content('''<div data-video-id="7682105671503990037">
      <video id="active" style="width:600px;height:400px"></video>
      <a href="https://www.tiktok.com/@ana/video/7682105671503990037">ana</a></div>''')
    page.evaluate('''kind => {
      const video = document.querySelector('video');
      Object.defineProperty(video, 'currentSrc', {value: 'blob:https://www.tiktok.com/local'});
      const data = {items: [
        {id: '111', video: {playAddr: 'https://v.tiktokcdn.com/wrong.mp4'}},
        {id: '7682105671503990037', video: {playAddr: 'https://v.tiktokcdn.com/correct.mp4?sign=test'}}
      ]};
      if (kind === 'react_array') data.items[1].video.playAddr = [{src: data.items[1].video.playAddr}];
      if (kind.startsWith('react')) {
        video.parentElement.__reactProps$test = {children: {props: data}};
      } else {
        const script = document.createElement('script');
        script.type = 'application/json'; script.id = 'SIGI_STATE';
        script.textContent = JSON.stringify(data); document.body.append(script);
      }
    }''', state_kind)
    install_embedded_tiktok(page)
    result = page.evaluate("command('download_link')")
    assert result['ok'] is True
    assert result['media_url'] == 'https://v.tiktokcdn.com/correct.mp4?sign=test'


def test_download_captures_dynamic_feed_response(page):
    page.set_content('''<div data-video-id="7682105671503990037"><video id="active" style="width:600px;height:400px"></video>
      <a href="https://www.tiktok.com/@ana/video/7682105671503990037">ana</a></div>''')
    page.evaluate('''() => {
      window.fetch = async () => new Response(JSON.stringify({itemList: [
        {id: '7682105671503990037', video: {playAddr: 'https://v.tiktokcdn.com/live.mp4'}}
      ]}), {headers: {'content-type': 'application/json'}});
    }''')
    page.evaluate(Path('ui/web_scripts/media_capture.js').read_text(encoding='utf-8'))
    install_embedded_tiktok(page)
    page.evaluate("fetch('https://www.tiktok.com/api/recommend/item_list/')")
    page.wait_for_function('window.__accessibleMediaItems.size === 1')
    result = page.evaluate("command('download_link')")
    assert result['media_url'] == 'https://v.tiktokcdn.com/live.mp4'


def test_search_waits_for_delayed_cards_without_needing_a_video(page):
    page.set_content('<main id="results"></main>')
    install_embedded_tiktok(page)
    page.evaluate('''() => setTimeout(() => {
      document.getElementById('results').innerHTML =
        '<a href="https://www.tiktok.com/@ana/video/123"><img alt="Resultado tardio"></a>';
    }, 350)''')
    result = page.evaluate("command('collect_search_results')")
    assert result['ok'] is True
    assert result['results'] == [{'url': 'https://www.tiktok.com/@ana/video/123',
                                  'author': '@ana', 'description': 'Resultado tardio'}]


def test_search_collects_video_cards(page):
    page.set_content('''<main>
      <div data-e2e="search-card-video-container">
        <a href="https://www.tiktok.com/@bia/video/456"><img alt="Vídeo da Bia"></a>
      </div>
      <a href="https://www.tiktok.com/@ana/video/123"><img alt="Vídeo da Ana"></a>
      <a href="https://www.tiktok.com/@ana/other/page">Outra página</a>
    </main>''')
    install_embedded_tiktok(page)
    result = page.evaluate("command('collect_search_results')")
    assert result['ok'] is True
    assert result['results'] == [
        {'url': 'https://www.tiktok.com/@bia/video/456', 'author': '@bia', 'description': 'Vídeo da Bia'},
        {'url': 'https://www.tiktok.com/@ana/video/123', 'author': '@ana', 'description': 'Vídeo da Ana'},
    ]


TIKTOK_COMMENT_PAGE = '''
  <style>
    video { display:block; width:400px; height:300px; }
    [role=button], button { display:block; width:140px; height:30px; }
    #panel { display:none; }
    #panel [contenteditable] { display:block; width:300px; height:40px; }
    [data-e2e=comment-level-1] { display:block; min-height:20px; }
  </style>
  <article>
    <video id="active"></video>
    <div role="button" data-e2e="comment-icon" aria-label="Comentários"
      onclick="document.getElementById('panel').style.display='block'">Comentários</div>
  </article>
  <section id="panel">
    <div data-e2e="comment-level-1">ana: Primeiro comentário</div>
    <div id="list"></div>
    <div data-e2e="comment-input">
      <div contenteditable="true" role="textbox"
        oninput="document.getElementById('post').setAttribute('aria-disabled', String(!this.textContent.trim()))"></div>
    </div>
    <button id="post" data-e2e="comment-post" aria-disabled="true" onclick="
      const editor = document.querySelector('[data-e2e=comment-input] [contenteditable]');
      if (this.getAttribute('aria-disabled') === 'true') return;
      const row = document.createElement('div');
      row.dataset.e2e = 'comment-level-1';
      row.textContent = 'eu: ' + editor.textContent;
      document.getElementById('list').append(row);
      editor.textContent = '';
      window.published = (window.published || 0) + 1;">Publicar</button>
    <button aria-label="Fechar" onclick="document.getElementById('panel').style.display='none'">X</button>
  </section>
'''


def install_trusted_typing(page, accept=True):
    """Fake the application side: real clicks focus, trusted text types into the focused field."""
    page.evaluate('''accept => {
      window.typed = [];
      window.__accessibleTransport.runtime.sendMessage = async message => {
        if (message.type === 'accessible-reels-trusted-text') {
          window.typed.push(message.text);
          if (accept) document.execCommand('insertText', false, message.text);
          return {ok: true};
        }
        const hit = document.elementFromPoint(message.x, message.y);
        hit.focus();
        hit.click();
        return {ok: true};
      };
    }''', accept)


def test_tiktok_comment_is_typed_by_the_application_and_confirmed(page):
    page.set_content(TIKTOK_COMMENT_PAGE)
    install_embedded_tiktok(page)
    install_trusted_typing(page)
    result = page.evaluate("command('post_comment', {text: 'Comentário novo'})")
    assert result == {'ok': True}
    assert page.evaluate('window.typed') == ['Comentário novo']
    assert page.evaluate('window.published') == 1
    assert page.locator('#list').inner_text() == 'eu: Comentário novo'
    assert not page.locator('#panel').is_visible()


def test_tiktok_comment_opens_a_panel_that_was_closed_out_of_the_screen(page):
    # A closed panel can stay in the page, past the edge of the window, where no click lands.
    page.set_content(TIKTOK_COMMENT_PAGE)
    install_embedded_tiktok(page)
    install_trusted_typing(page)
    page.evaluate('''() => {
      const panel = document.getElementById('panel');
      panel.style.cssText = 'display:block; position:fixed; top:60px; width:350px; left:3000px';
      const toggle = () => { panel.style.left = panel.style.left === '3000px' ? '400px' : '3000px'; };
      document.querySelector('[data-e2e=comment-icon]').onclick = toggle;
      panel.querySelector('[aria-label=Fechar]').onclick = toggle;
    }''')
    assert page.evaluate("command('post_comment', {text: 'Comentário novo'})") == {'ok': True}
    assert page.evaluate('window.typed') == ['Comentário novo']
    assert page.evaluate("document.getElementById('panel').style.left") == '3000px'


def test_tiktok_comment_is_not_published_when_the_editor_rejects_the_text(page):
    page.set_content(TIKTOK_COMMENT_PAGE)
    install_embedded_tiktok(page)
    install_trusted_typing(page, accept=False)
    result = page.evaluate("command('post_comment', {text: 'Comentário novo'})")
    assert result['ok'] is False
    assert 'não aceitou o texto' in result['error']
    assert page.evaluate('window.published') is None


def test_tiktok_comment_keeps_a_draft_left_on_the_page(page):
    page.set_content(TIKTOK_COMMENT_PAGE)
    install_embedded_tiktok(page)
    install_trusted_typing(page)
    page.evaluate("document.querySelector('[contenteditable]').textContent = 'Rascunho'")
    result = page.evaluate("command('post_comment', {text: 'Comentário novo'})")
    assert result['ok'] is False
    assert 'rascunho' in result['error']
    assert page.evaluate('window.typed') == []
    assert page.locator('[contenteditable]').inner_text() == 'Rascunho'


def test_tiktok_comment_reports_when_the_network_does_not_show_it(page):
    page.set_content(TIKTOK_COMMENT_PAGE)
    install_embedded_tiktok(page)
    install_trusted_typing(page)
    # The site accepts the click but never lists the comment.
    page.evaluate("document.getElementById('post').onclick = () => { window.published = 1; }")
    result = page.evaluate("command('post_comment', {text: 'Comentário novo'})")
    assert result['ok'] is False
    assert 'não foi confirmado' in result['error']


@pytest.mark.parametrize('text, shown', [
    ('Que gato 😂', 'eu: Que gato <img alt="😂" src="data:,">'),
    ('Oi @ana, tudo bem?', 'eu: Oi <a href="/@ana">@ana</a>, tudo bem?'),
])
def test_tiktok_comment_is_confirmed_as_tiktok_shows_it(page, text, shown):
    page.set_content(TIKTOK_COMMENT_PAGE)
    install_embedded_tiktok(page)
    install_trusted_typing(page)
    page.evaluate('''shown => {
      document.getElementById('post').onclick = () => {
        const row = document.createElement('div');
        row.dataset.e2e = 'comment-level-1';
        row.innerHTML = shown;
        document.getElementById('list').append(row);
        document.querySelector('[data-e2e=comment-input] [contenteditable]').textContent = '';
      };
    }''', shown)
    assert page.evaluate("text => command('post_comment', {text})", text) == {'ok': True}


def install_comment_answer(page, answer):
    """Publicar sends TikTok's publish request, answered with `answer`, and lists
    nothing: only the server's answer can tell what happened."""
    page.set_content(TIKTOK_COMMENT_PAGE)
    page.evaluate('''answer => {
      window.fetch = async () => new Response(JSON.stringify(answer), {headers: {'content-type': 'application/json'}});
      document.getElementById('post').onclick = () => {
        window.published = 1;
        fetch('https://www.tiktok.com/api/comment/publish/?aweme_id=1&text=x');
      };
    }''', answer)
    page.evaluate(Path('ui/web_scripts/media_capture.js').read_text(encoding='utf-8'))
    install_embedded_tiktok(page)
    install_trusted_typing(page)


def test_tiktok_comment_accepted_by_the_server_is_confirmed_without_showing_on_the_page(page):
    install_comment_answer(page, {'status_code': 0, 'comment': {'cid': '1'}})
    assert page.evaluate("command('post_comment', {text: 'Comentário novo'})") == {'ok': True}
    # Only the endpoint and the outcome are kept, never the text.
    assert set(page.evaluate('window.__accessibleCommits[0]')) == {'path', 'action', 'ok', 'at'}


@pytest.mark.parametrize('answer, error', [
    ({'status_code': 3001, 'status_msg': 'Você está comentando rápido demais'},
     'O TikTok recusou o comentário: Você está comentando rápido demais'),
    ({'status_code': 3001}, 'O TikTok recusou o comentário. Nada foi publicado.'),
])
def test_tiktok_comment_refused_by_the_server_says_so(page, answer, error):
    install_comment_answer(page, answer)
    result = page.evaluate("command('post_comment', {text: 'Comentário novo'})")
    assert (result['ok'], result['error']) == (False, error)


def test_tiktok_comment_whose_click_sent_nothing_says_where_it_stopped(page):
    install_comment_answer(page, {'status_code': 0})
    page.evaluate("document.getElementById('post').onclick = () => {}")
    result = page.evaluate("command('post_comment', {text: 'Comentário novo'})")
    assert result['error'] == 'O envio não foi confirmado. Confira os comentários antes de tentar novamente.'
    # The log learns the click sent nothing, never what was written.
    assert result['details'] == {'publish_answered': False, 'field_still_filled': True,
                                 'post_still_enabled': True, 'shown_before': 0, 'shown_after': 0}


def test_initial_details_refresh_waits_for_delayed_video(page):
    page.set_content('<main id="player"></main>')
    install_embedded_tiktok(page)
    page.evaluate('''() => setTimeout(() => {
      document.getElementById('player').innerHTML =
        '<div><video style="width:600px;height:400px"></video>' +
        '<a href="https://www.tiktok.com/@ana">@ana</a>' +
        '<a href="https://www.tiktok.com/@ana/video/123">Vídeo</a></div>';
    }, 350)''')
    result = page.evaluate("command('refresh_info')")
    assert result['ok'] is True
    assert result['author'] == '@ana'


def test_tiktok_follow_status_is_unknown_without_an_explicit_control(page):
    page.set_content('''<article><video id="active" style="width:600px;height:400px"></video>
      <a href="https://www.tiktok.com/@ana">@ana</a></article>''')
    install_embedded_tiktok(page)

    result = page.evaluate("command('author')")

    assert result['ok'] is True
    assert result['author'] == '@ana'
    assert result['follow_state'] is None
    assert result['needs_profile_follow'] is True


def test_tiktok_follow_clicks_feed_button_when_it_exposes_a_state(page):
    page.set_content('''<article><video id="active" style="width:600px;height:400px"></video>
      <a href="https://www.tiktok.com/@ana">@ana</a>
      <button data-e2e="feed-follow" aria-label="Seguir @ana" aria-pressed="false"
        style="width:80px;height:40px"
        onclick="this.setAttribute('aria-pressed', this.getAttribute('aria-pressed') === 'false' ? 'true' : 'false')"></button>
      </article>''')
    install_embedded_tiktok(page)

    assert page.evaluate("command('author')")['follow_state'] is False
    result = page.evaluate("command('toggle_follow')")
    assert result['follow_click_sent'] is True
    assert result['expected_state'] is True
    assert page.evaluate("command('author')")['follow_state'] is True


def test_tiktok_page_tells_the_follow_state_only_from_a_button_that_says_it(page):
    page.set_content('''<article><video id="active" style="width:600px;height:400px"></video>
        <button data-e2e="cinema-video-info-follow" style="width:80px;height:40px">Seguindo</button></article>''')
    install_embedded_tiktok(page)
    assert page.evaluate("window.__accessibleFollowState()") is True
    # The icon on the avatar has no words: the state stays unknown.
    page.set_content('''<article><video id="active" style="width:600px;height:400px"></video>
        <button data-e2e="feed-follow" style="width:40px;height:40px"><svg></svg></button></article>''')
    install_embedded_tiktok(page)
    assert page.evaluate("window.__accessibleFollowState()") is None


def test_tiktok_follow_ignores_a_seguir_button_of_another_account(page):
    page.set_content("""<article><video id="active" style="width:600px;height:400px"></video>
        <a href="https://www.tiktok.com/@ana">@ana</a></article>
      <aside><div role="button" aria-label="Seguir @bia" style="width:80px;height:40px"
        onclick="window.clicks=(window.clicks || 0)+1"></div></aside>""")
    install_embedded_tiktok(page)
    assert page.evaluate("window.__accessibleFollowState()") is None
    assert page.evaluate("command('toggle_follow')")['ok'] is False
    assert page.evaluate('window.clicks') is None


def test_tiktok_follow_refuses_a_state_read_for_another_author(page):
    page.set_content("""<article><video id="active" style="width:600px;height:400px"></video>
      <a href="https://www.tiktok.com/@bia">@bia</a>
      <button data-e2e="feed-follow" style="width:80px;height:40px"
        onclick="window.clicks=(window.clicks || 0)+1"></button></article>""")
    install_embedded_tiktok(page)
    result = page.evaluate(
        "command('toggle_follow', {known_follow_state: false, profile_url: 'https://www.tiktok.com/@ana'})")
    assert result['ok'] is False
    assert 'O vídeo mudou' in result['error']
    assert page.evaluate('window.clicks') is None


def test_tiktok_follow_uses_the_cinema_layout_text_button(page):
    # The current feed puts a plain "Seguir"/"Seguindo" button beside the
    # author, outside the video's own wrapper and without aria-label.
    page.set_content('''<article><video id="active" style="width:600px;height:400px"></video></article>
      <div data-e2e="cinema-creator-identity"><a href="https://www.tiktok.com/@ana">@ana</a>
        <button data-e2e="cinema-video-info-follow" style="width:80px;height:40px"
          onclick="this.textContent = this.textContent === 'Seguir' ? 'Seguindo' : 'Seguir'">Seguir</button></div>''')
    install_embedded_tiktok(page)

    assert page.evaluate("command('author')")['follow_state'] is False
    result = page.evaluate("command('toggle_follow')")
    assert result['follow_click_sent'] is True
    assert result['expected_state'] is True
    assert page.evaluate("command('author')")['follow_state'] is True


def test_feed_follow_without_accessible_state_uses_profile_toggle(page):
    page.set_content('''<article><video id="active" style="width:600px;height:400px"></video>
      <a href="https://www.tiktok.com/@ana">@ana</a>
      <button data-e2e="feed-follow" style="width:80px;height:40px"
        onclick="window.clicks=(window.clicks || 0)+1"></button></article>''')
    install_embedded_tiktok(page)
    result = page.evaluate("command('toggle_follow')")
    assert result['needs_follow_state'] is True
    assert result['follow_click_sent'] is False
    assert result['profile_url'] == 'https://www.tiktok.com/@ana'
    assert 'state' not in result
    assert page.evaluate('window.clicks') is None


def test_tiktok_follow_requires_a_feed_button_for_the_real_click(page):
    page.set_content('''<article><video id="active" style="width:600px;height:400px"></video>
      <a href="https://www.tiktok.com/@ana">@ana</a>
      <button data-e2e="feed-follow" aria-label="Seguir @ana" aria-pressed="false"
        style="width:80px;height:40px" onclick="this.remove()"></button>
      </article>''')
    install_embedded_tiktok(page)

    result = page.evaluate("command('toggle_follow')")

    assert result['follow_click_sent'] is True
    assert result['expected_state'] is True


def test_tiktok_profile_follow_reads_and_changes_explicit_button_state(page):
    load_tiktok_page(page, '/@ana', '''
      <aside><button data-e2e="follow-button" style="width:100px;height:40px"
        onclick="window.wrongProfileClicked=true">Follow suggested account</button></aside>
      <main style="width:600px;height:400px"><header style="width:500px;height:100px">
        <button data-e2e="follow-button" aria-label="Seguir @ana" aria-pressed="false"
          style="width:100px;height:40px"
          onclick="this.setAttribute('aria-pressed', this.getAttribute('aria-pressed') === 'false' ? 'true' : 'false')"></button>
      </header></main>''')
    install_embedded_tiktok(page)
    const_argument = "{toggle:%s, profile_url:'https://www.tiktok.com/@ana'}"

    assert page.evaluate("command('profile_follow', " + const_argument % 'false' + ")") == {'ok': True, 'state': False}
    assert page.evaluate("command('profile_follow', " + const_argument % 'true' + ")") == {'ok': True, 'state': True}
    assert page.evaluate("command('profile_follow', " + const_argument % 'true' + ")") == {'ok': True, 'state': False}
    assert page.evaluate("Boolean(window.wrongProfileClicked)") is False


def test_tiktok_profile_message_button_is_not_follow_evidence(page):
    load_tiktok_page(page, '/@ana', '''<main><header style="width:500px;height:100px">
      <button style="width:100px;height:40px">Message</button>
    </header></main>''')
    install_embedded_tiktok(page)

    result = page.evaluate("""async () => {
      setTimeout(() => {
        const follow = document.createElement('button');
        follow.dataset.e2e = 'follow-button';
        follow.textContent = 'Follow';
        follow.style = 'width:100px;height:40px';
        document.querySelector('header').append(follow);
      }, 250);
      return await command('profile_follow', {
        toggle:false, profile_url:'https://www.tiktok.com/@ana'
      });
    }""")

    assert result == {'ok': True, 'state': False}


def test_profile_read_waits_for_initial_state_to_settle(page):
    load_tiktok_page(page, '/@ana', '''<header style="width:500px;height:100px">
      <button data-e2e="follow-button" style="width:100px;height:40px">Follow</button>
    </header>''')
    install_embedded_tiktok(page)
    result = page.evaluate("""async () => {
      setTimeout(() => document.querySelector('button').textContent = 'Following', 400);
      return command('profile_follow', {toggle:false, profile_url:'https://www.tiktok.com/@ana'});
    }""")
    assert result == {'ok': True, 'state': True}


def test_profile_toggle_does_not_confirm_a_brief_optimistic_change(page):
    load_tiktok_page(page, '/@ana', '''<header style="width:500px;height:100px">
      <button data-e2e="follow-button" style="width:100px;height:40px"
        onclick="this.textContent='Following'; setTimeout(() => this.textContent='Follow', 300)">Follow</button>
    </header>''')
    install_embedded_tiktok(page)
    result = page.evaluate("command('profile_follow', {toggle:true, profile_url:'https://www.tiktok.com/@ana'})")
    assert result['ok'] is False
    assert 'não confirmou' in result['error']


def test_tiktok_profile_unfollow_uses_follow_icon_and_verifies_replacement(page):
    load_tiktok_page(page, '/@ana', '''<main style="width:600px;height:400px"><header style="width:500px;height:100px">
      <button style="width:100px;height:40px">Message</button>
      <div role="button" class="DivFollowIcon-test" aria-label="Unfollow @ana"
        style="width:40px;height:40px" onclick="this.outerHTML='<button data-e2e=&quot;follow-button&quot; style=&quot;width:100px;height:40px&quot;>Follow</button>'"></div>
      </header></main>''')
    install_embedded_tiktok(page)

    argument = "{toggle:%s, profile_url:'https://www.tiktok.com/@ana'}"
    assert page.evaluate("command('profile_follow', " + argument % 'false' + ")") == {'ok': True, 'state': True}
    assert page.evaluate("command('profile_follow', " + argument % 'true' + ")") == {'ok': True, 'state': False}


def test_tiktok_profile_follow_refuses_a_different_profile(page):
    load_tiktok_page(page, '/@outra', '''<main><header style="width:500px;height:100px">
      <button data-e2e="follow-button" style="width:100px;height:40px">Follow</button>
    </header></main>''')
    install_embedded_tiktok(page)

    result = page.evaluate("""command('profile_follow', {
      toggle:true, profile_url:'https://www.tiktok.com/@ana'
    })""")

    assert result['ok'] is False
    assert 'não corresponde ao autor esperado' in result['error']


def test_tiktok_profile_follow_reports_captcha_without_clicking(page):
    load_tiktok_page(page, '/@ana', '''<main><header style="width:500px;height:100px">
      <div class="secsdk-captcha-wrapper" style="width:200px;height:80px">Verify</div>
    </header></main>''')
    install_embedded_tiktok(page)

    result = page.evaluate("""command('profile_follow', {
      toggle:true, profile_url:'https://www.tiktok.com/@ana'
    })""")

    assert result['ok'] is False
    assert 'exige uma verificação' in result['error']
    assert 'Não foi possível confirmar' in result['error']


def test_profile_link_ignores_video_permalink_before_author_link(page):
    page.set_content('''<div>
      <video id="active" style="width:600px;height:400px"></video>
      <a href="https://www.tiktok.com/@ana/video/7682105671503990037">Vídeo</a>
      <a href="https://www.tiktok.com/@ana">@ana</a>
    </div>''')
    install_embedded_tiktok(page)

    result = page.evaluate("command('refresh_info')")

    assert result['ok'] is True
    assert result['profile_url'] == 'https://www.tiktok.com/@ana'


def test_search_keeps_cards_that_tiktok_virtualizes_during_collection(page):
    page.set_content('''<main id="results">
      <a href="https://www.tiktok.com/@ana/video/123"><img alt="Primeiro resultado"></a>
    </main>''')
    install_embedded_tiktok(page)
    page.evaluate('''() => setTimeout(() => {
      document.getElementById('results').innerHTML =
        '<a href="https://www.tiktok.com/@bia/video/456"><img alt="Segundo resultado"></a>';
    }, 400)''')
    result = page.evaluate("command('collect_search_results')")
    assert result['ok'] is True
    assert [item['url'] for item in result['results']] == [
        'https://www.tiktok.com/@ana/video/123',
        'https://www.tiktok.com/@bia/video/456',
    ]


def test_embedded_play_starts_paused_video_and_keeps_playing_video(page):
    page.set_content('<video id="active" style="width:300px;height:300px"></video>')
    install_embedded_tiktok(page)
    page.eval_on_selector('video', 'v => v.pause()')
    assert page.evaluate("command('play')") == {'ok': True, 'paused': False}
    assert page.evaluate("command('play')") == {'ok': True, 'paused': False}


def test_embedded_play_retries_after_tiktok_replaces_an_empty_video_source(page):
    page.set_content('<video id="active" style="width:300px;height:300px"></video>')
    install_embedded_tiktok(page)
    page.evaluate('''() => {
      const video = document.querySelector('#active');
      let attempts = 0;
      Object.defineProperty(video, 'currentSrc', {configurable: true, value: ''});
      Object.defineProperty(video, 'readyState', {configurable: true, value: 0});
      video.play = () => {
        attempts += 1;
        if (attempts === 1) {
          setTimeout(() => {
            Object.defineProperty(video, 'currentSrc', {configurable: true, value: 'https://v.tiktokcdn.com/ready.mp4'});
            Object.defineProperty(video, 'readyState', {configurable: true, value: HTMLMediaElement.HAVE_METADATA});
          }, 200);
          return Promise.reject(new DOMException('Failed to load because no supported source was found.', 'NotSupportedError'));
        }
        video.testPaused = false;
        return Promise.resolve();
      };
    }''')
    assert page.evaluate("command('play')") == {'ok': True, 'paused': False}


def test_embedded_speed_commands_use_quarter_step_presets(page):
    page.set_content('<video id="active" style="width:300px;height:300px"></video>')
    install_embedded_tiktok(page)
    assert page.evaluate("command('speed_down')") == {'ok': True, 'playbackRate': 0.75}
    assert page.evaluate("command('speed_up')") == {'ok': True, 'playbackRate': 1}
    assert page.evaluate("command('speed_up')") == {'ok': True, 'playbackRate': 1.25}


def test_embedded_volume_moves_by_five_percent_with_exact_bounds(page):
    page.set_content('<video id="active" style="width:300px;height:300px"></video>')
    page.eval_on_selector('video', 'video => video.volume = 0')
    install_embedded_tiktok(page)
    for step in range(1, 23):
        result = page.evaluate("command('volume_up')")
        assert result['ok'] is True
        assert result['volume'] == pytest.approx(min(step * 5, 100) / 100)
    for step in range(1, 23):
        result = page.evaluate("command('volume_down')")
        assert result['ok'] is True
        assert result['volume'] == pytest.approx(max(100 - step * 5, 0) / 100)


def test_embedded_copy_link_uses_active_author_and_video_id_without_anchors(page):
    page.set_content('''
      <article data-video-id="222">
        <span data-e2e="video-author-uniqueid">correto</span>
        <video id="active" style="width:300px;height:300px"></video>
      </article>
    ''')
    install_embedded_tiktok(page)
    result = page.evaluate("command('copy_link')")
    assert result['ok'] is True
    assert result['link'] == 'https://www.tiktok.com/@correto/video/222'


def test_embedded_link_is_never_taken_from_another_video_on_the_page(page):
    # A direct video page lists other videos outside the active one's own card.
    load_tiktok_page(page, '/@ana/video/222', '''
      <article><span data-e2e="browse-username">ana</span>
        <video id="active" style="width:300px;height:200px"></video></article>
      <section><a href="/@outra/video/111">Outro vídeo</a></section>''')
    install_embedded_tiktok(page)
    assert page.evaluate("command('refresh_info')")['link'] == 'https://www.tiktok.com/@ana/video/222'
    assert page.evaluate("command('copy_link')")['link'] == 'https://www.tiktok.com/@ana/video/222'


def test_embedded_link_stays_empty_instead_of_naming_another_video(page):
    load_tiktok_page(page, '/foryou', '''
      <article><video id="active" style="width:300px;height:200px"></video></article>
      <section><a href="/@outra/video/111">Outro vídeo</a></section>''')
    install_embedded_tiktok(page)
    assert page.evaluate("command('refresh_info')")['link'] == ''


def test_embedded_copy_link_uses_current_tiktok_feed_wrapper_id(page):
    page.set_content('''
      <article>
        <a href="/@correto">correto</a>
        <div id="xgwrapper-0-7667796792532094209">
          <div><video id="active" style="width:300px;height:300px"></video></div>
        </div>
      </article>
    ''')
    install_embedded_tiktok(page)
    result = page.evaluate("command('copy_link')")
    assert result['ok'] is True
    assert result['link'] == 'https://www.tiktok.com/@correto/video/7667796792532094209'


def test_embedded_copy_link_uses_matching_tiktok_page_state(page):
    page.set_content('''
      <script id="__UNIVERSAL_DATA_FOR_REHYDRATION__" type="application/json">
        {"feed":{"id":"333","desc":"descrição atual","author":{"uniqueId":"correto"}}}
      </script>
      <article>
        <span data-e2e="video-author-uniqueid">@correto</span>
        <div data-e2e="video-desc">descrição atual</div>
        <video id="active" style="width:300px;height:300px"></video>
      </article>
    ''')
    install_embedded_tiktok(page)
    result = page.evaluate("command('copy_link')")
    assert result['ok'] is True
    assert result['link'] == 'https://www.tiktok.com/@correto/video/333'


def test_tiktok_author_shown_as_unreadable_characters_comes_from_the_profile_link(page):
    # December 2026: the feed showed the name as "@" and a row of U+FFF4.
    page.set_content('''
      <article>
        <a href="/@ana_lima"><span data-e2e="video-author-uniqueid">@\ufff4 \ufff4 \ufff4:\ufff4</span></a>
        <div data-e2e="video-desc">Gato tocando piano</div>
        <video id="active" style="width:300px;height:300px"></video>
      </article>
    ''')
    install_embedded_tiktok(page)
    result = page.evaluate("command('refresh_info')")
    assert (result['author'], result['profile_url']) == ('@ana_lima', 'https://www.tiktok.com/@ana_lima')


def test_embedded_copy_link_uses_tiktok_share_when_no_canonical_link_is_available(page):
    page.set_content('''
      <article>
        <video id="active" style="width:300px;height:300px"></video>
        <button data-e2e="share-button" style="width:40px;height:40px"
          onclick="document.querySelector('#copy').style.display='block'">Compartilhar</button>
      </article>
      <div id="copy" style="display:none;width:80px;height:40px"
        onclick="window.tiktokCopied=true">Copiar link</div>
    ''')
    install_embedded_tiktok(page)
    assert page.evaluate("command('copy_link')") == {'ok': True, 'nativeCopied': True}
    assert page.evaluate('window.tiktokCopied') is True


def test_embedded_copy_link_accepts_unlabeled_tiktok_copy_icon(page):
    page.set_content('''
      <article>
        <video id="active" style="width:300px;height:300px"></video>
        <button data-e2e="share-button" style="width:40px;height:40px"
          onclick="document.querySelector('#panel').style.display='block'">Compartilhar</button>
      </article>
      <div id="panel" style="display:none">
        <div data-e2e="share-group">Destinatários</div>
        <button id="more" style="width:40px;height:40px"
          onclick="window.tiktokCopied=true; document.querySelector('[data-e2e=share-group]').remove()"></button>
        <button aria-label="close" style="width:40px;height:40px"></button>
      </div>
    ''')
    install_embedded_tiktok(page)
    assert page.evaluate("command('copy_link')") == {'ok': True, 'nativeCopied': True}
    assert page.evaluate('window.tiktokCopied') is True


@pytest.mark.parametrize("style", ["display:none", "opacity:0", "width:0;height:0"])
def test_embedded_controls_pause_and_resume_invisible_playing_video(page, style):
    page.set_content(f"""
      <video id="preload" style="position:absolute;top:900px"></video>
      <article><video id="active" style="{style}"></video></article>
    """)
    install_embedded_tiktok(page)
    assert page.evaluate("command('toggle')") == {"ok": True, "paused": True}
    assert page.evaluate("command('toggle')") == {"ok": True, "paused": False}
    assert page.eval_on_selector("#preload", "v => v.paused") is True
    page.eval_on_selector("#active", "v => v.remove()")
    assert page.evaluate("command('toggle')")['ok'] is False


@pytest.mark.parametrize("action, selector", [
    ("next", "feed-navigation-next"), ("previous", "feed-navigation-prev")
])
def test_embedded_navigation_with_invisible_playing_video(page, action, selector):
    page.set_content(f"""
      <article><video id="active" style="display:none"></video>
      <button data-e2e="{selector}" onclick="window.navigated=true; document.querySelector('video').setAttribute('src', 'next.mp4')">Navigate</button>
      </article>
    """)
    install_embedded_tiktok(page)
    page.evaluate("() => { document.querySelector('button').scrollIntoView = () => { throw new Error('Must not scroll navigation'); }; }")
    assert page.evaluate("action => command(action)", action)['ok'] is True
    assert page.evaluate("window.navigated") is True


@pytest.mark.parametrize("action, start, end", [("next", 0, 400), ("previous", 400, 0)])
def test_embedded_navigation_scrolls_feed_container(page, action, start, end):
    page.set_content('''
      <style>
        #feed {height:400px;overflow-y:scroll;scroll-snap-type:y mandatory}
        article {height:400px;scroll-snap-align:start}
        video {width:300px;height:350px}
      </style>
      <div id="feed"><article><video id="active"></video></article>
      <article><video></video></article></div>
    ''')
    install_embedded_tiktok(page)
    page.eval_on_selector("#feed", "(el, top) => el.scrollTop = top", start)
    assert page.evaluate("action => command(action)", action)['ok'] is True
    page.wait_for_function("top => Math.abs(document.querySelector('#feed').scrollTop - top) < 2", arg=end)
    assert page.evaluate("window.scrollY") == 0


def load_photo_feed(page, kinds, start):
    """A For You feed mixing videos and photo posts (which have no video element)."""
    items = ''.join(
        f'''<article data-e2e="recommend-list-item-container" id="item{index}">
          <a href="https://www.tiktok.com/@autor{index}/video/{100 + index}" data-e2e="video-author-uniqueid">autor{index}</a>
          <video id="{'active' if index == start else f'v{index}'}"></video></article>''' if kind == 'video' else
        f'''<article data-e2e="recommend-list-item-container" id="item{index}">
          <div class="css-1-7937d88b--DivPhotoPlayerContainer"><img class="css-2--ImgPhotoSlide" alt=""></div></article>'''
        for index, kind in enumerate(kinds))
    page.set_content('''<style>body {margin:0}
      #feed {height:600px;overflow-y:scroll;scroll-snap-type:y mandatory}
      article {height:590px;scroll-snap-align:start} video {width:300px;height:500px}
      </style><div id="feed">''' + items + '</div>')
    install_embedded_tiktok(page)
    page.eval_on_selector('#feed', '(feed, index) => { feed.scrollTop = index * 590; }', start)


def centered_item(page):
    return page.evaluate("""() => [...document.querySelectorAll('article')].find(item => {
      const rect = item.getBoundingClientRect();
      return rect.top <= 300 && rect.bottom > 300;
    }).id""")


@pytest.mark.parametrize('kinds, start, action, end', [
    (['video', 'photo', 'video'], 0, 'next', 2),
    (['video', 'photo', 'photo', 'video'], 0, 'next', 3),
    (['video', 'photo', 'video'], 2, 'previous', 0),
])
def test_tiktok_navigation_skips_photo_posts(page, kinds, start, action, end):
    load_photo_feed(page, kinds, start)
    result = page.evaluate('action => command(action)', action)
    assert result['ok'] is True, result
    assert result['author'] == f'@autor{end}'
    assert result['link'].endswith(f'/@autor{end}/video/{100 + end}')
    assert centered_item(page) == f'item{end}'


@pytest.mark.parametrize('action, end', [('next', 2), ('previous', 0)])
def test_tiktok_navigation_leaves_a_photo_post_already_on_screen(page, action, end):
    load_photo_feed(page, ['video', 'photo', 'video'], 1)
    result = page.evaluate('action => command(action)', action)
    assert result['ok'] is True, result
    assert result['author'] == f'@autor{end}'
    assert centered_item(page) == f'item{end}'


def test_tiktok_photo_post_is_not_described_as_the_next_video(page):
    # The next video already peeks into the screen below the photo post.
    load_photo_feed(page, ['video', 'photo', 'video'], 1)
    for action in ('refresh_info', 'copy_link', 'toggle'):
        result = page.evaluate('action => command(action)', action)
        assert result['ok'] is False
        assert 'publicação de fotos' in result['error']


def test_tiktok_navigation_explains_when_only_photo_posts_are_left(page):
    load_photo_feed(page, ['video', 'photo', 'photo'], 0)
    started = time.monotonic()
    result = page.evaluate("command('next')")
    assert result['ok'] is False
    assert 'publicações de fotos' in result['error']
    # The application gives up on a command after 20 seconds.
    assert time.monotonic() - started < 18


def test_tiktok_transparent_current_video_is_not_replaced_by_the_next_one(page):
    # TikTok may paint the current video on a canvas and make its element
    # transparent, while the preloaded next video already peeks into the screen.
    load_photo_feed(page, ['video', 'video'], 0)
    page.evaluate("document.querySelector('#active').style.opacity = '0'")
    info = page.evaluate("command('refresh_info')")
    assert info['link'].endswith('/@autor0/video/100')
    assert page.evaluate("command('toggle')") == {'ok': True, 'paused': True}
    assert page.evaluate("document.querySelector('#active').testPaused") is True
    assert page.evaluate("document.querySelector('#v1').testPaused") is True


def test_tiktok_next_is_not_confirmed_while_the_feed_stays_on_the_same_item(page):
    load_photo_feed(page, ['video', 'video'], 0)
    page.evaluate("""() => {
      // The current video turns transparent, but the feed never moves.
      document.querySelector('#feed').scrollBy = () => {};
      document.addEventListener('keydown', () => {
        document.querySelector('#active').style.opacity = '0';
      });
    }""")
    result = page.evaluate("command('next')")
    assert result['ok'] is False
    assert centered_item(page) == 'item0'


@pytest.mark.parametrize('attributes, text, expected', [
    ('data-e2e="login-modal"', 'Entrar no TikTok', 'O TikTok pediu login para trocar de vídeo. Use F6 para entrar na sua conta.'),
    ('role="dialog"', 'Escolha seus interesses', 'Uma janela do TikTok está cobrindo a página: “Escolha seus interesses”. '
                                                 'Use F6 para fechá-la na página e tente de novo.'),
])
@pytest.mark.parametrize('feed', [True, False])
def test_tiktok_next_names_the_dialog_that_locks_the_feed(page, feed, attributes, text, expected):
    load_photo_feed(page, ['video', 'video'] if feed else [], 0)
    page.evaluate("""html => {
      document.querySelector('#feed').scrollBy = () => {};
      document.body.insertAdjacentHTML('beforeend', html);
    }""", f'<div {attributes} style="position:fixed;inset:0;background:white">{text}</div>')
    result = page.evaluate("command('next')")
    assert (result['ok'], result['error']) == (False, expected)


def test_tiktok_tells_which_dialog_covers_the_page(page):
    load_photo_feed(page, ['video'], 0)
    assert page.evaluate('window.__accessibleDialog()') is None
    page.evaluate("""() => document.body.insertAdjacentHTML('beforeend',
      '<div role="dialog" style="position:fixed;inset:0">Verifique que é você<p>Arraste a peça</p></div>')""")
    assert page.evaluate('window.__accessibleDialog()') == {'login': False, 'title': 'Verifique que é você'}
    page.evaluate("document.querySelector('[role=dialog]').dataset.e2e = 'login-modal'")
    assert page.evaluate('window.__accessibleDialog().login') is True


def test_tiktok_next_waits_for_a_late_video_instead_of_advancing_twice(page):
    load_photo_feed(page, ['video', 'video', 'video'], 0)
    page.evaluate("""() => {
      const late = document.querySelector('#v1');
      const item = document.querySelector('#item1');
      late.remove();
      document.addEventListener('keydown', () => {
        document.querySelector('#feed').scrollTop = 590;
        setTimeout(() => item.append(late), 2200);
      }, {once: true});
    }""")
    result = page.evaluate("command('next')")
    assert result['ok'] is True, result
    assert result['link'].endswith('/@autor1/video/101')
    assert centered_item(page) == 'item1'


@pytest.mark.parametrize("action, key", [("next", "ArrowDown"), ("previous", "ArrowUp")])
def test_embedded_navigation_uses_native_key_press_before_any_button(page, action, key):
    # No navigation button at all: only a real key press (which the mocked
    # transport turns into a genuine keydown/keyup) can advance this feed,
    # mirroring how TikTok's own player reacts to arrow keys regardless of
    # whatever nav-button markup it currently ships.
    page.set_content('''<video id="active"></video>''')
    install_embedded_tiktok(page)
    page.evaluate("""key => {
      document.addEventListener('keydown', event => {
        if (event.key === key) document.querySelector('video').setAttribute('src', 'next.mp4');
      });
    }""", key)
    result = page.evaluate("action => command(action)", action)
    assert result['ok'] is True
    assert page.evaluate("window.dispatchedKeys") == [key]


def test_embedded_navigation_does_not_report_replay_as_next_video(page):
    page.set_content('''<video id="active"></video>
      <button data-e2e="feed-navigation-next"
        onclick="document.querySelector('video').currentTime = 0">Next</button>''')
    install_embedded_tiktok(page)
    result = page.evaluate("command('next')")
    assert result['ok'] is False
    assert 'não mudou de vídeo' in result['error']


def test_embedded_controls_follow_new_playing_video_after_pause(page):
    page.set_content('''
      <video id="active" style="display:none"></video>
      <video id="next" style="display:none"></video>
    ''')
    install_embedded_tiktok(page)
    assert page.evaluate("command('toggle')") == {"ok": True, "paused": True}
    page.eval_on_selector("#next", "v => v.play()")
    assert page.evaluate("command('toggle')") == {"ok": True, "paused": True}
    assert page.eval_on_selector("#next", "v => v.paused") is True
    assert page.eval_on_selector("#active", "v => v.paused") is True


def test_extension_audio_guard_blocks_volume_spike_before_playback(page):
    page.set_content("<main><video id='first'></video></main>")
    page.evaluate(
        """() => {
            window.nativeVolumeSet = Object.getOwnPropertyDescriptor(
                HTMLMediaElement.prototype, 'volume'
            ).set;
        }"""
    )
    guard = (
        Path(__file__).resolve().parents[1] / "ui" / "web_scripts" / "audio_guard.js"
    ).read_text(encoding="utf-8")
    page.add_script_tag(content=guard)
    page.evaluate(
        """() => document.dispatchEvent(new CustomEvent(
            'accessible-reels-volume-preference',
            {detail: JSON.stringify({volume: 0.3, muted: false})}
        ))"""
    )
    # Simula uma redefinição interna do TikTok que contorna o setter protegido.
    page.evaluate(
        """() => {
            const video = document.querySelector('#first');
            window.nativeVolumeSet.call(video, 1);
            video.play().catch(() => {});
        }"""
    )
    assert page.eval_on_selector("#first", "video => video.volume") == 0.3

    page.eval_on_selector(
        "main",
        "main => main.appendChild(Object.assign(document.createElement('video'), {id: 'new'}))",
    )
    page.wait_for_function(
        "() => Math.abs(document.querySelector('#new').volume - 0.3) < 0.001"
    )


def test_audio_guard_hides_minimize_visibility_event_only_from_active_platform(page):
    page.set_content("<video></video>")
    page.evaluate("globalThis.__accessibleNetworkActive = true")
    guard = (Path(__file__).resolve().parents[1] / "ui" / "web_scripts" / "audio_guard.js").read_text(encoding="utf-8")
    page.add_script_tag(content=guard)
    page.evaluate("document.addEventListener('visibilitychange', () => globalThis.visibilityCount = (globalThis.visibilityCount || 0) + 1)")
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    assert page.evaluate("globalThis.visibilityCount || 0") == 0
    assert page.evaluate("document.hidden") is False
    assert page.evaluate("document.visibilityState") == "visible"
    page.evaluate("globalThis.__accessibleNetworkActive = false")
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    assert page.evaluate("globalThis.visibilityCount") == 1


NOT_INTERESTED_PAGE = """
<style>
  article, video { width:500px; height:350px; }
  [role="button"], button { display:block; width:120px; height:30px; }
  #menu { position:fixed; left:600px; top:50px; width:180px; background:white; }
</style>
<article>
  <video id="active"></video>
  %s
</article>
<script>
  window.pressed = null;
  function openMenu(items) {
    const menu = document.createElement('div');
    menu.id = 'menu';
    menu.setAttribute('role', 'menu');
    for (const text of items) {
      const item = document.createElement('div');
      item.setAttribute('role', 'menuitem');
      item.style.cssText = 'height:30px';
      item.textContent = text;
      item.onclick = () => { window.pressed = text; menu.remove(); };
      menu.append(item);
    }
    document.body.append(menu);
  }
</script>
"""


def test_tiktok_not_interested_uses_the_more_button(page):
    page.set_content(NOT_INTERESTED_PAGE % """
      <div role="button" data-e2e="more-menu-icon" aria-label="Mais opções"
        onclick="openMenu(['Copiar link', 'Não tenho interesse', 'Denunciar'])">Mais</div>""")
    install_embedded_tiktok(page)
    assert page.evaluate("command('not_interested')") == {"ok": True, "advance": True}
    assert page.evaluate("window.pressed") == "Não tenho interesse"


def test_tiktok_not_interested_falls_back_to_the_context_menu(page):
    page.set_content(NOT_INTERESTED_PAGE % "")
    page.evaluate("""document.querySelector('video').addEventListener('contextmenu',
      () => openMenu(['Not interested', 'Report']))""")
    install_embedded_tiktok(page)
    assert page.evaluate("command('not_interested')") == {"ok": True, "advance": True}
    assert page.evaluate("window.pressed") == "Not interested"


def test_tiktok_not_interested_reports_a_menu_without_the_option(page):
    page.set_content(NOT_INTERESTED_PAGE % """
      <div role="button" data-e2e="more-menu-icon" aria-label="Mais opções"
        onclick="openMenu(['Copiar link', 'Denunciar'])">Mais</div>""")
    install_embedded_tiktok(page)
    result = page.evaluate("command('not_interested')")
    assert result["ok"] is False and "Não tenho interesse" in result["error"]
    assert page.evaluate("window.pressed") is None


def test_tiktok_not_interested_reveals_the_hover_only_more_button(page):
    page.set_content(NOT_INTERESTED_PAGE % """
      <div role="button" id="more" data-e2e="more-menu-icon" style="display:none"
        onclick="openMenu(['Velocidade', 'Não tenho interesse'])">Mais</div>""")
    page.evaluate("""document.querySelector('article').addEventListener('mouseover',
      () => { document.querySelector('#more').style.display = 'block'; })""")
    install_embedded_tiktok(page)
    assert page.evaluate("command('not_interested')") == {"ok": True, "advance": True}
    assert page.evaluate("window.pressed") == "Não tenho interesse"


def test_tiktok_not_interested_clicks_a_more_button_that_never_becomes_visible(page):
    page.set_content(NOT_INTERESTED_PAGE % """
      <div role="button" data-e2e="more-menu-icon" style="display:none"
        onclick="openMenu(['Velocidade', 'Não tenho interesse'])">Mais</div>""")
    install_embedded_tiktok(page)
    assert page.evaluate("command('not_interested')") == {"ok": True, "advance": True}
    assert page.evaluate("window.pressed") == "Não tenho interesse"


def test_tiktok_not_interested_finds_plain_text_items_in_the_menu(page):
    page.set_content(NOT_INTERESTED_PAGE % """
      <div role="button" data-e2e="more-menu-icon" aria-label="Mais opções"
        onclick="const m=document.createElement('div');m.setAttribute('role','menu');m.id='menu';
          m.innerHTML='<div><span>Velocidade</span></div><div id=ni><span>Não tenho interesse</span></div>';
          m.querySelector('#ni').onclick=()=>{window.pressed='ni';m.remove()};document.body.append(m)">Mais</div>""")
    install_embedded_tiktok(page)
    assert page.evaluate("command('not_interested')") == {"ok": True, "advance": True}
    assert page.evaluate("window.pressed") == "ni"


def test_tiktok_failure_report_lists_menus_and_account_controls(page):
    page.set_content(NOT_INTERESTED_PAGE % """
      <div data-e2e="top-login-button" style="width:50px;height:20px">Entrar</div>
      <div role="button" data-e2e="more-menu-icon" aria-label="Mais opções"
        onclick="openMenu(['Velocidade', 'Copiar link'])">Mais</div>""")
    install_embedded_tiktok(page)
    result = page.evaluate("command('not_interested')")
    assert result["ok"] is False
    details = result["details"]
    assert any("Copiar link" in popup for popup in details["popups"])
    assert "visible|top-login-button" in details["account"]


def test_tiktok_not_interested_does_not_skip_when_the_feed_already_moved_on(page):
    page.set_content(NOT_INTERESTED_PAGE % """
      <div role="button" data-e2e="more-menu-icon" aria-label="Mais opções"
        onclick="openMenu(['Não tenho interesse'])">Mais</div>""")
    page.evaluate('''() => {
      new MutationObserver(records => {
        for (const record of records) for (const node of record.addedNodes) {
          if (node.id === 'menu') {
            node.firstChild.addEventListener('click', () => {
              const next = document.createElement('video');
              next.id = 'next';
              document.querySelector('#active').replaceWith(next);
            });
          }
        }
      }).observe(document.body, {childList: true});
    }''')
    install_embedded_tiktok(page)
    assert page.evaluate("command('not_interested')") == {"ok": True}


def test_transport_sends_trusted_text_only_during_an_app_command(page):
    page.set_content('<main></main>')
    page.evaluate("() => { window.posted = []; window.reelsHost = {postMessage: m => window.posted.push(JSON.parse(m))}; }")
    page.add_script_tag(content=(Path(__file__).resolve().parents[1] / "ui/web_scripts/transport.js").read_text(encoding="utf-8"))
    result = page.evaluate('''async () => {
      const runtime = __accessibleTransport.runtime;
      const outside = await runtime.sendMessage({type: 'accessible-reels-trusted-text', text: 'fora'});
      runtime.onMessage.addListener((message, _sender, respond) => {
        runtime.sendMessage({type: 'accessible-reels-trusted-text', text: message.argument.text}).then(respond);
        setTimeout(() => __accessibleClickDone(1, {ok: true}), 10);
      });
      const inside = await __accessibleRun('post_comment', {text: 'Olá'}, 'token-1', 'tiktok');
      return {outside, inside, posted: window.posted};
    }''')
    assert result['outside']['ok'] is False
    assert result['inside'] == {'ok': True}
    assert result['posted'] == [{'type': 'text', 'token': 'token-1', 'id': 1, 'text': 'Olá'}]


@pytest.mark.parametrize('platform, url, key', [
    ('tiktok', 'https://www.tiktok.com/foryou', 'accessibleReels'),
    ('instagram', 'https://www.instagram.com/reels/', 'accessibleReelsInstagram'),
    ('youtube', 'https://www.youtube.com/shorts/AbCdEfGhI_j', 'accessibleReelsYouTube'),
])
@pytest.mark.parametrize('saved, volume, muted', [
    (None, 0.5, False),
    ({'Volume': 0.25, 'Muted': False}, 0.25, False),
    ({'Volume': 0.8, 'Muted': True}, 0.8, True),
])
def test_every_network_starts_at_half_volume_unless_a_volume_is_saved(page, platform, url, key, saved, volume, muted):
    # Instagram mutes its players and keeps them at full volume.
    page.route('**/*', lambda route: route.fulfill(
        status=200, content_type='text/html; charset=utf-8',
        body='<video id="active" muted style="width:600px;height:400px"></video>'))
    page.goto(url)
    if saved:
        page.evaluate("values => localStorage.setItem('accessible-reels-audio', JSON.stringify(values))",
                      {key + name: value for name, value in saved.items()})
    scripts = Path(__file__).resolve().parents[1] / 'ui/web_scripts'
    for name in ('transport.js', 'audio_guard.js', platform + '.js'):
        page.add_script_tag(content=(scripts / name).read_text(encoding='utf-8'))
    page.wait_for_function(
        "([volume, muted]) => { const v = document.querySelector('video');"
        " return Math.abs(v.volume - volume) < 0.01 && v.muted === muted; }",
        arg=[volume, muted], timeout=3000)
    # The default is not written down as if the person had chosen it.
    stored = page.evaluate("JSON.parse(localStorage.getItem('accessible-reels-audio') || '{}')")
    assert stored == ({key + name: value for name, value in saved.items()} if saved else {})


def test_transport_trusted_click_message_is_unchanged(page):
    page.set_content('<main></main>')
    page.evaluate("() => { window.posted = []; window.reelsHost = {postMessage: m => window.posted.push(JSON.parse(m))}; }")
    page.add_script_tag(content=(Path(__file__).resolve().parents[1] / "ui/web_scripts/transport.js").read_text(encoding="utf-8"))
    result = page.evaluate('''async () => {
      const runtime = __accessibleTransport.runtime;
      runtime.onMessage.addListener((_message, _sender, respond) => {
        runtime.sendMessage({type: 'accessible-reels-trusted-click', x: 10, y: 20, follow_diagnostic: {target: 'x'}}).then(respond);
        setTimeout(() => __accessibleClickDone(1, {ok: true}), 10);
      });
      const done = await __accessibleRun('toggle_like', null, 'token-2', 'tiktok');
      const unknown = await runtime.sendMessage({type: 'outro-tipo'});
      return {done, unknown, posted: window.posted};
    }''')
    assert result['done'] == {'ok': True}
    assert result['unknown']['ok'] is False
    assert result['posted'] == [{'type': 'click', 'token': 'token-2', 'id': 1, 'x': 10, 'y': 20,
                                 'follow_diagnostic': {'target': 'x'}}]


TIKTOK_REPLY_PAGE = TIKTOK_COMMENT_PAGE.replace(
    '<div data-e2e="comment-level-1">ana: Primeiro comentário</div>',
    '''<div data-e2e="comment-level-1" id="ana">ana: Primeiro comentário
      <button onclick="
        const box = document.createElement('div');
        box.className = 'reply';
        box.innerHTML = '<div contenteditable=true role=textbox style=white-space:pre-wrap></div>' +
          '<button data-e2e=comment-post aria-disabled=true>Publicar</button>';
        const editor = box.firstChild, post = box.lastChild;
        editor.textContent = window.replyMention || '';
        editor.oninput = () => post.setAttribute('aria-disabled', String(!editor.textContent.trim()));
        post.onclick = () => {
          const row = document.createElement('div');
          row.dataset.e2e = 'comment-level-2';
          row.textContent = 'eu: ' + editor.textContent;
          document.getElementById('ana').append(row);
          box.remove();
          window.replies = (window.replies || 0) + 1;
        };
        this.after(box);
        editor.focus();">Responder</button></div>''')


def tiktok_reply_target(page):
    comments = page.evaluate("command('comments')")['comments']
    return next(item for item in comments if 'Primeiro comentário' in item['text'])


def test_tiktok_reply_is_typed_in_the_reply_editor_and_confirmed(page):
    page.set_content(TIKTOK_REPLY_PAGE)
    install_embedded_tiktok(page)
    install_trusted_typing(page)
    target = tiktok_reply_target(page)
    result = page.evaluate("t => command('post_comment', {text: 'Concordo', replyTo: t.id, replyText: t.text})", target)
    assert result == {'ok': True}
    assert page.evaluate('window.typed') == ['Concordo']
    assert page.evaluate('window.replies') == 1
    assert page.locator('[data-e2e=comment-level-2]').inner_text() == 'eu: Concordo'
    # The main field was not used.
    assert page.evaluate('window.published') is None


def test_tiktok_reply_keeps_the_mention_tiktok_fills_in(page):
    page.set_content(TIKTOK_REPLY_PAGE)
    install_embedded_tiktok(page)
    install_trusted_typing(page)
    page.evaluate("window.replyMention = '@ana '")
    target = tiktok_reply_target(page)
    result = page.evaluate("t => command('post_comment', {text: 'Concordo', replyTo: t.id, replyText: t.text})", target)
    assert result == {'ok': True}
    assert page.locator('[data-e2e=comment-level-2]').inner_text() == 'eu: @ana Concordo'


def test_tiktok_reply_keeps_a_draft_in_the_reply_editor(page):
    page.set_content(TIKTOK_REPLY_PAGE)
    install_embedded_tiktok(page)
    install_trusted_typing(page)
    page.evaluate("window.replyMention = 'Rascunho meu'")
    target = tiktok_reply_target(page)
    result = page.evaluate("t => command('post_comment', {text: 'Concordo', replyTo: t.id, replyText: t.text})", target)
    assert result['ok'] is False
    assert 'rascunho' in result['error']
    assert page.evaluate('window.typed') == []


def test_tiktok_reply_reports_a_comment_that_disappeared(page):
    page.set_content(TIKTOK_REPLY_PAGE)
    install_embedded_tiktok(page)
    install_trusted_typing(page)
    result = page.evaluate("command('post_comment', {text: 'Concordo', replyTo: 'nao-existe', replyText: 'zé: sumiu'})")
    assert result['ok'] is False
    assert 'não está mais disponível' in result['error']
    assert page.evaluate('window.typed') == []


def test_tiktok_reply_is_not_sent_when_the_mention_would_merge_with_the_text(page):
    # An editor that collapses the mention's trailing space would publish "@anaConcordo".
    page.set_content(TIKTOK_REPLY_PAGE.replace(" style=white-space:pre-wrap", ""))
    install_embedded_tiktok(page)
    install_trusted_typing(page)
    page.evaluate("window.replyMention = '@ana '")
    target = tiktok_reply_target(page)
    result = page.evaluate("t => command('post_comment', {text: 'Concordo', replyTo: t.id, replyText: t.text})", target)
    assert result['ok'] is False
    assert 'não aceitou o texto' in result['error']
    assert page.evaluate('window.replies') is None


def test_tiktok_new_comment_ignores_a_reply_box_left_open(page):
    page.set_content(TIKTOK_REPLY_PAGE)
    install_embedded_tiktok(page)
    install_trusted_typing(page)
    page.evaluate("window.replyMention = '@ana '")
    page.evaluate("document.getElementById('panel').style.display = 'block'; document.querySelector('#ana button').click()")
    result = page.evaluate("command('post_comment', {text: 'Comentário normal'})")
    assert result == {'ok': True}
    assert page.locator('#list').inner_text() == 'eu: Comentário normal'
    assert page.evaluate('window.replies') is None


SEND_BUTTONS = {
    'texto': '<button class="send">Publicar</button>',
    'icone_data_e2e': ('<div role="button" class="send" data-e2e="comment-post">'
                       '<svg viewBox="0 0 10 10" width="20" height="20"><path d="M0 0L10 5L0 10z" fill="currentColor"/></svg></div>'),
    'icone_so_cor': ('<div role="button" class="send">'
                     '<svg viewBox="0 0 10 10" width="20" height="20"><path d="M0 0L10 5L0 10z" fill="currentColor"/></svg></div>'),
}


def draft_field(kind, send):
    """A comment field shaped like TikTok's Draft.js editor: the text box sits 7 levels below the send button's area."""
    return (f'<div class="DivCommentInputWrapper" data-kind="{kind}"><div class="DivInputAreaContainer">'
            '<div class="DivInputEditorContainer"><div class="DraftEditor-root"><div class="DraftEditor-editorContainer">'
            '<div class="public-DraftStyleDefault-block"><div>'
            '<div contenteditable="true" role="textbox" style="white-space:pre-wrap"></div>'
            '</div></div></div></div></div>'
            '<div role="button" data-e2e="comment-emoji" aria-label="Emoji">😀</div></div>'
            f'{send}</div>')


def tiktok_draft_page(send):
    return f'''
      <style>
        video {{ display:block; width:400px; height:200px; }}
        [role=button], button {{ display:block; min-width:40px; min-height:28px; }}
        #panel {{ display:none; }}
        [contenteditable] {{ display:block; width:300px; min-height:30px; }}
        [data-e2e=comment-level-1] {{ display:block; min-height:20px; }}
      </style>
      <article><video id="active"></video>
        <div role="button" data-e2e="comment-icon" aria-label="Comentários"
          onclick="document.getElementById('panel').style.display='block'">Comentários</div></article>
      <section id="panel">
        <div data-e2e="comment-level-1" id="ana">ana: Primeiro comentário
          <button id="reply-trigger" onclick="this.insertAdjacentHTML('afterend', window.replyField); wire(this.nextElementSibling);">Responder</button></div>
        <div id="list"></div>
        {draft_field('main', send)}
        <button aria-label="Fechar" onclick="document.getElementById('panel').style.display='none'">X</button>
      </section>
      <script>
        window.replyField = {draft_field('reply', send)!r};
        function wire(wrapper) {{
          const editor = wrapper.querySelector('[contenteditable]'), send = wrapper.querySelector('.send');
          if (!send) return;
          const update = () => {{
            const on = Boolean(editor.textContent.trim());
            send.setAttribute('aria-disabled', String(!on));
            send.style.color = on ? 'rgb(254, 44, 85)' : 'rgb(160, 160, 160)';
          }};
          editor.addEventListener('input', update);
          update();
          send.addEventListener('click', () => {{
            if (send.getAttribute('aria-disabled') === 'true') return;
            const reply = wrapper.dataset.kind === 'reply';
            const row = document.createElement('div');
            row.dataset.e2e = reply ? 'comment-level-2' : 'comment-level-1';
            row.textContent = 'eu: ' + editor.textContent;
            (reply ? document.getElementById('ana') : document.getElementById('list')).append(row);
            editor.textContent = '';
            update();
            if (reply) wrapper.remove();
            window.sent = (window.sent || []).concat(wrapper.dataset.kind);
          }});
        }}
        document.querySelectorAll('.DivCommentInputWrapper').forEach(wire);
      </script>'''


@pytest.mark.parametrize('send', sorted(SEND_BUTTONS))
def test_tiktok_reply_finds_the_send_button_of_a_deep_draft_editor(page, send):
    page.set_content(tiktok_draft_page(SEND_BUTTONS[send]))
    install_embedded_tiktok(page)
    install_trusted_typing(page)
    target = tiktok_reply_target(page)
    result = page.evaluate("t => command('post_comment', {text: 'Concordo', replyTo: t.id, replyText: t.text})", target)
    assert result == {'ok': True}
    assert page.evaluate('window.sent') == ['reply']
    assert page.locator('[data-e2e=comment-level-2]').inner_text() == 'eu: Concordo'


@pytest.mark.parametrize('send', sorted(SEND_BUTTONS))
def test_tiktok_new_comment_finds_the_send_button_of_a_deep_draft_editor(page, send):
    page.set_content(tiktok_draft_page(SEND_BUTTONS[send]))
    install_embedded_tiktok(page)
    install_trusted_typing(page)
    result = page.evaluate("command('post_comment', {text: 'Comentário novo'})")
    assert result == {'ok': True}
    assert page.evaluate('window.sent') == ['main']
    assert page.locator('#list').inner_text() == 'eu: Comentário novo'


@pytest.mark.parametrize('send', sorted(SEND_BUTTONS))
def test_tiktok_new_comment_uses_its_own_button_while_a_reply_box_is_open(page, send):
    page.set_content(tiktok_draft_page(SEND_BUTTONS[send]))
    install_embedded_tiktok(page)
    install_trusted_typing(page)
    page.evaluate("document.getElementById('panel').style.display = 'block'; document.getElementById('reply-trigger').click()")
    result = page.evaluate("command('post_comment', {text: 'Comentário novo'})")
    assert result == {'ok': True}
    assert page.evaluate('window.sent') == ['main']


def test_tiktok_reply_never_uses_the_emoji_button_or_another_fields_button(page):
    # The reply box has only an emoji button; the main field's button must not send the reply.
    page.set_content(tiktok_draft_page(SEND_BUTTONS['icone_so_cor']))
    install_embedded_tiktok(page)
    install_trusted_typing(page)
    page.evaluate("f => { window.replyField = f; }", draft_field('reply', ''))
    target = tiktok_reply_target(page)
    result = page.evaluate("t => command('post_comment', {text: 'Concordo', replyTo: t.id, replyText: t.text})", target)
    assert result['ok'] is False
    assert 'Não foi possível localizar Publicar comentário' in result['error']
    assert page.evaluate('window.sent') is None
    # The log gets the controls around the field, to fix the selector with the real page.
    area = result['details']['post_area']
    assert any('comment-emoji' in line for line in area)
    assert all('Concordo' not in line for line in area)


def test_tiktok_reply_is_cancelled_when_the_reply_box_does_not_open(page):
    page.set_content(tiktok_draft_page(SEND_BUTTONS['texto']))
    install_embedded_tiktok(page)
    install_trusted_typing(page)
    page.evaluate("document.getElementById('reply-trigger').onclick = null")
    target = tiktok_reply_target(page)
    result = page.evaluate("t => command('post_comment', {text: 'Concordo', replyTo: t.id, replyText: t.text})", target)
    assert result['ok'] is False
    assert 'caixa de resposta do TikTok não abriu' in result['error']
    assert page.evaluate('window.typed') == []
    assert page.evaluate('window.sent') is None


def tiktok_comment_item(author, text, reply_thread=''):
    """A comment shaped like TikTok's: the text paragraph is comment-level-1 inside the item with Responder."""
    return f'''
      <div class="css-1i7ohvi-DivCommentItemContainer eo72wou0" data-author="{author}">
        <div class="css-x-DivCommentContentContainer"><div class="css-x-DivContentContainer">
          <a href="/@{author}"><span data-e2e="comment-username-1">{author}</span></a>
          <p data-e2e="comment-level-1"><span>{text}</span></p>
          <p class="css-x-PCommentSubContent"><span data-e2e="comment-time-1">2d</span>
            <span data-e2e="comment-reply-1" role="button" onclick="openReply(this)">Responder</span></p>
        </div></div>
        <div class="css-x-DivReplyContainer">{reply_thread}</div>
      </div>'''


TIKTOK_REAL_COMMENTS_PAGE = '''
  <style>
    video { display:block; width:400px; height:200px; }
    [role=button], button { display:inline-block; min-width:40px; min-height:24px; }
    #panel { display:none; }
    [contenteditable] { display:block; width:300px; min-height:30px; }
  </style>
  <article><video id="active"></video>
    <div role="button" data-e2e="comment-icon" aria-label="Comentários"
      onclick="document.getElementById('panel').style.display='block'">Comentários</div></article>
  <section id="panel">
    <div id="comments">''' + tiktok_comment_item('ana', 'Primeiro comentário', '''
      <div class="css-y-DivCommentItemContainer"><span data-e2e="comment-username-2">carla</span>
        <p data-e2e="comment-level-2"><span>Resposta antiga</span></p></div>''') + tiktok_comment_item('bia', 'Segundo comentário') + '''
    </div>
    <button aria-label="Fechar" onclick="document.getElementById('panel').style.display='none'">X</button>
  </section>
  <script>
    function openReply(control) {
      const item = control.closest('[class*=DivCommentItemContainer]');
      const box = document.createElement('div');
      box.innerHTML = '<div contenteditable="true" role="textbox" style="white-space:pre-wrap"></div><button>Publicar</button>';
      const editor = box.firstChild, send = box.lastChild;
      send.onclick = () => {
        const row = document.createElement('div');
        row.innerHTML = '<p data-e2e="comment-level-2"></p>';
        row.firstChild.textContent = editor.textContent;
        item.querySelector('[class*=DivReplyContainer]').append(row);
        box.remove();
        window.sentTo = (window.sentTo || []).concat(item.dataset.author);
      };
      item.querySelector('[class*=DivContentContainer]').append(box);
      editor.focus();
    }
  </script>'''


def test_tiktok_refresh_waits_for_the_author_layer_mounted_after_the_video(page):
    # The feed of December 2026: the video sits in the item, while the author
    # and the description arrive later, in a layer outside it.
    page.set_content('''
      <main><div data-e2e="anchoring-player-column">
        <article data-e2e="recommend-list-item-container"><section data-e2e="feed-video">
          <video id="active" style="width:300px;height:400px"></video></section></article>
        <div data-e2e="anchoring-chrome-host" id="chrome"></div>
      </div></main>
      <script>
        setTimeout(() => {
          document.getElementById('chrome').innerHTML = `
            <div data-e2e="anchoring-description-layer">
              <div data-e2e="cinema-creator-identity">
                <a data-e2e="video-author-avatar" href="/@ana.silva"><img alt="ana.silva"></a>
                <a href="/@ana.silva"><p>Ana Silva</p></a>
              </div>
              <div data-e2e="multiline-text-content"><div data-e2e="video-desc">Receita de bolo</div></div>
            </div>`;
        }, 700);
      </script>''')
    install_embedded_tiktok(page)
    info = page.evaluate("command('refresh_info')")
    assert (info['author'], info['description']) == ('@ana.silva', 'Receita de bolo')
    assert info['profile_url'] == 'https://www.tiktok.com/@ana.silva'


def test_tiktok_lists_each_comment_once_with_its_author(page):
    page.set_content(TIKTOK_REAL_COMMENTS_PAGE)
    install_embedded_tiktok(page)
    comments = page.evaluate("command('comments')")['comments']
    assert [item['text'] for item in comments] == ['ana: Primeiro comentário', 'bia: Segundo comentário']
    assert len({item['id'] for item in comments}) == 2


def test_tiktok_comments_carry_the_time_and_likes_the_page_shows(page):
    page.set_content(TIKTOK_REAL_COMMENTS_PAGE)
    # Only the first comment shows a like count; the second keeps just its time.
    page.evaluate('''() => {
      const first = document.querySelector('[data-author="ana"] [class*=PCommentSubContent]');
      first.insertAdjacentHTML('beforeend', '<span data-e2e="comment-like-count">1,2 mil</span>');
      document.querySelector('[data-author="bia"] [data-e2e=comment-time-1]').textContent = '3-15';
    }''')
    install_embedded_tiktok(page)
    comments = page.evaluate("command('comments')")['comments']
    assert (comments[0]['time'], comments[0]['likes']) == ('2d', '1,2 mil')
    assert comments[1]['time'] == '3-15'
    assert 'likes' not in comments[1]


def tiktok_december_comment(author, text, time, likes, level=1):
    """A comment as TikTok draws it in December 2026: no data-e2e on the date or the likes."""
    return f'''
      <div class="css-a-7937d88b--DivCommentItemWrapper evufktr0">
        <div class="css-b-7937d88b--DivCommentContentWrapper">
          <div class="css-c-7937d88b--DivCommentHeaderWrapper">
            <div data-e2e="comment-username-{level}"><a href="/@{author}"><p class="TUXText">{author}</p></a></div>
          </div>
          <span data-e2e="comment-level-{level}"><span class="TUXText">{text}</span></span>
          <div class="css-d-7937d88b--DivCommentSubContentSplitWrapper">
            <div class="css-e-7937d88b--DivCommentSubContentWrapper">
              <span class="TUXText">{time}</span>
              <div><p data-e2e="comment-reply-{level}" role="button" aria-label="Responder">Responder</p></div>
            </div>
            <div class="css-f-7937d88b--DivLikeContainer" role="button" aria-label="Curtir vídeo {likes} curtidas"
              aria-pressed="false"><svg width="10" height="10"></svg><span class="TUXText">{likes}</span></div>
          </div>
        </div>
      </div>'''


TIKTOK_DECEMBER_COMMENTS_PAGE = '''
  <style>
    video { display:block; width:400px; height:200px; }
    [role=button], button { display:inline-block; min-width:40px; min-height:24px; }
    #panel { display:none; }
  </style>
  <article><video id="active"></video>
    <div role="button" data-e2e="comment-icon" aria-label="Comentários"
      onclick="document.getElementById('panel').style.display='block'">Comentários</div></article>
  <section id="panel">
    <div class="css-g-7937d88b--DivCommentListContainer">
      <div class="css-h-7937d88b--DivCommentObjectWrapper">''' + tiktok_december_comment(
          'ana', 'Primeiro comentário', '12-9', '97.6K') + '''
        <div class="css-i-7937d88b--DivReplyContainer" id="thread">
          <button class="TUXButton" onclick="openThread(this)"><div class="TUXButton-content">
            <div class="TUXButton-label">Visualizar 2 respostas</div></div></button>
        </div>
      </div>
      <div class="css-h-7937d88b--DivCommentObjectWrapper">''' + tiktok_december_comment(
          'bia', 'Segundo comentário', '1 sem. atrás', '1389') + '''
        <div class="css-i-7937d88b--DivReplyContainer"></div>
      </div>
    </div>
    <button aria-label="Fechar" onclick="document.getElementById('panel').style.display='none'">X</button>
  </section>
  <script>
    function openThread(button) {
      const replies = document.createElement('div');
      replies.innerHTML = `''' + tiktok_december_comment('carla', 'Primeira resposta', '12-9', '73', level=2) + \
    tiktok_december_comment('davi', 'Segunda resposta', '12-10', '13', level=2) + '''`;
      button.replaceWith(...replies.children);
    }
  </script>'''


def test_tiktok_december_comments_carry_the_time_and_likes_the_page_shows(page):
    page.set_content(TIKTOK_DECEMBER_COMMENTS_PAGE)
    install_embedded_tiktok(page)
    comments = page.evaluate("command('comments')")['comments']
    by_text = {item['text']: item for item in comments}
    assert (by_text['ana: Primeiro comentário']['time'], by_text['ana: Primeiro comentário']['likes']) == ('12-9', '97.6K')
    assert (by_text['bia: Segundo comentário']['time'], by_text['bia: Segundo comentário']['likes']) == ('1 sem. atrás', '1389')


def test_tiktok_december_replies_open_and_stay_under_their_comment(page):
    # The replies sit beside the comment, in its reply container, and are opened
    # by "Visualizar N respostas" after the comments were first read.
    page.set_content(TIKTOK_DECEMBER_COMMENTS_PAGE)
    install_embedded_tiktok(page)
    comments = page.evaluate("command('comments')")['comments']
    assert [item['text'] for item in comments] == [
        'ana: Primeiro comentário',
        '[Resposta] carla: Primeira resposta',
        '[Resposta] davi: Segunda resposta',
        'bia: Segundo comentário',
    ]
    assert (comments[1]['time'], comments[1]['likes']) == ('12-9', '73')


@pytest.mark.parametrize('index, author', [(0, 'ana'), (1, 'bia')])
def test_tiktok_reply_uses_the_responder_of_the_chosen_comment(page, index, author):
    page.set_content(TIKTOK_REAL_COMMENTS_PAGE)
    install_embedded_tiktok(page)
    install_trusted_typing(page)
    target = page.evaluate("command('comments')")['comments'][index]
    result = page.evaluate("t => command('post_comment', {text: 'Concordo', replyTo: t.id, replyText: t.text})", target)
    assert result == {'ok': True}
    assert page.evaluate('window.sentTo') == [author]


def test_tiktok_reply_scrolls_to_a_comment_that_is_not_loaded_yet(page):
    # Reopened comments show only the first ones; the others come with the scroll.
    page.set_content(TIKTOK_REAL_COMMENTS_PAGE)
    install_embedded_tiktok(page)
    install_trusted_typing(page)
    page.evaluate("""([more, last]) => {
      const list = document.getElementById('comments');
      list.style.cssText = 'height:120px; overflow-y:auto';
      const pages = [more, last];
      let loading = false;
      list.addEventListener('scroll', () => {
        if (loading || !pages.length || list.scrollTop + list.clientHeight < list.scrollHeight - 5) return;
        loading = true;
        setTimeout(() => { list.insertAdjacentHTML('beforeend', pages.shift()); loading = false; }, 100);
      });
    }""", [''.join(tiktok_comment_item(f'p{i}', f'Comentário {i}') for i in range(5)),
           tiktok_comment_item('zoe', 'Lá embaixo')])
    result = page.evaluate("command('post_comment', {text: 'Concordo', replyTo: 'antigo', replyText: 'zoe: Lá embaixo'})")
    assert result == {'ok': True}
    assert page.evaluate('window.sentTo') == ['zoe']


def test_tiktok_reply_never_goes_to_another_comment_with_the_same_id(page):
    # Ids start over with the page, so an old one may now belong to someone else.
    page.set_content(TIKTOK_REAL_COMMENTS_PAGE)
    install_embedded_tiktok(page)
    install_trusted_typing(page)
    other = page.evaluate("command('comments')")['comments'][0]
    result = page.evaluate("id => command('post_comment', {text: 'Concordo', replyTo: id, replyText: 'zé: sumiu'})", other['id'])
    assert result['ok'] is False
    assert 'não está mais disponível' in result['error']
    assert page.evaluate('window.typed') == []


def test_tiktok_reply_finds_a_comment_inside_a_collapsed_thread(page):
    page.set_content(TIKTOK_REAL_COMMENTS_PAGE)
    install_embedded_tiktok(page)
    install_trusted_typing(page)
    page.evaluate("""html => {
      window.pressed = [];
      const add = (parent, name, text, aria, onclick) => {
        const button = document.createElement('button');
        if (aria) button.setAttribute('aria-label', aria);
        button.textContent = text;
        button.onclick = () => { window.pressed.push(name); onclick?.(); };
        parent.append(button);
      };
      // A control of the page that only mentions replies is not part of the comments.
      add(document.body, 'unrelated', 'x', 'Ver reply no perfil');
      add(document.querySelector('#comments > div'), 'expand', 'Ver mais 2 respostas', '', () =>
        document.querySelector('#comments').insertAdjacentHTML('beforeend', html));
      const send = window.__accessibleTransport.runtime.sendMessage;
      window.clicks = 0;
      // The application accepts at most seven clicks in this command.
      window.__accessibleTransport.runtime.sendMessage = message =>
        message.type === 'accessible-reels-trusted-click' && ++window.clicks > 7
          ? Promise.resolve({ok: false, error: 'limite'}) : send(message);
    }""", tiktok_comment_item('zoe', 'Escondido'))
    result = page.evaluate("command('post_comment', {text: 'Concordo', replyTo: 'sumiu', replyText: 'zoe: Escondido'})")
    assert result['ok'] is True, result
    assert page.evaluate('window.sentTo') == ['zoe']
    assert page.evaluate('window.pressed') == ['expand']
    assert page.evaluate('window.clicks') <= 7


def test_tiktok_reply_reports_the_shape_of_a_comment_without_responder(page):
    page.set_content(TIKTOK_REAL_COMMENTS_PAGE)
    install_embedded_tiktok(page)
    install_trusted_typing(page)
    target = page.evaluate("command('comments')")['comments'][0]
    page.evaluate("document.querySelectorAll('[data-e2e=comment-reply-1]').forEach(e => e.remove())")
    result = page.evaluate("t => command('post_comment', {text: 'Concordo', replyTo: t.id, replyText: t.text})", target)
    assert result['ok'] is False
    assert result['error'] == 'Não foi possível localizar Responder neste comentário.'
    shape = result['details']['comment_item']
    assert any('DivCommentItemContainer' in line for line in shape)
    assert any('comment-level-1' in line for line in shape)
    # Neither the comment's text nor its author goes to the log.
    assert not any('Primeiro' in line or 'ana' in line.split('|') for line in shape)
    assert page.evaluate('window.typed') == []


def cover_tiktok_page(page, attributes, text):
    """A TikTok dialog over the whole page, as the login and the interests ones."""
    page.evaluate("""([attributes, text]) => {
      const cover = document.createElement('div');
      cover.id = 'cover';
      cover.style.cssText = 'position:fixed;inset:0;background:white;z-index:99';
      cover.innerHTML = `<div role="dialog" ${attributes} style="width:400px;height:300px">
        <h2>${text}</h2><button aria-label="Fechar">X</button></div>`;
      cover.onclick = () => { window.coverClicks = (window.coverClicks || 0) + 1; };
      document.body.append(cover);
    }""", [attributes, text])


@pytest.mark.parametrize('attributes, text, expected', [
    ('data-e2e="login-modal" id="loginModalContentContainer"', 'Entrar no TikTok', 'pediu login'),
    ('', 'O que você gostaria de assistir no TikTok?', 'O que você gostaria de assistir no TikTok?'),
])
def test_tiktok_comments_report_a_dialog_covering_the_page(page, attributes, text, expected):
    page.set_content(TIKTOK_REAL_COMMENTS_PAGE)
    install_embedded_tiktok(page)
    cover_tiktok_page(page, attributes, text)
    for action, argument in (('comments', None), ('post_comment', {'text': 'Não enviar'})):
        result = page.evaluate("([action, argument]) => command(action, argument)", [action, argument])
        assert result['ok'] is False
        assert expected in result['error'] and 'F6' in result['error']
    # Nothing in the dialog was pressed by mistake, not even its close button.
    assert page.evaluate('window.coverClicks || 0') == 0


def test_tiktok_comments_report_a_login_dialog_opened_by_the_click(page):
    page.set_content(TIKTOK_REAL_COMMENTS_PAGE)
    install_embedded_tiktok(page)
    page.evaluate("""() => {
      document.querySelector('[data-e2e=comment-icon]').onclick = () => {
        const dialog = document.createElement('div');
        dialog.setAttribute('role', 'dialog');
        dialog.setAttribute('data-e2e', 'login-modal');
        dialog.style.cssText = 'position:fixed;inset:0;background:white';
        dialog.textContent = 'Entrar no TikTok';
        document.body.append(dialog);
      };
    }""")
    result = page.evaluate("command('comments')")
    assert result['ok'] is False
    assert 'pediu login' in result['error']


TIKTOK_LIKE_PAGE = '''
  <style>
    video { display:block; width:400px; height:200px; }
    [role=button] { display:inline-block; min-width:40px; min-height:24px; }
  </style>
  <article><video id="active"></video>
    <div role="button" data-e2e="like-icon" aria-label="Curtir vídeo" aria-pressed="false">Curtir</div>
    <div role="button" data-e2e="favorite-icon" aria-label="Favoritar" aria-pressed="false">Favoritar</div>
  </article>'''


@pytest.mark.parametrize('action, purpose', [('toggle_like', 'curtir'), ('toggle_favorite', 'favoritar')])
def test_tiktok_logged_out_like_reports_the_login_dialog_opened_by_the_click(page, action, purpose):
    page.set_content(TIKTOK_LIKE_PAGE)
    install_embedded_tiktok(page)
    page.evaluate("""() => document.querySelectorAll('[role=button]').forEach(button => {
      button.onclick = () => document.body.insertAdjacentHTML('beforeend',
        '<div role="dialog" data-e2e="login-modal" style="position:fixed;inset:0;background:white">Entrar no TikTok</div>');
    })""")
    result = page.evaluate("action => command(action)", action)
    assert result['ok'] is False
    assert f'pediu login para {purpose}' in result['error'] and 'F6' in result['error']


def install_feed_favorite(page, status_code=0):
    """The feed's favorite button: it looks the same before and after the click,
    and only TikTok's answer to /api/item/collect/ tells what happened."""
    page.set_content(TIKTOK_LIKE_PAGE)
    favorite = '[data-e2e=favorite-icon]'
    page.evaluate("""([favorite, statusCode]) => {
      window.fetch = async () => new Response(JSON.stringify({status_code: statusCode, log_pb: {impr_id: 'x'}}),
        {headers: {'content-type': 'application/json'}});
      const button = document.querySelector(favorite);
      button.removeAttribute('aria-pressed');
      button.setAttribute('aria-label', 'Adicionar aos favoritos. 41 adicionado aos Favoritos');
      window.saved = false;
      button.onclick = () => {
        window.saved = !window.saved;
        fetch(`https://www.tiktok.com/api/item/collect/?action=${window.saved ? 1 : 0}&itemId=1`);
      };
    }""", [favorite, status_code])
    page.evaluate(Path('ui/web_scripts/media_capture.js').read_text(encoding='utf-8'))
    install_embedded_tiktok(page)


def test_tiktok_feed_favorite_is_confirmed_by_the_server_answer(page):
    install_feed_favorite(page)
    assert page.evaluate("command('toggle_favorite')") == {'ok': True, 'state': True}
    assert page.evaluate("command('toggle_favorite')") == {'ok': True, 'state': False}
    # Only the endpoint, the action and the outcome are kept.
    assert set(page.evaluate('window.__accessibleCommits[0]')) == {'path', 'action', 'ok', 'at'}


def test_tiktok_feed_favorite_refused_by_the_server_is_not_reported_as_done(page):
    install_feed_favorite(page, status_code=10201)
    result = page.evaluate("command('toggle_favorite')")
    assert result['ok'] is False
    assert result['error'] == 'O TikTok não confirmou a alteração na conta.'


def install_feed_follow(page, answer):
    page.set_content("""<article><video id="active" style="width:600px;height:400px"></video>
      <a href="https://www.tiktok.com/@ana">@ana</a>
      <button data-e2e="cinema-video-info-follow" style="width:80px;height:40px">Seguir</button></article>""")
    page.evaluate("""answer => {
      window.fetch = async () => new Response(JSON.stringify(answer), {headers: {'content-type': 'application/json'}});
      // As on the feed: the button goes away as soon as it is clicked, whatever TikTok answers.
      document.querySelector('button').onclick = event => {
        event.currentTarget.remove();
        fetch('https://www.tiktok.com/api/commit/follow/user/?action_type=1&user_id=1');
      };
    }""", answer)
    page.evaluate(Path('ui/web_scripts/media_capture.js').read_text(encoding='utf-8'))
    install_embedded_tiktok(page)


def test_tiktok_follow_refused_by_the_server_says_so_in_tiktoks_words(page):
    install_feed_follow(page, {'status_code': 10000, 'status_msg': 'Você está seguindo rápido demais'})
    result = page.evaluate("command('toggle_follow')")
    assert result['ok'] is False
    assert result['error'] == ('O TikTok recusou a alteração de seguimento de @ana. '
                               'Motivo: Você está seguindo rápido demais')


def test_tiktok_follow_accepted_by_the_server_is_reported_with_its_answer(page):
    install_feed_follow(page, {'status_code': 0})
    result = page.evaluate("command('toggle_follow')")
    assert result['follow_click_sent'] is True and result['follow_commit'] is True
    assert result['expected_state'] is True
    # Without the button TikTok shows nothing to click: the menu leaves Seguir out.
    assert page.evaluate("window.__accessibleHasFollowButton()") is False


def test_tiktok_like_is_not_clicked_through_a_login_dialog(page):
    page.set_content(TIKTOK_LIKE_PAGE)
    install_embedded_tiktok(page)
    cover_tiktok_page(page, 'data-e2e="login-modal" id="loginModalContentContainer"', 'Entrar no TikTok')
    result = page.evaluate("command('toggle_like')")
    assert result['ok'] is False
    assert 'pediu login para curtir' in result['error']
    assert page.evaluate('window.coverClicks || 0') == 0


def test_tiktok_like_without_state_change_keeps_the_generic_error(page):
    page.set_content(TIKTOK_LIKE_PAGE)
    install_embedded_tiktok(page)
    result = page.evaluate("command('toggle_like')")
    assert result['ok'] is False
    assert result['error'] == 'O TikTok não confirmou a alteração na conta.'


def test_tiktok_dialog_outside_the_screen_does_not_hide_the_comments(page):
    page.set_content(TIKTOK_REAL_COMMENTS_PAGE)
    install_embedded_tiktok(page)
    page.evaluate("""() => document.body.insertAdjacentHTML('beforeend',
      '<div role="dialog" data-e2e="login-modal" style="position:fixed;top:2000px;width:300px;height:60px">Entrar no TikTok</div>')""")
    assert len(page.evaluate("command('comments')")['comments']) == 2


def test_tiktok_comments_only_expand_replies_and_stay_within_the_click_limit(page):
    page.set_content(TIKTOK_REAL_COMMENTS_PAGE)
    install_embedded_tiktok(page)
    page.evaluate('''() => {
      window.pressed = [];
      const add = (parent, name, text, aria) => {
        const button = document.createElement('button');
        if (aria) button.setAttribute('aria-label', aria);
        button.textContent = text;
        button.onclick = () => window.pressed.push(name);
        parent.append(button);
      };
      // Unrelated controls of the page, and the options menu of each comment.
      add(document.body, 'sidebar', 'Ver mais', 'Ver mais');
      add(document.querySelector('article'), 'video options', '...', 'Mais opções');
      for (const item of document.querySelectorAll('#comments > div')) {
        add(item, 'comment options', '...', 'Mais opções');
        add(item, 'replies', 'Ver mais 3 respostas');
      }
      const send = window.__accessibleTransport.runtime.sendMessage;
      window.clicks = 0;
      // The application accepts at most ten clicks to read the comments.
      window.__accessibleTransport.runtime.sendMessage = message => {
        if (message.type === 'accessible-reels-trusted-click' && ++window.clicks > 10) {
          return new Promise(resolve => setTimeout(() => resolve({ok: false}), 5000));
        }
        return send(message);
      };
    }''')
    started = time.monotonic()
    result = page.evaluate("command('comments')")
    assert time.monotonic() - started < 10
    assert len(result['comments']) == 2
    assert page.evaluate('window.pressed') == ['replies', 'replies']
    assert page.evaluate('window.clicks') <= 10
    assert not page.locator('#panel').is_visible()


def test_tiktok_comments_open_the_replies_of_up_to_eight_comments(page):
    page.set_content(TIKTOK_REAL_COMMENTS_PAGE.replace(
        tiktok_comment_item('bia', 'Segundo comentário'),
        ''.join(tiktok_comment_item(f'autor{n}', f'Comentário {n}') for n in range(10))))
    install_embedded_tiktok(page)
    page.evaluate('''() => {
      window.pressed = [];
      document.querySelectorAll('#comments > div').forEach((item, index) => {
        const button = document.createElement('button');
        button.textContent = 'Ver 1 resposta';
        button.onclick = () => {
          window.pressed.push(index);
          item.querySelector('[class*=DivReplyContainer]').insertAdjacentHTML('beforeend',
            `<div data-e2e="comment-reply-item"><span data-e2e="comment-username-2">r${index}</span>
             <p data-e2e="comment-level-2"><span>Resposta ${index}</span></p></div>`);
          button.remove();
        };
        item.append(button);
      });
      const send = window.__accessibleTransport.runtime.sendMessage;
      window.clicks = 0;
      window.__accessibleTransport.runtime.sendMessage = message =>
        message.type === 'accessible-reels-trusted-click' && ++window.clicks > 10
          ? Promise.resolve({ok: false}) : send(message);
    }''')
    comments = page.evaluate("command('comments')")['comments']
    assert len(page.evaluate('window.pressed')) == 8
    assert page.evaluate('window.clicks') <= 10
    texts = [item['text'] for item in comments]
    assert texts.count('[Resposta] r0: Resposta 0') == 1
    # Each reply stays right under the comment it answers.
    assert texts.index('[Resposta] r0: Resposta 0') == texts.index('ana: Primeiro comentário') + 1
    assert texts.index('[Resposta] r1: Resposta 1') == texts.index('autor0: Comentário 0') + 1
    assert not page.locator('#panel').is_visible()


def test_tiktok_reply_does_not_answer_a_comment_that_only_starts_the_same(page):
    page.set_content(TIKTOK_REAL_COMMENTS_PAGE)
    install_embedded_tiktok(page)
    install_trusted_typing(page)
    result = page.evaluate("command('post_comment', {text: 'Concordo', replyTo: 'x', replyText: 'ana: Primeiro'})")
    assert result['ok'] is False
    assert 'não está mais disponível' in result['error']
    assert page.evaluate('window.typed') == []
    assert page.evaluate('window.sentTo') is None


def test_tiktok_reply_ignores_an_id_that_now_marks_another_comment(page):
    page.set_content(TIKTOK_REAL_COMMENTS_PAGE)
    install_embedded_tiktok(page)
    install_trusted_typing(page)
    comments = {item['text']: item for item in page.evaluate("command('comments')")['comments']}
    ana, bia = comments['ana: Primeiro comentário'], comments['bia: Segundo comentário']
    # TikTok rebuilt the panel and the id read before is now on another comment.
    page.evaluate('''([a, b]) => {
      const first = document.querySelector(`[data-accessible-reels-comment-id="${a}"]`);
      const second = document.querySelector(`[data-accessible-reels-comment-id="${b}"]`);
      first.setAttribute('data-accessible-reels-comment-id', b);
      second.setAttribute('data-accessible-reels-comment-id', a);
    }''', [ana['id'], bia['id']])
    result = page.evaluate("t => command('post_comment', {text: 'Concordo', replyTo: t.id, replyText: t.text})", ana)
    assert result == {'ok': True}
    assert page.evaluate('window.sentTo') == ['ana']


def test_tiktok_comment_is_not_confirmed_by_someone_elses_with_the_same_text(page):
    page.set_content(TIKTOK_COMMENT_PAGE.replace('<div id="list"></div>',
                                                 '<div id="list"><div data-e2e="comment-level-1">bia: Concordo</div></div>'))
    install_embedded_tiktok(page)
    install_trusted_typing(page)
    # The site accepts the click and empties the field, but never lists this comment.
    page.evaluate('''() => document.getElementById('post').onclick = () => {
      document.querySelector('[data-e2e=comment-input] [contenteditable]').textContent = '';
      window.published = 1;
    }''')
    result = page.evaluate("command('post_comment', {text: 'Concordo'})")
    assert result['ok'] is False
    assert 'não foi confirmado' in result['error']


def test_tiktok_comment_ids_never_repeat_after_the_list_is_rebuilt(page):
    page.set_content(TIKTOK_REAL_COMMENTS_PAGE)
    install_embedded_tiktok(page)
    first = page.evaluate("command('comments')")['comments']
    # TikTok renders the comments again with new elements.
    page.evaluate("document.getElementById('comments').innerHTML = document.getElementById('comments').innerHTML"
                  ".replace(/ data-accessible-reels-comment-id=\"[^\"]*\"/g, '')")
    second = page.evaluate("command('comments')")['comments']
    assert not {item['id'] for item in first} & {item['id'] for item in second}


# =============================================================================
# TESTES DE LIVES NO TIKTOK E LEITURA DE CHAT COM NVDA
# =============================================================================

LIVE_CHAT_PAGE = """
<article>
  <div data-e2e="video-author-uniqueid">streamer_top</div>
  <div data-e2e="video-desc">Live jogando ao vivo</div>
  <video id="active" style="width:400px;height:400px"></video>
  <div data-e2e="live-chat-room">
    <div data-e2e="chat-message-list">
      <div data-e2e="chat-message"><span>Ana</span>: Olá streamer</div>
      <div data-e2e="chat-message"><span>Bruno</span>: Boa noite!</div>
    </div>
  </div>
</article>
"""


def test_canonical_live_link_and_copy_on_standard_live_path(page):
    load_tiktok_page(page, "/@streamer_top/live", LIVE_CHAT_PAGE)
    install_embedded_tiktok(page)

    info = page.evaluate("command('refresh_info')")
    assert info["author"] == "@streamer_top"
    assert info["link"] == "https://www.tiktok.com/@streamer_top/live"

    copy_res = page.evaluate("command('copy_link')")
    assert copy_res["ok"] is True
    assert copy_res["link"] == "https://www.tiktok.com/@streamer_top/live"


def test_canonical_live_link_on_subdomain(page):
    html = """
    <article>
      <div data-e2e="video-author-uniqueid">streamer_sub</div>
      <video id="active" style="width:400px;height:400px"></video>
    </article>
    """
    load_tiktok_page(page, "https://live.tiktok.com/@streamer_sub", html)
    install_embedded_tiktok(page)

    info = page.evaluate("command('refresh_info')")
    assert info["link"] == "https://www.tiktok.com/@streamer_sub/live"


def test_live_chat_reading_and_toggle(page):
    load_tiktok_page(page, "/@streamer_top/live", LIVE_CHAT_PAGE)
    install_embedded_tiktok(page)

    read_res = page.evaluate("command('read_live_chat')")
    assert read_res["ok"] is True
    assert read_res["count"] == 2
    assert "Ana: Olá streamer" in read_res["messages"]
    assert "Bruno: Boa noite!" in read_res["messages"]

    toggle_on = page.evaluate("command('toggle_live_chat')")
    assert toggle_on["ok"] is True
    assert toggle_on["active"] is True
    assert len(toggle_on["messages"]) >= 2

    toggle_off = page.evaluate("command('toggle_live_chat')")
    assert toggle_off["ok"] is True
    assert toggle_off["active"] is False


def test_live_chat_fails_gracefully_outside_live(page):
    html = """
    <article>
      <div data-e2e="video-author-uniqueid">canal_padrao</div>
      <video id="active" style="width:400px;height:400px"></video>
    </article>
    """
    load_tiktok_page(page, "/@canal_padrao/video/123456789", html)
    install_embedded_tiktok(page)

    res_read = page.evaluate("command('read_live_chat')")
    assert res_read["ok"] is False
    assert "Você não está em uma live." in res_read["error"]

    res_toggle = page.evaluate("command('toggle_live_chat')")
    assert res_toggle["ok"] is False
    assert "Você não está em uma live." in res_toggle["error"]


TIKTOK_EMPTY_COMMENTS_PAGE = TIKTOK_COMMENT_PAGE.replace(
    '<div data-e2e="comment-level-1">ana: Primeiro comentário</div>', '<p class="css-x-DivCommentEmpty">{notice}</p>'
).replace('>Comentários</div>\n  </article>', '>Comentários</div>\n    {counter}\n  </article>')


@pytest.mark.parametrize('counter, notice, ok, expected', [
    ('<strong data-e2e="comment-count">1.234</strong>', '', False, 'mostra 1.234 comentários'),
    ('<strong data-e2e="comment-count">0</strong>', '', True, 'none'),
    ('', 'Seja o primeiro a comentar!', True, 'none'),
    ('<strong data-e2e="comment-count">12</strong>', 'Os comentários estão desativados', False, 'desativados'),
    ('', '', True, 'unknown'),
])
def test_tiktok_empty_comments_say_why_they_are_empty(page, counter, notice, ok, expected):
    assert '{counter}' in TIKTOK_EMPTY_COMMENTS_PAGE
    page.set_content(TIKTOK_EMPTY_COMMENTS_PAGE.replace('{counter}', counter).replace('{notice}', notice))
    install_embedded_tiktok(page)
    result = page.evaluate("command('comments')")
    assert result['ok'] is ok, result
    if ok:
        assert (result['comments'], result['empty']) == ([], expected)
    else:
        assert expected in result['error']
    assert not page.locator('#panel').is_visible()


def use_side_panel(page):
    # The side panel has no close button: the comments button opens and closes it.
    page.evaluate("""() => {
      const panel = document.getElementById('panel');
      panel.querySelector('[aria-label=Fechar]').remove();
      document.querySelector('[data-e2e=comment-icon]').onclick = () => {
        panel.style.display = panel.style.display === 'block' ? 'none' : 'block';
      };
    }""")


def test_tiktok_reply_works_after_reading_in_a_panel_without_close_button(page):
    page.set_content(TIKTOK_REAL_COMMENTS_PAGE)
    install_embedded_tiktok(page)
    install_trusted_typing(page)
    use_side_panel(page)
    target = page.evaluate("command('comments')")['comments'][0]
    assert page.evaluate("document.getElementById('panel').style.display") == 'none'
    result = page.evaluate("t => command('post_comment', {text: 'Concordo', replyTo: t.id, replyText: t.text})", target)
    assert result == {'ok': True}
    assert page.evaluate('window.sentTo') == ['ana']


def test_tiktok_comments_are_read_when_the_side_panel_is_already_open(page):
    page.set_content(TIKTOK_REAL_COMMENTS_PAGE)
    install_embedded_tiktok(page)
    use_side_panel(page)
    page.evaluate("document.getElementById('panel').style.display = 'block'")
    result = page.evaluate("command('comments')")
    assert result['ok'] is True
    assert [item['text'] for item in result['comments'] if 'Segundo' in item['text']]


def test_tiktok_comments_load_past_the_first_page(page):
    # More comments load only while the space after the last one is in view.
    page.set_content(TIKTOK_REAL_COMMENTS_PAGE)
    install_embedded_tiktok(page)
    page.evaluate("""pages => {
      const list = document.getElementById('comments');
      list.style.cssText = 'height:200px; overflow-y:auto';
      const more = document.createElement('p');
      more.style.cssText = 'height:80px; margin:16px 0 0';
      list.append(more);
      new IntersectionObserver((entries, observer) => {
        if (!entries.some(entry => entry.isIntersecting)) return;
        more.insertAdjacentHTML('beforebegin', pages.shift());
        if (!pages.length) { observer.disconnect(); more.remove(); }
      }, {root: list}).observe(more);
    }""", [''.join(tiktok_comment_item(f'p{n}{i}', f'Página {n} item {i}') for i in range(5)) for n in range(3)])
    result = page.evaluate("command('comments')")
    assert result['ok'] is True
    assert len([item for item in result['comments'] if 'Página' in item['text']]) == 15
