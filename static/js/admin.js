(() => {
  'use strict';
  const dialog = document.querySelector('[data-command-dialog]');
  const input = document.querySelector('[data-command-input]');
  const results = [...document.querySelectorAll('[data-command-item]')];
  const open = () => {
    if (!dialog || dialog.open) return;
    if (typeof dialog.showModal === 'function') dialog.showModal();
    else dialog.setAttribute('open', '');
    input?.focus();
  };
  document.querySelectorAll('[data-command-open]').forEach((button) => button.addEventListener('click', open));
  document.addEventListener('keydown', (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
      event.preventDefault();
      open();
    }
  });
  input?.addEventListener('input', () => {
    const query = input.value.trim().toLowerCase();
    results.forEach((item) => {
      const searchableText = item.dataset.commandItemName || item.textContent.toLowerCase();
      item.hidden = Boolean(query && !searchableText.includes(query));
    });
  });
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && dialog?.open) dialog.close();
  });
  dialog?.addEventListener('click', (event) => {
    if (event.target === dialog) dialog.close();
  });
  const navToggle = document.querySelector('[data-admin-nav-toggle]');
  const navSidebar = document.querySelector('#admin-sidebar-nav');
  const navBackdrop = document.querySelector('[data-admin-nav-close]');
  const setMobileNav = (open) => {
    if (!navToggle || !navSidebar || !navBackdrop) return;
    navSidebar.classList.toggle('is-open', open);
    navBackdrop.hidden = !open;
    navToggle.setAttribute('aria-expanded', String(open));
    document.body.classList.toggle('admin-nav-open', open);
  };
  navToggle?.addEventListener('click', () => setMobileNav(!navSidebar?.classList.contains('is-open')));
  navBackdrop?.addEventListener('click', () => setMobileNav(false));
  navSidebar?.querySelectorAll('a').forEach((link) => link.addEventListener('click', () => setMobileNav(false)));
  document.addEventListener('click', (event) => {
    if (!(event.target instanceof Element) || !navSidebar?.classList.contains('is-open')) return;
    if (!navSidebar.contains(event.target) && !navToggle?.contains(event.target)) setMobileNav(false);
  });
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && navSidebar?.classList.contains('is-open')) setMobileNav(false);
  });

  const moduleSearch = document.querySelector('[data-module-search]');
  const moduleCards = [...document.querySelectorAll('[data-admin-module-card]')];
  const searchStatus = document.querySelector('[data-module-search-status]');
  moduleSearch?.addEventListener('input', () => {
    const query = moduleSearch.value.trim().toLowerCase();
    let visibleCount = 0;
    moduleCards.forEach((card) => {
      const matches = !query || card.textContent.toLowerCase().includes(query);
      card.hidden = !matches;
      if (matches) visibleCount += 1;
    });
    document.querySelectorAll('.modules-grid').forEach((grid) => {
      grid.hidden = !grid.querySelector('[data-admin-module-card]:not([hidden])');
    });
    document.querySelectorAll('.admin-module-section').forEach((section) => {
      section.hidden = !section.querySelector('[data-admin-module-card]:not([hidden])');
    });
    if (searchStatus) {
      searchStatus.hidden = !query;
      searchStatus.textContent = visibleCount ? `${visibleCount} matching modules` : 'No modules match your search.';
    }
  });

  document.querySelectorAll('[data-category-toggle]').forEach((button) => {
    button.addEventListener('click', () => {
      const card = button.closest('[data-category-card]');
      const services = card?.querySelector('.category-service-list');
      if (!services) return;
      const expanded = button.getAttribute('aria-expanded') === 'true';
      button.setAttribute('aria-expanded', String(!expanded));
      button.querySelector('span').textContent = expanded ? 'Show services' : 'Hide services';
      services.hidden = expanded;
      card.classList.toggle('is-collapsed', expanded);
    });
  });

  document.addEventListener('click', (event) => {
    if (!(event.target instanceof Element)) return;
    const activeCard = event.target.closest('[data-category-card]');
    document.querySelectorAll('[data-category-card]').forEach((card) => {
      if (card === activeCard) return;
      const toggle = card.querySelector('[data-category-toggle]');
      const services = card.querySelector('.category-service-list');
      if (!toggle || !services || toggle.getAttribute('aria-expanded') !== 'true') return;
      toggle.setAttribute('aria-expanded', 'false');
      const label = toggle.querySelector('span');
      if (label) label.textContent = 'Show services';
      services.hidden = true;
      card.classList.add('is-collapsed');
    });
  });
})();
