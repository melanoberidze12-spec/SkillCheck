document.addEventListener('DOMContentLoaded', () => {
  // Burger menu logic
  const burger = document.getElementById('burger');
  const navLinks = document.getElementById('nav-links');
  if (burger && navLinks) {
    burger.addEventListener('click', () => {
      const open = navLinks.classList.toggle('show');
      burger.setAttribute('aria-expanded', String(open));
      burger.setAttribute('aria-label', open ? 'Close menu' : 'Open menu');
    });
  }

  // Quiz form validation
  const form = document.getElementById('quizForm');
  if (form) {
    const numInput = form.querySelector('input[name="num_questions"]');
    if (numInput) {
      numInput.addEventListener('input', () => {
        numInput.value = numInput.value.replace(/[^0-9]/g, '');
      });
    }
  }

  // Loading state on forms that call the AI (also stops double submits)
  document.querySelectorAll('form[data-loading]').forEach((f) => {
    f.addEventListener('submit', () => {
      const btn = f.querySelector('button[type=submit], button:not([type])');
      if (!btn || btn.disabled) return;
      btn.disabled = true;
      btn.innerHTML = '<span class="spinner" aria-hidden="true"></span>' + f.dataset.loading;
    });
  });

  // Dark mode toggle (remembers the choice; otherwise follows the system setting)
  const root = document.documentElement;
  const toggle = document.querySelector('[data-theme-toggle]');
  const label = () => {
    if (!toggle) return;
    const dark = root.getAttribute('data-theme') === 'dark';
    toggle.setAttribute('aria-label', dark ? 'Switch to light mode' : 'Switch to dark mode');
    toggle.title = dark ? 'Light mode' : 'Dark mode';
  };
  if (toggle) {
    toggle.addEventListener('click', () => {
      const next = root.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
      root.setAttribute('data-theme', next);
      try { localStorage.setItem('theme', next); } catch (e) {}
      label();
    });
  }
  const sys = window.matchMedia('(prefers-color-scheme: dark)');
  const follow = (e) => {
    let saved = null;
    try { saved = localStorage.getItem('theme'); } catch (err) {}
    if (!saved) { root.setAttribute('data-theme', e.matches ? 'dark' : 'light'); label(); }
  };
  if (sys.addEventListener) sys.addEventListener('change', follow);
  label();

  // Navigation: shadow once the page scrolls; close the account menu on outside click or Escape
  const siteNav = document.getElementById('site-nav');
  if (siteNav) {
    const onScroll = () => siteNav.classList.toggle('scrolled', window.scrollY > 8);
    window.addEventListener('scroll', onScroll, { passive: true });
    onScroll();
  }
  const account = document.querySelector('.account');
  if (account) {
    document.addEventListener('click', (e) => { if (!account.contains(e.target)) account.open = false; });
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape') account.open = false; });
  }

  // Quiz form: practice quiz vs mock exam, timer
  const quizForm = document.getElementById('quizForm');
  if (quizForm) {
    const modeInputs = quizForm.querySelectorAll('input[name="mode"]');
    const examStyle = quizForm.querySelector('[data-exam-style]');
    const timerBox = quizForm.querySelector('input[name="timer"]');
    const minutesRow = quizForm.querySelector('[data-timer-minutes]');
    const minutes = quizForm.querySelector('input[name="time_limit"]');
    const count = quizForm.querySelector('input[name="num_questions"]');
    const label = quizForm.querySelector('[data-submit-label]');
    const isExam = () => [...modeInputs].some((i) => i.checked && i.value === 'exam');
    const syncTimer = () => { if (minutesRow) minutesRow.hidden = !(timerBox && timerBox.checked); };
    const syncMode = (fromUser) => {
      const exam = isExam();
      if (examStyle) examStyle.hidden = !exam;
      if (label) label.textContent = exam ? 'Generate my mock exam' : 'Generate my quiz';
      if (exam && fromUser && timerBox && !timerBox.checked) {
        timerBox.checked = true;
        if (minutes && !minutes.value) minutes.value = Math.max(10, (Number(count && count.value) || 5) * 3);
      }
      syncTimer();
    };
    modeInputs.forEach((i) => i.addEventListener('change', () => syncMode(true)));
    if (timerBox) timerBox.addEventListener('change', () => {
      if (timerBox.checked && minutes && !minutes.value) minutes.value = Math.max(10, (Number(count && count.value) || 5) * 3);
      syncTimer();
      if (timerBox.checked && minutes) minutes.focus();
    });
    syncMode(false);
  }

  // Landing page demo video: big play button, chapter buttons, current chapter
  const demo = document.getElementById('demoVideo');
  if (demo) {
    const wrap = demo.closest('.lp-video');
    const chapters = [...document.querySelectorAll('.lp-chapters [data-seek]')];
    const play = () => { const p = demo.play(); if (p && p.catch) p.catch(() => {}); };
    document.querySelectorAll('[data-play-demo]').forEach((btn) => btn.addEventListener('click', (e) => {
      e.preventDefault();
      document.getElementById('demo').scrollIntoView({ behavior: 'smooth', block: 'center' });
      play();
    }));
    chapters.forEach((btn) => btn.addEventListener('click', () => {
      const go = () => { demo.currentTime = Number(btn.dataset.seek); play(); };
      if (demo.readyState >= 1) go(); else { demo.addEventListener('loadedmetadata', go, { once: true }); demo.load(); }
    }));
    demo.addEventListener('play', () => { wrap.classList.add('playing'); demo.controls = true; });
    demo.addEventListener('timeupdate', () => {
      let current = null;
      chapters.forEach((b) => { if (demo.currentTime >= Number(b.dataset.seek) - 0.2) current = b; });
      chapters.forEach((b) => b.classList.toggle('on', b === current));
    });
  }

  // Upload drop zone: show what was chosen
  document.querySelectorAll('[data-dropzone]').forEach((zone) => {
    const input = zone.querySelector('input[type=file]');
    const text = zone.querySelector('[data-dropzone-text]');
    if (!input || !text) return;
    input.addEventListener('change', () => {
      const n = input.files.length;
      text.textContent = n === 1 ? input.files[0].name : n ? `${n} files chosen` : text.textContent;
    });
    ['dragenter', 'dragover'].forEach((ev) => input.addEventListener(ev, () => zone.classList.add('over')));
    ['dragleave', 'drop'].forEach((ev) => input.addEventListener(ev, () => zone.classList.remove('over')));
  });

  // Show page range only when studying from a document
  const docSelect = document.querySelector('select[name="document"]');
  const range = document.querySelector('[data-page-range]');
  if (docSelect && range) {
    const sync = () => { range.hidden = !docSelect.value; };
    docSelect.addEventListener('change', sync);
    sync();
  }

  // Quiz progress bar + warning before leaving with unsaved answers
  const quiz = document.querySelector('form[data-quiz]');
  if (quiz) {
    const items = [...quiz.querySelectorAll('[data-q]')];
    const bar = quiz.querySelector('[data-progress]');
    const label = quiz.querySelector('[data-progress-label]');
    let submitting = false;
    const answered = (item) => {
      const box = item.querySelector('textarea');
      return box ? box.value.trim() !== '' : !!item.querySelector('input[type=radio]:checked');
    };
    const update = () => {
      const done = items.filter(answered).length;
      if (bar) bar.style.width = (items.length ? (100 * done) / items.length : 0) + '%';
      if (label) label.textContent = `${done} of ${items.length} answered`;
    };
    quiz.addEventListener('input', update);
    quiz.addEventListener('change', update);
    update();
    quiz.addEventListener('submit', () => { submitting = true; });

    // Countdown for timed quizzes and mock exams; hands the answers in when time is up.
    const timerBox = quiz.querySelector('[data-timer]');
    if (timerBox && quiz.dataset.remaining !== undefined) {
      const text = timerBox.querySelector('[data-timer-text]');
      const endAt = Date.now() + Number(quiz.dataset.remaining) * 1000;
      const fmt = (sec) => `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, '0')}`;
      const tick = () => {
        const left = Math.max(0, Math.round((endAt - Date.now()) / 1000));
        text.textContent = fmt(left);
        timerBox.classList.toggle('low', left <= 300);
        timerBox.classList.toggle('critical', left <= 60);
        if (left === 0) {
          clearInterval(timerId);
          submitting = true;
          timerBox.querySelector('small').textContent = 'Time is up: handing in…';
          quiz.dispatchEvent(new Event('submit', { cancelable: true }));
          quiz.submit();
        }
      };
      const timerId = setInterval(tick, 1000);
      tick();
    }
    window.addEventListener('beforeunload', (e) => {
      if (!submitting && items.some(answered)) { e.preventDefault(); e.returnValue = ''; }
    });
  }
});

