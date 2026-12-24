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
def page(browser, request):
    page = browser.new_page(viewport={"width": 900, "height": 700})
    page.set_content('''
      <base href="https://www.instagram.com/">
      <style>article{width:600px;height:650px}video{display:block;width:500px;height:350px}
      button, [role=button]{min-width:40px;min-height:25px}svg{width:20px;height:20px}</style>
      <main>
        <article id="active">
          <div role="group"><video id="v1"></video><a href="https://www.instagram.com/ana/reels/">ana</a>
          <button id="caption">Descrição correta</button></div>
          <a href="https://www.instagram.com/reel/ABC_123/">Link</a>
          <div role="button" id="like" onclick="const s=this.querySelector('svg');s.setAttribute('aria-label',s.getAttribute('aria-label')==='Curtir'?'Descurtir':'Curtir')"><svg aria-label="Curtir"></svg></div>
          <div role="button"><div role="button" id="save" onclick="const s=this.querySelector('svg');s.setAttribute('aria-label',s.getAttribute('aria-label')==='Salvar'?'Remover':'Salvar')"><svg aria-label="Salvar"></svg></div></div>
          <button aria-label="Comentar" onclick="document.querySelector('[role=dialog]').style.display='block'"></button>
        </article>
        <article id="other"><video id="v2"></video><a href="https://www.instagram.com/errado/reels/">errado</a><button>Descrição errada</button></article>
      </main>
      <div style="position:fixed;left:760px;top:400px">
        <button aria-label="Navegar para o próximo reel" onclick="document.querySelector('#other').scrollIntoView()">Próximo</button>
        <button aria-label="Navegar para o reel anterior" onclick="document.querySelector('#active').scrollIntoView()">Anterior</button>
      </div>
      <div role="dialog" style="display:none;position:fixed;right:0;top:0;width:280px;background:white">
        Comentários
        <div><a href="/ana/">ana</a><time>1 h</time><span>Comentário de teste</span></div>
        <div><a href="/bia/">bia</a><time>2 h</time><span>Outro comentário</span></div>
        <input placeholder="Adicione um comentário...">
        <button onclick="const e=document.querySelector('input'); const row=document.createElement('div'); row.append(document.createElement('time'), document.createTextNode(e.value)); this.parentElement.append(row); e.value='';">Publicar</button>
        <button onclick="this.parentElement.style.display='none'">Fechar</button>
      </div>
    ''')
    page.evaluate('''() => {
      window.igStorage = {};
      window.igClicks = [];
      window.dispatchedKeys = [];
      window.__accessibleTransport = {
        storage: {local: {
          get: async () => window.igStorage,
          set: async values => Object.assign(window.igStorage, values)
        }},
        runtime: {
          onMessage: {addListener: handler => window.igListener = handler},
          sendMessage: async message => {
            if (message.type === 'accessible-reels-trusted-click') {
              const hit = document.elementFromPoint(message.x, message.y);
              const target = hit.closest('button,[role=button]') || hit;
              window.igClicks.push(target.id || target.textContent);
              target.focus();
              target.click();
            }
            if (message.type === 'accessible-reels-trusted-key') {
              window.dispatchedKeys.push(message.key);
              document.dispatchEvent(new KeyboardEvent('keydown', {key: message.key, bubbles: true, cancelable: true}));
              document.dispatchEvent(new KeyboardEvent('keyup', {key: message.key, bubbles: true, cancelable: true}));
            }
            if (message.type === 'accessible-reels-trusted-text') {
              // Same effect as the application's Input.insertText: typing into the focused field.
              window.igTyped = (window.igTyped || []).concat(message.text);
              document.execCommand('insertText', false, message.text);
            }
            return {ok:true};
          }
        }
      };
      window.igCommand = (action, argument) => new Promise(resolve =>
        window.igListener({type:'accessible-reels-command',platform:'instagram',action,argument}, {}, resolve));
    }''')
    page.evaluate('''config => {
      window.igStorage = config.storage || {};
      const video = document.querySelector('#v1');
      video.volume = config.volume ?? 1;
      video.muted = config.muted ?? false;
    }''', getattr(request, "param", {}))
    page.evaluate(Path("ui/web_scripts/audio_guard.js").read_text(encoding="utf-8"))
    source = Path("ui/web_scripts/instagram.js").read_text(encoding="utf-8")
    page.evaluate(source)
    yield page
    page.close()


def command(page, action, argument=None):
    return page.evaluate("([action, argument]) => window.igCommand(action, argument)", [action, argument])


def test_download_uses_active_feed_video(page):
    page.evaluate("Object.defineProperty(document.querySelector('#v1'), 'currentSrc', {value: 'https://s.cdninstagram.com/current.mp4'})")
    result = command(page, 'download_link')
    assert result['ok'] is True
    assert result['link'] == 'https://www.instagram.com/reel/ABC_123/'
    assert result['media_url'] == 'https://s.cdninstagram.com/current.mp4'


def test_instagram_search_collects_delayed_results_without_video(page):
    page.evaluate('''() => {
      document.body.innerHTML = '<main id="search-results"></main>';
      setTimeout(() => { document.getElementById('search-results').innerHTML =
        '<a href="https://www.instagram.com/reel/TEST123/"><img alt="Reel encontrado"></a>'; }, 350);
    }''')
    result = page.evaluate("igCommand('collect_search_results')")
    assert result['ok'] is True
    assert result['results'][0]['url'] == 'https://www.instagram.com/reel/TEST123/'
    assert result['results'][0]['description'] == 'Reel encontrado'


def test_instagram_search_collects_post_cards_outside_the_main_region(page):
    page.evaluate('''() => {
      document.body.innerHTML = '<aside><a href="https://www.instagram.com/p/POST123/"><img alt="Vídeo de humor"></a></aside>';
    }''')
    result = page.evaluate("igCommand('collect_search_results')")
    assert result['ok'] is True
    assert result['results'][0]['url'] == 'https://www.instagram.com/p/POST123/'


