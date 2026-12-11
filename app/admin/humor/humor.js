(() => {
  'use strict';
  const base = '/api/admin/humor';
  const managing = document.body.dataset.manage === 'true';
  const items = document.getElementById('humor-items');
  const status = document.getElementById('humor-load-status');
  const more = document.getElementById('humor-more');
  const form = document.getElementById('humor-form');
  const message = document.getElementById('humor-form-status');
  const date = new Intl.DateTimeFormat('ru-RU', {dateStyle:'long', timeStyle:'short'});
  let next = null, loading = false, first = true, epoch = 0;
  const make = (tag, text, cls) => {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    if (cls) node.className = cls;
    return node;
  };
  async function request(url, options = {}) {
    const response = await fetch(url, {cache:'no-store', ...options,
      headers:{'X-Requested-With':'OSK-Map', ...options.headers}});
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      throw new Error(data.error || (response.status === 413 ? 'Файл слишком большой.' : 'Не удалось выполнить действие.'));
    }
    return response.json();
  }
  const nearbyVideo = 'IntersectionObserver' in window ? new IntersectionObserver(entries => {
    for (const {target, isIntersecting} of entries) {
      if (!isIntersecting) continue;
      nearbyVideo.unobserve(target);
      target.preload = 'metadata';
    }
  }, {rootMargin:'160px'}) : null;

  function videoCard(post) {
    const player = make('div', null, 'humor-video-player');
    const stage = make('div', null, 'humor-video-stage');
    const video = make('video', null, 'humor-video');
    const controls = make('div', null, 'humor-video-actions');
    const full = make('button', 'На весь экран');
    const message = make('span', null, 'humor-note');
    full.type = 'button';
    message.setAttribute('role','status');
    video.controls = true;
    video.playsInline = true;
    video.preload = nearbyVideo ? 'none' : 'metadata';
    video.setAttribute('aria-label', post.title || 'Ролик к публикации');
    video.addEventListener('loadedmetadata', () => {
      if (video.videoWidth && video.videoHeight) video.dataset.frameReady = 'true';
    });
    video.addEventListener('play', () => {
      for (const other of items.querySelectorAll('video')) if (other !== video) other.pause();
    });
    video.addEventListener('error', () => {
      nearbyVideo?.unobserve(video);
      player.replaceWith(make('p', 'Ролик не удалось открыть.', 'humor-note'));
    }, {once:true});
    const fullscreen = document.fullscreenEnabled && typeof video.requestFullscreen === 'function';
    const safariFullscreen = typeof video.webkitEnterFullscreen === 'function';
    full.hidden = !fullscreen && !safariFullscreen;
    full.addEventListener('click', async () => {
      message.textContent = '';
      try {
        if (fullscreen) await video.requestFullscreen();
        else if (safariFullscreen) video.webkitEnterFullscreen();
      } catch {
        message.textContent = 'Не удалось развернуть. Сначала запусти ролик и попробуй снова.';
      }
    });
    stage.append(video);
    controls.append(full, message);
    player.append(stage, controls);
    video.src = post.media.url;
    nearbyVideo?.observe(video);
    return player;
  }

  function card(post) {
    const node = make('article', null, 'humor-post');
    const when = date.format(new Date(post.published || post.created));
    node.append(make('p', (managing ? (post.published ? 'Опубликовано · ' : 'Черновик · ') : '') + when, 'humor-meta'));
    if (post.title) node.append(make('h2', post.title));
    if (post.body) node.append(make('p', post.body, 'humor-copy'));
    if (post.media) {
      if (post.media.mime.startsWith('video/')) {
        node.append(videoCard(post));
      } else {
        const image = make('img', null, 'humor-media');
        image.alt = post.title || 'Изображение к публикации';
        image.loading = 'lazy'; image.decoding = 'async'; image.src = post.media.url;
        image.addEventListener('error', () => image.replaceWith(make('p', 'Файл не удалось открыть.', 'humor-note')), {once:true});
        node.append(image);
      }
    }
    if (managing) {
      const actions = make('div', null, 'humor-actions');
      const toggle = make('button', post.published ? 'Убрать из ленты' : 'Опубликовать');
      toggle.type = 'button';
      toggle.addEventListener('click', async () => {
        toggle.disabled = true;
        try {
          await request(`${base}/${post.id}/visibility`, {method:'POST',
            headers:{'Content-Type':'application/json'}, body:JSON.stringify({published:!post.published})});
          const changed = !post.published;
          message.classList.remove('humor-error');
          await load(true);
          message.textContent = changed ? 'Добавлено в приватную ленту.' : 'Публикация перемещена в черновики.';
        } catch (error) {
          message.textContent = error.message;
          message.classList.add('humor-error');
        } finally {toggle.disabled = false;}
      });
      actions.append(toggle); node.append(actions);
    }
    return node;
  }
  async function load(reset = false) {
    if (!reset && (loading || (!first && !next))) return;
    if (reset) {
      first = true; next = null;
      for (const video of items.querySelectorAll('video')) nearbyVideo?.unobserve(video);
      items.replaceChildren();
    }
    const token = ++epoch;
    loading = true;
    const params = new URLSearchParams();
    if (managing) params.set('manage', '1');
    if (next) {
      params.set('before', next.before);
      if (next.at) params.set('at', next.at);
    }
    more.disabled = true;
    status.textContent = 'Загружаем…';
    status.classList.remove('humor-error');
    try {
      const data = await request(base + '?' + params);
      if (token !== epoch) return;
      items.append(...data.posts.map(card));
      status.textContent = items.children.length ? '' : managing
        ? 'Публикаций пока нет. Создай первую выше.' : 'Пока нет публикаций.';
      next = data.next;
      first = false;
      more.hidden = !next;
    } catch (error) {
      if (token !== epoch) return;
      status.textContent = error.message; status.classList.add('humor-error'); more.textContent = 'Повторить'; more.hidden = false;
    } finally {if (token === epoch) {loading = false; more.disabled = false;}}
  }
  more.addEventListener('click', () => {more.textContent = 'Показать ещё'; load();});
  if ('IntersectionObserver' in window && !managing) {
    new IntersectionObserver(entries => {
      if (next && entries.some(e => e.isIntersecting)) load();
    }, {rootMargin:'320px'}).observe(more);
  }
  if (form) form.addEventListener('submit', async event => {
    event.preventDefault();
    const publish = event.submitter?.dataset.publish || 'false';
    const data = new FormData(form);
    const file = form.elements.media.files[0];
    message.classList.remove('humor-error');
    if (file?.size > 64*1024**2) {
      message.textContent = 'Файл больше 64 МБ.'; message.classList.add('humor-error'); return;
    }
    data.set('publish', publish);
    const buttons = form.querySelectorAll('button[type=submit]');
    buttons.forEach(b => b.disabled = true);
    message.textContent = file ? 'Загружаем файл…' : 'Сохраняем…';
    try {
      await request(base, {method:'POST', body:data});
      form.reset();
      await load(true);
      message.textContent = publish === 'true' ? 'Опубликовано в приватной ленте.' : 'Черновик сохранён.';
    } catch (error) {
      message.textContent = error.message; message.classList.add('humor-error');
    } finally {buttons.forEach(b => b.disabled = false);}
  });
  load();
})();