// Registration form validation
document.addEventListener('DOMContentLoaded', () => {
  const form = document.getElementById('registerForm');
  if (!form) return;
  const { username, first_name: firstName, last_name: lastName, email, password1, password2 } = form;
  const errors = {
    username: document.getElementById('usernameError'),
    firstName: document.getElementById('firstNameError'),
    lastName: document.getElementById('lastNameError'),
    email: document.getElementById('emailError'),
    password1: document.getElementById('password1Error'),
    password2: document.getElementById('password2Error'),
    agree: document.getElementById('agreeError'),
  };
  document.getElementById('togglePassword1')?.addEventListener('change', function () {
    password1.type = this.checked ? 'text' : 'password';
  });
  document.getElementById('togglePassword2')?.addEventListener('change', function () {
    password2.type = this.checked ? 'text' : 'password';
  });
  form.addEventListener('submit', (e) => {
    let valid = true;
    Object.values(errors).forEach((err) => { if (err) err.textContent = ''; });
    const fail = (key, msg) => { if (errors[key]) errors[key].textContent = msg; valid = false; };
    if (username.value.trim().length < 3) fail('username', 'Username must be at least 3 characters.');
    if (!firstName.value.trim()) fail('firstName', 'First name is required.');
    if (!lastName.value.trim()) fail('lastName', 'Last name is required.');
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.value)) fail('email', 'Enter a valid email address.');
    if (password1.value.length < 8) fail('password1', 'Password must be at least 8 characters.');
    if (password1.value !== password2.value) fail('password2', 'Passwords do not match.');
    if (form.agree && !form.agree.checked) fail('agree', 'Please accept the privacy policy to create an account.');
    if (!valid) e.preventDefault();
  });
});

