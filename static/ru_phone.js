'use strict';
(() => {
  const field = document.querySelector('input[name="phone"]');
  const error = document.getElementById('phone-error');
  function validate() {
    const ok = /^(?:[+]7|7|8)[0-9]{10}$/.test(field.value.trim());
    field.setAttribute('aria-invalid', String(!ok));
    error.hidden = ok;
    error.textContent = ok ? '' : 'Неверный формат номера. Укажите +7, 7 или 8 и ещё 10 цифр без пробелов, скобок и дефисов. Например, +79001234567.';
    return ok;
  }
  field.addEventListener('blur', validate);
  field.addEventListener('input', () => { if (!error.hidden) validate(); });
  field.addEventListener('invalid', validate);
  field.form.addEventListener('submit', event => {
    if (!validate()) {
      event.preventDefault();
      field.focus();
    }
  });
})();
