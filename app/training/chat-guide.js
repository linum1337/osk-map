(() => {
  const demo = document.querySelector('[data-osk-chat-demo]');
  if (!demo) return;
  const screens = [...demo.querySelectorAll('[data-osk-chat-screen]')];
  const steps = [...demo.querySelectorAll('[data-osk-chat-jump]')];
  const form = demo.querySelector('[data-osk-chat-form]');
  const result = demo.querySelector('[data-osk-chat-result]');
  function show(index) {
    if (!screens[index]) return;
    screens.forEach((screen, i) => { screen.hidden = index !== i; });
    steps.forEach((step, i) => {
      if (index === i) step.setAttribute('aria-current', 'step');
      else step.removeAttribute('aria-current');
    });
    screens[index].querySelector('h6').focus({preventScroll: true});
  }
  demo.querySelectorAll('[data-osk-chat-jump], [data-osk-chat-next]').forEach(button => {
    button.addEventListener('click', () => show(Number(button.dataset.oskChatJump ?? button.dataset.oskChatNext)));
  });
  const toggle = demo.querySelector('[data-osk-chat-members-toggle]');
  const members = demo.querySelector('#osk-chat-members');
  toggle.addEventListener('click', () => {
    members.hidden = !members.hidden;
    toggle.setAttribute('aria-expanded', String(!members.hidden));
  });
  form.addEventListener('submit', event => {
    event.preventDefault();
    result.textContent = 'Готово: в реальном чате проверь, что сотрудник появился в списке участников. Это был макет, приглашение не отправлено.';
  });
  form.addEventListener('change', () => { result.textContent = ''; });
  demo.hidden = false;
})();
