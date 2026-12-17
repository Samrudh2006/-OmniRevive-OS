
        (function () {
          var sizeEl = document.getElementById("landing-suite-size");
          var noteEl = document.getElementById("landing-suite-note");
          if (!sizeEl || !noteEl) return;
          function unavailable(reason) {
            sizeEl.textContent = "not collected";
            noteEl.textContent = reason;
          }
          fetch("https://razorrevive-os.onrender.com/api/v1/suite/size", { cache: "no-store" })
            .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
            .then(function (body) {
              var data = body && body.data ? body.data : null;
              var count = data ? data.tests : null;
              if (typeof count === "number" && count > 0) {
                sizeEl.textContent = count.toLocaleString("en-IN") + " tests";
                noteEl.textContent = "Collected from tests/ in this repo; the suite runs in the repo, and no coverage figure is published.";
              } else {
                unavailable("Suite size is collected from the repository; this deployment has no collected count.");
              }
            })
            .catch(function () {
              unavailable("Suite size is collected from the repository; this page could not read it.");
            });
        })();

        // Policy rules and the bank count are read from the running service, not typed in.
        (function () {
          function text(id, value) { var el = document.getElementById(id); if (el && value) el.textContent = value; }
          fetch("https://razorrevive-os.onrender.com/api/v1/dashboard/summary", { cache: "no-store" })
            .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
            .then(function (body) {
              var cedar = body && body.data && body.data.cedar_runtime ? body.data.cedar_runtime : null;
              if (!cedar) return;
              if (typeof cedar.rule_count === "number") text("landing-cedar-rules", cedar.rule_count + " Cedar Rules");
              if (typeof cedar.permit_count === "number" && typeof cedar.forbid_count === "number") {
                text("landing-cedar-split", cedar.permit_count + " permit, " + cedar.forbid_count + " forbid (cedarpy Rust)");
              }
            })
            .catch(function () {
              text("landing-cedar-rules", "Cedar rules");
              text("landing-cedar-split", "Policy engine did not answer; rule counts unavailable");
            });
          fetch("https://razorrevive-os.onrender.com/api/v1/telemetry/npci-switch", { cache: "no-store" })
            .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
            .then(function (body) {
              var d = body && body.data ? body.data : null;
              var n = d ? d.total_monitored_switches : null;
              if (typeof n === "number" && n > 0) text("landing-bank-count", n + " Banks");
            })
            .catch(function () { text("landing-bank-count", "Banks"); });
        })();
      