(() => {
  'use strict';

  const dashboard = document.querySelector('.dashboard-layout');
  if (!dashboard) return;

  const sidebar = dashboard.querySelector('.dashboard-sidebar');
  const toggle = dashboard.querySelector('[data-dashboard-nav-toggle]');
  const nav = dashboard.querySelector('[data-dashboard-nav]');

  if (sidebar && toggle && nav) {
    const setOpen = (isOpen) => {
      sidebar.classList.toggle('is-open', isOpen);
      toggle.setAttribute('aria-expanded', String(isOpen));
      toggle.setAttribute('aria-label', isOpen ? 'Close dashboard navigation' : 'Open dashboard navigation');
    };

    toggle.hidden = false;
    toggle.addEventListener('click', () => {
      setOpen(toggle.getAttribute('aria-expanded') !== 'true');
    });

    nav.addEventListener('click', (event) => {
      if (event.target.closest('a, button')) setOpen(false);
    });

    window.addEventListener('resize', () => {
      if (window.innerWidth > 800) setOpen(false);
    });
  }

  const sectionLinks = Array.from(
    dashboard.querySelectorAll('.dashboard-content-nav a, .dashboard-section-nav a, .workspace-nav a')
  );
  sectionLinks.forEach((link) => {
    link.addEventListener('click', () => {
      sectionLinks.forEach((item) => item.classList.remove('is-active'));
      link.classList.add('is-active');
    });
  });

  document.querySelectorAll('[data-office-message-open]').forEach((button) => {
    const dialog = document.querySelector('#dashboard-office-message');
    if (!dialog) return;
    button.addEventListener('click', () => {
      if (typeof dialog.showModal === 'function') dialog.showModal();
    });
  });

  const hash = window.location.hash.slice(1);
  if (hash) {
    requestAnimationFrame(() => {
      const target = document.getElementById(hash);
      if (target) target.scrollIntoView({ behavior: 'auto', block: 'start' });
    });
  }
})();
