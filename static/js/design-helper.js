document.addEventListener('DOMContentLoaded', () => {
  const dialog = document.getElementById('design-helper-dialog');
  const form = document.getElementById('design-helper-form');
  const result = document.getElementById('design-helper-result');
  const typeInput = document.getElementById('design-helper-type');
  const title = document.getElementById('design-helper-title');
  const intro = document.getElementById('design-helper-intro');
  const brief = document.getElementById('design-helper-brief');
  const copyStatus = document.getElementById('design-helper-copy-status');
  const formEndpoint = form.dataset.endpoint;
  const guides = {
    software: {
      label: 'Laptops & devices',
      title: 'Ask about an LSDT device.',
      intro: 'Describe the laptop or device you want, the use case, and your budget.',
      direction: 'Compare the required processor, memory, storage, display, condition, warranty, and availability before purchase.',
      firstStep: 'Share the main task you will use the device for and confirm the preferred price range.',
    },
    ai: {
      label: 'Repairs',
      title: 'Request LSDT repair help.',
      intro: 'Describe the device, fault, and any symptoms you have noticed.',
      direction: 'Check the device type, fault scope, parts availability, data safety, and turnaround before starting repair.',
      firstStep: 'Provide the device brand, model, and the first symptom you noticed.',
    },
    'digital-support': {
      label: 'Products & support',
      title: 'Ask about LSDT products or support.',
      intro: 'Choose a product, digital package, or technical support need.',
      direction: 'Define the product or support outcome, required quantity, compatibility, and preferred contact method.',
      firstStep: 'Describe what you need and whether it is for purchase or technical assistance.',
    },
  };

  if (!dialog || !form || !result) return;

  document.querySelectorAll('[data-design-type]').forEach((button) => {
    button.addEventListener('click', () => {
      const guide = guides[button.dataset.designType];
      if (!guide) return;

      form.reset();
      form.hidden = false;
      result.hidden = true;
      copyStatus.textContent = '';
      typeInput.value = button.dataset.designType;
      title.textContent = guide.title;
      intro.textContent = guide.intro;
      if (typeof dialog.showModal === 'function') {
        dialog.showModal();
      } else {
        dialog.setAttribute('open', '');
      }
      document.getElementById('design-helper-goal').focus();
    });
  });

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (!form.reportValidity()) return;

    const guide = guides[typeInput.value];
    if (!guide) return;

    const goal = document.getElementById('design-helper-goal').value.trim();
    const audience = document.getElementById('design-helper-audience').value.trim();
    const needs = document.getElementById('design-helper-needs').value.trim();
    const submitButton = form.querySelector('button[type="submit"]');
    submitButton.disabled = true;
    submitButton.textContent = 'Asking LSDT assistant...';

    try {
      const csrfInput = document.querySelector('[name="csrfmiddlewaretoken"]');
      const response = await fetch(formEndpoint, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': csrfInput ? csrfInput.value : '',
        },
        body: JSON.stringify({
          type: typeInput.value,
          goal,
          audience,
          needs,
        }),
      });
      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.error || 'The LSDT assistant is unavailable.');
      }

      brief.textContent = [
        `LSDT ${guide.label.toUpperCase()} ASSISTANT`,
        '',
        data.answer,
      ].join('\n');
    } catch (error) {
      brief.textContent = [
        `LSDT ${guide.label.toUpperCase()} PROJECT BRIEF`,
        '',
        `Project goal: ${goal}`,
        `Intended users: ${audience || 'To be confirmed with LSDT.'}`,
        `Key needs: ${needs || "Prioritize the users' most important tasks."}`,
        '',
        `Planning direction: ${guide.direction}`,
        `Suggested first step: ${guide.firstStep}`,
        '',
        `Assistant status: ${error.message}`,
      ].join('\n');
    } finally {
      submitButton.disabled = false;
      submitButton.textContent = 'Ask LSDT assistant';
      form.hidden = true;
      result.hidden = false;
      document.getElementById('design-helper-copy').focus();
    }
  });

  document.getElementById('design-helper-edit').addEventListener('click', () => {
    result.hidden = true;
    form.hidden = false;
    copyStatus.textContent = '';
    document.getElementById('design-helper-goal').focus();
  });

  document.getElementById('design-helper-copy').addEventListener('click', async () => {
    if (!navigator.clipboard || !navigator.clipboard.writeText) {
      copyStatus.textContent = 'Clipboard access is unavailable. You can select and copy the brief above.';
      return;
    }

    try {
      await navigator.clipboard.writeText(brief.textContent);
      copyStatus.textContent = 'Design brief copied.';
    } catch (error) {
      console.error('Could not copy the design brief.', error);
      copyStatus.textContent = 'Could not copy the brief. You can select and copy it above.';
    }
  });

  dialog.addEventListener('click', (event) => {
    if (event.target === dialog) dialog.close();
  });
});
