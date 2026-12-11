
      (function () {
        function syncOSClock() {
          var el = document.getElementById('os-status-clock');
          if (el) {
            var d = new Date();
            var h = String(d.getHours()).padStart(2, '0');
            var m = String(d.getMinutes()).padStart(2, '0');
            var s = String(d.getSeconds()).padStart(2, '0');
            el.textContent = h + ':' + m + ':' + s + ' IST';
          }
        }
        syncOSClock();
        setInterval(syncOSClock, 1000);
      })();
    