def test_instagram_search_uses_post_metadata_for_the_result_label(page):
    page.evaluate('''() => {
      document.body.innerHTML = '<aside><a href="https://www.instagram.com/p/POST123/"><img></a></aside>';
      window.fetch = async () => new Response(
        '<meta property="og:description" content="1,234 likes - zetrovaoemarrua on September 3: &quot;Essa é linda demais!\\n#humor&quot;.">'
      );
      window.__accessibleInstagramEnableMetadataTest = true;
    }''')
    result = page.evaluate("igCommand('collect_search_results')")
    assert result['ok'] is True
    assert result['results'][0]['author'] == '@zetrovaoemarrua'
    assert result['results'][0]['description'] == 'Essa é linda demais!'


def test_instagram_play_starts_without_toggling_back_to_pause(page):
    page.evaluate('''() => {
      const v = document.querySelector('#v1');
      v.testPaused = true;
      Object.defineProperty(v, 'paused', {get: () => v.testPaused});
      v.play = async () => { v.testPaused = false; };
      v.pause = () => { v.testPaused = true; };
    }''')
    assert command(page, 'play') == {'ok': True, 'paused': False}
    assert command(page, 'play') == {'ok': True, 'paused': False}


def test_instagram_holds_early_play_until_video_is_ready(page):
    page.evaluate('''() => {
      const v = document.querySelector('#v1');
      window.igPlays = 0; window.igPauses = 0;
      v.play = async () => { window.igPlays++; };
      v.pause = () => { window.igPauses++; };
      Object.defineProperty(v, 'currentSrc', {configurable: true, value: 'blob:early'});
      Object.defineProperty(v, 'readyState', {configurable: true, value: 1});
      v.dispatchEvent(new Event('play'));
      v.dispatchEvent(new Event('playing'));
    }''')
    page.wait_for_timeout(1000)
    assert page.evaluate("[igPauses > 0, igPlays]") == [True, 0]
    page.evaluate("Object.defineProperty(document.querySelector('#v1'), 'readyState', {configurable: true, value: 4})")
    page.wait_for_timeout(1500)
    assert page.evaluate("igPlays") == 1


def test_instagram_new_player_resumes_where_the_old_one_stopped(page):
    page.evaluate('''() => {
      const fake = (v, time) => {
        let t = time;
        v.play = async () => {}; v.pause = () => {};
        Object.defineProperty(v, 'currentTime', {configurable: true, get: () => t, set: x => { t = x; }});
        Object.defineProperty(v, 'currentSrc', {configurable: true, value: 'blob:x'});
        Object.defineProperty(v, 'readyState', {configurable: true, value: 4});
      };
      const old = document.querySelector('#v1');
      fake(old, 0);
      window.igOld = old;
    }''')
    page.wait_for_timeout(1800)
    page.evaluate('''() => {
      igOld.currentTime = 4.2;
    }''')
    page.wait_for_timeout(200)
    page.evaluate('''() => {
      const group = igOld.parentElement;
      const fresh = document.createElement('video');
      let t = 0;
      fresh.play = async () => {}; fresh.pause = () => {};
      Object.defineProperty(fresh, 'currentTime', {configurable: true, get: () => t, set: x => { t = x; }});
      Object.defineProperty(fresh, 'currentSrc', {configurable: true, value: 'blob:y'});
      Object.defineProperty(fresh, 'readyState', {configurable: true, value: 4});
      igOld.remove();
      group.prepend(fresh);
      window.igFresh = fresh;
    }''')
    page.wait_for_timeout(500)
    assert page.evaluate("igFresh.currentTime") == pytest.approx(4.2)


# O elemento <video> continua no documento, mas recebe uma fonte nova. Como no
# navegador, trocar a fonte zera o tempo e o elemento passa a ter ``readyState``
# baixo até os metadados da nova fonte chegarem.
SAME_ELEMENT_PLAYER = '''() => {
  const v = document.querySelector('#v1');
  let t = 0, src = 'blob:first', ready = 4;
  v.play = async () => {}; v.pause = () => {};
  Object.defineProperty(v, 'currentTime', {configurable: true, get: () => t, set: x => { t = x; }});
  Object.defineProperty(v, 'currentSrc', {configurable: true, get: () => src});
  Object.defineProperty(v, 'readyState', {configurable: true, get: () => ready});
  window.igV = v;
  window.igSwapSource = (next, readyState = 4) => { src = next; t = 0; ready = readyState; };
  window.igSetReady = value => { ready = value; };
}'''


def start_same_element_playback(page, position=4.2):
    page.evaluate(SAME_ELEMENT_PLAYER)
    page.wait_for_timeout(1800)  # a rotina inicial libera o play depois de 750 ms estável
    page.evaluate("position => { igV.currentTime = position; }", position)
    page.wait_for_timeout(200)  # o acompanhamento amostra a posição a cada 50 ms


def test_instagram_same_element_source_swap_resumes_position(page):
    start_same_element_playback(page)
    page.evaluate("igSwapSource('blob:definitive')")
    page.wait_for_timeout(600)
    assert page.evaluate("igV.isConnected") is True
    assert page.evaluate("igV.currentTime") == pytest.approx(4.2)


def test_instagram_same_element_source_swap_waits_for_metadata(page):
    start_same_element_playback(page)
    page.evaluate("igSwapSource('blob:definitive', 0)")
    page.wait_for_timeout(300)
    assert page.evaluate("igV.currentTime") == 0  # sem metadados, ainda não dá para retomar
    page.evaluate("igSetReady(4)")
    page.wait_for_timeout(300)
    assert page.evaluate("igV.currentTime") == pytest.approx(4.2)


