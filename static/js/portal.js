(() => {
  'use strict';

  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
  const mainNav = document.querySelector('.main-nav');
  const sectionNavLinks = document.querySelectorAll('.main-nav a[href*="#"], .custom-nav-section a[href*="#"]');
  const navToggle = mainNav?.querySelector('[data-nav-toggle]');
  const navPanel = mainNav?.querySelector('[data-nav-panel]');

  if (mainNav && navToggle && navPanel) {
    const mobileNav = window.matchMedia('(max-width: 860px)');
    const setNavOpen = (isOpen) => {
      mainNav.classList.toggle('is-open', isOpen);
      navToggle.setAttribute('aria-expanded', String(isOpen));
      navToggle.setAttribute('aria-label', isOpen ? 'Close navigation' : 'Open navigation');
      navPanel.inert = mobileNav.matches && !isOpen;
      navPanel.setAttribute('aria-hidden', String(mobileNav.matches && !isOpen));
    };

    navToggle.hidden = false;
    mainNav.classList.add('has-toggle');
    setNavOpen(!mobileNav.matches);
    navToggle.addEventListener('click', () => {
      setNavOpen(navToggle.getAttribute('aria-expanded') !== 'true');
    });
    navPanel.addEventListener('click', (event) => {
      const link = event.target.closest('a');
      if (!link) return;
      const destination = new URL(link.href, window.location.href);
      if (destination.origin !== window.location.origin || destination.pathname !== window.location.pathname) {
        setNavOpen(false);
      }
    });
    mainNav.addEventListener('keydown', (event) => {
      if (event.key === 'Escape' && navToggle.getAttribute('aria-expanded') === 'true') {
        setNavOpen(false);
        navToggle.focus();
      }
    });
    document.addEventListener('click', (event) => {
      if (mobileNav.matches && !mainNav.contains(event.target)) setNavOpen(false);
    });
    mobileNav.addEventListener('change', () => setNavOpen(!mobileNav.matches));
  }

  const dashboardSidebar = document.querySelector('.dashboard-sidebar');
  const dashboardNavToggle = dashboardSidebar?.querySelector('[data-dashboard-nav-toggle]');
  const dashboardNav = dashboardSidebar?.querySelector('[data-dashboard-nav]');

  if (dashboardSidebar && dashboardNavToggle && dashboardNav) {
    const mobileDashboardNav = window.matchMedia('(max-width: 800px)');
    const dashboardLinks = Array.from(dashboardNav.querySelectorAll('a'));
    const setActiveDashboardLink = (activeLink) => {
      dashboardLinks.forEach((link) => {
        const isActive = link === activeLink;
        link.classList.toggle('is-active', isActive);
        if (isActive) link.setAttribute('aria-current', 'location');
        else link.removeAttribute('aria-current');
      });
    };
    const setDashboardNavOpen = (isOpen) => {
      dashboardSidebar.classList.toggle('is-open', isOpen);
      dashboardNavToggle.setAttribute('aria-expanded', String(isOpen));
      dashboardNavToggle.setAttribute('aria-label', isOpen ? 'Close dashboard navigation' : 'Open dashboard navigation');
      dashboardNav.inert = mobileDashboardNav.matches && !isOpen;
      dashboardNav.setAttribute('aria-hidden', String(mobileDashboardNav.matches && !isOpen));
    };

    dashboardNavToggle.hidden = false;
    dashboardSidebar.classList.add('has-toggle');
    setDashboardNavOpen(!mobileDashboardNav.matches);
    dashboardNavToggle.addEventListener('click', () => {
      setDashboardNavOpen(dashboardNavToggle.getAttribute('aria-expanded') !== 'true');
    });
    const currentHashLink = dashboardLinks.find((link) => link.hash && link.hash === window.location.hash);
    if (currentHashLink) setActiveDashboardLink(currentHashLink);
    else {
      const currentPathLink = dashboardLinks.find((link) => {
        const destination = new URL(link.href, window.location.href);
        return destination.pathname === window.location.pathname && !destination.hash;
      }) || dashboardLinks.find((link) => new URL(link.href, window.location.href).pathname === window.location.pathname);
      if (currentPathLink) setActiveDashboardLink(currentPathLink);
    }

    if ('IntersectionObserver' in window) {
      const observedSections = dashboardLinks
        .map((link) => ({ link, section: link.hash ? document.getElementById(link.hash.slice(1)) : null }))
        .filter(({ section }) => section && section.id !== 'overview' && section.closest('.dashboard-main'));
      if (observedSections.length) {
        const sectionLinks = new Map(observedSections.map(({ section, link }) => [section, link]));
        const sectionObserver = new IntersectionObserver((entries) => {
          const visibleSection = entries
            .filter((entry) => entry.isIntersecting)
            .sort((first, second) => first.boundingClientRect.top - second.boundingClientRect.top)[0];
          if (visibleSection) setActiveDashboardLink(sectionLinks.get(visibleSection.target));
        }, { rootMargin: '-16% 0px -72% 0px', threshold: [0, .1, .25] });
        observedSections.forEach(({ section }) => sectionObserver.observe(section));
      }
    }

    dashboardNav.addEventListener('click', (event) => {
      const link = event.target.closest('a');
      if (!link) return;
      const destination = new URL(link.href, window.location.href);
      if (destination.origin === window.location.origin
        && destination.pathname === window.location.pathname
        && destination.search === window.location.search
        && destination.hash) {
        const target = document.getElementById(decodeURIComponent(destination.hash.slice(1)));
        if (!target) {
          event.preventDefault();
          document.querySelector('.dashboard-main')?.scrollIntoView({ behavior: reducedMotion.matches ? 'auto' : 'smooth' });
        }
      }
      setActiveDashboardLink(link);
      if (mobileDashboardNav.matches) setDashboardNavOpen(false);
    });
    dashboardSidebar.addEventListener('keydown', (event) => {
      if (mobileDashboardNav.matches && event.key === 'Escape' && dashboardNavToggle.getAttribute('aria-expanded') === 'true') {
        setDashboardNavOpen(false);
        dashboardNavToggle.focus();
      }
    });
    document.addEventListener('click', (event) => {
      if (mobileDashboardNav.matches && !dashboardSidebar.contains(event.target)) setDashboardNavOpen(false);
    });
    mobileDashboardNav.addEventListener('change', () => setDashboardNavOpen(!mobileDashboardNav.matches));
  }

  document.querySelectorAll('.dashboard-layout .dashboard-action-grid a[href^="#"]').forEach((link) => {
    const target = document.getElementById(decodeURIComponent(link.hash.slice(1)));
    if (!target) return;
    link.addEventListener('click', (event) => {
      event.preventDefault();
      target.setAttribute('tabindex', '-1');
      window.history.replaceState(null, '', link.hash);
      target.scrollIntoView({ behavior: reducedMotion.matches ? 'auto' : 'smooth', block: 'start' });
      target.focus({ preventScroll: true });
    });
  });

  const serviceAuthModal = document.querySelector('#service-auth-modal');
  const center = document.querySelector('.center-panel');
  const listingAreas = document.querySelector('.lsdt-business-areas');
  if (center && listingAreas) {
    const listingViews = ['laptop-sales', 'repairs', 'products-and-support'];
    const listingButtons = document.querySelectorAll('[data-lsdt-view]');
    let lastListingTrigger = null;
    const setListingView = (viewId, trigger = null) => {
      const activeSection = document.getElementById(viewId);
      if (!listingViews.includes(viewId) || !activeSection || !listingAreas.contains(activeSection)) return;

      listingAreas.dataset.activeView = viewId;
      center.classList.add('lsdt-view-active');
      listingButtons.forEach((button) => {
        button.setAttribute('aria-pressed', String(button.dataset.lsdtView === viewId));
      });
      if (trigger) lastListingTrigger = trigger;
      window.history.replaceState(null, '', `${window.location.pathname}${window.location.search}#${viewId}`);
      listingAreas.scrollIntoView({
        behavior: reducedMotion.matches ? 'auto' : 'smooth',
        block: 'center',
      });
      activeSection.setAttribute('tabindex', '-1');
      activeSection.focus({ preventScroll: true });
    };
    const clearListingView = () => {
      delete listingAreas.dataset.activeView;
      center.classList.remove('lsdt-view-active');
      listingButtons.forEach((button) => button.setAttribute('aria-pressed', 'false'));
      if (listingViews.includes(window.location.hash.slice(1))) {
        window.history.replaceState(null, '', `${window.location.pathname}${window.location.search}`);
      }
      if (lastListingTrigger?.isConnected) lastListingTrigger.focus({ preventScroll: true });
      lastListingTrigger = null;
    };

    listingButtons.forEach((button) => {
      button.addEventListener('click', () => {
        if (serviceAuthModal && !serviceAuthModal.contains(button)) {
          const closeUrl = serviceAuthModal.getAttribute('data-close-url');
          if (closeUrl) {
            const destination = new URL(closeUrl, window.location.href);
            destination.hash = button.dataset.lsdtView;
            window.location.assign(destination);
            return;
          }
        }
        setListingView(button.dataset.lsdtView, button);
      });
    });

    document.querySelectorAll('[data-lsdt-back]').forEach((button) => {
      button.addEventListener('click', () => {
        clearListingView();
        document.querySelector('.studio-overview')?.scrollIntoView({
          behavior: reducedMotion.matches ? 'auto' : 'smooth',
          block: 'start',
        });
      });
    });

    document.addEventListener('keydown', (event) => {
      if (event.key !== 'Escape' || !listingAreas.dataset.activeView) return;
      clearListingView();
    });

    const requestedView = window.location.hash.slice(1);
    if (
      ['laptop-sales', 'repairs', 'products-and-support'].includes(requestedView)
      && !serviceAuthModal
    ) {
      setListingView(requestedView);
    }

  }
  const searchForm = document.querySelector('.header-search');
  const searchInput = searchForm?.querySelector('input');
  const officeMessageDialog = document.querySelector('#dashboard-office-message');
  const officeMessageOpenButtons = document.querySelectorAll('[data-office-message-open]');
  if (officeMessageDialog && officeMessageOpenButtons.length) {
    officeMessageOpenButtons.forEach((button) => {
      button.addEventListener('click', () => officeMessageDialog.showModal());
    });
    officeMessageDialog.addEventListener('click', (event) => {
      if (event.target === officeMessageDialog) officeMessageDialog.close();
    });
  }

  if (serviceAuthModal) {
    const closeUrl = serviceAuthModal.getAttribute('data-close-url');
    const guestRequestForm = serviceAuthModal.querySelector('[data-guest-request-form]');
    const authGate = serviceAuthModal.querySelector('[data-auth-required]');
    const requestDraftKey = 'lsdt-service-request:' + (guestRequestForm?.dataset.serviceId || '');

    if (guestRequestForm && authGate) {
      const requestField = guestRequestForm.querySelector('textarea[name="details"]');
      const emptyMessage = guestRequestForm.querySelector('[data-guest-request-empty-status]');
      const authGateStatus = authGate.querySelector('[data-auth-gate-status]');
      const setEmptyMessageVisible = (isVisible) => {
        if (!requestField || !emptyMessage) return;
        emptyMessage.hidden = !isVisible;
        requestField.setAttribute('aria-invalid', String(isVisible));
      };
      requestField?.addEventListener('invalid', (event) => {
        event.preventDefault();
        setEmptyMessageVisible(true);
        requestField.focus();
      });
      requestField?.addEventListener('input', () => {
        if (requestField.value.trim()) setEmptyMessageVisible(false);
      });
      guestRequestForm.addEventListener('submit', (event) => {
        event.preventDefault();
        event.stopPropagation();

        const details = requestField?.value.trim();
        if (!details) {
          setEmptyMessageVisible(true);
          requestField?.focus();
          return;
        }
        setEmptyMessageVisible(false);

        try {
          sessionStorage.setItem(requestDraftKey, details);
        } catch {
          if (authGateStatus) authGateStatus.textContent = 'Your browser could not keep this draft. Copy your message before continuing to sign in or create an account.';
          authGate.hidden = false;
          return;
        }

        guestRequestForm.hidden = true;
        authGate.hidden = false;
        authGate.querySelector('a')?.focus();
      });
    }

    const proposalForm = serviceAuthModal.querySelector('form.service-auth-form:not([data-guest-request-form])');
    const proposalDetails = proposalForm?.querySelector('textarea[name="details"]');
    const proposalServiceId = proposalForm?.querySelector('input[name="service"]')?.value;
    if (proposalDetails && proposalServiceId) {
      const draftKey = 'lsdt-service-request:' + proposalServiceId;
      try {
        const savedDraft = sessionStorage.getItem(draftKey);
        if (savedDraft && !proposalDetails.value) proposalDetails.value = savedDraft;
      } catch {
        const draftStatus = proposalForm.querySelector('[data-proposal-draft-status]');
        if (draftStatus) {
          draftStatus.textContent = 'This browser could not restore your draft. Please re-enter your message before submitting.';
          draftStatus.hidden = false;
        }
      }
      proposalForm.addEventListener('submit', () => {
        try {
          sessionStorage.removeItem(draftKey);
        } catch {
          const draftStatus = proposalForm.querySelector('[data-proposal-draft-status]');
          if (draftStatus) {
            draftStatus.textContent = 'Your request is being submitted. This browser may retain a local copy of your draft.';
            draftStatus.hidden = false;
          }
        }
      });
    }

    serviceAuthModal.querySelectorAll('.service-auth-modal-close, .service-auth-modal-cancel').forEach((button) => {
      button.addEventListener('click', () => {
        if (closeUrl) {
          window.location.href = closeUrl;
          return;
        }

        const url = new URL(window.location.href);
        url.searchParams.delete('service');
        window.location.href = url.toString();
      });
    });

    document.addEventListener('keydown', (event) => {
      if (event.key !== 'Escape') return;
      if (closeUrl) {
        window.location.assign(closeUrl);
        return;
      }
      const destination = new URL(window.location.href);
      destination.searchParams.delete('service');
      window.location.assign(destination);
    });
  }

  document.addEventListener('click', (event) => {
    if (!(event.target instanceof Element)) return;
    const target = event.target;
    const isControl = target.closest('a, button, input, select, textarea, summary, [role="button"], [data-bs-toggle]');
    const categoryShowcase = document.querySelector('.category-showcase');

    if (
      listingAreas?.dataset.activeView
      && !listingAreas.contains(target)
      && !target.closest('[data-lsdt-view]')
      && !isControl
    ) {
      delete listingAreas.dataset.activeView;
      center?.classList.remove('lsdt-view-active');
    }

    if (
      categoryShowcase
      && !categoryShowcase.contains(target)
      && !listingAreas?.contains(target)
      && !isControl
    ) {
      const destination = new URL(window.location.href);
      destination.searchParams.delete('category');
      destination.searchParams.delete('service');
      destination.hash = '';
      window.location.assign(destination);
      return;
    }

    if (serviceAuthModal && !serviceAuthModal.querySelector('.service-auth-panel')?.contains(target) && !isControl) {
      const closeUrl = serviceAuthModal.getAttribute('data-close-url');
      if (closeUrl) {
        window.location.assign(closeUrl);
      } else {
        const destination = new URL(window.location.href);
        destination.searchParams.delete('service');
        window.location.assign(destination);
      }
      return;
    }

    document.querySelectorAll('.right-widget.is-expanded').forEach((widget) => {
      if (!widget.contains(target)) widget.classList.remove('is-expanded');
    });

    if (window.bootstrap?.Dropdown) {
      document.querySelectorAll('.dropdown-menu.show').forEach((menu) => {
        if (menu.contains(target)) return;
        const toggle = menu.closest('.dropdown')?.querySelector('[data-bs-toggle="dropdown"]');
        if (toggle) window.bootstrap.Dropdown.getOrCreateInstance(toggle).hide();
      });
    }

    if (window.bootstrap?.Collapse) {
      document.querySelectorAll('.collapse.show').forEach((panel) => {
        if (panel.contains(target)) return;
        const selector = `#${CSS.escape(panel.id)}`;
        if (target.closest(`[data-bs-target="${selector}"], [href="${selector}"]`)) return;
        window.bootstrap.Collapse.getOrCreateInstance(panel, { toggle: false }).hide();
      });
    }
  });

  const setActive = (link) => {
    document.querySelectorAll('.category-only, .filter-link').forEach((item) => item.classList.remove('is-active'));
    link?.classList.add('is-active');
  };

  document.addEventListener('click', (event) => {
    const mediaTab = event.target.closest('[data-media-tab]');
    const advancementDismiss = event.target.closest('.advancement-dismiss');
    const category = event.target.closest('.category-only, .job-title-link, .category-preview');
    const filter = event.target.closest('.filter-link');
    const service = event.target.closest('.category-services a, .service-results a, .service-card-button, .service-select-button');
    const widget = event.target.closest('.right-widget.is-expandable');

    if (advancementDismiss) {
      const item = advancementDismiss.closest('.advancement-item');
      item?.remove();
      return;
    }

    if (mediaTab) {
      const switcher = mediaTab.closest('.media-switcher');
      if (!switcher) return;
      switcher.querySelectorAll('[data-media-tab]').forEach((tab) => {
        const selected = tab === mediaTab;
        tab.classList.toggle('is-active', selected);
        tab.setAttribute('aria-selected', selected ? 'true' : 'false');
      });
      switcher.querySelectorAll('.media-tab-panel').forEach((panel) => {
        panel.classList.toggle('is-hidden', panel.id !== mediaTab.dataset.mediaTab);
      });
      return;
    }

    if (category || filter) {
      setActive(category || filter);
      return;
    }

    if (service) {
      service.classList.add('is-loading');
      window.setTimeout(() => service.classList.remove('is-loading'), 350);
      return;
    }

    if (widget && !event.target.closest('a')) {
      widget.classList.toggle('is-expanded');
    }
  });

  document.querySelectorAll('.live-media-item[data-live-ends]').forEach((item) => {
    const endTime = Date.parse(item.dataset.liveEnds);
    if (Number.isNaN(endTime)) return;
    const expire = () => item.remove();
    if (endTime <= Date.now()) expire();
    else window.setTimeout(expire, endTime - Date.now());
  });

  document.querySelectorAll('.advancement-rotator').forEach((rotator) => {
    let items = Array.from(rotator.querySelectorAll('.advancement-item'));
    let index = 0;
    const rotate = () => {
      items = Array.from(rotator.querySelectorAll('.advancement-item'));
      if (items.length < 2) return;
      items[index]?.classList.add('is-hidden');
      index = (index + 1) % items.length;
      items[index]?.classList.remove('is-hidden');
      window.setTimeout(rotate, Number(items[index]?.dataset.rotationSeconds || 6) * 1000);
    };
    if (items.length > 1) window.setTimeout(rotate, Number(items[0].dataset.rotationSeconds || 6) * 1000);
  });

  searchForm?.addEventListener('submit', () => {
    if (searchInput) searchInput.classList.add('is-searching');
  });

  document.addEventListener('submit', (event) => {
    const form = event.target;
    if (!(form instanceof HTMLFormElement) || form.dataset.noLoading === 'true') return;
    const submitter = event.submitter || form.querySelector('button[type="submit"], input[type="submit"]');
    if (!submitter || submitter.dataset.noLoading === 'true') return;
    submitter.classList.add('is-loading');
    submitter.setAttribute('aria-busy', 'true');
    if (submitter instanceof HTMLButtonElement) {
      submitter.disabled = true;
      submitter.dataset.originalLabel = submitter.textContent;
      submitter.textContent = 'Working...';
    }
  });

  document.addEventListener('click', (event) => {
    const control = event.target.closest('.btn, .button-option, .job-title-link');
    if (!control || control.matches(':disabled') || control.dataset.noRipple === 'true') return;
    control.classList.remove('is-pressed');
    requestAnimationFrame(() => control.classList.add('is-pressed'));
    window.setTimeout(() => control.classList.remove('is-pressed'), 260);
  });

  const studioPanels = Array.from(document.querySelectorAll('.studio-panel'));
  const studioEmptyState = document.querySelector('.studio-empty-state');
  const studioGrid = document.querySelector('.studio-grid');
  let sectionScrollTimer;
  const setVisibleSection = (targetId, clickedLink = null) => {
    if (!studioPanels.length && !studioEmptyState) return;
    if (listingAreas?.dataset.activeView) {
      delete listingAreas.dataset.activeView;
      center?.classList.remove('lsdt-view-active');
    }
    const selectedPanel = studioPanels.find((panel) => panel.id === targetId) || null;
    const nextId = selectedPanel?.id || null;
    const currentVisible = studioPanels.find((panel) => panel.classList.contains('is-visible')) || null;

    window.clearTimeout(sectionScrollTimer);
    document.body.classList.toggle('has-center-nav-selection', Boolean(nextId));

    if (currentVisible && currentVisible.id !== nextId) {
      currentVisible.classList.add('is-exiting');
      window.setTimeout(() => {
        currentVisible.classList.remove('is-visible', 'is-exiting');
      }, 260);
    }

    studioPanels.forEach((panel) => {
      panel.classList.toggle('is-visible', panel.id === nextId);
      if (panel !== currentVisible) panel.classList.remove('is-exiting');
    });
    studioGrid?.classList.toggle('is-focused', Boolean(nextId));
    studioEmptyState?.classList.toggle('is-hidden', Boolean(nextId));

    const selectedLink = clickedLink || (nextId
      ? Array.from(document.querySelectorAll('.main-nav a, .custom-nav-section a')).find((item) => {
        const url = new URL(item.href, window.location.href);
        return url.origin === window.location.origin && url.hash === `#${nextId}`;
      })
      : null);
    document.querySelectorAll('.main-nav a, .custom-nav-section a').forEach((item) => {
      const isActive = item === selectedLink;
      item.classList.toggle('active', isActive);
      if (isActive) item.setAttribute('aria-current', 'location');
      else item.removeAttribute('aria-current');
    });

    if (!selectedPanel || !center) return;
    sectionScrollTimer = window.setTimeout(() => {
      if (!selectedPanel.classList.contains('is-visible')) return;
      const navOffset = mainNav?.getBoundingClientRect().height || 0;
      const targetTop = selectedPanel.getBoundingClientRect().top + window.scrollY;
      window.scrollTo({
        top: Math.max(0, targetTop - navOffset - 8),
        behavior: reducedMotion.matches ? 'auto' : 'smooth'
      });
    }, 300);
  };

  sectionNavLinks.forEach((link) => {
    link.addEventListener('click', (event) => {
      const url = new URL(link.href, window.location.href);
      const targetId = url.hash.slice(1);
      const target = targetId ? document.getElementById(targetId) : null;

      if (
        url.origin !== window.location.origin
        || url.pathname !== window.location.pathname
        || !target
        || !center
      ) {
        return;
      }

      event.preventDefault();
      setVisibleSection(targetId, link);
      if (window.location.hash !== url.hash) {
        history.pushState(null, '', `${window.location.pathname}${window.location.search}${url.hash}`);
      }
    });
  });

  setVisibleSection(window.location.hash.slice(1));
  window.addEventListener('popstate', () => setVisibleSection(window.location.hash.slice(1)));
  if (window.location.hash) {
    window.addEventListener('load', () => setVisibleSection(window.location.hash.slice(1)), { once: true });
  }

  document.querySelectorAll('.portal-section, .right-widget, .category-services a').forEach((element, index) => {
    element.style.setProperty('--reveal-order', index);
    element.classList.add('portal-reveal');
  });

  document.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape') return;
    document.querySelectorAll('.right-widget.is-expanded').forEach((widget) => {
      widget.classList.remove('is-expanded');
    });
  });
})();
