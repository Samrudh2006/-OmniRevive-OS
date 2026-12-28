
      function toggleLandingMobileMenu() {
        var menu = document.getElementById('landing-mobile-menu');
        var toggle = document.getElementById('landing-nav-toggle');
        if (!menu) { return; }
        var nowHidden = menu.classList.toggle('hidden');
        if (toggle) { toggle.setAttribute('aria-expanded', nowHidden ? 'false' : 'true'); }
      }
    