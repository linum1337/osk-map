(async () => {
  'use strict';
  const byId = (id) => document.getElementById(id),
    makeElement = (tag, text, cls) => {
      const el = document.createElement(tag);
      if (text !== undefined) el.textContent = text;
      if (cls) el.className = cls;
      return el;
    };
  let course,
    beginnerGuide,
    progressState = { completed: [] },
    // Не менять формат ключа: он привязывает уже сохранённые отметки к версии курса и пользователю.
    storageKey = '',
    activeSectionId = '';

  // Каркас курса: уведомление и урок остаются в одной колонке, рядом с меню.
  const lessonContent = byId('lesson-content');
  const continuous = lessonContent.closest('.course-page').dataset.layout === 'continuous';
  const pricePolicy = makeElement('aside', undefined, 'beginner-click');
  pricePolicy.setAttribute('aria-label', 'Правило согласования ОСК');
  pricePolicy.append(
    makeElement('strong', 'До одобрения руководителя цену клиенту не называем и ценовое КП не отправляем. '),
    document.createTextNode('Цену и условия поставки согласуй в чате компании Битрикс24. '),
    makeLink('/training/#bitrix-work', 'Правило и примеры'),
  );
  const mainColumn = makeElement('div', undefined, 'course-main-column');
  lessonContent.before(mainColumn);
  mainColumn.append(pricePolicy, lessonContent);
  lessonContent.removeAttribute('aria-live');

  // Подсказки: одно всплывающее окно на страницу. При смене урока оно закрывается.
  const tooltip = makeElement('div', undefined, 'course-term-tooltip');
  tooltip.id = 'course-term-tooltip';
  tooltip.setAttribute('role', 'tooltip');
  tooltip.hidden = true;
  document.body.append(tooltip);
  let activeTermButton = null,
    isTooltipPinned = false,
    termCloseTimer;

  // Небольшая задержка позволяет перейти указателем с кнопки на окно подсказки.
  function scheduleTooltipClose() {
    clearTimeout(termCloseTimer);
    termCloseTimer = setTimeout(() => {
      if (!isTooltipPinned && document.activeElement !== activeTermButton) closeTooltip();
    }, 140);
  }
  function closeTooltip() {
    clearTimeout(termCloseTimer);
    if (activeTermButton) activeTermButton.removeAttribute('aria-describedby');
    activeTermButton = null;
    isTooltipPinned = false;
    tooltip.hidden = true;
  }
  function positionTooltip() {
    if (!activeTermButton?.isConnected) {
      closeTooltip();
      return;
    }
    const pin = activeTermButton.getBoundingClientRect();
    if (pin.bottom < 44 || pin.top > innerHeight) {
      closeTooltip();
      return;
    }
    const box = tooltip.getBoundingClientRect();
    const top =
      pin.bottom + box.height + 10 > innerHeight && pin.top - box.height - 8 > 44
        ? pin.top - box.height - 8
        : Math.min(innerHeight - box.height - 8, pin.bottom + 8);
    tooltip.style.top = Math.max(48, top) + 'px';
    tooltip.style.left =
      Math.max(8, Math.min(innerWidth - box.width - 8, pin.left + (pin.width - box.width) / 2)) + 'px';
  }
  function openTooltip(button) {
    clearTimeout(termCloseTimer);
    if (activeTermButton !== button) {
      closeTooltip();
      activeTermButton = button;
    }
    tooltip.textContent = button.dataset.definition;
    tooltip.hidden = false;
    button.setAttribute('aria-describedby', tooltip.id);
    positionTooltip();
  }
  function makeTermHint(label, definition) {
    const pair = makeElement('span', undefined, 'course-term');
    const help = makeElement('button', '?', 'course-term-help');
    help.type = 'button';
    help.setAttribute('aria-label', 'Что значит «' + label + '»');
    help.dataset.definition = definition;
    help.addEventListener('pointerenter', (e) => {
      if (e.pointerType !== 'touch' && !isTooltipPinned) openTooltip(help);
    });
    help.addEventListener('pointerleave', () => {
      if (activeTermButton === help && !isTooltipPinned && document.activeElement !== help)
        scheduleTooltipClose();
    });
    help.addEventListener('focus', () => openTooltip(help));
    help.addEventListener('blur', () => {
      if (activeTermButton === help) closeTooltip();
    });
    help.addEventListener('click', () => {
      if (activeTermButton === help && isTooltipPinned) closeTooltip();
      else {
        openTooltip(help);
        isTooltipPinned = true;
      }
    });
    pair.append(makeElement('span', label), help);
    return pair;
  }
  tooltip.addEventListener('pointerenter', () => clearTimeout(termCloseTimer));
  tooltip.addEventListener('pointerleave', () => {
    if (!isTooltipPinned) scheduleTooltipClose();
  });
  document.addEventListener('pointerdown', (e) => {
    if (activeTermButton && e.target !== activeTermButton && !tooltip.contains(e.target)) closeTooltip();
  });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && activeTermButton) {
      closeTooltip();
      e.preventDefault();
    }
  });
  window.addEventListener('resize', () => {
    if (activeTermButton) positionTooltip();
  });
  window.addEventListener(
    'scroll',
    () => {
      if (activeTermButton) positionTooltip();
    },
    { passive: true },
  );
  function decorateTerms(scope) {
    const entries = course.handbook?.terms;
    if (!entries?.length) return;
    const termDefinitions = new Map(
      entries.map(([name, meaning]) => [name.toLocaleLowerCase('ru'), meaning]),
    );

    // В данных хранится основная форма термина. Здесь перечислены формы, встречающиеся в уроках.
    const forms = {
      'оптика': ['оптику', 'оптикой'],
      'воздушка': ['воздушку', 'воздушки'],
      'дроп': ['дропа', 'дропом'],
      'строительная длина': ['строительную длину', 'строительной длины'],
      'задувка': ['задувкой', 'задувку'],
      'сварка': ['сварки', 'сварок', 'сварку'],
      'кассета': ['кассеты', 'кассетой', 'кассету', 'кассет'],
      'гильза': ['гильзы', 'гильз', 'гильзу', 'гильзами'],
      'ввод': ['вводы', 'вводов'],
      'пигтейл': ['пигтейлы', 'пигтейлов', 'пигтейлом', 'пигтейлами'],
      'патч-корд': ['патч-корды', 'патч-кордов', 'патч-кордом'],
      'адаптер': ['адаптеры', 'адаптеров', 'адаптером', 'адаптерами'],
      'шестёрка': ['шестёрку', 'шестёрки'],
      'витуха': ['витуху', 'витухой'],
      'анкер': ['анкеры', 'анкеров'],
      'пролёт': ['пролёты', 'пролётов', 'пролёта'],
      'ведомость узлов': ['ведомости узлов'],
      'восьмёрка': ['восьмёрку', 'восьмёрки'],
      'броня': ['брони', 'бронёй', 'броне'],
      'райзер': ['райзера', 'райзером'],
    };
    const canonicalTermByForm = new Map([...termDefinitions.keys()].map((key) => [key, key]));
    for (const [key, variants] of Object.entries(forms))
      if (termDefinitions.has(key)) {
        for (const variant of variants) canonicalTermByForm.set(variant, key);
      }
    const escapeRegExp = (value) => value.replace(/[.*+?^${}()|[\]\\]/g, (letter) => '\\' + letter);
    const alternatives = [...canonicalTermByForm.keys()]
      .sort((a, b) => b.length - a.length)
      .map(escapeRegExp)
      .join('|');
    const pattern = new RegExp(String.raw`(^|[^\p{L}\p{N}_])(${alternatives})(?![\p{L}\p{N}_])`, 'giu');

    // В тексте помечаем только первое употребление, не трогаем тесты и ссылки.
    const seen = new Set();
    for (const p of scope.querySelectorAll('p,li')) {
      if (p.closest('.course-word-bank,.sources,.photo-credit,.quiz-question')) continue;
      for (const n of [...p.childNodes]) {
        if (n.nodeType !== Node.TEXT_NODE) continue;
        const value = n.textContent;
        let pos = 0,
          changed = false;
        const fragment = document.createDocumentFragment();
        for (const match of value.matchAll(pattern)) {
          const key = canonicalTermByForm.get(match[2].toLocaleLowerCase('ru'));
          if (!termDefinitions.has(key) || seen.has(key)) continue;
          seen.add(key);
          const offset = match.index + match[1].length;
          fragment.append(value.slice(pos, offset), makeTermHint(match[2], termDefinitions.get(key)));
          pos = offset + match[2].length;
          changed = true;
        }
        if (changed) {
          fragment.append(value.slice(pos));
          n.replaceWith(fragment);
        }
      }
    }
  }

  // Меню: на узком экране открывается по нажатию, на широком видно сразу.
  const sidebar = document.querySelector('.course-sidebar');
  const coursePage = sidebar.closest('.course-page');
  coursePage.classList.add('training-course-menu');
  if (!sidebar.querySelector('h2')) sidebar.prepend(makeElement('h2', 'Содержание курса'));
  const back = coursePage.querySelector('.course-heading a.back');
  if (back) {
    const breadcrumb = makeElement('nav', undefined, 'training-breadcrumbs');
    breadcrumb.setAttribute('aria-label', 'Путь по обучению');
    breadcrumb.append(
      makeLink('/training/', '← Обучение ОСК'),
      makeLink('/training/#product-course-title', 'Все курсы'),
    );
    back.replaceWith(breadcrumb);
  }
  const outline = makeElement('details', undefined, 'course-outline');
  outline.append(makeElement('summary', 'Содержание курса и прогресс'), ...sidebar.childNodes);
  sidebar.append(outline);
  const groupPreferences = new Map();
  const mobileViewport = window.matchMedia('(max-width:760px)');
  const updateOutline = () => {
    outline.open = !mobileViewport.matches;
  };
  updateOutline();
  mobileViewport.addEventListener?.('change', updateOutline);

  // Прогресс локальный: при отключённом хранилище обучение всё равно работает.
  function saveProgress() {
    try {
      localStorage.setItem(storageKey, JSON.stringify(progressState));
    } catch {}
  }
  function makeLink(href, text, cls, stayOnPage = false) {
    const el = makeElement('a', text, cls);
    el.href = href;
    // Cross-references keep the reader's place. The table of contents still scrolls this page.
    if (continuous && !stayOnPage && (href.startsWith('#') || href === '/training/#bitrix-work')) {
      el.target = '_blank';
      el.rel = 'noopener noreferrer';
      el.title = 'Откроется в новой вкладке';
    }
    return el;
  }

  // Конструкторы материалов из JSON. Текст вставляется как текст, а не как HTML.
  function makeTable(data) {
    const wrap = makeElement('div', undefined, 'table-wrap'),
      t = makeElement('table'),
      thead = makeElement('thead'),
      row = makeElement('tr');
    data.heads.forEach((x) => row.append(makeElement('th', x)));
    thead.append(row);
    const body = makeElement('tbody');
    data.rows.forEach((values) => {
      const r = makeElement('tr');
      values.forEach((x, i) => {
        const cell = makeElement('td', x);
        cell.dataset.label = data.heads[i];
        r.append(cell);
      });
      body.append(r);
    });
    t.append(thead, body);
    wrap.append(t);
    return wrap;
  }
  function makeFlowDiagram(parts) {
    const figure = makeElement('figure', undefined, 'course-diagram'),
      chain = makeElement('div', undefined, 'link-diagram');
    parts.forEach(([title, text]) => {
      const part = makeElement('div');
      part.append(makeElement('strong', title), makeElement('span', text));
      chain.append(part);
    });
    figure.append(chain);
    return figure;
  }
  function appendMaterialBlocks(values, parent = lessonContent) {
    values.forEach((b) => {
      const section = makeElement('section');
      section.append(makeElement('h3', b.title));
      b.paragraphs.forEach((p) => section.append(makeElement('p', p)));
      if (b.diagram) section.append(makeBuiltInDiagram(b.diagram));
      if (b.flow) section.append(makeFlowDiagram(b.flow));
      if (b.image) section.append(makeIllustration(b.image));
      if (b.items) {
        const list = makeElement('ul');
        b.items.forEach((x) => list.append(makeElement('li', x)));
        section.append(list);
      }
      if (b.table) section.append(makeTable(b.table));
      if (b.note) section.append(makeElement('p', b.note, 'note'));
      parent.append(section);
    });
  }
  function makeIllustration(data) {
    const figure = makeElement(
        'figure',
        undefined,
        'lesson-photo' + (data.src.endsWith('.svg') ? ' lesson-schematic' : ''),
      ),
      img = makeElement('img'),
      caption = makeElement('figcaption');
    if (data.originalUrl) {
      // The portal already has a catalogue copy; the original is opened only on request.
      img.addEventListener('error', () => {
        img.hidden = true;
        caption.prepend(makeElement('p', 'Изображение не загрузилось. Попробуй открыть его крупнее.'));
      });
    }
    img.src = data.src;
    img.alt = data.alt;
    img.loading = 'lazy';
    img.decoding = 'async';
    const markers = (Array.isArray(data.markers) ? data.markers : []).filter((marker) =>
      Number.isFinite(marker.x) && marker.x >= 0 && marker.x <= 100 &&
      Number.isFinite(marker.y) && marker.y >= 0 && marker.y <= 100 && marker.label,
    );
    let visual = img;
    if (markers.length) {
      const stage = makeElement('div', undefined, 'lesson-photo-stage');
      stage.append(img);
      markers.forEach((marker, index) => {
        const point = makeElement('span', String(index + 1), 'lesson-photo-marker');
        point.setAttribute('aria-hidden', 'true');
        point.style.left = marker.x + '%';
        point.style.top = marker.y + '%';
        stage.append(point);
      });
      visual = stage;
    }
    if (data.title) caption.append(makeElement('h4', data.title, 'lesson-photo-title'));
    if (data.caption) caption.append(makeElement('p', data.caption));
    if (markers.length) {
      const legend = makeElement('ol', undefined, 'lesson-photo-legend');
      markers.forEach((marker) => legend.append(makeElement('li', marker.label)));
      caption.append(legend, externalLink(data.src, 'Открыть фото крупнее', 'diagram-full-size'));
    }
    // Keep source metadata for maintenance but show only the portal's enlargement link when requested.
    if (course.displaySources === false) {
      caption.append(externalLink(data.src, 'Открыть рисунок крупнее', 'diagram-full-size'));
      figure.append(visual, caption);
      return figure;
    }
    if (data.src.endsWith('.svg')) {
      const larger = makeLink(data.src, 'Открыть схему крупнее');
      larger.target = '_blank';
      larger.rel = 'noopener';
      larger.className = 'diagram-full-size';
      caption.append(larger);
    }
    const credit = makeElement('p', undefined, 'photo-credit');
    if (data.credit) {
      credit.textContent = data.credit;
      for (const [url, label] of [
        [data.sourceUrl, 'Карточка производителя'],
        [data.originalUrl, 'Открыть рисунок крупнее'],
        [data.specification, data.specificationLabel || 'Спецификация ДПТ-П (PDF)'],
      ]) {
        if (url) credit.append(' · ', externalLink(url, label));
      }
    }
    else {
      credit.append(
        document.createTextNode('Фото: ' + data.author + ' · '),
        makeLink(data.sourceUrl, 'Источник'),
        document.createTextNode(' · '),
        makeLink(data.licenseUrl, data.license),
        document.createTextNode('. ' + data.changes),
      );
      credit.querySelectorAll('a').forEach((a) => {
        a.target = '_blank';
        a.rel = 'noopener noreferrer';
      });
    }
    caption.append(credit);
    figure.append(visual, caption);
    return figure;
  }
  function makeIllustrations(data) {
    return data.preceding ? [makeIllustration(data.preceding), makeIllustration(data)] : [makeIllustration(data)];
  }

  function externalLink(url, text, className) {
    const link = makeLink(url, text, className);
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    return link;
  }

  function makeBuiltInDiagram(kind) {
    const figure = makeElement('figure', undefined, 'course-diagram');
    if (kind === 'link') {
      const chain = makeElement('div', undefined, 'link-diagram');
      for (const [label, text] of [
        ['Передатчик', 'Электрический сигнал в оптический'],
        ['Кабельная линия', 'Кабель, сварки и соединения'],
        ['Приёмник', 'Оптический сигнал в электрический'],
      ]) {
        const part = makeElement('div');
        part.append(makeElement('strong', label), makeElement('span', text));
        chain.append(part);
      }
      figure.append(
        chain,
        makeElement(
          'figcaption',
          'Каждый элемент влияет на результат. Скорость передачи зависит от оборудования и параметров линии.',
        ),
      );
      return figure;
    }
    const wrap = makeElement('div', undefined, 'cross-diagram'),
      ns = 'http://www.w3.org/2000/svg',
      svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('viewBox', '0 0 300 300');
    svg.setAttribute('role', 'img');
    svg.setAttribute(
      'aria-label',
      'Условное сечение многомодульного кабеля: оболочка, защитные слои, модули с волокнами и центральный силовой элемент',
    );
    function circle(cx, cy, r, fill) {
      const c = document.createElementNS(ns, 'circle');
      for (const [k, v] of Object.entries({ cx, cy, r, fill })) c.setAttribute(k, v);
      svg.append(c);
    }
    circle(150, 150, 142, '#21394e');
    circle(150, 150, 121, '#aebcca');
    circle(150, 150, 103, '#eaf1f6');
    circle(150, 150, 24, '#648db4');
    for (let i = 0; i < 6; i++) {
      let a = (i * Math.PI) / 3,
        x = 150 + 65 * Math.cos(a),
        y = 150 + 65 * Math.sin(a);
      circle(x, y, 25, ['#5482bd', '#58a694', '#d6a351', '#b382aa', '#7499ab', '#c87d69'][i]);
      circle(x, y, 18, '#fff');
      for (let j = 0; j < 4; j++) {
        let t = (j * Math.PI) / 2;
        circle(
          x + 8 * Math.cos(t),
          y + 8 * Math.sin(t),
          3.5,
          ['#2066ba', '#da8b36', '#4b9378', '#a16ca9'][j],
        );
      }
    }
    for (const [n, x, y, color] of [
      [1, 150, 23, '#fff'],
      [2, 150, 47, '#21394e'],
      [3, 215, 155, '#21394e'],
      [4, 150, 155, '#fff'],
    ]) {
      const text = document.createElementNS(ns, 'text');
      text.setAttribute('x', x);
      text.setAttribute('y', y);
      text.setAttribute('fill', color);
      text.setAttribute('font-size', '15');
      text.setAttribute('font-weight', '700');
      text.setAttribute('text-anchor', 'middle');
      text.textContent = n;
      svg.append(text);
    }
    const list = makeElement('ol');
    for (const text of [
      'Наружная оболочка',
      'Защитные слои: зависят от конструкции',
      'Оптические модули с волокнами',
      'Центральный силовой элемент',
    ])
      list.append(makeElement('li', text));
    wrap.append(svg, list);
    figure.append(
      wrap,
      makeElement(
        'figcaption',
        'Учебная схема без масштаба и привязки к конкретной марке. Состав слоёв проверяют по спецификации.',
      ),
    );
    return figure;
  }
  function appendPractice(value, parent = lessonContent, title = 'Попробуйте самостоятельно') {
    const section = makeElement('section', undefined, 'practice');
    section.append(makeElement('h3', title), makeElement('p', value.task));
    const details = makeElement('details'),
      summary = makeElement('summary', 'Сравнить с разбором');
    details.append(
      summary,
      makeElement('p', value.answer),
      makeElement('h4', 'Что должно быть в вашем ответе'),
    );
    const list = makeElement('ul');
    value.criteria.forEach((x) => list.append(makeElement('li', x)));
    details.append(list);
    section.append(details);
    parent.append(section);
  }

  // Начальная страница: вводная часть, разбор заявки и словарь курса.
  function renderHandbookStart(data, target, guided = false) {
    const top = makeElement('header', undefined, 'course-handbook-intro');
    top.append(
      makeElement('div', 'СТАРТ ДЛЯ НОВИЧКА', 'lesson-kicker'),
      makeElement('h2', 'С чего начать'),
      makeElement('p', data.intro, 'lesson-goal'),
    );
    if (!guided) {
      const actions = makeElement('nav', undefined, 'course-start-actions');
      actions.setAttribute('aria-label', 'Быстрые переходы курса');
      actions.append(
        makeLink('#' + course.lessons[0].id, 'Начать первый урок', 'primary'),
        makeLink('#cases', 'Кейсы'),
        makeLink('#memos', 'Памятки'),
      );
      top.append(actions);
    }
    target.append(top);
    const pictures = makeIllustrations(data.image);
    pictures.forEach((picture) => picture.classList.add('course-handbook-picture'));
    pictures[0].querySelector('img').loading = 'eager';
    target.append(...pictures);
    const checkpoints = makeElement('section', undefined, 'course-checkpoints');
    checkpoints.append(makeElement('h3', 'Чему научишься'));
    const goals = makeElement('ol');
    data.outcomes.forEach((x) => goals.append(makeElement('li', x)));
    checkpoints.append(goals);
    target.append(checkpoints);
    if (!guided) appendHandbookExample(data, target);
    appendHandbookTerms(data, target);
  }

  function appendHandbookExample(data, target, guided = false) {
    const example = makeElement('section', undefined, 'course-worked-example');
    const x = data.worked;
    example.append(
      makeElement('div', 'ПРИМЕР ИЗ РАБОТЫ', 'lesson-kicker'),
      makeElement('h3', x.title),
      makeElement('p', x.situation),
    );
    const steps = makeElement('ol');
    x.steps.forEach((step) => steps.append(makeElement('li', step)));
    const check = makeElement('details', undefined, 'practice');
    check.append(makeElement('summary', 'Открыть ответ'), makeElement('p', x.answer));
    example.append(
      steps,
      makeElement('p', 'Проверь себя: ' + x.check, 'course-check-question'),
      check,
    );
    if (!guided) example.append(makeLink('#' + data.visualLesson + '/diagram', 'Открыть схему в уроке', 'course-example-next'));
    const refs = Object.keys(course.sources).filter((key) => /^handbook[0-9]+$/.test(key));
    if (refs.length && course.displaySources !== false) {
      const citation = makeElement('p', undefined, 'course-example-source');
      citation.append(
        'Источник для проверки: ',
        makeLink(course.sources[refs[0]][1], course.sources[refs[0]][0]),
      );
      citation.lastElementChild.target = '_blank';
      citation.lastElementChild.rel = 'noopener noreferrer';
      example.append(citation);
    }
    target.append(example);
  }

  function appendHandbookTerms(data, target) {
    const terms = makeElement('section', undefined, 'course-word-bank');
    terms.append(
      makeElement('h3', 'Как говорят связисты'),
      makeElement('p', 'Наведи на «?», нажми на него или перейди к нему клавишей Tab.'),
    );
    const tags = makeElement('ul');
    data.terms.forEach(([term, definition]) => {
      const item = makeElement('li');
      item.append(makeTermHint(term, definition));
      tags.append(item);
    });
    terms.append(tags);
    target.append(terms);
  }
  function renderBeginnerPage(target = lessonContent) {
    if (course.handbook) renderHandbookStart(course.handbook, target);
    if (!course.handbook)
      target.append(
        makeElement('div', 'КОРОТКИЙ СТАРТ', 'lesson-kicker'),
        makeElement('h2', 'Что важно продавцу'),
        makeElement('p', beginnerGuide.purpose, 'lesson-goal'),
      );
    if (!beginnerGuide) return;
    appendBeginnerQuestions(target);
    const isClosureCourse =
      lessonContent.closest('.course-page').dataset.course === '/training/optical-closures/course.json';
    const steps = makeElement('ol', undefined, 'beginner-priority');
    for (const [id, title] of beginnerGuide.priority) {
      const row = makeElement('li');
      row.append(makeLink('#' + id, title));
      steps.append(row);
    }
    if (isClosureCourse) {
      // The course starts with lesson 1; the sales checklist is a shortcut, not a lesson sequence.
      const shortcuts = makeElement('details', undefined, 'practice');
      shortcuts.append(
        makeElement('summary', 'Быстрые ссылки, если у тебя уже есть заявка'),
        steps,
        makeLink('#cases', 'Открыть практикум'),
      );
      const next = makeElement('section', undefined, 'course-checkpoints');
      const first = course.lessons[0];
      const actions = makeElement('div', undefined, 'course-start-actions');
      actions.append(makeLink('#' + first.id, 'Начать урок 1', 'primary'));
      next.append(
        makeElement('p', 'ДАЛЬШЕ ПО КУРСУ', 'lesson-kicker'),
        makeElement('h3', 'Урок 1. ' + first.title),
        makeElement('p', 'Разберёшься, когда на трассе нужна муфта и что спросить у клиента перед подбором. В конце каждого урока есть кнопка перехода дальше.'),
        actions,
      );
      target.append(shortcuts, next);
    } else {
      target.append(
        makeElement('h3', 'Первые уроки для работы с заявкой'),
        steps,
        makeLink('#cases', 'Открыть практикум', 'onboarding-primary'),
        makeElement('p', 'Проверь знания после уроков: открой «Проверка знаний» в меню курса.', 'lesson-kicker'),
      );
    }
  }

  function appendBeginnerQuestions(target) {
    const kit = makeElement('section', undefined, 'beginner-kit');
    kit.append(makeElement('h3', 'Уточни у клиента до расчёта'));
    const questions = makeElement('ul');
    beginnerGuide.questions.forEach((q) => questions.append(makeElement('li', q)));
    const stop = makeElement('p', undefined, 'beginner-click');
    stop.append(makeElement('strong', 'Стоп: '), document.createTextNode(beginnerGuide.stop));
    kit.append(questions, stop);
    const worked = makeElement('details', undefined, 'practice');
    worked.append(
      makeElement('summary', 'Попробовать на примере'),
      makeElement('p', beginnerGuide.example.task),
    );
    const answer = makeElement('details');
    answer.append(
      makeElement('summary', 'Посмотреть разбор'),
      makeElement('p', beginnerGuide.example.answer),
    );
    worked.append(answer);
    kit.append(worked);
    target.append(kit);
  }
  // Переход в действующий справочник, а не копия складской базы.
  function cableCatalogueLink(label, group) {
    const query = group ? '?' + new URLSearchParams({ group }) : '';
    return externalLink('/references/' + query + '#cable', label);
  }

  function renderCableTypes(target) {
    const data = course.cableTypes;
    target.append(
      makeElement('h2', 'Типы оптического кабеля по назначению'),
      makeElement('p', 'Начинай с трассы: опоры, труба, колодцы, траншея, здание или отвод до абонента. На разных участках одной сети могут понадобиться разные кабели. Марки Инкаб ниже — примеры, а не универсальная расшифровка маркировки.', 'lesson-goal'),
    );

    for (const [currentIndex, type] of data.items.entries()) {
      appendCableType(type, currentIndex, data, target);
    }
    const catalogue = makeElement('section', undefined, 'beginner-kit');
    catalogue.append(
      makeElement('h3', 'Как работать с базой кабеля ОСК'),
      makeElement('p', 'Открой конструкцию по ссылке под нужным типом или найди марку в справочнике. Для примеров собственного ассортимента выбери производителя «ОСК». Добавь две позиции в сравнение и сверь прокладку, диаметр, тип и число волокон, нагрузки, оболочку и строительные длины по спецификациям. Для подвеса проверь зажимы, а на соединениях — муфту и диаметры кабелей.'),
      makeElement('p', 'Справочник помогает найти кандидатов, но не подтверждает наличие или взаимозаменяемость. Цену и условия сначала согласуй с руководителем в чате компании Битрикс24. Без одобрения цену клиенту не называй и КП с ценой не отправляй.'),
      cableCatalogueLink('Открыть базу оптического кабеля ОСК'),
    );
    target.append(catalogue);
    const practice = makeElement('section', undefined, 'beginner-kit');
    practice.append(makeElement('h3', 'Проверь себя на трёх заявках'));
    for (const [question, answer] of data.exercise) {
      const check = makeElement('details', undefined, 'practice');
      check.append(makeElement('summary', question), makeElement('p', answer));
      practice.append(check);
    }
    target.append(practice);
  }

  function appendCableType(type, currentIndex, data, target) {
    const card = makeElement('section', undefined, 'course-worked-example cable-type-panel');
    card.id = 'cable-types/' + type.id;
    card.append(
      makeElement('div', 'ПРИМЕР ' + (currentIndex + 1) + ' ИЗ ' + data.items.length + ' · ИНКАБ', 'lesson-kicker'),
      makeElement('h3', type.title + ' · ' + type.mark),
    );
    if (type.image) card.append(...makeIllustrations(type.image));
    for (const [label, value] of [
      ['Где применяют', type.where], ['Как устроен', type.look],
      ['Что спросить у клиента', type.ask], ['Типичная ошибка', type.trap],
    ]) {
      const line = makeElement('p');
      line.append(makeElement('strong', label + ': '), value);
      card.append(line);
    }
    if (type.id === 'self') {
      const list = makeElement('ul');
      data.cutaway.forEach((value) => list.append(makeElement('li', value)));
      card.append(makeElement('h4', 'Что означают подписи на разрезе'), list);
    }
    const links = makeElement('nav', undefined, 'course-start-actions');
    links.setAttribute('aria-label', course.displaySources === false ? 'Позиции по этому типу' : 'Документы и позиции по этому типу');
    if (course.displaySources !== false) {
      if (!type.image) links.append(externalLink(type.sourceUrl, 'Карточка Инкаб'));
      if (type.specification && type.id !== 'self') {
        links.append(externalLink(type.specification, 'Чертёж в спецификации (PDF)'));
      }
    }
    links.append(cableCatalogueLink('Сравнить конструкции в базе ОСК', type.group));
    card.append(links);
    if (type.dropExamples?.length) appendDropExamples(type.dropExamples, card);
    target.append(card);
    decorateTerms(card);
  }

  function appendDropExamples(examples, parent) {
    const group = makeElement('section', undefined, 'training-drop-examples');
    group.id = 'drop-constructions';
    group.append(
      makeElement('h4', 'Три формы абонентского дропа'),
      makeElement('p', 'Сравни срезы: круглый, плоский и плоский с отдельным несущим элементом. По форме можно различить конструкции, но условия прокладки проверяют по конкретной марке.'),
    );
    for (const example of examples) {
      const row = makeElement('section', undefined, 'training-drop-example');
      const images = makeElement('div', undefined, 'training-drop-pair');
      images.append(...example.images.map(makeIllustration));
      const ask = makeElement('p');
      ask.append(makeElement('strong', 'Что уточнить: '), example.ask);
      row.id = 'drop-' + example.id;
      row.append(makeElement('h5', example.title), makeElement('p', example.model, 'lesson-kicker'),
        makeElement('p', example.construction), images, ask);
      group.append(row);
    }
    parent.append(group);
  }

  function renderCasesPage(target = lessonContent) {
    target.append(
      makeElement('div', 'ИТОГОВАЯ ПРАКТИКА', 'lesson-kicker'),
      makeElement('h2', 'Практикум: ' + course.cases.length + ' рабочие ситуации'),
      makeElement(
        'p',
        'Подготовьте ответ до открытия разбора. Для каждой ситуации сформулируйте решение, его обоснование, сообщение клиенту и следующую запись в карточке. Затем сравните ответ с критериями.',
        'lesson-goal',
      ),
    );
    course.cases.forEach((c) => {
      appendPractice(c, target, c.title);
      const refs = makeElement('p', undefined, 'case-links');
      refs.append(makeElement('span', 'Повторить: '));
      c.lessons.forEach((id) => {
        const l = course.lessons.find((x) => x.id === id);
        refs.append(makeLink('#' + id, l.title));
      });
      target.append(refs);
    });
  }

  // Фильтр меняет только список ссылок и не переоткрывает текущий урок.
  function renderCourseNavigation() {
    const nav = byId('lesson-nav');
    const query = PortalSearch.value(byId('lesson-search')).trim().toLocaleLowerCase('ru');

    // Запоминаем раскрытые группы вне фильтра, чтобы не сохранять временное раскрытие результатов поиска.
    for (const group of nav.querySelectorAll('details[data-module]')) {
      if (group.dataset.filtered === 'no') groupPreferences.set(group.dataset.module, group.open);
    }
    nav.replaceChildren();
    if (continuous && course.learningPath) {
      renderGuidedNavigation(nav, query);
      updateProgressIndicator();
      return;
    }
    const activeModule = course.lessons.find((l) => l.id === activeSectionId)?.module;
    let count = 0,
      lastModule = '',
      parent = nav;
    function group(label, openByDefault) {
      const disclosure = makeElement('details', undefined, 'cable-nav-group');
      disclosure.dataset.module = label;
      disclosure.dataset.filtered = query ? 'yes' : 'no';
      disclosure.open = Boolean(query) || openByDefault || (groupPreferences.get(label) ?? false);
      const list = makeElement('div');
      disclosure.append(makeElement('summary', label), list);
      nav.append(disclosure);
      return list;
    }
    if (beginnerGuide || course.handbook) {
      const start = makeLink('#start', 'С чего начать', 'lesson-link', true);
      if (activeSectionId === 'start') start.setAttribute('aria-current', 'page');
      nav.append(start);
    }
    if (course.cableTypes) {
      const types = makeLink('#cable-types', 'Типы кабелей: подробно', 'lesson-link', true);
      if (activeSectionId === 'cable-types') types.setAttribute('aria-current', 'page');
      nav.append(types);
    }
    course.lessons.forEach((l, i) => {
      if (query && !JSON.stringify(l).toLocaleLowerCase('ru').includes(query)) return;
      count++;
      if (l.module !== lastModule) {
        parent = group(
          l.module,
          l.module === activeModule || (!activeModule && i === 0 && activeSectionId === 'start'),
        );
        lastModule = l.module;
      }
      const a = makeLink(
        '#' + l.id,
        '',
        'lesson-link' + (progressState.completed.includes(l.id) ? ' completed' : ''),
        true,
      );
      a.append(
        makeElement('span', String(i + 1).padStart(2, '0'), 'lesson-number'),
        makeElement('span', l.title),
      );
      if (activeSectionId === l.id) a.setAttribute('aria-current', 'page');
      parent.append(a);
    });
    byId('search-empty').hidden = count > 0;
    const resources = [
      ['cases', 'Практикум: ' + course.cases.length + ' ситуации'],
      ['memos', 'Рабочие памятки'],
      ['glossary', 'Словарь терминов'],
      ['quiz', 'Проверка знаний'],
      ['sources', 'Источники'],
    ];
    const resourceList = group(
      'Практика и справочник',
      resources.some(([id]) => id === activeSectionId),
    );
    for (const [id, title] of resources) {
      const a = makeLink('#' + id, title, 'lesson-link', true);
      if (activeSectionId === id) a.setAttribute('aria-current', 'page');
      resourceList.append(a);
    }
    updateProgressIndicator();
  }

  function updateProgressIndicator() {
    byId('progress-label').textContent =
      progressState.completed.length + ' из ' + course.lessons.length + ' уроков';
    byId('course-progress').max = course.lessons.length;
    byId('course-progress').value = progressState.completed.length;
  }
  const guidedResources = {
    'cable-types': 'Типы кабеля: семь конструкций',
    'sales-example': 'Пример заявки и вопросы клиенту',
    cases: 'Практикум', quiz: 'Проверка знаний',
    memos: 'Рабочие памятки', glossary: 'Словарь терминов', sources: 'Источники',
  };

  function guidedReferenceSections() {
    return course.displaySources === false ? ['memos', 'glossary'] : ['memos', 'glossary', 'sources'];
  }

  function guidedLessonTitle(lesson) {
    return lesson.id === 'construction' ? 'Из чего состоит оптический кабель' : lesson.title;
  }

  function renderGuidedNavigation(nav, query) {
    function item(id, label) {
      const completed = progressState.completed.includes(id) ? ' completed' : '';
      const link = makeLink('#' + id, label, 'lesson-link' + completed, true);
      if (id === activeSectionId) link.setAttribute('aria-current', 'page');
      return link;
    }
    const lessonById = new Map(course.lessons.map((lesson) => [lesson.id, lesson]));
    const allStages = [...course.learningPath, {
      id: 'help', title: 'Справочные материалы', items: guidedReferenceSections(),
    }];
    let found = 0;
    if (!query) nav.append(item('start', 'Короткий старт'));
    for (const [index, stage] of allStages.entries()) {
      const matching = stage.items.filter((id) => !query ||
        (guidedResources[id] || JSON.stringify(lessonById.get(id))).toLocaleLowerCase('ru').includes(query));
      if (!matching.length) continue;
      found += matching.length;
      const label = (stage.id === 'help' ? '' : (index + 1) + '. ') + stage.title;
      const details = makeElement('details', undefined, 'cable-nav-group');
      details.dataset.module = stage.id;
      details.dataset.filtered = query ? 'yes' : 'no';
      details.open = Boolean(query) || stage.items.includes(activeSectionId) ||
        activeSectionId === 'stage-' + stage.id ||
        (activeSectionId === 'start' && index === 0) || (groupPreferences.get(stage.id) ?? false);
      const list = makeElement('div');
      list.append(item('stage-' + stage.id, 'Начало блока'));
      for (const id of matching) {
        const name = guidedResources[id] || guidedLessonTitle(lessonById.get(id));
        list.append(item(id, name));
      }
      details.append(makeElement('summary', label), list);
      nav.append(details);
    }
    byId('search-empty').hidden = found > 0;
  }

  function appendSources(keys, parent = lessonContent) {
    const area = makeElement('section', undefined, 'sources');
    area.append(makeElement('h3', 'Материалы для углубления'));
    const list = makeElement('ul');
    keys.forEach((key) => {
      const [label, url] = course.sources[key],
        li = makeElement('li'),
        a = makeLink(url, label);
      a.target = '_blank';
      a.rel = 'noopener noreferrer';
      li.append(a);
      list.append(li);
    });
    area.append(list);
    parent.append(area);
  }

  // Урок: материал, практическое задание, отметка о прохождении и переходы.
  function renderLessonPage(l, requestedPart = '', target = lessonContent) {
    const chapter = continuous && course.learningPath;
    const courseOrder = chapter
      ? chapter.flatMap((stage) => stage.items).filter((id) => course.lessons.some((lesson) => lesson.id === id))
      : course.lessons.map((lesson) => lesson.id);
    const i = courseOrder.indexOf(l.id);
    target.append(
      makeElement(
        'div',
        'Урок ' + (i + 1) + ' из ' + course.lessons.length + ' · ' + l.minutes + ' минут',
        'lesson-kicker',
      ),
      makeElement('h2', continuous ? guidedLessonTitle(l) : l.title),
      makeElement('p', l.goal, 'lesson-goal'),
    );
    const isSalesLesson = !chapter || chapter.find((stage) => stage.id === 'selling').items.includes(l.id);
    if (isSalesLesson && beginnerGuide?.lessons?.[l.id]) {
      const result = makeElement('aside', undefined, 'beginner-click');
      result.append(
        makeElement('p', 'ЧТО СДЕЛАТЬ В ЗАЯВКЕ', 'eyebrow'),
        makeElement('p', beginnerGuide.lessons[l.id]),
      );
      target.append(result);
    }
    if (continuous) appendContinuousLesson(l, target);
    else appendLessonWorkspace(l, requestedPart, target);
    const footer = makeElement('footer', undefined, 'lesson-footer'),
      label = makeElement('label', undefined, 'completion'),
      check = makeElement('input');
    check.type = 'checkbox';
    check.checked = progressState.completed.includes(l.id);
    check.addEventListener('change', () => {
      progressState.completed = progressState.completed.filter((x) => x !== l.id);
      if (check.checked) progressState.completed.push(l.id);
      saveProgress();
      renderCourseNavigation();
    });
    label.append(check, makeElement('span', 'Я изучил(а) урок и могу применить его в разговоре с клиентом'));
    footer.append(label);
    if (continuous && course.learningPath) {
      target.append(footer);
      return;
    }
    const pager = makeElement('nav', undefined, 'lesson-pager');
    pager.setAttribute('aria-label', 'Переход между уроками');
    pager.append(
      i
        ? makeLink('#' + course.lessons[i - 1].id, 'Предыдущий урок')
        : makeLink('/training/', 'Все обучение'),
      makeLink(
        '#' + (course.lessons[i + 1]?.id || 'quiz'),
        i === course.lessons.length - 1 ? 'Проверить знания' : 'Следующий урок',
      ),
    );
    footer.append(pager);
    target.append(footer);
  }

  // Оптический кабель: все темы, схема и задание идут подряд и не заменяют друг друга.
  function appendContinuousLesson(l, target) {
    const material = makeElement('div', undefined, 'course-lesson-blocks');
    material.id = l.id + '/material';
    appendMaterialBlocks(l.blocks, material);
    for (const topic of material.children) decorateTerms(topic);
    target.append(material);
    if (l.id === course.handbook?.visualLesson) {
      const diagram = makeElement('section', undefined, 'course-inline-diagram');
      diagram.id = l.id + '/diagram';
      diagram.append(makeElement('h3', 'Конструкция ДПТ и разрез ДПТ-П'), ...makeIllustrations(course.handbook.image));
      target.append(diagram);
    }
    const practice = makeElement('div', undefined, 'course-inline-practice');
    practice.id = l.id + '/practice';
    appendPractice(l.practice, practice);
    decorateTerms(practice);
    target.append(practice);
    if (course.displaySources !== false && l.sources.length) {
      const refs = makeElement('div', undefined, 'course-inline-sources');
      refs.id = l.id + '/sources';
      appendSources(l.sources, refs);
      target.append(refs);
    }
  }

  function appendLessonWorkspace(l, requestedPart, target) {
    // Один материал за раз: сохраняем адрес урока и состояние, меняем только видимую часть.
    const desk = makeElement('div', undefined, 'lesson-workspace');
    const modes = makeElement('div', undefined, 'lesson-modes');
    modes.setAttribute('role', 'group');
    modes.setAttribute('aria-label', 'Части урока');
    const activePanels = [];

    function openPart(key, moveFocus = false) {
      closeTooltip();
      for (const [partKey, button, panel] of activePanels) {
        const active = partKey === key;
        button.setAttribute('aria-pressed', String(active));
        panel.hidden = !active;
        if (active && moveFocus) {
          panel.tabIndex = -1;
          panel.focus({ preventScroll: true });
        }
      }
    }

    function addPart(key, caption) {
      const button = makeElement('button', caption);
      button.type = 'button';
      button.setAttribute('aria-controls', 'lesson-part-' + key);
      const panel = makeElement('section', undefined, 'lesson-workspace-panel');
      panel.id = 'lesson-part-' + key;
      panel.setAttribute('aria-label', caption);
      button.addEventListener('click', () => openPart(key, true));
      activePanels.push([key, button, panel]);
      modes.append(button);
      return panel;
    }

    const theory = addPart('material', 'Разбор');
    const material = makeElement('div', undefined, 'course-lesson-blocks');
    appendMaterialBlocks(l.blocks, material);
    const topics = [...material.children];
    const topicPicker = makeElement('select');
    topicPicker.id = 'lesson-topic-picker';
    l.blocks.forEach((block, index) => {
      const option = makeElement('option', (index + 1) + '. ' + block.title);
      option.value = String(index);
      topicPicker.append(option);
    });

    const topicLabel = makeElement('label', 'Тема в уроке');
    topicLabel.htmlFor = topicPicker.id;
    const topicControls = makeElement('div', undefined, 'lesson-topic-picker');
    topicControls.append(topicLabel, topicPicker);
    const topicPager = makeElement('div', undefined, 'lesson-topic-pager');
    const backTopic = makeElement('button', '← Предыдущая тема');
    const nextTopic = makeElement('button', 'Следующая тема →');
    backTopic.type = nextTopic.type = 'button';
    const topicCount = makeElement('span', undefined, 'lesson-topic-count');
    topicCount.setAttribute('role', 'status');
    topicPager.append(backTopic, topicCount, nextTopic);
    let activeTopic = 0;
    function openTopic(index, focusHeading = false) {
      if (!Number.isInteger(index) || index < 0 || index >= topics.length) return;
      closeTooltip();
      activeTopic = index;
      topics.forEach((topic, number) => { topic.hidden = number !== index; });
      topicPicker.value = String(index);
      topicCount.textContent = 'Тема ' + (index + 1) + ' из ' + topics.length;
      backTopic.disabled = index === 0;
      nextTopic.textContent = index === topics.length - 1 ? 'К заданию →' : 'Следующая тема →';
      if (focusHeading) {
        const heading = topics[index].querySelector('h3');
        heading.tabIndex = -1;
        heading.focus({ preventScroll: true });
        heading.scrollIntoView({ block: 'start' });
      }
    }
    topicPicker.addEventListener('change', () => openTopic(Number(topicPicker.value)));
    backTopic.addEventListener('click', () => openTopic(activeTopic - 1, true));
    nextTopic.addEventListener('click', () => {
      if (activeTopic < topics.length - 1) openTopic(activeTopic + 1, true);
      else {
        openPart('practice', true);
        modes.scrollIntoView({ block: 'start' });
      }
    });
    theory.append(topicControls, material, topicPager);
    openTopic(0);

    if (l.id === course.handbook?.visualLesson) {
      const illustration = addPart('diagram', 'Схема');
      illustration.append(...makeIllustrations(course.handbook.image));
    }
    const exercise = addPart('practice', 'Задание');
    appendPractice(l.practice, exercise);
    if (l.sources.length) {
      const references = addPart('sources', 'Источники');
      appendSources(l.sources, references);
    }
    for (const topic of topics) decorateTerms(topic);
    decorateTerms(exercise);
    desk.append(modes, ...activePanels.map((entry) => entry[2]));
    target.append(desk);
    openPart(activePanels.some(([key]) => key === requestedPart) ? requestedPart : 'material');
  }

  // Проверка знаний: данные вопроса, варианты и индекс ответа берутся из курса.
  function renderQuizPage(target = lessonContent) {
    target.append(
      makeElement('h2', 'Проверка знаний'),
      makeElement(
        'p',
        course.quiz.length +
          ' вопросов: технические решения, расчёты и ситуации продажи. Сначала пройдите уроки и практикум. После проверки у каждого ответа будет объяснение и ссылка на нужный урок.',
        'lesson-goal',
      ),
    );
    const result = makeElement('div', undefined, 'quiz-result');
    result.hidden = true;
    result.tabIndex = -1;
    result.setAttribute('role', 'status');
    target.append(result);
    if (progressState.lastScore)
      target.append(
        makeElement(
          'p',
          'Последняя попытка в этом браузере: ' + progressState.lastScore + ' правильных ответов.',
          'lesson-kicker',
        ),
      );
    const form = makeElement('form'),
      feedback = [];
    course.quiz.forEach((q, i) => {
      const field = makeElement('fieldset', undefined, 'quiz-question');
      field.append(makeElement('legend', i + 1 + '. ' + q.question));
      q.options.forEach((option, j) => {
        const label = makeElement('label', undefined, 'quiz-option'),
          input = makeElement('input');
        input.type = 'radio';
        input.name = 'q' + i;
        input.value = j;
        input.required = true;
        label.append(input, makeElement('span', option));
        field.append(label);
      });
      const f = makeElement('div', undefined, 'quiz-feedback');
      f.hidden = true;
      feedback.push(f);
      field.append(f);
      form.append(field);
    });
    const actions = makeElement('div', undefined, 'quiz-actions'),
      submit = makeElement('button', 'Проверить ответы', 'primary'),
      again = makeElement('button', 'Пройти заново');
    submit.type = 'submit';
    again.type = 'button';
    again.hidden = true;
    again.addEventListener('click', () => {
      restartQuiz(target);
      target.scrollIntoView({ block: 'start' });
    });
    actions.append(submit, again);
    form.append(actions);
    form.addEventListener('submit', (e) => {
      e.preventDefault();
      let score = 0;
      const data = new FormData(form);
      course.quiz.forEach((q, i) => {
        const correct = Number(data.get('q' + i)) === q.answer;
        if (correct) score++;
        const f = feedback[i];
        f.hidden = false;
        f.className = 'quiz-feedback ' + (correct ? 'correct' : 'wrong');
        f.textContent =
          (correct ? 'Верно. ' : 'Нужно повторить. Правильный ответ: ' + q.options[q.answer] + '. ') +
          q.explanation;
        const renderLessonPage = course.lessons.find((x) => x.id === q.lesson);
        f.append(
          document.createTextNode(' '),
          makeLink('#' + renderLessonPage.id, 'Повторить: ' + renderLessonPage.title),
        );
      });
      form.querySelectorAll('input').forEach((x) => (x.disabled = true));
      submit.hidden = true;
      again.hidden = false;
      result.hidden = false;
      result.replaceChildren(
        makeElement('h3', score + ' из ' + course.quiz.length + ' правильных ответов'),
        makeElement(
          'p',
          score === course.quiz.length
            ? 'Все ответы верны. Проверьте себя на ситуациях практикума: там нужно самостоятельно составить решение и ответ клиенту.'
            : 'Разберите ошибки по ссылкам под вопросами, затем пройдите попытку заново. Результат самопроверки не заменяет разбор реальной заявки.',
        ),
      );
      progressState.lastScore = score + ' из ' + course.quiz.length;
      saveProgress();
      result.focus();
      result.scrollIntoView({ block: 'start' });
    });
    target.append(form);
  }
  function restartQuiz(target) {
    target.replaceChildren();
    renderQuizPage(target);
  }

  function renderCourseResource(id, target) {
    if (id === 'memos') {
      target.append(
        makeElement('h2', 'Рабочие памятки'),
        makeElement(
          'p',
          'Используйте как основу запроса, сравнения и проверки КП. Неизвестные поля оставляйте для уточнения, не подставляйте примерные данные.',
          'lesson-goal',
        ),
      );
      appendMaterialBlocks(course.memos, target);
    } else if (id === 'glossary') {
      target.append(makeElement('h2', 'Словарь терминов'));
      const dl = makeElement('dl', undefined, 'glossary');
      course.glossary.forEach(([term, text]) => dl.append(makeElement('dt', term), makeElement('dd', text)));
      target.append(dl);
    } else if (id === 'sources') {
      target.append(
        makeElement('h2', 'Источники и применение материалов'),
        makeElement('p', course.sourceNote),
        makeElement(
          'p',
          'Каталоги и спецификации по ссылкам могут обновляться. Учебные примеры не заменяют документацию отгружаемого товара. Для реальной замены берут документы на обе конкретные позиции.',
        ),
        makeElement(
          'p',
          'Материалы проверены: ' +
            course.updated +
            '. Наличие и коммерческие цены смотрите в текущем складе и прайсе.',
        ),
      );
      appendSources(Object.keys(course.sources), target);
    }
  }

  // Одна разметка на весь курс. Якоря перемещают страницу, не сбрасывая ответы или раскрытые примеры.
  function renderContinuousCourse() {
    lessonContent.classList.add('course-continuous');
    lessonContent.setAttribute('aria-live', 'off');
    lessonContent.replaceChildren();
    function addSection(parent, id, render) {
      const section = makeElement('section', undefined, 'continuous-course-section');
      section.id = id;
      render(section);
      parent.append(section);
      return section;
    }
    function addContentsLink(parent) {
      parent.append(makeLink('#course-contents', '↑ К содержанию', 'course-contents-jump', true));
    }
    const lessonById = new Map(course.lessons.map((lesson) => [lesson.id, lesson]));
    function renderItem(parent, id) {
      return addSection(parent, id, (target) => {
        if (lessonById.has(id)) {
          renderLessonPage(lessonById.get(id), '', target);
        } else if (id === 'cable-types') {
          renderCableTypes(target);
        } else if (id === 'sales-example') {
          target.append(makeElement('h2', 'Первая заявка: от вопроса клиента до подбора'));
          appendHandbookExample(course.handbook, target, true);
          if (beginnerGuide) appendBeginnerQuestions(target);
          decorateTerms(target);
        } else if (id === 'cases') {
          renderCasesPage(target);
          decorateTerms(target);
        } else if (id === 'quiz') {
          const quiz = makeElement('div');
          target.append(quiz);
          renderQuizPage(quiz);
        } else {
          renderCourseResource(id, target);
          if (id === 'memos') decorateTerms(target);
        }
      });
    }
    outline.id = 'course-contents';
    // Сохраняем знакомый короткий старт с иллюстрациями, целями и подсказками.
    // Рабочий пример остаётся в продажах, а не перекидывает новичка туда из вводной.
    const intro = addSection(lessonContent, 'start', (target) => {
      renderHandbookStart(course.handbook, target, true);
    });
    decorateTerms(intro);
    for (const stage of course.learningPath) {
      addSection(lessonContent, 'stage-' + stage.id, (target) => {
        target.classList.add('course-path-stage');
        if (stage.intro) {
          target.append(
            makeElement('h2', stage.title),
            makeElement('p', stage.intro, 'lesson-goal'),
          );
        }
        for (const id of stage.items) renderItem(target, id);
        target.append(makeElement('p', stage.takeaway, 'course-path-takeaway'));
        addContentsLink(target);
      });
    }
    addSection(lessonContent, 'stage-help', (target) => {
      target.classList.add('course-path-stage');
      target.append(makeElement('div', 'НЕОБЯЗАТЕЛЬНО ДЛЯ ПЕРВОГО ПРОХОДА', 'lesson-kicker'),
        makeElement('h2', 'Справочные материалы'));
      for (const id of guidedReferenceSections()) renderItem(target, id);
      addContentsLink(target);
    });
  }

  function navigateContinuousCourse(scroll = false) {
    const anchor = location.hash.slice(1);
    const [main] = anchor.split('/');
    const destination = anchor && (byId(anchor) || byId(main));
    activeSectionId = destination ? main : 'start';
    renderCourseNavigation();
    if (!destination || !scroll) return;
    if (anchor === 'course-contents') {
      outline.open = true;
      outline.querySelector('summary').focus({ preventScroll: true });
    } else {
      if (mobileViewport.matches) outline.open = false;
      const heading = destination.querySelector('h2,h3');
      if (heading) {
        heading.tabIndex = -1;
        heading.focus({ preventScroll: true });
      }
    }
    destination.scrollIntoView({ block: 'start' });
  }

  // Маршрут курса хранится в якоре URL: ссылка на урок остаётся пригодной для отправки.
  function renderSectionFromUrl(scroll = false) {
    let [id, requestedPart] = location.hash.slice(1).split('/');
    const lessonItem = course.lessons.find((l) => l.id === id);
    if (!lessonItem && !['quiz', 'glossary', 'sources', 'cases', 'memos'].includes(id))
      id = beginnerGuide || course.handbook ? 'start' : course.lessons[0].id;
    activeSectionId = id;
    closeTooltip();
    lessonContent.replaceChildren();
    if (id === 'start') renderBeginnerPage();
    else if (id === 'quiz') renderQuizPage();
    else if (id === 'cases') renderCasesPage();
    else if (['memos', 'glossary', 'sources'].includes(id)) renderCourseResource(id, lessonContent);
    else renderLessonPage(course.lessons.find((l) => l.id === id), requestedPart);
    if (!lessonItem && !['quiz', 'glossary', 'sources'].includes(id)) decorateTerms(lessonContent);
    renderCourseNavigation();
    document.title =
      (course.lessons.find((l) => l.id === id)?.title ||
        {
          start: 'Короткий старт',
          'cable-types': 'Типы оптического кабеля',
          quiz: 'Проверка знаний',
          glossary: 'Словарь терминов',
          sources: 'Источники',
          cases: 'Практикум',
          memos: 'Рабочие памятки',
        }[id]) + ' · Обучение ОСК';
    if (scroll) {
      if (mobileViewport.matches) {
        outline.open = false;
        const heading = lessonContent.querySelector('h2');
        if (heading) {
          heading.tabIndex = -1;
          heading.focus({ preventScroll: true });
        }
      }
      lessonContent.scrollIntoView({ block: 'start' });
    }
  }
  PortalSearch.bind(byId('lesson-search'), () => course && renderCourseNavigation());
  byId('reset-progress').addEventListener('click', () => {
    if (!confirm('Сбросить отметки изученных уроков и результат самопроверки в этом браузере?')) return;
    progressState = { completed: [] };
    saveProgress();
    if (continuous) {
      renderContinuousCourse();
      navigateContinuousCourse();
    } else renderSectionFromUrl();
  });
  try {
    // Запуск: шаблон задаёт путь к курсу. Доступ к файлам проверяет сервер, не этот скрипт.
    const coursePath =
      document.querySelector('.course-page').dataset.course || '/training/optical-cable/course.json';
    const beginnerData = fetch('/training/beginner.json', { cache: 'no-store' })
      .then((r) => (r.ok ? r.json() : null))
      .catch(() => null);
    const response = await fetch(coursePath, { cache: 'no-store' });
    if (!response.ok)
      throw Error(
        response.status === 403
          ? 'Раздел доступен только администратору.'
          : 'Не удалось загрузить материалы. Обновите страницу.',
      );
    course = await response.json();
    if (course.handbook) {
      coursePage.classList.add('has-course-handbook');
      const oldStarter = coursePage.querySelector('.course-start');
      if (oldStarter) oldStarter.hidden = true;
    }
    beginnerGuide = (await beginnerData)?.[coursePath.split('/')[2]];
    storageKey = 'osk-training:' + course.version + ':' + window.CURRENT_USER.login;
    try {
      const saved = JSON.parse(localStorage.getItem(storageKey));
      if (saved && Array.isArray(saved.completed))
        progressState = {
          completed: [...new Set(saved.completed.filter((id) => course.lessons.some((l) => l.id === id)))],
          lastScore: typeof saved.lastScore === 'string' ? saved.lastScore : undefined,
        };
    } catch {}
    if (continuous) {
      renderContinuousCourse();
      navigateContinuousCourse(Boolean(location.hash));
      window.addEventListener('hashchange', () => navigateContinuousCourse(true));
    } else {
      renderSectionFromUrl();
      window.addEventListener('hashchange', () => renderSectionFromUrl(true));
    }
  } catch (e) {
    lessonContent.replaceChildren(
      makeElement('h2', 'Материалы недоступны'),
      makeElement('p', e.message, 'error'),
      makeLink('/training/', 'Вернуться в обучение'),
    );
  }
})();
