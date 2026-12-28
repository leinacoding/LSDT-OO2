(() => {
  'use strict';

  const shell = document.querySelector('.app-shell:not(.admin-shell)');
  if (!shell) return;

  const topbar = shell.querySelector('.topbar');
  const mainNav = shell.querySelector('.main-nav');
  const footer = shell.querySelector('.footer');

  topbar?.setAttribute('data-public-header', 'ready');
  mainNav?.setAttribute('data-public-navbar', 'ready');
  footer?.setAttribute('data-public-footer', 'ready');

  const navLinks = Array.from(shell.querySelectorAll('.main-nav .main-nav-link'));
  const panels = Array.from(shell.querySelectorAll('.studio-panel'));
  const grid = shell.querySelector('.studio-grid');
  const center = shell.querySelector('.center-panel');
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');

  const setActiveNavLink = (link) => {
    navLinks.forEach((item) => {
      const active = item === link;
      item.classList.toggle('active', active);
      if (active) item.setAttribute('aria-current', 'location');
      else item.removeAttribute('aria-current');
    });
  };

  const showPanel = (targetId, link = null) => {
    if (!panels.length) return;
    const selected = panels.find((panel) => panel.id === targetId) || null;

    document.body.classList.toggle('has-center-nav-selection', Boolean(selected));
    if (selected) {
      const listingAreas = shell.querySelector('.lsdt-business-areas');
      if (listingAreas) delete listingAreas.dataset.activeView;
      center?.classList.remove('lsdt-view-active');
    }
    grid?.classList.toggle('is-focused', Boolean(selected));
    panels.forEach((panel) => {
      panel.classList.toggle('is-visible', panel === selected);
    });

    if (link) setActiveNavLink(link);
    else {
      const matchingLink = navLinks.find((item) => {
        try {
          return new URL(item.href, window.location.href).hash === `#${targetId}`;
        } catch {
          return false;
        }
      });
      setActiveNavLink(matchingLink || null);
    }

    if (selected && center) {
      const navOffset = mainNav?.getBoundingClientRect().height || 0;
      window.setTimeout(() => {
        if (!selected.classList.contains('is-visible')) return;
        window.scrollTo({
          top: Math.max(0, selected.getBoundingClientRect().top + window.scrollY - navOffset - 12),
          behavior: reducedMotion.matches ? 'auto' : 'smooth',
        });
      }, 80);
    }
  };

  navLinks.forEach((link) => {
    link.addEventListener('click', (event) => {
      const destination = new URL(link.href, window.location.href);
      if (
        destination.origin !== window.location.origin
        || destination.pathname !== window.location.pathname
        || !destination.hash
      ) {
        return;
      }

      const targetId = destination.hash.slice(1);
      if (!panels.some((panel) => panel.id === targetId)) return;

      event.preventDefault();
      showPanel(targetId, link);

      if (window.location.hash !== destination.hash) {
        window.history.pushState(null, '', `${destination.pathname}${destination.search}${destination.hash}`);
      }
    });
  });

  const applyHash = () => showPanel(window.location.hash.slice(1));
  applyHash();
  window.addEventListener('popstate', applyHash);
})();
