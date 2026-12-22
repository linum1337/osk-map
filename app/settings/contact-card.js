(() => {
  'use strict';
  const form = document.getElementById('osk-contact-form');
  const output = document.getElementById('osk-contact-output');
  const empty = document.getElementById('osk-contact-empty');
  const error = document.getElementById('osk-contact-error');
  const status = document.getElementById('osk-contact-status');
  const canvas = document.getElementById('osk-contact-canvas');
  const generate = document.getElementById('osk-contact-generate');
  const encoder = new TextEncoder();
  const fields = Array.from(form.querySelectorAll('[data-field]'));
  const storageKey = 'osk-contact-card:v1:' + window.CURRENT_USER?.login;
  const saveButton = document.getElementById('osk-contact-save');
  const clearSaved = document.getElementById('osk-contact-clear-saved');
  const storageStatus = document.getElementById('osk-contact-storage-status');
  let card = '';


  // Escape vCard TEXT values; never interpret input as HTML, and prevent property injection.
  const text = value => value.replace(/\\/g, '\\\\').replace(/\r\n|\r|\n/g, '\\n').replace(/([,;])/g, '\\$1');
  const value = field => form.querySelector('[data-field="' + field + '"]').value.trim();

  function buildCard() {
    const given = value('given');
    const family = value('family');
    const patronymic = value('patronymic');
    const name = [family, given, patronymic].filter(Boolean).join(' ');
    const rawPhone = value('phone');
    const email = value('email');
    if (!given || !family) throw new Error('Укажите фамилию и имя.');
    if (!rawPhone && !email) throw new Error('Укажите телефон или рабочую почту.');
    const phone = rawPhone.replace(/[ ().-]/g, '');
    if (rawPhone && !/^\+?\d{7,15}$/.test(phone)) throw new Error('Проверьте номер: от 7 до 15 цифр, можно начать с «+».');
    const lines = ['BEGIN:VCARD', 'VERSION:3.0', 'N:' + text(family) + ';' + text(given) + ';' + text(patronymic) + ';;', 'FN:' + text(name)];
    if (phone) lines.push('TEL;TYPE=WORK,VOICE:' + phone);
    if (email) lines.push('EMAIL;TYPE=INTERNET,WORK:' + text(email));
    lines.push('ORG:' + text(document.getElementById('osk-contact-company').textContent));
    lines.push('END:VCARD', '');
    return {name, lines};
  }

  // .vcf folding counts bytes, not JS characters, and never divides a UTF-8 code point.
  function fold(line) {
    let result = '';
    let width = 0;
    for (const char of line) {
      const size = encoder.encode(char).length;
      if (width + size > 75) {
        result += '\r\n ';
        width = 1;
      }
      result += char;
      width += size;
    }
    return result;
  }

  function renderQr(payload) {
    // Use locally bundled QR generator, with UTF-8 bytes for Cyrillic names.
    qrcode.stringToBytes = input => Array.from(encoder.encode(input));
    const qr = qrcode(0, 'M');
    qr.addData(payload, 'Byte');
    qr.make();
    const modules = qr.getModuleCount();
    const quiet = 4;
    const pixel = 12;
    canvas.width = canvas.height = (modules + 2 * quiet) * pixel;
    const context = canvas.getContext('2d');
    context.fillStyle = '#fff';
    context.fillRect(0, 0, canvas.width, canvas.height);
    context.fillStyle = '#000';
    for (let row = 0; row < modules; row++) {
      for (let col = 0; col < modules; col++) {
        if (qr.isDark(row, col)) context.fillRect((col + quiet) * pixel, (row + quiet) * pixel, pixel, pixel);
      }
    }
  }

  function clearPreview() {
    card = '';
    canvas.width = canvas.height = 0;
    document.getElementById('osk-contact-person').textContent = '';
    output.hidden = true;
    empty.hidden = false;
    error.hidden = true;
    status.textContent = '';
  }

  function save(blob, filename) {
    if (!blob) {
      status.textContent = 'Не удалось создать файл. Попробуйте ещё раз.';
      return;
    }
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    // Keep this internal download link outside the portal permissions CSS.
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
  }

  if (typeof qrcode !== 'function') {
    error.textContent = 'Не удалось загрузить генератор. Обновите страницу.';
    error.hidden = false;
    return;
  }
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey));
    if (saved && typeof saved === 'object') {
      for (const field of fields) {
        const savedValue = saved[field.dataset.field];
        if (typeof savedValue === 'string') field.value = savedValue.slice(0, field.maxLength);
      }
      clearSaved.hidden = false;
    }
  } catch {
    // Generation does not require browser storage.
  }
  saveButton.disabled = false;
  saveButton.addEventListener('click', () => {
    if (!form.reportValidity()) return;
    try {
      buildCard();
      const saved = Object.fromEntries(fields.map(field => [field.dataset.field, field.value.trim()]));
      localStorage.setItem(storageKey, JSON.stringify(saved));
      clearSaved.hidden = false;
      storageStatus.textContent = 'Данные сохранены в этом браузере.';
      error.hidden = true;
    } catch (problem) {
      const storageError = problem instanceof DOMException;
      error.textContent = storageError ? 'Браузер не разрешил сохранить данные.' : problem.message;
      error.hidden = false;
    }
  });
  clearSaved.addEventListener('click', () => {
    try {
      localStorage.removeItem(storageKey);
      form.reset();
      clearSaved.hidden = true;
      storageStatus.textContent = 'Сохранённые данные удалены.';
    } catch {
      storageStatus.textContent = 'Браузер не разрешил удалить данные.';
    }
  });
  generate.disabled = false;
  form.addEventListener('input', clearPreview);
  form.addEventListener('reset', clearPreview);
  form.addEventListener('submit', event => {
    event.preventDefault();
    clearPreview();
    try {
      const {name, lines} = buildCard();
      const payload = lines.join('\r\n');
      if (encoder.encode(payload).length > 700) throw new Error('В визитке слишком много текста для удобного сканирования. Сократите дополнительные поля.');
      renderQr(payload);
      card = lines.map(fold).join('\r\n');
      document.getElementById('osk-contact-person').textContent = name;
      empty.hidden = true;
      output.hidden = false;
      status.textContent = 'Визитка готова.';
      document.getElementById('contact-preview-title').focus({preventScroll: true});
      if (matchMedia('(max-width:800px)').matches) document.querySelector('.osk-contact-preview').scrollIntoView({block: 'start'});
    } catch (problem) {
      error.textContent = problem instanceof Error && problem.message ? problem.message : 'Не удалось создать QR-код.';
      error.hidden = false;
    }
  });
  document.getElementById('osk-contact-png').addEventListener('click', () => {
    if (card) canvas.toBlob(blob => save(blob, 'OSK-QR.png'), 'image/png');
  });
  document.getElementById('osk-contact-vcf').addEventListener('click', () => {
    if (card) save(new Blob([card], {type: 'text/vcard;charset=utf-8'}), 'OSK-Contact.vcf');
  });
})();