def test_instagram_source_swap_for_another_reel_does_not_inherit_position(browser):
    page = browser.new_page(viewport={"width": 900, "height": 700})
    try:
        page.route("https://www.instagram.com/**", lambda route: route.fulfill(
            status=200, content_type="text/html",
            body='<video id="v1" style="display:block;width:400px;height:300px"></video>'))
        page.goto("https://www.instagram.com/reels/AAA/")
        page.evaluate('''() => {
          window.__accessibleTransport = {
            storage: {local: {get: async () => ({}), set: async () => ({})}},
            runtime: {onMessage: {addListener: () => {}}, sendMessage: async () => ({ok: true})}
          };
        }''')
        page.evaluate(Path("ui/web_scripts/audio_guard.js").read_text(encoding="utf-8"))
        page.evaluate(Path("ui/web_scripts/instagram.js").read_text(encoding="utf-8"))
        start_same_element_playback(page)
        # O usuário vai para o próximo Reel: o Instagram reaproveita o elemento
        # com outra fonte, e a posição do Reel anterior não pode ser aplicada.
        page.evaluate("history.pushState(null, '', '/reels/BBB/'); igSwapSource('blob:other')")
        page.wait_for_timeout(600)
        assert page.evaluate("igV.currentTime") == 0
    finally:
        page.close()


def test_instagram_reads_only_active_reel_metadata(page):
    info = command(page, "refresh_info")
    assert info["ok"] is True
    assert info["author"] == "@ana"
    assert info["description"] == "Descrição correta"
    assert info["link"] == "https://www.instagram.com/reel/ABC_123/"


def test_instagram_follow_status_is_unknown_without_an_explicit_control(page):
    result = command(page, "author")

    assert result["ok"] is True
    assert result["author"] == "@ana (Não foi possível verificar se você segue)"


def test_instagram_follow_uses_explicit_accessible_state(page):
    page.locator("#active").evaluate('''root => {
      const button = document.createElement('button');
      button.id = 'follow';
      button.setAttribute('aria-label', 'Seguir @ana');
      button.setAttribute('aria-pressed', 'false');
      button.onclick = () => button.setAttribute(
        'aria-pressed', button.getAttribute('aria-pressed') === 'false' ? 'true' : 'false'
      );
      root.append(button);
    }''')

    assert command(page, "author")["author"].endswith("(Não segue)")
    assert command(page, "toggle_follow") == {"ok": True, "state": True}
    assert command(page, "author")["author"].endswith("(Você já segue)")
    assert command(page, "toggle_follow") == {"ok": True, "state": False}


def test_instagram_like_and_save_verify_state_and_target_inner_button(page):
    assert command(page, "toggle_like") == {"ok": True, "state": True}
    assert command(page, "toggle_like") == {"ok": True, "state": False}
    assert command(page, "toggle_favorite") == {"ok": True, "state": True}
    assert page.evaluate("window.igClicks") == ["like", "like", "save"]


def test_instagram_audio_preferences_are_separate_from_tiktok(page):
    result = command(page, "volume_down")
    assert result["volume"] == pytest.approx(0.95)
    stored = page.evaluate("window.igStorage")
    assert stored == {"accessibleReelsInstagramVolume": pytest.approx(0.95), "accessibleReelsInstagramMuted": False}
    assert command(page, "toggle_mute")["muted"] is True


@pytest.mark.parametrize("page", [
    {"muted": True, "volume": 1},
    {"muted": False, "volume": 0},
    {"storage": {"accessibleReelsInstagramVolume": 0.85, "accessibleReelsInstagramMuted": True}},
], indirect=True)
def test_instagram_first_increase_from_silence_is_five_percent(page):
    assert command(page, "volume_up") == {"ok": True, "volume": 0.05, "muted": False}
    assert page.evaluate("document.querySelector('#v1').volume") == pytest.approx(0.05)
    assert page.evaluate("document.querySelector('#v1').muted") is False
    assert command(page, "volume_up")["volume"] == 0.1


@pytest.mark.parametrize("page", [{"volume": 0}], indirect=True)
def test_instagram_volume_moves_by_five_with_exact_bounds(page):
    for step in range(1, 23):
        assert command(page, "volume_up")["volume"] == min(step * 5, 100) / 100
    for step in range(1, 23):
        assert command(page, "volume_down")["volume"] == max(100 - step * 5, 0) / 100


@pytest.mark.parametrize("page", [{"muted": True, "volume": 1}], indirect=True)
def test_instagram_decrease_from_silence_does_not_make_sound(page):
    assert command(page, "volume_down")["volume"] == 0


@pytest.mark.parametrize("page", [{"muted": True, "volume": 1}], indirect=True)
def test_instagram_five_percent_survives_reel_change_and_site_reset(page):
    command(page, "volume_up")
    assert command(page, "next")["ok"] is True
    page.evaluate('''() => {
      const video = document.querySelector('#v2');
      video.volume = 1;
      video.muted = true;
    }''')
    assert page.evaluate("document.querySelector('#v2').volume") == pytest.approx(0.05)
    assert page.evaluate("document.querySelector('#v2').muted") is False
    assert page.evaluate("window.igStorage.accessibleReelsInstagramVolume") == 0.05


def test_instagram_comments_carry_the_time_and_likes_the_page_shows(page):
    page.evaluate('''() => {
      const [first, second] = document.querySelectorAll('[role=dialog] > div');
      first.querySelector('time').setAttribute('datetime', '2026-12-13T12:00:00.000Z');
      first.insertAdjacentHTML('beforeend', '<span>1.234 curtidas</span><span>Responder</span>');
      second.querySelector('span').textContent = 'quero 1000 likes neste comentário';
    }''')
    comments = command(page, "comments")["comments"]
    assert (comments[0]["time"], comments[0]["likes"]) == ('2026-12-13T12:00:00.000Z', '1.234')
    # Without the machine date, the text the row shows is what there is.
    assert comments[1]["time"] == '2 h'
    # A number written by the author is not the comment's like count.
    assert "likes" not in comments[1]


