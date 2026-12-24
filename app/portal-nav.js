(() => {
  'use strict';
  // Search drafts must not affect any render until explicitly applied.
  const applied = new WeakMap();
  const PortalSearch = {
    value(input) { return applied.get(input) ?? input.value; },
    set(input, value) { applied.set(input, value); input.value = value; },
    bind(input, onSubmit, existingButton = null) {
      applied.set(input, input.value);
      input.dataset.explicitSearch = 'true';
      input.enterKeyHint = 'search';
      const button = existingButton || document.createElement('button');
      button.classList.add('portal-query-submit');
      button.type = 'button';
      button.textContent = 'Поиск';
      if (!existingButton) {
        const field = input.parentElement.matches('label') ? input.parentElement : input;
        const wrap = document.createElement('div');
        wrap.className = 'portal-query';
        field.before(wrap);
        wrap.append(field, button);
      }
      async function submit() {
        if (button.disabled) return;
        const started = performance.now();
        PortalSearch.set(input, input.value);
        button.disabled = true;
        button.setAttribute('aria-busy', 'true');
        button.textContent = 'Ищем…';
        input.dispatchEvent(new Event('osk:search', {bubbles:true}));
        // Let the browser paint the indicator even before a local table scan.
        // The small timer also covers a tab that goes into the background.
        try {
          await Promise.race([
            new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))),
            new Promise(resolve => setTimeout(resolve, 70))
          ]);
          await onSubmit();
        } finally {
          const remaining = 220 - (performance.now() - started);
          if (remaining > 0) await new Promise(resolve => setTimeout(resolve, remaining));
          button.removeAttribute('aria-busy');
          button.textContent = 'Поиск';
          button.disabled = false;
        }
      }
      button.addEventListener('click', submit);
      input.addEventListener('keydown', event => {
        if (event.key !== 'Enter' || event.isComposing || event.keyCode === 229) return;
        event.preventDefault();
        if (!event.repeat) submit();
      });
    }
  };
  if (typeof window !== 'undefined') window.PortalSearch = PortalSearch;
  const sections = [
    ['Продажи', [
      ['manager-desk','/admin/manager-desk/','Кабинет руководителя'],
      ['companies','/companies/','Компании и таблица'],
      ['requests','/requests/','Запрос в головной офис'],
      ['competitors','/competitors/','Продукция и цены конкурентов'],
      ['sales-news','/#sales-news','Новости для продаж']
    ]],
    ['Снабжение и логистика', [
      ['warehouse','/warehouse/','Склад Краснодар'],
      ['suppliers','/suppliers/','Поставщики'],
      ['transport','/transport/','Транспортные компании']
    ]],
    ['Знания и рынок', [
      ['references','/references/','Справочные материалы'],
      ['training','/training/','Обучение'],
      ['news','/#industry-news','Новости отрасли']
    ]],
    ['Лента', [
      ['humor','/humor/','Отраслевой юмор']
    ]],
    ['Управление', [
      ['administration','/admin/','Администрирование'],
      ['settings','/settings/','Настройки']
    ]]
  ];
  const entries = sections.flatMap(([,items]) => items);
  const known = new Set(entries.map(([key]) => key));
  function sectionKey(path, hash='') {
    const parts = path.split('/').filter(Boolean);
    let [first, second] = parts;
    if (first === 'companies' && ['admin','training','references','warehouse','suppliers','transport','requests','competitors'].includes(second)) {
      [,first,second] = parts;
    }
    if (first === 'admin') return second === 'manager-desk' ? 'manager-desk' : second === 'humor' ? 'humor' : 'administration';
    if (!first && hash === '#industry-news') return 'news';
    if (!first && hash === '#sales-news') return 'sales-news';
    return known.has(first) ? first : 'home';
  }
  function allowed(user,key) {
    if (key === 'home') return true;
    if (key === 'humor') return !!user;
    if (key === 'sales-news') return !!user?.permissions?.news;
    if (key === 'settings') return !!user?.permissions?.contactCard;
    if (key === 'manager-desk') return user?.role === 'admin' && !!user?.permissions?.administration;
    return !!user?.permissions?.[key];
  }
  if (typeof module === 'object' && module.exports) {
    module.exports = {sections,sectionKey,allowed};
    return;
  }
  function mount() {
    const user = window.CURRENT_USER;
    if (!user || document.getElementById('portal-nav')) return;
    const nav = document.createElement('nav');
    nav.id='portal-nav'; nav.setAttribute('aria-label','Разделы рабочего портала');
    const brand=document.createElement('a');
    brand.href='/'; brand.className='portal-brand'; brand.setAttribute('aria-label','ОСК — главная страница');
    const logo=document.createElement('img'); logo.src='/assets/osk-logo.png'; logo.alt='OSK group'; logo.width=92; logo.height=29;
    brand.append(logo); nav.append(brand);
    const menu=document.createElement('details'); menu.className='portal-menu';
    const toggle=document.createElement('summary'); toggle.textContent='Разделы';
    const panel=document.createElement('div'); panel.className='portal-menu-panel';
    const makeLink=([key,href,label],cls='')=>{
      const a=document.createElement('a');a.href=href;a.textContent=label;a.dataset.navKey=key;
      if(cls)a.className=cls;
      return a;
    };
    panel.append(makeLink(['home','/','Главная'],'portal-menu-home'));
    for(const [label,links] of sections){
      const visible=links.filter(([key])=>allowed(user,key));
      if(!visible.length)continue;
      const group=document.createElement('div');group.className='portal-nav-group';
      if (visible.length === 1 && visible[0][0] === 'settings') group.classList.add('portal-nav-settings-only');
      const title=document.createElement('p');title.textContent=label;group.append(title);
      for(const entry of visible)group.append(makeLink(entry));
      panel.append(group);
    }
    const mobileAccount=document.createElement('div');mobileAccount.className='portal-menu-account';
    const who=document.createElement('span');who.textContent=user.login;
    const change=document.createElement('a');change.href='/login';change.textContent='Сменить пользователя';
    mobileAccount.append(who,change);panel.append(mobileAccount);
    // Safari requires the user to confirm installation in its own share menu.
    if (document.querySelector('link[href="/osk.webmanifest"]')) {
      const install = document.createElement('button'); install.type = 'button';
      install.className = 'osk-install-menu'; install.textContent = 'Установить на iPhone';
      const installDialog=document.createElement('dialog'); installDialog.className='osk-install-dialog';
      installDialog.setAttribute('aria-labelledby','osk-install-title');
      const title=document.createElement('h2'); title.id='osk-install-title'; title.textContent='ОСК на экране «Домой»';
      const intro=document.createElement('p'); intro.textContent='Откройте портал как обычное приложение, без адресной строки браузера.';
      const list=document.createElement('ol');
      for(const instruction of ['Откройте главную страницу портала в Safari.','Нажмите «Поделиться» (или сначала откройте меню страницы).','Выберите «На экран Домой».','Включите «Открыть как веб-приложение», если есть такой переключатель.','Нажмите «Добавить».']) {
        const li=document.createElement('li');li.textContent=instruction;list.append(li);
      }
      const note=document.createElement('p'); note.className='osk-install-note';
      note.textContent='Если значок уже добавлен, для его обновления удалите старый ярлык и добавьте заново в Safari.';
      const guide=document.createElement('a');guide.href='https://support.apple.com/ru-ru/guide/iphone/iphea86e5236/27/ios/27';guide.target='_blank';guide.rel='noopener noreferrer';guide.textContent='Инструкция Apple';
      const dismiss=document.createElement('button');dismiss.type='button';dismiss.className='osk-install-dismiss';dismiss.textContent='Понятно';dismiss.addEventListener('click',()=>installDialog.close());
      const appIcon=document.createElement('img');appIcon.src='/assets/osk-touch-180.png?v=2';appIcon.alt='Значок ОСК';appIcon.className='osk-install-icon';
      installDialog.append(appIcon,title,intro,list,note,guide,dismiss);document.body.append(installDialog);
      install.addEventListener('click',()=>{menu.open=false;installDialog.showModal()});
      panel.append(install);
    }
    menu.append(toggle,panel);nav.append(menu);
    for(const [key, label] of [['companies','Компании'],['warehouse','Склад'],['references','Справочники']]){
      if(allowed(user,key)){
        const entry=entries.find(item=>item[0]===key);
        nav.append(makeLink([key,entry[1],label],'portal-nav-quick'));
      }
    }
    const context=document.createElement('span');context.className='portal-page-indicator';
    nav.append(context);
    const account=document.createElement('span');account.className='portal-user';account.textContent=user.login;nav.append(account);
    if (allowed(user,'settings')) {
      const settings = makeLink(entries.find(([key]) => key === 'settings'),'portal-settings-quick');
      settings.setAttribute('aria-label','Настройки');
      settings.title='Настройки';
      const svg = document.createElementNS('http://www.w3.org/2000/svg','svg');
      svg.setAttribute('viewBox','0 0 24 24');
      svg.setAttribute('aria-hidden','true');
      svg.setAttribute('focusable','false');
      const wheel = document.createElementNS('http://www.w3.org/2000/svg','path');
      wheel.setAttribute('d','M10 3h4l.5 2.4 1.4.8 2.3-.8 2 3.5-1.8 1.6v1.7l1.8 1.6-2 3.5-2.3-.8-1.4.8-.5 2.7h-4l-.5-2.7-1.4-.8-2.3.8-2-3.5 1.8-1.6v-1.7L3.8 8.9l2-3.5 2.3.8 1.4-.8z');
      const hub = document.createElementNS('http://www.w3.org/2000/svg','circle');
      hub.setAttribute('cx','12');hub.setAttribute('cy','11.7');hub.setAttribute('r','3');
      svg.append(wheel,hub);settings.replaceChildren(svg);nav.append(settings);
    }
    const skip = document.querySelector(".portal-skip");
    if (skip) skip.after(nav); else document.body.prepend(nav);
    const mobile = document.createElement('nav');
    mobile.id = 'osk-mobile-nav';
    mobile.hidden = true;
    mobile.setAttribute('aria-label','Быстрые разделы');
    const choices = [
      ['home','/','Главная','M3 10.5 12 3l9 7.5v10H15v-7H9v7H3z'],
      ['companies','/companies/?view=clients','Клиенты','M4 20v-2a4 4 0 0 1 4-4h3a4 4 0 0 1 4 4v2M9.5 10.5a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7M17 11a3 3 0 0 0 0-6M17 14a4 4 0 0 1 4 4v2'],
      ['manager-desk','/admin/manager-desk/','Планы','M8 4h12v17H4V4h4m0-2v4h8V2M8 11l1.5 1.5 2.5-3M14 11h3M8 16l1.5 1.5L12 14M14 16h3'],
      ['references','/references/','Справочник','M12 5c-3-3-6-3-10-2v16c4-1 7-1 10 2 3-3 6-3 10-2V3c-4-1-7-1-10 2zM12 5v16']
    ];
    for (const [key, href, label, iconPath] of choices) {
      if (!allowed(user,key)) continue;
      const link = makeLink([key,href,label]);
      const icon = document.createElement('span');
      icon.className = 'osk-mobile-nav-icon';
      icon.setAttribute('aria-hidden','true');
      const svg = document.createElementNS('http://www.w3.org/2000/svg','svg');
      svg.setAttribute('viewBox','0 0 24 24');
      const path = document.createElementNS('http://www.w3.org/2000/svg','path');
      path.setAttribute('d',iconPath); svg.append(path); icon.append(svg);
      link.prepend(icon);
      mobile.append(link);
    }
    const mobileScreen = window.matchMedia('(max-width: 800px)');
    const mobileAssets = document.querySelector('link[href="/osk.webmanifest"]');
    if (mobileAssets && mobile.childElementCount > 1) {
      document.body.append(mobile);
      const syncMobile = () => {
        mobile.hidden = !mobileScreen.matches;
        document.body.classList.toggle('has-osk-mobile-nav',mobileScreen.matches);
      };
      syncMobile();
      if (mobileScreen.addEventListener) mobileScreen.addEventListener('change',syncMobile);
      else if (mobileScreen.addListener) mobileScreen.addListener(syncMobile);
    }
    const paint=()=>{
      const key=sectionKey(location.pathname,location.hash);
      const topLevel=key==='administration'||key==='manager-desk'?'admin':(key==='news'||key==='sales-news')?'home':key;
      document.documentElement.dataset.section=topLevel;
      const current=entries.find(([k])=>k===key);
      context.textContent=current?.[2]||'Главная';
      for(const a of [...nav.querySelectorAll('[data-nav-key]'),...mobile.querySelectorAll('[data-nav-key]')]){
        if(a.dataset.navKey===key)a.setAttribute('aria-current','page');
        else a.removeAttribute('aria-current');
      }
    };
    paint();window.addEventListener('hashchange',paint);
    document.addEventListener('click',ev=>{
      if(!menu.open)return;
      if(!menu.contains(ev.target)||ev.target.closest('a'))menu.open=false;
    });
    nav.addEventListener('keydown',ev=>{
      if(ev.key==='Escape'&&menu.open){ev.preventDefault();menu.open=false;toggle.focus();}
    });
    document.querySelectorAll('img[src*="osk-logo.png"]').forEach(img=>{
      if(img.closest('a'))return;
      const link=document.createElement('a');link.href='/';link.className='portal-logo-link';
      link.setAttribute('aria-label','Главная страница портала');img.replaceWith(link);link.append(img);
    });
    const header=document.querySelector('header');
    if(header){
      const fit=()=>document.documentElement.style.setProperty('--portal-content-top',Math.ceil(header.getBoundingClientRect().bottom)+'px');
      fit();if(typeof ResizeObserver==='function')new ResizeObserver(fit).observe(header);window.addEventListener('resize',fit);
    }
  }
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',mount,{once:true});else mount();
})();
