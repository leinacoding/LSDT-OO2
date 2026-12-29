document.addEventListener('DOMContentLoaded', function () {
  const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  const revealTargets = document.querySelectorAll(
    '.work-marketplace-header, .work-area-sidebar, .work-opportunity-card, ' +
    '.work-dashboard-heading, .work-dashboard-stat, .work-dashboard-panel, ' +
    '.client-work-heading, .client-work-shortcuts, .client-work-dashboard .workspace-panel'
  );
  if ('IntersectionObserver' in window && !reduceMotion) {
    const revealObserver = new IntersectionObserver(function (entries, observer) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) {
          entry.target.classList.add('is-visible');
          observer.unobserve(entry.target);
        }
      });
    }, { rootMargin: '0px 0px -8% 0px', threshold: 0.06 });
    revealTargets.forEach(function (target) { revealObserver.observe(target); });
  } else {
    revealTargets.forEach(function (target) { target.classList.add('is-visible'); });
  }

  const workSearch = document.querySelector('[data-work-board-search]');
  const workCards = Array.from(document.querySelectorAll('[data-work-opportunity]'));
  const workCount = document.querySelector('[data-work-board-count]');
  if (workSearch) {
    workSearch.addEventListener('input', function () {
      const query = workSearch.value.trim().toLowerCase();
      let visibleCount = 0;
      workCards.forEach(function (card) {
        const matches = !query || card.textContent.toLowerCase().includes(query);
        card.hidden = !matches;
        if (matches) visibleCount += 1;
      });
      if (workCount) {
        workCount.textContent = visibleCount + (visibleCount === 1 ? ' opportunity' : ' opportunities');
      }
    });
  }

  document.querySelectorAll('.client-work-shortcuts a, .work-dashboard-action-link[href^="#"]').forEach(function (link) {
    link.addEventListener('click', function (event) {
      const target = document.querySelector(link.hash);
      if (!target) return;
      event.preventDefault();
      target.scrollIntoView({ behavior: reduceMotion ? 'auto' : 'smooth', block: 'start' });
    });
  });

  document.querySelectorAll('.work-form, .work-application-form, .work-services-form').forEach(function (form) {
    form.addEventListener('submit', function () {
      const submit = form.querySelector('[type="submit"]');
      if (!submit || submit.disabled) return;
      submit.dataset.originalText = submit.textContent;
      submit.disabled = true;
      submit.textContent = 'Saving...';
    });
  });

  const serviceDialog = document.getElementById('work-services-dialog');
  const serviceSearch = document.querySelector('[data-work-service-search]');
  const serviceEmptyState = document.querySelector('[data-work-service-empty]');
  const serviceCards = Array.from(document.querySelectorAll('[data-work-service-card]'));

  if (serviceDialog) {
    document.querySelectorAll('[data-work-services-open]').forEach(function (button) {
      button.addEventListener('click', function () {
        if (!serviceDialog.open) {
          serviceDialog.showModal();
        }
        if (serviceSearch) {
          serviceSearch.focus();
        }
      });
    });

    document.querySelectorAll('[data-work-services-close]').forEach(function (button) {
      button.addEventListener('click', function () {
        serviceDialog.close();
      });
    });

    serviceDialog.addEventListener('click', function (event) {
      if (event.target === serviceDialog) {
        serviceDialog.close();
      }
    });
  }

  if (serviceSearch) {
    serviceSearch.addEventListener('input', function () {
      const query = serviceSearch.value.trim().toLowerCase();
      let visibleCount = 0;
      serviceCards.forEach(function (card) {
        const matches = card.textContent.toLowerCase().includes(query);
        card.hidden = !matches;
        if (matches) {
          visibleCount += 1;
        }
      });
      if (serviceEmptyState) {
        serviceEmptyState.hidden = visibleCount > 0;
      }
    });
  }

  const advertisementDialog = document.querySelector('[data-dashboard-ad-dialog]');
  if (advertisementDialog && advertisementDialog.open) {
    advertisementDialog.close();
    advertisementDialog.showModal();
    advertisementDialog.addEventListener('cancel', function (event) {
      event.preventDefault();
      const dismissForm = advertisementDialog.querySelector('[data-dashboard-ad-dismiss-form]');
      if (dismissForm) {
        dismissForm.requestSubmit();
      }
    });
  }
});
