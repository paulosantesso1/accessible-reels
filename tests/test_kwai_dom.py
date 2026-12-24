"""The Kwai page script must answer with the fields ui/app_frame.py reads."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from playwright.sync_api import sync_playwright

from ui.app_frame import MainFrame


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        yield browser
        browser.close()


@pytest.fixture
def page(browser):
    page = browser.new_page(viewport={"width": 900, "height": 700})
    page.route("https://www.kwai.com/**", lambda route: route.fulfill(content_type="text/html", body='''
      <style>video { display:block; width:500px; height:650px }</style>
      <div class="feed-item">
        <a class="author-name" href="/@ana">@ana</a>
        <p class="video-desc">Gato tocando piano</p>
        <video id="active"></video>
      </div>
    '''))
    page.goto("https://www.kwai.com/@ana/video/123")
    page.evaluate('''() => {
      window.__accessibleTransport = {
        storage: {local: {get: async () => ({}), set: async () => {}}},
        runtime: {onMessage: {addListener: handler => window.kwaiListener = handler}}
      };
      window.command = (action, argument) => new Promise(resolve =>
        window.kwaiListener({action, argument}, {}, resolve));
      const video = document.querySelector('video');
      video.testPaused = true;
      Object.defineProperty(video, 'paused', {get: () => video.testPaused});
      Object.defineProperty(video, 'duration', {get: () => video.testDuration, configurable: true});
      video.testDuration = 60;
      video.pause = () => { video.testPaused = true; };
      video.play = async () => { video.testPaused = false; };
      video.volume = 0.5;
    }''')
    page.add_script_tag(content=(
        Path(__file__).resolve().parents[1] / "ui/web_scripts/kwai.js"
    ).read_text(encoding="utf-8"))
    yield page
    page.close()


def command(page, action, argument=None):
    return page.evaluate("([action, argument]) => window.command(action, argument)", [action, argument])


def announce(platform_action, result, active='Kwai'):
    """Feed a page answer to the app and return what it announced."""
    frame = SimpleNamespace(platform_data={'Kwai': {}}, _active_name=active, _restore_fields=Mock(),
                            status=Mock(), dispatch=Mock(), _copy_link=Mock(),
                            _cancel_library=Mock(), _platform_error=Mock(), publish_button=Mock(),
                            _read_player_states=Mock())
    MainFrame._result(frame, 'Kwai', platform_action, None, result)
    return frame


def test_toggle_reports_the_real_paused_state(page):
    playing = command(page, 'toggle')
    paused = command(page, 'toggle')
    assert playing == {'ok': True, 'paused': False}
    assert paused == {'ok': True, 'paused': True}
    assert announce('toggle_playback', paused).status.call_args.args[0] == 'Vídeo pausado.'
    assert announce('toggle_playback', playing).status.call_args.args[0] == 'Reproduzindo vídeo.'


@pytest.mark.parametrize('page_action, app_action, announced', [
    ('author', 'read_author', 'Autor: @ana'),
    ('description', 'read_description', 'Descrição: Gato tocando piano'),
])
def test_author_and_description_reach_the_app(page, page_action, app_action, announced):
    result = command(page, page_action)
    assert result['author'] == '@ana'
    assert result['description'] == 'Gato tocando piano'
    assert result['link'] == 'https://www.kwai.com/@ana/video/123'
    assert announce(app_action, result).status.call_args.args[0] == announced


def test_refresh_info_fills_author_description_and_link(page):
    frame = announce('refresh_info', command(page, 'refresh_info'))
    data = frame.platform_data['Kwai']
    assert {field: data[field] for field in ('author', 'description', 'link')} == {
        'author': '@ana', 'description': 'Gato tocando piano',
        'link': 'https://www.kwai.com/@ana/video/123'}
    frame.status.assert_not_called()


def test_volume_is_a_fraction_announced_as_percent(page):
    result = command(page, 'volume_up')
    assert result == {'ok': True, 'volume': 0.55, 'muted': False}
    assert announce('volume_up', result).status.call_args.args[0] == 'Volume: 55%.'


def test_volume_down_to_zero_mutes(page):
    page.evaluate("document.querySelector('video').volume = 0.05")
    assert command(page, 'volume_down') == {'ok': True, 'volume': 0, 'muted': True}


def test_copy_link_returns_the_link_field(page):
    frame = announce('copy_link', command(page, 'copy_link'))
    frame._copy_link.assert_called_once_with('Kwai', 'https://www.kwai.com/@ana/video/123')


def test_seek_moves_within_the_video(page):
    page.evaluate("document.querySelector('video').currentTime = 10")
    assert command(page, 'seek', 15)['position'] == 25


def test_seek_explains_when_the_duration_is_unknown(page):
    page.evaluate("document.querySelector('video').testDuration = NaN")
    result = command(page, 'seek', 15)
    assert result['ok'] is False
    assert 'ainda não permite' in result['error']


TRANSPORT = '''() => {
  window.__accessibleTransport = {runtime: {onMessage: {addListener: handler => window.kwaiListener = handler}}};
  window.command = (action, argument) => new Promise(resolve =>
    window.kwaiListener({action, argument}, {}, resolve));
}'''
KWAI_SCRIPT = (Path(__file__).resolve().parents[1] / "ui/web_scripts/kwai.js").read_text(encoding="utf-8")

# Layout real da página de vídeo do Kwai: carrossel vertical (Swiper) em que
# as setas trocam o slide e a URL passa a ser a do novo vídeo.
SWIPER_PAGE = '''
  <style>.swiper-slide { height: 650px } video { display:block; width:400px; height:600px }</style>
  <div class="swiper-slide swiper-slide-active" data-path="/@ana/video/1">
    <div class="author-info"><div class="author-name"><div class="name-detail"> ana </div></div>
      <div class="author-desc"><span>Receita de bolo de cen…<span class="more">Mais</span></span></div></div>
    <video></video>
  </div>
  <div class="swiper-slide" data-path="/@bia/video/2">
    <div class="author-info"><div class="author-name"><div class="name-detail">bia</div></div>
      <div class="author-desc"><span>...</span></div></div>
    <video></video>
  </div>
  <script>
    let index = 0;
    const slides = [...document.querySelectorAll('.swiper-slide')];
    document.addEventListener('keydown', event => {
      const next = index + (event.key === 'ArrowDown' ? 1 : event.key === 'ArrowUp' ? -1 : 0);
      if (next < 0 || next >= slides.length || next === index) return;
      index = next;
      window.scrollTo(0, slides[index].offsetTop);
      setTimeout(() => history.replaceState(null, '', slides[index].dataset.path), 100);
    });
  </script>
'''


def open_kwai(browser, path, body):
    page = browser.new_page(viewport={"width": 900, "height": 700})
    page.route("https://www.kwai.com/**", lambda route: route.fulfill(
        content_type="text/html; charset=utf-8", body=body))
    page.goto("https://www.kwai.com" + path)
    page.evaluate(TRANSPORT)
    return page


def test_video_page_reads_the_active_slide_and_follows_the_arrows(browser):
    page = open_kwai(browser, "/@ana/video/1", SWIPER_PAGE)
    try:
        page.add_script_tag(content=KWAI_SCRIPT)
        first = command(page, 'refresh_info')
        assert (first['author'], first['description'], first['link']) == (
            'ana', 'Receita de bolo de cen…', 'https://www.kwai.com/@ana/video/1')
        moved = command(page, 'next')
        assert (moved['author'], moved['description'], moved['link']) == (
            'bia', 'Vídeo sem descrição.', 'https://www.kwai.com/@bia/video/2')
        back = command(page, 'previous')
        assert back['link'] == 'https://www.kwai.com/@ana/video/1'
    finally:
        page.close()


def test_video_page_prefers_the_full_caption_kept_by_the_page(browser):
    page = open_kwai(browser, "/@ana/video/1", SWIPER_PAGE)
    try:
        page.evaluate("""() => {
          document.querySelector('.author-desc').__vue__ = {$props: {descript: 'Receita de bolo de cenoura  fofinho'}};
        }""")
        page.add_script_tag(content=KWAI_SCRIPT)
        assert command(page, 'description')['description'] == 'Receita de bolo de cenoura fofinho'
    finally:
        page.close()


def test_feed_moves_to_the_video_page_of_its_first_video(browser):
    page = open_kwai(browser, "/", '''
      <div class="foryou-content">
        <div class="video-card" id="ad-banner"><span class="name">Anúncio</span></div>
        <div class="video-card" id="5219259130624002176"><span class="name">Ana K</span>
          <span class="content-convert">Gato</span><video></video></div>
      </div>
    ''')
    try:
        page.evaluate("""() => {
          document.getElementById('5219259130624002176').__vue__ = {$props: {item: {kwai_id: 'ana.k'}}};
        }""")
        page.add_script_tag(content=KWAI_SCRIPT)
        page.wait_for_url("https://www.kwai.com/@ana.k/video/5219259130624002176")
    finally:
        page.close()


@pytest.mark.parametrize('action, what', [
    ('toggle_like', 'curtir vídeos'),
    ('toggle_follow', 'seguir perfis'),
    ('post_comment', 'publicar comentários'),
    ('toggle_favorite', 'salvar vídeos'),
])
def test_actions_the_kwai_site_does_not_offer_point_to_the_app(page, action, what):
    page.evaluate("window.clicks = 0; document.addEventListener('click', () => window.clicks++, true)")
    result = command(page, action, {'text': 'oi'} if action == 'post_comment' else None)
    assert result == {'ok': False, 'error': f'O site do Kwai não permite {what}; '
                                            'isso só funciona no aplicativo do Kwai no celular.'}
    # Clicar abriria a janela de login/baixar o app do Kwai.
    assert page.evaluate('window.clicks') == 0
    frame = announce(action, result)
    frame._platform_error.assert_called_once_with('Kwai', result['error'])


def test_other_unknown_actions_fail_with_a_clear_message(page):
    result = command(page, 'not_interested')
    assert result == {'ok': False, 'error': 'Esta ação não está disponível no Kwai.'}


# Busca real do Kwai (/discover/<termo>): cartões .video-card cujo componente
# guarda o vídeo em item; mais cartões aparecem ao rolar #search-content.
SEARCH_PAGE = '''
  <style>#search-content { height: 600px; overflow-y: scroll } .video-card { height: 500px }</style>
  <div id="search-content" class="search-content"><div class="foryou-content"></div></div>
  <script>
    const box = document.querySelector('.foryou-content');
    let added = 0;
    window.addCards = count => {
      for (let i = 0; i < count; i++) {
        added += 1;
        const card = document.createElement('div');
        card.className = 'video-card';
        card.id = String(5200000000000000000n + BigInt(added));
        card.innerHTML = '<span class="name">DOM ' + added + '</span><span class="content-convert">dom</span>';
        card.__vue__ = {$props: {item: {
          photo_id_str: card.id, kwai_id: added === 2 ? 'bad handle!' : 'chef' + added,
          user_name: added === 3 ? '' : 'Chef ' + added,
          caption: added === 4 ? '...' : 'Receita &amp; dica ' + added
        }}};
        box.appendChild(card);
      }
    };
    addCards(3);
    const banner = document.createElement('div');
    banner.className = 'video-card'; banner.id = 'ad-banner';
    box.prepend(banner);
    document.getElementById('search-content').addEventListener('scroll', () => {
      if (added < 12) setTimeout(() => addCards(3), 50);
    });
  </script>
'''


def test_search_collects_kwai_cards_and_scrolls_for_more(browser):
    page = open_kwai(browser, "/discover/receita", SEARCH_PAGE)
    try:
        page.add_script_tag(content=KWAI_SCRIPT)
        result = command(page, 'collect_search_results')
        assert result['ok'] is True
        results = result['results']
        assert len(results) >= 6
        assert results[0] == {'url': 'https://www.kwai.com/@chef1/video/5200000000000000001',
                              'author': 'Chef 1', 'description': 'Receita & dica 1'}
        # Um @ inválido vira um @ neutro (o Kwai abre o vídeo pelo id).
        assert results[1]['url'] == 'https://www.kwai.com/@kwai/video/5200000000000000002'
        # Sem nome, usa o @; legenda só com "..." fica vazia para o app usar o padrão.
        assert results[2]['author'] == '@chef3'
        assert results[3]['description'] == ''
        assert len({item['url'] for item in results}) == len(results)
    finally:
        page.close()


def test_search_results_reach_the_app_list(browser):
    page = open_kwai(browser, "/discover/receita", SEARCH_PAGE)
    try:
        page.add_script_tag(content=KWAI_SCRIPT)
        # Outra rede em foco: só a lista guardada do Kwai importa aqui.
        frame = announce('collect_search_results', command(page, 'collect_search_results'), active='TikTok')
        listed = frame.platform_data['Kwai']['results']
        assert listed[0].url == 'https://www.kwai.com/@chef1/video/5200000000000000001'
        assert listed[3].description == 'Vídeo do Kwai'
    finally:
        page.close()


def test_profile_lists_the_videos_kept_by_the_page(browser):
    page = open_kwai(browser, "/@chef", '<div class="video-boxs"><div class="video-content">x</div></div>')
    try:
        page.evaluate("""() => {
          document.querySelector('.video-boxs').__vue__ = {$props: {feedsData: [
            {photo_id_str: '5204340953390385397', kwai_id: 'chef', user_name: 'Chef',
             caption: 'Epis&oacute;dio 3: bolo'},
            {photo_id_str: 'sem-id', kwai_id: 'chef', user_name: 'Chef', caption: 'x'},
            {photo_id_str: '5201526200170932589', kwai_id: 'chef', user_name: 'Chef', caption: 'Frango'},
          ]}};
        }""")
        page.add_script_tag(content=KWAI_SCRIPT)
        result = command(page, 'collect_search_results', 'profile')
        assert result['results'] == [
            {'url': 'https://www.kwai.com/@chef/video/5204340953390385397', 'author': 'Chef',
             'description': 'Episódio 3: bolo'},
            {'url': 'https://www.kwai.com/@chef/video/5201526200170932589', 'author': 'Chef',
             'description': 'Frango'},
        ]
    finally:
        page.close()


def test_video_page_reports_the_author_profile(browser):
    page = open_kwai(browser, "/@ana/video/1", SWIPER_PAGE)
    try:
        page.evaluate("""() => {
          const action = document.createElement('div');
          action.className = 'action';
          action.__vue__ = {$props: {item: {kwai_id: 'ana.k', comment_count: 0}}};
          document.querySelector('.swiper-slide-active').appendChild(action);
        }""")
        page.add_script_tag(content=KWAI_SCRIPT)
        frame = announce('refresh_info', command(page, 'refresh_info'))
        assert frame.platform_data['Kwai']['profile_url'] == 'https://www.kwai.com/@ana.k'
    finally:
        page.close()


# Gaveta de comentários da página de vídeo: fechada (comment-nowidth) até o
# segundo botão da coluna de ações ser clicado; a lista fica em commentsList.
COMMENTS_PAGE = '''
  <style>video { display:block; width:400px; height:600px }</style>
  <div class="swiper-slide swiper-slide-active">
    <div class="action"><div class="video-action">
      <div class="common like"></div><div class="common comment"></div></div></div>
    <div class="author-info"><div class="name-detail">ana</div></div>
    <video></video>
    <div class="video-draw comment-nowidth"><div class="comment drawer"><div class="comment-bottom">
      <div class="content-comment"></div></div></div></div>
  </div>
'''


def open_comments_page(browser, count, comments):
    page = open_kwai(browser, "/@ana/video/1", COMMENTS_PAGE)
    page.evaluate("""([count, comments]) => {
      document.querySelector('.action').__vue__ = {$props: {item: {kwai_id: 'ana', comment_count: count}}};
      const box = document.querySelector('.content-comment');
      box.__vue__ = {$props: {commentsList: []}};
      document.querySelector('.comment').addEventListener('click', () => {
        document.querySelector('.video-draw').className = 'video-draw comment-width';
        setTimeout(() => { box.__vue__.$props.commentsList = comments; }, 200);
      });
    }""", [count, comments])
    page.add_script_tag(content=KWAI_SCRIPT)
    return page


def test_comments_open_the_drawer_and_reach_the_app(browser):
    page = open_comments_page(browser, 2, [
        {'commentId': '11', 'userName': 'Bia', 'content': 'Que delícia &lt;3'},
        {'commentId': '12', 'userName': '', 'content': ' Amei   a receita '},
    ])
    try:
        result = command(page, 'comments')
        assert result == {'ok': True, 'comments': [
            {'id': '11', 'text': 'Bia: Que delícia <3'},
            {'id': '12', 'text': 'Amei a receita'},
        ]}
        assert page.evaluate("document.querySelector('.video-draw').className") == 'video-draw comment-width'
    finally:
        page.close()


def test_comments_carry_the_time_and_likes_when_the_list_has_them(browser):
    page = open_comments_page(browser, 2, [
        {'commentId': '11', 'userName': 'Bia', 'content': 'Amei', 'timestamp': 1797249600000, 'likedCount': 0},
        {'commentId': '12', 'userName': 'Caio', 'content': 'Boa'},
    ])
    try:
        comments = command(page, 'comments')['comments']
        assert comments == [
            {'id': '11', 'text': 'Bia: Amei', 'time': 1797249600000, 'likes': 0},
            {'id': '12', 'text': 'Caio: Boa'},
        ]
    finally:
        page.close()


def test_comments_the_site_hides_point_to_the_app(browser):
    page = open_comments_page(browser, 506, [])
    try:
        result = command(page, 'comments')
        assert result == {'ok': False, 'error': 'O site do Kwai não mostrou os comentários deste vídeo; '
                                                'hoje eles só aparecem no aplicativo do Kwai no celular.'}
    finally:
        page.close()


def test_video_without_comments_returns_an_empty_list(browser):
    page = open_comments_page(browser, 0, [])
    try:
        # The counter says zero, so the empty list is the video's own.
        assert command(page, 'comments') == {'ok': True, 'comments': [], 'empty': 'none'}
    finally:
        page.close()
