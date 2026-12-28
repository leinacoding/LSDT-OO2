document.addEventListener('DOMContentLoaded', function () {
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const sidebar = document.querySelector('.user-sidebar');
  const menuToggle = document.querySelector('[data-user-menu-toggle]');

  document.querySelectorAll('.user-nav a[href^="#"]').forEach(function (link) {
    link.addEventListener('click', function (event) {
      const target = document.querySelector(link.hash);
      if (!target) return;
      event.preventDefault();
      document.querySelectorAll('.user-nav a').forEach(function (item) {
        item.classList.toggle('is-active', item === link);
      });
      if (sidebar) sidebar.classList.remove('is-open');
      menuToggle?.setAttribute('aria-expanded', 'false');
      window.history.replaceState(null, '', link.hash);
      window.requestAnimationFrame(function () {
        target.scrollIntoView({
          behavior: reducedMotion ? 'auto' : 'smooth',
          block: 'start',
        });
      });
    });
  });

  const requestDialog = document.getElementById('user-request-dialog');
  const supportDialog = document.getElementById('user-support-dialog');

  document.querySelectorAll('[data-user-request-open]').forEach(function (button) {
    button.addEventListener('click', function () {
      requestDialog?.showModal();
    });
  });
  document.querySelectorAll('[data-user-support-open]').forEach(function (button) {
    button.addEventListener('click', function () {
      supportDialog?.showModal();
    });
  });
  document.querySelectorAll('[data-user-dialog-close]').forEach(function (button) {
    button.addEventListener('click', function () {
      button.closest('dialog')?.close();
    });
  });
  document.querySelectorAll('.user-dialog').forEach(function (dialog) {
    dialog.addEventListener('click', function (event) {
      if (event.target === dialog) dialog.close();
    });
  });

  document.querySelectorAll('.user-workspace form').forEach(function (form) {
    form.addEventListener('submit', function () {
      const submit = form.querySelector('[type="submit"]');
      if (!submit || submit.disabled) return;
      submit.disabled = true;
      submit.dataset.userOriginalText = submit.textContent;
      submit.textContent = 'Saving...';
    });
  });
});