def test_instagram_comments_and_explicit_post(page):
    result = command(page, "comments")
    assert result["ok"] is True
    assert len(result["comments"]) == 2
    assert "Comentário de teste" in result["comments"][0]["text"]
    assert result["comments"][0]["id"]
    assert not page.locator('[role="dialog"]').is_visible()
    page.evaluate('''id => {
      const row = document.querySelector(`[data-accessible-reels-comment-id="${id}"]`);
      const reply = document.createElement("button");
      reply.id = "reply";
      reply.textContent = "Responder";
      row.append(reply);
    }''', result["comments"][0]["id"])
    reply = {"text": "Comentário fictício", "replyTo": result["comments"][0]["id"],
             "replyText": result["comments"][0]["text"]}
    # This Responder does not write the author's mention: the field is still the
    # one for new comments, and publishing there would not answer the comment.
    result = command(page, "post_comment", reply)
    assert result["ok"] is False
    assert "caixa de resposta" in result["error"]
    assert "reply" in page.evaluate("window.igClicks")
    assert "Publicar" not in page.evaluate("window.igClicks")
    assert page.evaluate("window.igTyped") is None
    assert not page.locator('[role="dialog"]').is_visible()


INSTAGRAM_LOGIN_PROMPT = '''
  Fazer um comentário<br>Compartilhe sua opinião sobre o post.<br>
  Ao continuar, você concorda com os Termos de Uso.
  <button onclick="this.parentElement.style.display='none'">Fechar</button>
  <button>Cadastre-se</button><button>Entrar</button>'''


def test_instagram_login_prompt_is_not_read_as_an_empty_comment_list(page):
    page.evaluate("html => { document.querySelector('[role=dialog]').innerHTML = html; }", INSTAGRAM_LOGIN_PROMPT)
    result = command(page, "comments")
    assert result["ok"] is False
    assert "login" in result["error"]
    # The prompt is dismissed so it does not cover the Reel.
    assert not page.locator('[role="dialog"]').is_visible()
    assert page.evaluate("window.igClicks").count("Entrar") == 0


def test_instagram_comments_panel_with_a_login_button_is_still_read(page):
    page.evaluate("document.querySelector('[role=dialog]').insertAdjacentHTML('beforeend', '<button>Entrar</button>')")
    result = command(page, "comments")
    assert result["ok"] is True
    assert len(result["comments"]) == 2


@pytest.mark.parametrize("path, body, needs_login", [
    # Right after signing in, Instagram offers to save the login on a page with no video.
    ("/accounts/onetap/", "<button>Salvar informações</button><button>Agora não</button>", False),
    ("/direct/inbox/", "<a href='/reels/'>Reels</a>", False),
    ("/accounts/login/", "<input name='username'><input name='password' type='password'>", True),
    ("/reels/", "<a href='/accounts/login/?next=%2Freels%2F'>Entrar</a>", True),
])
def test_instagram_page_without_video_only_asks_to_log_in_when_logged_out(page, path, body, needs_login):
    page.route("https://www.instagram.com/**", lambda route: route.fulfill(
        status=200, content_type="text/html; charset=utf-8", body=body))
    page.goto("https://www.instagram.com" + path)
    for name in ("transport.js", "instagram.js"):
        page.add_script_tag(content=Path("ui/web_scripts/" + name).read_text(encoding="utf-8"))
    result = page.evaluate("window.__accessibleRun('refresh_info', null, 'token', 'instagram')")
    assert result["ok"] is False
    assert ("login" in result["error"]) is needs_login
    assert "navegador" not in result["error"]
    assert ("F6" if needs_login else "Ctrl+2") in result["error"]


def test_instagram_comment_is_typed_by_the_application_and_confirmed(page):
    result = command(page, "post_comment", {"text": "Comentário novo"})
    assert result == {"ok": True}
    assert page.evaluate("window.igTyped") == ["Comentário novo"]
    assert "Publicar" in page.evaluate("window.igClicks")
    assert "Comentário novo" in page.locator('[role="dialog"]').inner_text()
    assert not page.locator('[role="dialog"]').is_visible()


def test_instagram_comment_is_confirmed_when_publishing_swaps_the_field(page):
    # Instagram may draw the form again after Publicar: the typed field leaves the page.
    page.evaluate('''() => {
      const post = [...document.querySelectorAll('[role=dialog] button')].find(b => b.textContent === 'Publicar');
      post.onclick = () => {
        const old = document.querySelector('[role=dialog] input');
        const row = document.createElement('div');
        row.append(document.createElement('time'), document.createTextNode(old.value));
        post.parentElement.append(row);
        const fresh = document.createElement('input');
        fresh.placeholder = 'Adicione um comentário...';
        old.replaceWith(fresh);
      };
    }''')
    assert command(page, "post_comment", {"text": "Comentário novo"}) == {"ok": True}


def test_instagram_same_comment_published_again_is_confirmed(page):
    assert command(page, "post_comment", {"text": "Comentário novo"}) == {"ok": True}
    # The first copy is already in the list; the second must still be told apart.
    assert command(page, "post_comment", {"text": "Comentário novo"}) == {"ok": True}
    assert page.locator('[role="dialog"]').inner_text().count("Comentário novo") == 2


def test_instagram_comment_is_not_published_when_the_field_rejects_the_text(page):
    page.evaluate('''() => {
      const send = window.__accessibleTransport.runtime.sendMessage;
      window.__accessibleTransport.runtime.sendMessage = async message =>
        message.type === 'accessible-reels-trusted-text' ? {ok: true} : send(message);
    }''')
    result = command(page, "post_comment", {"text": "Comentário novo"})
    assert result["ok"] is False
    assert "não aceitou o texto" in result["error"]
    assert "Publicar" not in page.evaluate("window.igClicks")


