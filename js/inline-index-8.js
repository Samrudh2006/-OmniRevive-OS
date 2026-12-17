
        document.addEventListener('click', function (e) {
          const link = e.target.closest('a[href^="#showcase-"]');
          if (!link) return;
          const href = link.getAttribute('href');
          const targetId = href.slice(1);
          const targetEl = document.getElementById(targetId);

          // If landing page was hidden (e.g. user was inside Control Plane), restore it immediately!
          const landing = document.getElementById('landing-gateway-container');
          const appShell = document.getElementById('app-workspace-shell');
          if (landing && landing.classList.contains('hidden')) {
            landing.classList.remove('hidden');
            if (appShell) appShell.classList.add('hidden');
          }

          if (targetEl) {
            e.preventDefault();
            targetEl.scrollIntoView({ behavior: 'smooth', block: 'start' });
            if (window.history && window.history.pushState) {
              window.history.pushState(null, null, href);
            }
          }
        });
      