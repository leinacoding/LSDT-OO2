(() => {
  'use strict';

  const memberWorkspace = document.querySelector('.user-workspace');
  if (memberWorkspace) {
    const memberMain = memberWorkspace.querySelector('.user-main');
    const memberNavigation = Array.from(memberWorkspace.querySelectorAll('.user-nav a[href^="#"]'));
    const sidebar = memberWorkspace.querySelector('.user-sidebar');
    const menuToggle = memberWorkspace.querySelector('[data-user-menu-toggle]');
    const sectionGrid = memberMain?.querySelector('.user-section-grid');
    const contentBlocks = memberMain
      ? Array.from(memberMain.children).filter((element) => (
        element.matches('.user-overview, .user-section-grid, .user-panel')
      ))
      : [];
    const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    const setActiveNavigation = (hash) => {
      memberNavigation.forEach((link) => {
        const isActive = link.hash === hash;
        link.classList.toggle('is-active', isActive);
        if (isActive) {
          link.setAttribute('aria-current', 'page');
        } else {
          link.removeAttribute('aria-current');
        }
      });
    };

    const showAllSections = () => {
      contentBlocks.forEach((block) => {
        block.hidden = false;
      });
      if (sectionGrid) {
        sectionGrid.classList.remove('is-focused');
        Array.from(sectionGrid.children).forEach((section) => {
          section.hidden = false;
        });
      }
      setActiveNavigation('#user-overview');
    };

    const showSelectedSection = (target, hash) => {
      const panel = target.closest('.user-panel, .user-overview');
      if (!panel) return;
      const parentGrid = panel.closest('.user-section-grid');
      contentBlocks.forEach((block) => {
        block.hidden = block !== (parentGrid || panel);
      });
      if (parentGrid) {
        parentGrid.classList.add('is-focused');
        const group = panel.dataset.dashboardGroup;
        Array.from(parentGrid.children).forEach((section) => {
          section.hidden = section !== panel
            && (!group || section.dataset.dashboardGroup !== group);
        });
      }
      setActiveNavigation(hash);
    };

    const selectHash = (hash, shouldScroll) => {
      if (hash === '#user-overview') {
        showAllSections();
        if (shouldScroll) {
          window.scrollTo({ top: 0, behavior: reducedMotion ? 'auto' : 'smooth' });
        }
        return;
      }
      const target = document.getElementById(hash.slice(1));
      if (!target) return;
      showSelectedSection(target, hash);
      if (shouldScroll) {
        window.requestAnimationFrame(() => {
          target.scrollIntoView({
            behavior: reducedMotion ? 'auto' : 'smooth',
            block: 'start',
          });
        });
      }
    };

    memberWorkspace.querySelectorAll('a[href^="#"]').forEach((link) => {
      link.addEventListener('click', (event) => {
        const hash = link.hash;
        if (!hash || !document.getElementById(hash.slice(1))) return;
        event.preventDefault();
        sidebar?.classList.remove('is-open');
        menuToggle?.setAttribute('aria-expanded', 'false');
        window.history.replaceState(null, '', hash);
        selectHash(hash, true);
      });
    });

    menuToggle?.addEventListener('click', () => {
      const open = sidebar?.classList.toggle('is-open') ?? false;
      menuToggle.setAttribute('aria-expanded', String(open));
    });

    if (window.location.hash && window.location.hash !== '#user-overview') {
      selectHash(window.location.hash, false);
    } else {
      showAllSections();
    }
  }

  const dashboard = document.querySelector('.dashboard-layout');
  if (!dashboard) return;

  const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const revealTargets = dashboard.querySelectorAll(
    '.dashboard-welcome-banner, .dashboard-stat-grid, .dashboard-panel, .dashboard-grid'
  );

  revealTargets.forEach((target) => target.classList.add('dashboard-workspace-reveal'));

  if ('IntersectionObserver' in window && !reduceMotion) {
    const observer = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          entry.target.classList.add('is-visible');
          observer.unobserve(entry.target);
        }
      });
    }, { rootMargin: '0px 0px -8% 0px', threshold: 0.08 });
    revealTargets.forEach((target) => observer.observe(target));
  } else {
    revealTargets.forEach((target) => target.classList.add('is-visible'));
  }

  const navLinks = Array.from(document.querySelectorAll('.dashboard-sidebar-nav a[href]'));
  navLinks.forEach((link) => {
    const destination = new URL(link.href, window.location.href);
    const matchesPath = destination.pathname === window.location.pathname;
    const matchesHash = destination.hash
      ? destination.hash === window.location.hash
      : !window.location.hash;
    if (matchesPath && matchesHash) {
      navLinks.forEach((item) => item.classList.remove('is-active'));
      link.classList.add('is-active');
      link.setAttribute('aria-current', 'location');
    }
  });

  const searchInput = document.querySelector('.dashboard-search input');
  if (searchInput) {
    searchInput.addEventListener('keydown', (event) => {
      if (event.key === '/' && document.activeElement !== searchInput) {
        event.preventDefault();
        searchInput.focus();
      }
    });
  }

  document.addEventListener('keydown', (event) => {
    if (event.key === '/' && document.activeElement?.tagName !== 'INPUT'
      && document.activeElement?.tagName !== 'TEXTAREA') {
      event.preventDefault();
      searchInput?.focus();
    }
  });

  const copyButton = document.querySelector('[data-copy-referral]');
  const referralInput = document.querySelector('#referral-link');
  const copyStatus = document.querySelector('[data-copy-status]');
  if (copyButton && referralInput) {
    copyButton.addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(referralInput.value);
      } catch {
        referralInput.select();
        document.execCommand('copy');
      }
      if (copyStatus) copyStatus.textContent = 'Referral link copied.';
      copyButton.textContent = 'Copied';
      window.setTimeout(() => {
        copyButton.textContent = 'Copy link';
      }, 1800);
    });
  }

})();