def test_instagram_does_not_overwrite_unsent_comment(page):
    command(page, "comments")
    page.evaluate("document.querySelector('input').value = 'Rascunho do usuário'")
    result = command(page, "post_comment", "Outro texto")
    assert result["ok"] is False
    assert page.evaluate("document.querySelector('input').value") == "Rascunho do usuário"
    assert "Publicar" not in page.evaluate("window.igClicks")


def test_instagram_post_rejects_different_reel(page):
    command(page, "comments")
    page.evaluate("document.querySelector('#active').style.display='none'")
    result = command(page, "post_comment", "Não enviar")
    assert result["ok"] is False
    assert "Publicar" not in page.evaluate("window.igClicks")


def test_instagram_plain_letters_do_not_intercept_comment_typing(page):
    command(page, "comments")
    page.evaluate("document.querySelector('[role=dialog]').style.display = 'block'")
    page.locator("input").fill("")
    page.locator("input").press_sequentially("clf")
    assert page.locator("input").input_value() == "clf"
    assert "like" not in page.evaluate("window.igClicks")


def test_instagram_next_and_previous_change_active_reel(page):
    assert command(page, "next")["author"] == "@errado"
    assert command(page, "previous")["author"] == "@ana"


def test_instagram_navigation_uses_native_key_press_before_any_button(page):
    # No nav button and no adjacent Reel: only a real key press (which the
    # mocked transport turns into a genuine keydown) can move this one,
    # mirroring how Instagram's own player reacts to arrow keys regardless
    # of whatever nav-button markup or preloaded Reels are on screen.
    page.evaluate("""() => {
      document.querySelectorAll('[aria-label^="Navegar"]').forEach(b => b.parentElement.remove());
      document.querySelector('#other').remove();
      document.addEventListener('keydown', event => {
        if (event.key === 'ArrowDown') {
          document.querySelector('#v1').setAttribute('src', 'https://s.cdninstagram.com/next.mp4');
        }
      });
    }""")
    result = command(page, "next")
    assert result['ok'] is True
    assert page.evaluate("window.dispatchedKeys") == ['ArrowDown']


def test_instagram_next_without_button_or_loaded_reel_reports_end_of_list(page):
    page.evaluate("""() => {
      document.querySelectorAll('[aria-label^="Navegar"]').forEach(b => b.parentElement.remove());
      document.querySelector('#other').remove();
    }""")
    result = command(page, "next")
    assert result['ok'] is False
    assert result['error'] == 'Não há um próximo Reel carregado.'


def test_instagram_navigates_by_scrolling_when_responsive_layout_hides_arrows(page):
    page.locator('[aria-label="Navegar para o próximo reel"]').evaluate("element => element.parentElement.remove()")
    assert command(page, "next")["author"] == "@errado"
    assert command(page, "previous")["author"] == "@ana"


def test_instagram_failed_social_state_is_reported_as_error(page):
    page.evaluate("document.querySelector('#like').onclick=null")
    result = command(page, "toggle_like")
    assert result["ok"] is False
    assert "não confirmou" in result["error"]
    assert page.evaluate("window.igClicks") == ["like"]


def test_instagram_serializes_rapid_social_shortcuts(page):
    results = page.evaluate("Promise.all([window.igCommand('toggle_like'),window.igCommand('toggle_like')])")
    assert [result["state"] for result in results] == [True, False]


def test_instagram_speed_commands_use_quarter_step_presets(page):
    assert command(page, "speed_down") == {'ok': True, 'playbackRate': 0.75}
    assert command(page, "speed_up") == {'ok': True, 'playbackRate': 1}
    assert command(page, "speed_up") == {'ok': True, 'playbackRate': 1.25}


def test_instagram_playback_toggle_uses_current_video(page):
    page.evaluate('''() => {
      const video=document.querySelector('#v1');
      let paused=true;
      Object.defineProperty(video,'paused',{get:()=>paused});
      video.play=async()=>{paused=false;};
      video.pause=()=>{paused=true;};
    }''')
    assert command(page, "toggle")["paused"] is False
    assert command(page, "toggle")["paused"] is True


NOT_INTERESTED_MENU = '''(items) => {
  const more = document.createElement('div');
  more.setAttribute('role', 'button');
  more.id = 'more';
  more.innerHTML = '<svg aria-label="Mais"></svg>';
  more.onclick = () => {
    const menu = document.createElement('div');
    menu.setAttribute('role', 'dialog');
    menu.style.cssText = 'position:fixed;left:650px;top:100px;width:200px;background:white';
    for (const [id, text] of items) {
      const button = document.createElement('button');
      button.id = id;
      button.textContent = text;
      button.onclick = () => { window.pressed = id; menu.remove(); };
      menu.append(button);
    }
    document.body.append(menu);
  };
  document.querySelector('#active').append(more);
}'''


def test_instagram_not_interested_opens_the_menu_and_confirms(page):
    page.evaluate(NOT_INTERESTED_MENU, [["report", "Denunciar"], ["ni", "Não tenho interesse"]])
    assert command(page, "not_interested") == {"ok": True, "advance": True}
    assert page.evaluate("window.pressed") == "ni"
    assert page.evaluate("window.igClicks") == ["more", "ni"]


def test_instagram_not_interested_reports_a_menu_without_the_option(page):
    page.evaluate(NOT_INTERESTED_MENU, [["report", "Denunciar"]])
    result = command(page, "not_interested")
    assert result["ok"] is False and "Não tenho interesse" in result["error"]
    assert page.evaluate("window.pressed") is None


def test_instagram_not_interested_hides_an_ad_with_its_own_menu(page):
    page.evaluate(NOT_INTERESTED_MENU, [["why", "Por que você está vendo esse anúncio?"],
                                        ["hide", "Ocultar anúncio"], ["report", "Denunciar anúncio"]])
    assert command(page, "not_interested") == {"ok": True, "ad": True, "advance": True}
    assert page.evaluate("window.pressed") == "hide"


