(() => {
  'use strict';

  const password = document.querySelector('#id_password');
  const username = document.querySelector('#id_username');
  const capsLockMessage = document.querySelector('#caps-lock-message');
  const form = document.querySelector('.auth-form');
  const authStory = document.querySelector('.auth-story');
  const authStoryNote = authStory?.querySelector('.auth-story-note');
  const submitButton = form?.querySelector('[type="submit"]');
  const submitLabel = submitButton?.querySelector('[data-submit-label]');
  const registrationPassword = document.querySelector('#id_password1');
  const passwordConfirmation = document.querySelector('#id_password2');
  const passwordPolicy = document.querySelector('#password-policy');
  const passwordMatch = document.querySelector('#password-match');

  const updateLoginProgress = () => {
    if (!username || !password || !authStory) return;

    const hasUsername = Boolean(username.value.trim());
    const hasPassword = Boolean(password.value);
    const progress = (Number(hasUsername) + Number(hasPassword)) * 50;

    authStory.style.setProperty('--login-progress', `${progress}%`);
    authStory.classList.toggle('is-engaged', progress > 0);

    if (!authStoryNote || authStory.classList.contains('is-loading')) return;
    if (progress === 100) {
      authStoryNote.textContent = 'Your details are ready. Sign in to open your workspace.';
    } else if (hasUsername) {
      authStoryNote.textContent = 'Account identified. Add your password to continue.';
    } else if (hasPassword) {
      authStoryNote.textContent = 'Password entered. Add your account name to continue.';
    } else {
      authStoryNote.textContent = 'Enter your sign-in details to prepare your workspace.';
    }
  };

  username?.addEventListener('input', updateLoginProgress);
  password?.addEventListener('input', updateLoginProgress);
  updateLoginProgress();

  const updateRegistrationPasswordStatus = () => {
    if (!registrationPassword || !passwordConfirmation) return;

    const longEnough = registrationPassword.value.length >= 8;
    passwordPolicy?.classList.toggle('is-valid', longEnough);
    if (passwordConfirmation.value) {
      const matches = registrationPassword.value === passwordConfirmation.value;
      passwordConfirmation.setCustomValidity(matches ? '' : 'Passwords do not match.');
      if (passwordMatch) {
        passwordMatch.hidden = false;
        passwordMatch.textContent = matches ? 'Passwords match.' : 'Passwords do not match.';
        passwordMatch.classList.toggle('is-valid', matches);
        passwordMatch.classList.toggle('has-error', !matches);
      }
    } else {
      passwordConfirmation.setCustomValidity('');
      if (passwordMatch) passwordMatch.hidden = true;
    }
  };

  registrationPassword?.addEventListener('input', updateRegistrationPasswordStatus);
  passwordConfirmation?.addEventListener('input', updateRegistrationPasswordStatus);

  document.querySelectorAll('[data-password-toggle]').forEach((button) => {
    const input = document.getElementById(button.dataset.passwordToggle);
    if (!input) return;

    button.addEventListener('click', () => {
      const visible = input.type === 'text';
      input.type = visible ? 'password' : 'text';
      button.setAttribute('aria-pressed', String(!visible));
      button.setAttribute('aria-label', visible ? 'Show password' : 'Hide password');

      const icon = button.querySelector('i.bi');
      if (icon) icon.className = `bi ${visible ? 'bi-eye' : 'bi-eye-slash'}`;
      else button.textContent = visible ? 'Show' : 'Hide';

      input.focus();
    });
  });

  password?.addEventListener('keyup', (event) => {
    if (typeof event.getModifierState !== 'function' || !capsLockMessage) return;
    capsLockMessage.hidden = !event.getModifierState('CapsLock');
  });
  password?.addEventListener('blur', () => {
    if (capsLockMessage) capsLockMessage.hidden = true;
  });

  form?.addEventListener('submit', (event) => {
    if (registrationPassword && passwordConfirmation) {
      updateRegistrationPasswordStatus();
      if (!form.checkValidity()) {
        event.preventDefault();
        form.reportValidity();
        return;
      }
    }
    if (authStory) {
      authStory.classList.add('is-loading');
      authStory.style.setProperty('--login-progress', '100%');
      if (authStoryNote) {
        authStoryNote.textContent = submitButton?.dataset.storyPendingLabel || 'Securely preparing your sign-in...';
      }
    }
    if (!submitButton || !submitLabel) return;
    submitButton.disabled = true;
    submitButton.setAttribute('aria-busy', 'true');
    submitLabel.textContent = submitLabel.dataset.pendingLabel || 'Working...';
  });

  const countrySelect = document.querySelector('#id_country_code');
  const phonePrefix = document.querySelector('#phone-prefix');
  if (countrySelect && phonePrefix) {
    const selectedCode = countrySelect.value;
    const countryOptions = Array.from(countrySelect.options);
    const regionNames = typeof Intl.DisplayNames === 'function'
      ? new Intl.DisplayNames(['en'], { type: 'region' })
      : null;

    countryOptions.forEach((option) => {
      const countryName = regionNames?.of(option.value) || option.value;
      option.textContent = `${countryName} (${option.dataset.dialCode})`;
      option.dataset.countryName = countryName;
    });
    if (regionNames) {
      countryOptions.sort((a, b) => a.dataset.countryName.localeCompare(b.dataset.countryName, 'en', { sensitivity: 'base' }));
      countryOptions.forEach((option) => countrySelect.appendChild(option));
    }
    countrySelect.value = selectedCode;

    const updatePhonePrefix = () => {
      phonePrefix.textContent = countrySelect.options[countrySelect.selectedIndex].dataset.dialCode;
    };
    countrySelect.addEventListener('change', updatePhonePrefix);
    updatePhonePrefix();
  }

  const registrationCopyButton = document.querySelector('[data-registration-copy]');
  const registrationAccount = document.querySelector('[data-registration-account]');
  const registrationCopyStatus = document.querySelector('[data-registration-copy-status]');
  if (registrationCopyButton && registrationAccount && registrationCopyStatus) {
    registrationCopyButton.addEventListener('click', async () => {
      const accountName = registrationAccount.textContent.trim();
      registrationCopyButton.disabled = true;
      try {
        await navigator.clipboard.writeText(accountName);
        registrationCopyButton.textContent = 'Copied';
        registrationCopyStatus.textContent = 'Account name copied.';
      } catch {
        registrationCopyButton.textContent = 'Copy account';
        registrationCopyStatus.textContent = 'Copy failed. Select the account name above and copy it manually.';
      } finally {
        registrationCopyButton.disabled = false;
      }
    });
  }

  const registrationOTP = document.querySelector('[data-bs-otp] .otp-input');
  if (registrationOTP) {
    registrationOTP.addEventListener('input', () => {
      registrationOTP.value = registrationOTP.value.replace(/[^0-9]/g, '').slice(0, 4);
    });
  }

  const resendButton = document.querySelector('[data-registration-resend]');
  if (resendButton) {
    let remaining = Number.parseInt(resendButton.dataset.resendSeconds || '0', 10);
    const updateResendButton = () => {
      if (remaining <= 0) {
        resendButton.disabled = false;
        resendButton.textContent = 'Resend code';
        return false;
      }
      resendButton.disabled = true;
      resendButton.textContent = `Resend in ${remaining}s`;
      remaining -= 1;
      return true;
    };
    if (updateResendButton()) {
      const countdown = window.setInterval(() => {
        if (!updateResendButton()) window.clearInterval(countdown);
      }, 1000);
    }
  }
})();