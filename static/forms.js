'use strict';
const recovery = document.querySelector('#recovery');
if (recovery) {
  const hint = document.getElementById('password-error');
  function validate() {
    const password = recovery.elements.password.value;
    const repeat = recovery.elements.repeat.value;
    hint.textContent = Array.from(password).length < 12 ?
      'Пароль не подходит. Введите не менее 12 символов.' :
      new TextEncoder().encode(password).length > 72 ?
      'Пароль не подходит. Допустимо не более 72 байт в UTF-8.' :
      repeat && password !== repeat ? 'Пароли не совпадают.' : '';
    hint.hidden = !hint.textContent;
    return hint.hidden;
  }
  recovery.elements.password.addEventListener('input', validate);
  recovery.elements.repeat.addEventListener('input', validate);
  recovery.addEventListener('submit', event => { if (!validate()) event.preventDefault(); });
}

document.querySelectorAll('.calendar').forEach(box => {
  const form = box.closest('form');
  const doctor = form.elements.doctor;
  const dates = form.elements.date;
  const slots = box.querySelector('.slots');
  const message = box.querySelector('p');
  const refresh = box.querySelector('button');
  const current = box.dataset.start.split('T');
  let version = 0, days = [];
  function render(selected) {
    slots.replaceChildren();
    const day = days.find(d => d.date === dates.value);
    if (!day) {
      message.textContent = 'Свободных мест нет. Выберите другого врача.';
      return;
    }
    message.textContent = 'Выберите время. Приём длится 30 минут. Занятые интервалы недоступны.';
    for (const [time, free] of Object.entries(day.times)) {
      const label = document.createElement('label');
      const input = document.createElement('input');
      input.type = 'radio';
      input.name = 'time';
      input.value = time;
      input.disabled = !free;
      input.required = free;
      input.checked = free && time === selected;
      const title = document.createElement('span');
      title.textContent = time + (free ? '' : ' · занято');
      label.append(input, title);
      slots.append(label);
    }
  }
  async function load(preferred, time) {
    const requestId = ++version;
    slots.replaceChildren();
    dates.disabled = true;
    dates.replaceChildren(new Option(doctor.value ? 'Загрузка…' : 'Выберите врача', ''));
    refresh.hidden = !doctor.value;
    message.textContent = doctor.value ? 'Проверяем расписание…' : 'Выберите врача для просмотра расписания.';
    if (!doctor.value) return;
    try {
      const url = '/availability/' + doctor.value + (box.dataset.visit ? '?visit=' + box.dataset.visit : '');
      const res = await fetch(url, {cache:'no-store'});
      if (!res.ok) throw Error();
      const data = await res.json();
      if (requestId !== version) return;
      days = data.days;
      dates.replaceChildren();
      for (const day of days) {
        const count = Object.values(day.times).filter(Boolean).length;
        const date = new Date(day.date+'T12:00:00').toLocaleDateString('ru-RU', {weekday:'short',day:'numeric',month:'long'});
        const choice = new Option(date+(count ? ' · свободно '+count : ' · всё занято'), day.date);
        choice.disabled = count === 0;
        dates.add(choice);
      }
      const free = [...dates.options].filter(o => !o.disabled);
      dates.disabled = !free.length;
      dates.value = (free.find(o => o.value === preferred) || free[0])?.value || '';
      render(dates.value === preferred ? time : '');
    } catch {
      if (requestId !== version) return;
      dates.replaceChildren(new Option('Нет данных', ''));
      message.textContent = 'Не удалось получить расписание. Обновите его или войдите заново.';
    }
  }
  dates.addEventListener('change', () => render(''));
  doctor.addEventListener('change', () => load(dates.value));
  refresh.addEventListener('click', () => load(dates.value, slots.querySelector(':checked')?.value));
  form.addEventListener('submit', event => {
    if (event.submitter?.value !== 'cancel' && !slots.querySelector('input:checked:enabled')) {
      event.preventDefault();
      message.textContent = 'Выберите доступную дату и время приёма.';
    }
  });
  if (doctor.value) load(current[0],current[1]);
});