// Login form validation
document.addEventListener('DOMContentLoaded', () => {
  const loginForm = document.getElementById('loginForm');
  if (!loginForm) return;
  const usernameInput = document.getElementById('username');
  const passwordInput = document.getElementById('password');
  const usernameError = document.getElementById('usernameError');
  const passwordError = document.getElementById('passwordError');
  loginForm.addEventListener('submit', (e) => {
    let valid = true;
    usernameError.textContent = '';
    passwordError.textContent = '';
    if (!usernameInput.value.trim()) { usernameError.textContent = 'Username is required'; valid = false; }
    if (!passwordInput.value.trim()) { passwordError.textContent = 'Password is required'; valid = false; }
    if (!valid) e.preventDefault();
  });
  document.getElementById('togglePassword')?.addEventListener('change', function () {
    passwordInput.type = this.checked ? 'text' : 'password';
  });
});

// Cookie banner
document.addEventListener('DOMContentLoaded', () => {
  const banner = document.getElementById('cookie-banner');
  const acceptBtn = document.getElementById('accept-cookies');
  if (banner && !localStorage.getItem('cookieAccepted')) banner.style.display = 'block';
  acceptBtn?.addEventListener('click', () => {
    localStorage.setItem('cookieAccepted', 'true');
    banner.style.display = 'none';
  });
});
