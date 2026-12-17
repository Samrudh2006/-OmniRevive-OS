
  /* Figures come from this deployment's newest benchmark run. With no run they read an em dash. */
  (function () {
    function set(id, v) { var n = document.getElementById(id); if (n) n.textContent = v; }
    function note(msg) { var n = document.getElementById('bench-note'); if (n) n.textContent = msg; }
    fetch('https://razorrevive-os.onrender.com/api/v1/benchmark/latest').then(function (r) { return r.json(); }).then(function (j) {
      var d = (j && j.data) || {};
      if (!(d.run_count > 0) || d.gmv_recovery_rate_pct == null) {
        note('No benchmark run in this deployment, so no recovery figure is published here. Run POST /api/v1/benchmark/run to produce one.');
        return;
      }
      set('bench-tx', Number(d.recovery_rate_pct).toFixed(1) + '%');
      set('bench-gmv', Number(d.gmv_recovery_rate_pct).toFixed(2) + '%');
      set('bench-recovered', '\u20b9' + Math.round(d.recovered_gmv).toLocaleString('en-IN'));
      note('Figures from benchmark run ' + d.run_count + ' (' + d.total_transactions + ' cases; the cohort is produced by the benchmark runner, not real merchant traffic).');
    }).catch(function () {
      note('Could not reach the benchmark endpoint, so no recovery figure is shown.');
    });
  })();
  