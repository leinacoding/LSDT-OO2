(() => {
  'use strict';

  const page = document.body;
  if (!page?.classList.contains('home-page')) return;

  page.classList.add('home-enhanced-ready');

  const revealTargets = document.querySelectorAll(
    '.studio-panel, .lsdt-listing-card, .service-card, .right-widget, .category-showcase'
  );

  revealTargets.forEach((element) => element.classList.add('home-reveal'));

  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    revealTargets.forEach((element) => element.classList.add('is-revealed'));
  } else if ('IntersectionObserver' in window) {
    const observer = new IntersectionObserver((entries, revealObserver) => {
      entries.forEach((entry) => {
        if (!entry.isIntersecting) return;
        entry.target.classList.add('is-revealed');
        revealObserver.unobserve(entry.target);
      });
    }, {
      rootMargin: '0px 0px -8% 0px',
      threshold: 0.08,
    });

    revealTargets.forEach((element) => observer.observe(element));
  } else {
    revealTargets.forEach((element) => element.classList.add('is-revealed'));
  }

  const searchInput = document.querySelector('#catalog-query');
  const searchForm = document.querySelector('#catalog-search-form');
  if (searchInput && searchForm) {
    searchInput.addEventListener('keydown', (event) => {
      if (event.key === 'Escape') {
        searchInput.value = '';
        searchForm.requestSubmit();
      }
    });
  }

  const navLinks = Array.from(document.querySelectorAll('.main-nav a[href*="#"]'));
  if (navLinks.length && 'IntersectionObserver' in window) {
    const sections = navLinks
      .map((link) => ({
        link,
        section: document.querySelector(link.hash),
      }))
      .filter(({ section }) => section);

    const navObserver = new IntersectionObserver((entries) => {
      const visible = entries
        .filter((entry) => entry.isIntersecting)
        .sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top)[0];
      if (!visible) return;

      navLinks.forEach((link) => link.removeAttribute('aria-current'));
      const current = sections.find(({ section }) => section === visible.target);
      current?.link.setAttribute('aria-current', 'location');
    }, {
      rootMargin: '-18% 0px -68% 0px',
      threshold: 0.08,
    });

    sections.forEach(({ section }) => navObserver.observe(section));
  }
})();
