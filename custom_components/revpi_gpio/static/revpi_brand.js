/**
 * Revolution Pi Frontend Brand & Hardware Thumbnail Resolver for Home Assistant
 * Automatically intercepts custom integration brand 404s and injects official Kunbus hardware module thumbnails.
 */
(function() {
  const MODULE_MAP = [
    { pattern: /connect/i, img: '/revpi_static/revpi_connect.png' },
    { pattern: /mio/i,     img: '/revpi_static/revpi_mio.png' },
    { pattern: /dio/i,     img: '/revpi_static/revpi_dio.png' },
    { pattern: /aio/i,     img: '/revpi_static/revpi_aio.png' },
    { pattern: /core/i,    img: '/revpi_static/revpi_core.png' },
  ];

  const DEFAULT_ICON = '/revpi_static/icon.png';

  function resolveModuleImage(text) {
    if (!text) return DEFAULT_ICON;
    for (const item of MODULE_MAP) {
      if (item.pattern.test(text)) {
        return item.img;
      }
    }
    return DEFAULT_ICON;
  }

  // 1. Intercept image loading errors globally in capture phase
  window.addEventListener('error', function(event) {
    const target = event.target;
    if (target && target.tagName === 'IMG') {
      const src = target.src || '';
      if (src.includes('brands.home-assistant.io') && src.includes('revpi_gpio')) {
        target.src = DEFAULT_ICON;
      }
    }
  }, true);

  // 2. Intercept HTMLImageElement src setter for instant replacement before network request
  try {
    const srcDesc = Object.getOwnPropertyDescriptor(HTMLImageElement.prototype, 'src');
    if (srcDesc && srcDesc.set) {
      Object.defineProperty(HTMLImageElement.prototype, 'src', {
        set: function(val) {
          if (typeof val === 'string' && val.includes('brands.home-assistant.io') && val.includes('revpi_gpio')) {
            val = DEFAULT_ICON;
          }
          return srcDesc.set.call(this, val);
        },
        get: function() {
          return srcDesc.get.call(this);
        }
      });
    }
  } catch (e) {
    console.debug('RevPi brand hook initialized with fallback handler');
  }

  // 3. Scan DOM and Shadow DOM to assign specific module renders based on device name
  function processNode(node) {
    if (!node) return;

    // Check all images in current node
    if (node.querySelectorAll) {
      const imgs = node.querySelectorAll('img');
      imgs.forEach(function(img) {
        const src = img.src || '';
        if (src.includes('revpi_gpio') || src.includes('revpi_static')) {
          // Find row context
          let parent = img.parentElement;
          let rowText = '';
          for (let i = 0; i < 6 && parent; i++) {
            const txt = parent.textContent || '';
            if (txt.includes('RevPi') || txt.includes('cpu') || txt.includes('mio') || txt.includes('dio')) {
              rowText = txt;
              break;
            }
            parent = parent.parentElement;
          }

          const isCard = !!(img.closest && (img.closest('ha-integration-card') || img.closest('.integration-card') || img.closest('ha-card')));
          const targetImg = isCard ? DEFAULT_ICON : resolveModuleImage(rowText);
          if (img.src !== window.location.origin + targetImg && img.src !== targetImg) {
            img.src = targetImg;
            img.style.objectFit = 'contain';
            img.style.maxHeight = isCard ? '48px' : '36px';
            img.style.maxWidth = isCard ? '48px' : '36px';
            img.style.borderRadius = '6px';
          }
        }
      });

      // Recurse into all shadow roots
      const elements = node.querySelectorAll('*');
      elements.forEach(function(el) {
        if (el.shadowRoot) {
          processNode(el.shadowRoot);
        }
      });
    }
  }

  function runScan() {
    processNode(document);
  }

  // Periodic scan to handle dynamic navigation, pagination and search filtering
  setInterval(runScan, 1500);

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', runScan);
  } else {
    runScan();
  }
})();