def add_instagram_reply_button(page, comment_id, mention="@ana "):
    page.evaluate('''([id, mention]) => {
      const row = document.querySelector(`[data-accessible-reels-comment-id="${id}"]`);
      const reply = document.createElement("button");
      reply.id = "reply";
      reply.textContent = "Responder";
      // Instagram fills the field with the author's mention a moment after the click.
      reply.onclick = () => setTimeout(() => { document.querySelector("input").value = mention; }, 200);
      row.append(reply);
    }''', [comment_id, mention])


def test_instagram_reply_types_after_the_mention_and_is_confirmed(page):
    target = command(page, "comments")["comments"][0]
    add_instagram_reply_button(page, target["id"])
    result = command(page, "post_comment", {"text": "Concordo", "replyTo": target["id"], "replyText": target["text"]})
    assert result == {"ok": True}
    assert page.evaluate("window.igTyped") == ["Concordo"]
    clicks = page.evaluate("window.igClicks")
    assert clicks.index("reply") < clicks.index("Publicar")
    assert "@ana Concordo" in page.locator('[role="dialog"]').inner_text()


def test_instagram_reply_keeps_a_draft_that_is_not_a_mention(page):
    target = command(page, "comments")["comments"][0]
    add_instagram_reply_button(page, target["id"], mention="Meu rascunho")
    result = command(page, "post_comment", {"text": "Concordo", "replyTo": target["id"], "replyText": target["text"]})
    assert result["ok"] is False
    assert "não enviado" in result["error"]
    assert page.evaluate("window.igTyped") is None
    assert page.evaluate("document.querySelector('input').value") == "Meu rascunho"


def test_instagram_reply_reports_a_comment_that_disappeared(page):
    result = command(page, "post_comment", {"text": "Concordo", "replyTo": "sumiu", "replyText": "zé: apagado"})
    assert result["ok"] is False
    assert "não está mais disponível" in result["error"]
    assert page.evaluate("window.igTyped") is None


def test_instagram_failed_reply_removes_only_the_mention_so_the_next_comment_works(page):
    target = command(page, "comments")["comments"][0]
    add_instagram_reply_button(page, target["id"])
    page.evaluate('''() => {
      const send = window.__accessibleTransport.runtime.sendMessage;
      window.__accessibleTransport.runtime.sendMessage = async message =>
        message.type === 'accessible-reels-trusted-text'
          ? {ok: false, error: 'A página pediu para digitar um texto diferente do confirmado. Nada foi digitado.'}
          : send(message);
      window.restoreSend = () => { window.__accessibleTransport.runtime.sendMessage = send; };
    }''')
    result = command(page, "post_comment", {"text": "Concordo", "replyTo": target["id"], "replyText": target["text"]})
    assert result["ok"] is False
    assert page.evaluate("document.querySelector('input').value") == ""
    page.evaluate("window.restoreSend()")
    assert command(page, "post_comment", {"text": "Comentário normal"}) == {"ok": True}


INSTAGRAM_THREADED_COMMENTS = '''
  Comentários
  <ul>
    <li id="ana-item"><div><a href="/ana/">ana</a><time>1 min</time><span>Comentário com resposta</span>
      <span>3 curtidas</span><span role="button">Responder</span></div>
      <button id="open-replies" onclick="
        this.insertAdjacentHTML('afterend', '<ul><li><div><a href=&quot;/carla/&quot;>carla</a><time>1 h</time><span>Uma resposta</span></div></li></ul>');
        this.textContent = 'Ocultar respostas';">Ver respostas (1)</button></li>
    <li><div><a href="/bia/">bia</a><time>2 h</time><span>Sem respostas</span></div></li>
  </ul>
  <input placeholder="Adicione um comentário...">
  <button onclick="const e=document.querySelector('input'); const row=document.createElement('div'); row.append(document.createElement('time'), document.createTextNode(e.value)); this.parentElement.append(row); e.value='';">Publicar</button>
  <button onclick="this.parentElement.style.display='none'">Fechar</button>'''


def test_instagram_comments_open_the_replies_and_list_them_under_their_comment(page):
    page.evaluate("html => { document.querySelector('[role=dialog]').innerHTML = html; }", INSTAGRAM_THREADED_COMMENTS)
    comments = command(page, "comments")["comments"]
    # The time and the like count go to their own fields, not into the text.
    assert [item["text"] for item in comments] == [
        "ana: Comentário com resposta", "[Resposta] carla: Uma resposta", "bia: Sem respostas"]
    assert (comments[0]["time"], comments[0]["likes"]) == ("1 min", "3")
    assert page.evaluate("window.igClicks").count("open-replies") == 1


def test_instagram_reply_finds_the_comment_after_its_time_changed(page):
    target = command(page, "comments")["comments"][0]
    add_instagram_reply_button(page, target["id"])
    # "1 h" became "2 h" while the person wrote the answer.
    page.evaluate("document.querySelector('[role=dialog] time').textContent = '2 h'")
    result = command(page, "post_comment", {"text": "Concordo", "replyTo": target["id"], "replyText": target["text"]})
    assert result == {"ok": True}


def test_instagram_reply_ignores_an_id_that_now_marks_another_comment(page):
    ana, bia = command(page, "comments")["comments"]
    add_instagram_reply_button(page, ana["id"])
    # Instagram rebuilt the panel and the id read before is now on another comment.
    page.evaluate('''([a, b]) => {
      const first = document.querySelector(`[data-accessible-reels-comment-id="${a}"]`);
      const second = document.querySelector(`[data-accessible-reels-comment-id="${b}"]`);
      first.setAttribute('data-accessible-reels-comment-id', b);
      second.setAttribute('data-accessible-reels-comment-id', a);
    }''', [ana["id"], bia["id"]])
    result = command(page, "post_comment", {"text": "Concordo", "replyTo": ana["id"], "replyText": ana["text"]})
    assert result == {"ok": True}
    assert "reply" in page.evaluate("window.igClicks")


