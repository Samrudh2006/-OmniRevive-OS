
    window.__loadVendorExtras = function () {
      if (window.__vendorExtrasLoaded) return;
      window.__vendorExtrasLoaded = true;
      ["https://cdnjs.cloudflare.com/ajax/libs/qrcodejs/1.0.0/qrcode.min.js",
        "https://cdn.jsdelivr.net/npm/canvas-confetti@1.9.3/dist/confetti.browser.min.js"].forEach(function (src) {
          var s = document.createElement("script"); s.src = src; s.async = true; document.head.appendChild(s);
        });
    };
    window.addEventListener("pointerdown", window.__loadVendorExtras, { once: true, passive: true });
    setTimeout(window.__loadVendorExtras, 12000);
  