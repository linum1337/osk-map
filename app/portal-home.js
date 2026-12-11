(() => {
  'use strict';
  const user = window.CURRENT_USER;
  if (!user) return;
  const labels = {admin:'Администратор', manager:'Менеджер', warehouse:'Склад'};
  const account = document.getElementById('portal-account');
  if (account) {
    account.textContent = [user.login, labels[user.role]].filter(Boolean).join(' · ');
    account.hidden = false;
  }
  const exportLabel = document.getElementById('portal-rights');
  if (exportLabel && user.canExport) {
    exportLabel.textContent = 'Выгрузки доступны';
    exportLabel.hidden = false;
  }
  for (const section of document.querySelectorAll('.portal-group')) {
    const cards = [...section.querySelectorAll('.portal-card')];
    section.hidden = !cards.some(card => !card.hidden && !card.hasAttribute('data-access-denied') &&
      (!card.dataset.permission || user.permissions?.[card.dataset.permission]));
  }
})();