def test_instagram_reply_does_not_answer_a_comment_that_only_starts_the_same(page):
    result = command(page, "post_comment", {"text": "Concordo", "replyTo": "x", "replyText": "ana: Comentário"})
    assert result["ok"] is False
    assert "não está mais disponível" in result["error"]
    assert page.evaluate("window.igTyped") is None


@pytest.mark.parametrize('text, shown', [
    # Instagram links the mention, so the text arrives in three pieces.
    ('Oi @bia, tudo bem?', 'Oi <a href="/bia/">@bia</a>, tudo bem?'),
    ('Que gato 😂', 'Que gato <img alt="😂" src="data:,">'),
])
def test_instagram_comment_is_confirmed_as_instagram_shows_it(page, text, shown):
    page.evaluate('''shown => {
      [...document.querySelectorAll('[role=dialog] button')].find(b => b.textContent === 'Publicar').onclick = function() {
        const row = document.createElement('div');
        row.innerHTML = `<a href="/eu/">eu</a><time>1 min</time><span>${shown}</span>`;
        this.parentElement.append(row);
        document.querySelector('input').value = '';
      };
    }''', shown)
    assert command(page, "post_comment", {"text": text}) == {"ok": True}


def test_instagram_comment_is_not_confirmed_by_someone_elses_with_the_same_text(page):
    page.evaluate('''() => {
      document.querySelector('[role=dialog] > div span').textContent = 'Concordo';
      // The site accepts the click and empties the field, but never lists this comment.
      [...document.querySelectorAll('[role=dialog] button')].find(b => b.textContent === 'Publicar').onclick =
        () => { document.querySelector('input').value = ''; };
    }''')
    result = command(page, "post_comment", {"text": "Concordo"})
    assert result["ok"] is False
    assert "não foi confirmado" in result["error"]


@pytest.mark.parametrize('counter, notice, ok, expected', [
    ('12', '', False, 'mostra 12 comentários'),
    ('0', '', True, 'none'),
    ('', 'Nenhum comentário ainda. Seja o primeiro.', True, 'none'),
    ('', 'Os comentários foram desativados.', False, 'desativados'),
    ('', '', True, 'unknown'),
])
def test_instagram_empty_comments_say_why_they_are_empty(page, counter, notice, ok, expected):
    page.evaluate('''([counter, notice]) => {
      const dialog = document.querySelector('[role=dialog]');
      dialog.querySelectorAll('div').forEach(row => row.remove());
      dialog.insertAdjacentHTML('afterbegin', `<p>${notice}</p>`);
      // Comentar and its counter in their own action column.
      const button = document.querySelector('[aria-label=Comentar]');
      const column = document.createElement('div');
      button.replaceWith(column);
      column.append(button);
      if (counter) column.insertAdjacentHTML('beforeend', `<span>${counter}</span>`);
    }''', [counter, notice])
    result = command(page, "comments")
    assert result["ok"] is ok, result
    if ok:
        assert (result["comments"], result["empty"]) == ([], expected)
    else:
        assert expected in result["error"]
    assert not page.locator('[role="dialog"]').is_visible()


def test_instagram_like_count_beside_comentar_is_not_taken_for_comments(page):
    page.evaluate('''() => {
      document.querySelectorAll('[role=dialog] div').forEach(row => row.remove());
      document.querySelector('[aria-label=Comentar]').insertAdjacentHTML('afterend', '<span>99</span>');
    }''')
    result = command(page, "comments")
    assert (result["ok"], result["empty"]) == (True, "unknown")


def use_swapping_comment_field(page):
    # Instagram of December 2026: the <input> is replaced by a contenteditable when
    # it receives the focus or a reply starts, and by a new <input> after publishing.
    page.evaluate('''() => {
      const dialog = document.querySelector('[role=dialog]');
      window.swapField = text => {
        const old = dialog.querySelector('input, [contenteditable]');
        if (old.isContentEditable) return old;
        const field = document.createElement('div');
        field.setAttribute('contenteditable', 'true');
        field.setAttribute('role', 'textbox');
        field.setAttribute('aria-label', 'Adicione um comentário...');
        field.setAttribute('aria-placeholder', 'Adicione um comentário...');
        field.style.cssText = 'min-height:25px; white-space:pre-wrap';
        field.textContent = text;
        old.replaceWith(field);
        field.focus();
        return field;
      };
      dialog.querySelector('input').addEventListener('focus', () => swapField(''));
      const post = [...dialog.querySelectorAll('button')].find(e => e.textContent === 'Publicar');
      post.onclick = () => {
        const field = dialog.querySelector('[contenteditable]');
        window.igPublished = (window.igPublished || []).concat(field.innerText);
        const row = document.createElement('div');
        row.append(document.createElement('time'), document.createTextNode(field.innerText));
        dialog.append(row);
        const input = document.createElement('input');
        input.placeholder = 'Adicione um comentário...';
        field.replaceWith(input);
        dialog.querySelector('.reply-notice')?.remove();
      };
    }''')


def add_swapping_reply_button(page, comment_id):
    page.evaluate('''id => {
      const button = document.createElement('button');
      button.textContent = 'Responder';
      button.onclick = () => setTimeout(() => {
        const field = swapField('@ana ');
        const notice = document.createElement('div');
        notice.className = 'reply-notice';
        notice.innerHTML = '<span>Respondendo a ana</span><div role="button"><svg aria-label="Fechar"></svg></div>';
        notice.querySelector('[role=button]').onclick = () => { field.textContent = ''; notice.remove(); };
        field.before(notice);
      }, 150);
      document.querySelector(`[data-accessible-reels-comment-id="${id}"]`).append(button);
    }''', comment_id)


