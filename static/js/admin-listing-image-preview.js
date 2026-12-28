document.addEventListener('DOMContentLoaded', () => {
  const preview = document.querySelector('[data-storefront-image-preview]');
  if (!preview) return;

  const form = preview.closest('form');
  const fileInput = form?.querySelector('input[name="image"]');
  const imageUrlInput = form?.querySelector('input[name="image_url"]');
  const clearInput = form?.querySelector('input[name="image-clear"]');
  const image = preview.querySelector('[data-storefront-preview-image]');
  const status = preview.querySelector('[data-storefront-preview-status]');
  if (!fileInput || !imageUrlInput || !image || !status) return;

  let filePreviewUrl = '';
  let previewedFile = null;
  let urlPreviewTimer;

  const showPreview = (source) => {
    if (!source) {
      image.hidden = true;
      image.removeAttribute('src');
      status.textContent = 'Choose an uploaded image or enter an image URL to preview it.';
      return;
    }

    image.onload = () => {
      image.hidden = false;
      status.textContent = 'Image preview loaded.';
    };
    image.onerror = () => {
      image.hidden = true;
      status.textContent = 'Image preview could not be loaded. Check the selected file or image URL.';
    };
    image.hidden = false;
    image.src = source;
  };

  const renderPreview = () => {
    const file = fileInput.files?.[0];
    if (file) {
      if (file !== previewedFile) {
        if (filePreviewUrl) URL.revokeObjectURL(filePreviewUrl);
        filePreviewUrl = URL.createObjectURL(file);
        previewedFile = file;
      }
      showPreview(filePreviewUrl);
      return;
    }
    if (filePreviewUrl) {
      URL.revokeObjectURL(filePreviewUrl);
      filePreviewUrl = '';
      previewedFile = null;
    }

    const imageUrl = imageUrlInput.value.trim();
    if (clearInput?.checked) {
      showPreview(imageUrl);
      return;
    }

    const initialUrl = preview.dataset.initialImageUrl || '';
    if (preview.dataset.initialImageSource === 'upload' && initialUrl) {
      showPreview(initialUrl);
      return;
    }
    showPreview(imageUrl || initialUrl);
  };

  fileInput.addEventListener('change', () => {
    if (fileInput.files?.length && clearInput) clearInput.checked = false;
    renderPreview();
  });
  imageUrlInput.addEventListener('input', () => {
    window.clearTimeout(urlPreviewTimer);
    urlPreviewTimer = window.setTimeout(renderPreview, 250);
  });
  clearInput?.addEventListener('change', renderPreview);
  window.addEventListener('beforeunload', () => {
    if (filePreviewUrl) URL.revokeObjectURL(filePreviewUrl);
  });

  renderPreview();
});
