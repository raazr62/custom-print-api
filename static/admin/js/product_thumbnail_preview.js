(function () {
    function findFieldContainer(fileInput) {
        return fileInput.closest('.form-row') || fileInput.closest('.field-box') || fileInput.parentElement;
    }

    function findInitialImageUrl(container) {
        if (!container) {
            return '';
        }

        var link = container.querySelector('a[href]');
        if (!link) {
            return '';
        }

        return link.getAttribute('href') || '';
    }

    function getOrCreatePreview(container) {
        var preview = container.querySelector('#product-thumbnail-live-preview');
        if (preview) {
            return preview;
        }

        preview = document.createElement('img');
        preview.id = 'product-thumbnail-live-preview';
        preview.alt = 'Thumbnail preview';
        preview.style.display = 'none';
        preview.style.marginTop = '10px';
        preview.style.maxHeight = '140px';
        preview.style.maxWidth = '140px';
        preview.style.borderRadius = '8px';
        preview.style.objectFit = 'cover';
        container.appendChild(preview);
        return preview;
    }

    function setPreview(preview, url) {
        if (!url) {
            preview.removeAttribute('src');
            preview.style.display = 'none';
            return;
        }

        preview.src = url;
        preview.style.display = 'block';
    }

    function initializeThumbnailPreview() {
        var fileInput = document.getElementById('id_thumbnail');
        if (!fileInput) {
            return;
        }

        var container = findFieldContainer(fileInput);
        var preview = getOrCreatePreview(container);
        var initialUrl = findInitialImageUrl(container);
        setPreview(preview, initialUrl);

        fileInput.addEventListener('change', function (event) {
            var file = event.target.files && event.target.files[0];

            if (!file) {
                setPreview(preview, initialUrl);
                return;
            }

            var objectUrl = URL.createObjectURL(file);
            setPreview(preview, objectUrl);

            preview.onload = function () {
                URL.revokeObjectURL(objectUrl);
            };
        });
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initializeThumbnailPreview);
    } else {
        initializeThumbnailPreview();
    }
})();