def test_instagram_comment_follows_the_field_replaced_on_focus(page):
    use_swapping_comment_field(page)
    assert command(page, "post_comment", {"text": "Comentário novo"}) == {"ok": True}
    assert page.evaluate("window.igPublished") == ["Comentário novo"]


def test_instagram_reply_is_typed_in_the_field_that_replaced_the_input(page):
    use_swapping_comment_field(page)
    target = command(page, "comments")["comments"][0]
    add_swapping_reply_button(page, target["id"])
    result = command(page, "post_comment", {"text": "Concordo", "replyTo": target["id"], "replyText": target["text"]})
    assert result == {"ok": True}
    assert page.evaluate("window.igPublished") == ["@ana Concordo"]


def test_instagram_draft_in_the_replaced_field_is_kept(page):
    use_swapping_comment_field(page)
    command(page, "comments")
    page.evaluate("swapField('Rascunho')")
    result = command(page, "post_comment", {"text": "Comentário novo"})
    assert result["ok"] is False
    assert "não enviado" in result["error"]
    assert page.locator("[role=dialog] [contenteditable]").text_content() == "Rascunho"
    assert page.evaluate("window.igPublished") is None


def test_instagram_failed_reply_clears_the_mention_of_the_replaced_field(page):
    use_swapping_comment_field(page)
    target = command(page, "comments")["comments"][0]
    add_swapping_reply_button(page, target["id"])
    page.evaluate('''() => {
      const run = document.execCommand.bind(document);
      document.execCommand = (name, ...rest) => name === 'insertText' ? false : run(name, ...rest);
    }''')
    result = command(page, "post_comment", {"text": "Concordo", "replyTo": target["id"], "replyText": target["text"]})
    assert result["ok"] is False
    assert "não aceitou o texto" in result["error"]
    assert page.locator("[role=dialog] [contenteditable]").text_content() == ""
    assert page.evaluate("window.igPublished") is None


def test_instagram_reply_scrolls_to_a_comment_that_is_not_loaded_yet(page):
    # Reopened comments show only the first ones; the others come with the scroll.
    # The age, the likes and the replies changed since the list was read.
    use_swapping_comment_field(page)
    page.evaluate('''() => {
      const dialog = document.querySelector('[role=dialog]');
      const list = document.createElement('div');
      list.style.cssText = 'height:20px; overflow-y:auto';
      const rows = dialog.querySelectorAll('div');
      rows[0].before(list);
      list.append(...rows);
      const add = (id, html) => {
        const row = document.createElement('div');
        row.id = id;
        row.style.minHeight = '50px';
        row.innerHTML = html;
        list.append(row);
      };
      let pages = 0;
      let loading = false;
      list.addEventListener('scroll', () => {
        if (loading || pages === 2 || list.scrollTop + list.clientHeight < list.scrollHeight - 5) return;
        loading = true;
        setTimeout(() => {
          if (++pages === 1) for (let i = 0; i < 4; i++) add('p' + i, `<a>p${i}</a><time>3 h</time><span> Comentário ${i}</span>`);
          else {
            add('zoe', '<a href="/zoe/">zoe</a> <time>2 min</time> <span>Lá embaixo</span> <span>3 curtidas</span> <button>Responder</button> <button>Ver 1 resposta</button>');
            document.querySelector('#zoe button').onclick = () => { window.igReplied = 'zoe'; swapField('@zoe '); };
          }
          loading = false;
        }, 100);
      });
    }''')
    result = command(page, "post_comment", {"text": "Concordo", "replyTo": "antigo",
                                            "replyText": "zoe: Lá embaixo"})
    assert result == {"ok": True}
    assert page.evaluate("window.igReplied") == "zoe"
    assert page.evaluate("window.igPublished") == ["@zoe Concordo"]


def show_placeholder_panel_first(page):
    # The first opening shows an empty panel for a moment, then another one takes its place.
    page.evaluate('''() => {
      const real = document.querySelector('[role=dialog]');
      real.remove();
      document.querySelector('[aria-label=Comentar]').onclick = () => {
        const placeholder = document.createElement('div');
        placeholder.setAttribute('role', 'dialog');
        placeholder.textContent = 'Comentários';
        document.body.append(placeholder);
        setTimeout(() => { placeholder.replaceWith(real); real.style.display = 'block'; }, 400);
      };
    }''')


def test_instagram_comments_are_read_from_the_panel_that_replaced_the_placeholder(page):
    show_placeholder_panel_first(page)
    result = command(page, "comments")
    assert result["ok"] is True
    assert len(result["comments"]) == 2


def test_instagram_comment_uses_the_panel_that_replaced_the_placeholder(page):
    show_placeholder_panel_first(page)
    assert command(page, "post_comment", {"text": "Comentário novo"}) == {"ok": True}


def test_instagram_comments_load_past_the_first_page(page):
    # More comments load only while the space after the last one is in view.
    page.evaluate('''() => {
      const dialog = document.querySelector('[role=dialog]');
      const list = document.createElement('div');
      list.style.cssText = 'height:200px; overflow-y:auto';
      const rows = dialog.querySelectorAll('div');
      rows[0].before(list);
      list.append(...rows);
      const more = document.createElement('p');
      more.style.cssText = 'height:80px; margin:16px 0 0';
      list.append(more);
      let pages = 0;
      new IntersectionObserver((entries, observer) => {
        if (!entries.some(entry => entry.isIntersecting)) return;
        for (let i = 1; i <= 5; i++) {
          const row = document.createElement('div');
          row.style.height = '60px';
          row.innerHTML = `<time>3 h</time><span> Comentário ${pages * 5 + i}</span>`;
          more.before(row);
        }
        if (++pages === 3) { observer.disconnect(); more.remove(); }
      }, {root: list}).observe(more);
    }''')
    result = command(page, "comments")
    assert result["ok"] is True
    assert len(result["comments"]) == 17
