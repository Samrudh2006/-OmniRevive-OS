
        function dismissCookieBanner(choice) {
          localStorage.setItem('omnirevive_cookie_consent', choice);
          var el = document.getElementById('cookie-consent-banner');
          if (el) el.style.display = 'none';
        }
        if (localStorage.getItem('omnirevive_cookie_consent')) {
          var b = document.getElementById('cookie-consent-banner');
          if (b) b.style.display = 'none';
        }
      