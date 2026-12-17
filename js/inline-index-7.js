
    // The three bundles carry every control on this page. If they never execute
    // the page is not blank, it is worse than blank: every button is dead and
    // nothing says why. These three rules decide when that is the truth:
    //   - a bundle request errors            -> say so, name the files
    //   - 12s pass with nothing in flight    -> say so (the old fallback's clock)
    //   - a request makes no progress for 20s -> say so (stalled, not slow)
    // A slow but working load trips none of them, because progress keeps resetting.
    window.__bundleState = {
      total: 3, settled: 0, failed: [], pending: 0, ready: false, shown: false,
      attempt: 0, startedAt: Date.now(), lastProgressAt: Date.now(), loaded: {}
    };

    window.__bundleFailure = function (why) {
      var st = window.__bundleState;
      if (st.ready) return;
      var host = document.getElementById("boot-failure");
      var detail = document.getElementById("boot-failure-detail");
      if (detail && why) detail.textContent = why;
      if (host) host.classList.remove("hidden");
      st.shown = true;
      var btn = document.getElementById("boot-failure-retry");
      if (btn) { btn.disabled = false; btn.textContent = "Try loading again"; }
    };

    window.__bundleRecovered = function () {
      var host = document.getElementById("boot-failure");
      if (host) host.classList.add("hidden");
      var state = document.getElementById("boot-failure-state");
      if (state) state.textContent = "";
      var btn = document.getElementById("boot-failure-retry");
      if (btn) { btn.disabled = false; btn.textContent = "Try loading again"; }
      window.__bundleState.shown = false;
    };

    window.__retryBundles = function () {
      var st = window.__bundleState;
      st.attempt += 1;
      st.settled = 0;
      st.failed = [];
      st.pending = 0;
      st.ready = false;
      st.shown = false;
      st.lastProgressAt = Date.now();
      // Re-running a bundle that already executed throws a SyntaxError on its
      // top-level declarations (mountComponents, currentCopilotMode) and kills
      // every control on the page. Only files that never arrived may be loaded
      // again, so the latch is released only when one is still missing.
      var st2 = window.__bundleState;
      window.__inlineAppBundlesLoaded = !window.__bundleUrls.every(function (u) { return st2.loaded[u]; });
      var host = document.getElementById("boot-failure");
      if (host) host.classList.add("hidden");
      var btn = document.getElementById("boot-failure-retry");
      if (btn) { btn.disabled = true; btn.textContent = "Loading..."; }
      var state = document.getElementById("boot-failure-state");
      if (state) state.textContent = "Attempt " + (st.attempt + 1) + " started.";
      window.__loadInlineAppBundles();
    };

    window.__bundleUrls = [
      "/-OmniRevive-OS/js/app-inline-1.js?v=1",
      "/-OmniRevive-OS/js/app-inline-2.js?v=1",
      "/-OmniRevive-OS/js/app-inline-3.js?v=1"
    ];

    window.__loadInlineAppBundles = function () {
      if (window.__inlineAppBundlesLoaded) return;
      window.__inlineAppBundlesLoaded = true;
      var st = window.__bundleState;
      var attempt = st.attempt;
      // A file that already ran is never injected twice: its declarations would
      // collide with themselves. Retry is for the ones that never arrived.
      var urls = window.__bundleUrls.filter(function (u) { return !st.loaded[u]; });
      if (!urls.length) { setTimeout(finish, 0); return; }

      function finish() {
        st.ready = typeof window.bootControlPlaneTelemetry === "function";
        if (st.ready) {
          window.__bundleRecovered();
        } else if (st.failed.length) {
          window.__bundleFailure("The app's scripts did not arrive: " + st.failed.join(", ") +
            " failed to load. Nothing on this page is running.");
        } else {
          window.__bundleFailure("The app's scripts finished loading but did not run. A browser setting or an " +
            "extension may be blocking them.");
        }
        if (window.__copilotOpenIntent && typeof window.toggleAiCopilotDrawer === "function") {
          window.__copilotOpenIntent = false;
          window.toggleAiCopilotDrawer();
        }
        if (window.__shellMountIntent && typeof window.bootControlPlaneTelemetry === "function") {
          window.__shellMountIntent = false;
          window.bootControlPlaneTelemetry();
        }
        if (window.__readyQueue && window.__readyQueue.length) {
          var queued = window.__readyQueue.slice();
          window.__readyQueue.length = 0;
          queued.forEach(function (item) {
            try { item.fn.call(item.el || null); } catch (e) { /* the bundle does not define it either */ }
          });
        }
      }

      function loadNext(i) {
        if (i >= urls.length) { finish(); return; }
        var s = document.createElement("script");
        s.src = urls[i] + (st.attempt ? "&retry=" + st.attempt : "");
        st.pending += 1;
        s.onload = function () {
          st.loaded[urls[i]] = true;
          st.pending -= 1; st.settled += 1; st.lastProgressAt = Date.now(); loadNext(i + 1);
        };
        s.onerror = function () {
          st.pending -= 1; st.settled += 1; st.lastProgressAt = Date.now();
          st.failed.push(urls[i].split("/").pop().split("?")[0]);
          loadNext(i + 1);
        };
        document.body.appendChild(s);
      }

      setTimeout(function () {
        if (st.attempt !== attempt || st.ready || st.shown) return;
        if (st.pending === 0) {
          window.__bundleFailure("The app's scripts stopped arriving, so nothing on this page is running.");
        }
      }, 12000);

      var stallCheck = setInterval(function () {
        if (st.attempt !== attempt || st.ready || st.shown) { clearInterval(stallCheck); return; }
        if (st.pending > 0 && Date.now() - st.lastProgressAt > 20000) {
          clearInterval(stallCheck);
          window.__bundleFailure("The app's scripts have not finished loading and have made no progress for 20 " +
            "seconds, so nothing on this page is running yet.");
        }
      }, 5000);

      loadNext(0);
    };

    // Every control on this page calls a function that lives in one of the three
    // bundles, and the bundles load asynchronously. An inline handler that runs
    // before its function exists throws a ReferenceError and the click is lost,
    // which is exactly how the Cedar dropdown and the workspace shell broke. Each
    // handler is wrapped in this: run it now if the function is there, otherwise
    // remember the call and run it once the bundles are in. 185 handlers use it.
    window.__readyQueue = [];
    window.__ready = function (fn, el) {
      try {
        return fn.call(el || null);
      } catch (err) {
        if (err && err.name === "ReferenceError") {
          window.__readyQueue.push({ fn: fn, el: el });
          window.__loadInlineAppBundles();
          return undefined;
        }
        throw err;
      }
    };

    // The copilot controller lives in app-inline-2.js. A click on the pill is the
    // same interaction that starts the load, so remember the intent and replay it.
    window.__copilotClick = function () {
      if (typeof window.toggleAiCopilotDrawer === "function") { window.toggleAiCopilotDrawer(); return; }
      window.__copilotOpenIntent = true;
      window.__loadInlineAppBundles();
    };

    // Deep link straight into a control-plane view: /?view=overview
    // It presses the same Launch control a visitor would, because that path is
    // the one that mounts the workspace shell; calling the launcher directly can
    // hide the landing before the shell exists.
    (function () {
      try {
        var view = new URLSearchParams(window.location.search).get("view");
        if (!view) return;
        var go = function () {
          var btn = document.querySelector('button[onclick*="launchControlPlane"]');
          if (btn) btn.click();
          else if (typeof window.launchControlPlane === "function") window.launchControlPlane(view);
          if (view !== "overview") {
            setTimeout(function () {
              if (typeof window.switchNavTab === "function") window.switchNavTab(view);
            }, 1800);
          }
        };
        window.addEventListener("load", function () { setTimeout(go, 250); });
      } catch (e) { }
    })();

    // The dashboard shell (every workspace view, including the CFO queue and its
    // access form) is cloned from a template on the first pointer interaction.
    // That listener used to live in app-inline-1.js, so a click that arrived
    // before the bundle did was lost and the shell waited for the 12s fallback.
    var mountWorkspaceShell = function () {
      if (typeof window.bootControlPlaneTelemetry === "function") { window.bootControlPlaneTelemetry(); return; }
      window.__shellMountIntent = true;
      window.__loadInlineAppBundles();
    };
    window.addEventListener("pointerdown", mountWorkspaceShell, { once: true, passive: true });
    window.addEventListener("keydown", mountWorkspaceShell, { once: true, passive: true });
    window.addEventListener("pointerdown", window.__loadInlineAppBundles, { once: true, passive: true });
    window.addEventListener("keydown", window.__loadInlineAppBundles, { once: true, passive: true });

    // Keyboard activation for the controls the design renders as cards, chips and
    // nav tabs. role="button" + tabindex="0" makes them focusable and announces
    // them as buttons, but the browser does not press a div on Enter or Space, so
    // both keys are wired once here for every such element rather than per
    // handler. A nested native control keeps its own behaviour.
    window.addEventListener("keydown", function (event) {
      var target = event.target;
      if (!target || typeof target.getAttribute !== "function") { return; }
      if (event.key !== "Enter" && event.key !== " " && event.key !== "Spacebar") { return; }
      if (target.getAttribute("role") !== "button") { return; }
      if (event.repeat) { return; }
      if (event.key !== "Enter") { event.preventDefault(); }
      target.click();
    });


    // Keep the palette list's bottom fade honest: it is only there while there
    // is more to scroll to.
    (function () {
      var modalId = "command-palette-modal";
      var paletteOpen = function () {
        var modal = document.getElementById(modalId);
        if (!modal) { return false; }
        if (modal.classList.contains("hidden")) { return false; }
        return getComputedStyle(modal).display !== "none";
      };
      // Reading scrollTop/clientHeight/scrollHeight forces a layout of the whole
      // document. This used to run on every mutation of the palette list, so a
      // closed palette still paid for a full layout each time the page rendered
      // anything into it: 789 ms of script at 4x CPU throttle, and the repeated
      // layouts that came with it. Measure only while the palette is on screen,
      // and coalesce bursts into one frame.
      var syncPaletteEdge = function () {
        if (!paletteOpen()) { return; }
        var list = document.getElementById("cmdk-results-list");
        if (!list) { return; }
        var atEnd = list.scrollTop + list.clientHeight >= list.scrollHeight - 1;
        list.classList.toggle("at-scroll-end", atEnd);
        list.classList.toggle("at-scroll-start", list.scrollTop <= 1);
      };
      var scheduled = false;
      var schedule = function () {
        if (scheduled) { return; }
        scheduled = true;
        var run = function () { scheduled = false; syncPaletteEdge(); };
        if (window.requestAnimationFrame) { window.requestAnimationFrame(run); }
        else { setTimeout(run, 16); }
      };
      var wire = function () {
        var list = document.getElementById("cmdk-results-list");
        if (!list || list.dataset.edgeWired === "1") { return; }
        list.dataset.edgeWired = "1";
        list.addEventListener("scroll", schedule, { passive: true });
        // The rows are rendered after the palette opens, so the first check runs
        // against an empty list; re-check whenever the rows change.
        new MutationObserver(schedule).observe(list, { childList: true });
        // Opening the palette changes the modal's class, not the list's children.
        var modal = document.getElementById(modalId);
        if (modal) { new MutationObserver(schedule).observe(modal, { attributes: true, attributeFilter: ["class"] }); }
        schedule();
      };
      wire();
      if (document.readyState === "loading") { document.addEventListener("DOMContentLoaded", wire); }
      window.addEventListener("load", wire);
      document.addEventListener("input", function (event) {
        if (event.target && event.target.id === "cmdk-search-input") { schedule(); }
      });
    })();

    // The palette placeholder is written for a desktop field. Below 640px it was
    // clipped mid-word with no ellipsis, so the narrow widths get a short one and
    // the full string comes back as soon as there is room for it.
    (function () {
      var FULL = "Type a command or search (e.g. 'benchmark', 'whatsapp')...";
      var SHORT = "Search commands";
      var sync = function () {
        var input = document.getElementById("cmdk-search-input");
        if (!input) { return; }
        var narrow = window.matchMedia("(max-width: 640px)").matches;
        input.placeholder = narrow ? SHORT : FULL;
      };
      sync();
      if (document.readyState === "loading") { document.addEventListener("DOMContentLoaded", sync); }
      window.addEventListener("load", sync);
      window.addEventListener("resize", sync, { passive: true });
    })();
    // The copilot composer's placeholder is written for a wide panel. In the
    // 371 px drawer it was clipped mid-word, so the narrow widths get a short
    // one and the full string comes back as soon as there is room for it.
    (function () {
      var FULL = "Ask anything (e.g. 'Why did this payment fail?')...";
      var SHORT = "Ask anything...";
      var sync = function () {
        var input = document.getElementById("copilot-user-input");
        if (!input) { return; }
        var narrow = window.matchMedia("(max-width: 640px)").matches;
        var next = narrow ? SHORT : FULL;
        if (input.placeholder !== next) { input.placeholder = next; }
      };
      sync();
      if (document.readyState === "loading") { document.addEventListener("DOMContentLoaded", sync); }
      window.addEventListener("load", sync);
      window.addEventListener("resize", sync, { passive: true });
    })();

    // Dialogs: the four overlays open with no role, no aria-modal and no focus
    // move, so a keyboard or screen-reader user stayed on the page behind them.
    // One observer covers the whole group: it tags each dialog, moves focus in
    // when it becomes visible, keeps Tab inside it, and puts focus back on the
    // control that opened it when it closes. Nothing here duplicates per-dialog
    // open or close logic.
    (function () {
      var dialogIds = ["command-palette-modal", "architecture-node-modal", "whatsapp-modal",
                       "dispatched-email-modal", "apk-download-modal"];
      var focusReturn = null;
      var isVisible = function (el) {
        return !!el && !el.classList.contains("hidden") && getComputedStyle(el).display !== "none";
      };
      var focusables = function (el) {
        return Array.prototype.filter.call(
          el.querySelectorAll('a[href],button:not([disabled]),input:not([disabled]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])'),
          function (node) { return node.offsetParent !== null; }
        );
      };
      var wire = function (id) {
        var el = document.getElementById(id);
        if (!el || el.dataset.dialogWired === "1") { return; }
        el.dataset.dialogWired = "1";
        el.setAttribute("role", "dialog");
        el.setAttribute("aria-modal", "true");
        if (!el.getAttribute("aria-label") && !el.getAttribute("aria-labelledby")) {
          var heading = el.querySelector("h1, h2, h3");
          if (heading) {
            if (!heading.id) { heading.id = id + "-title"; }
            el.setAttribute("aria-labelledby", heading.id);
          } else {
            el.setAttribute("aria-label", "Dialog");
          }
        }
        new MutationObserver(function () {
          var open = isVisible(el);
          if (open && !el.dataset.dialogOpen) {
            el.dataset.dialogOpen = "1";
            focusReturn = document.activeElement;
            if (!el.contains(document.activeElement)) {
              var items = focusables(el);
              // Land on something a screen reader can name: a field if there is
              // one, otherwise the first control with a real label.
              var named = items.filter(function (node) {
                return ((node.getAttribute("aria-label") || node.getAttribute("title") || node.innerText || "").trim()).length > 1;
              });
              var target = el.querySelector("[autofocus]") || el.querySelector("input, select, textarea") || named[0] || items[0] || el;
              try { target.focus({ preventScroll: true }); } catch (err) {}
            }
          } else if (!open && el.dataset.dialogOpen) {
            delete el.dataset.dialogOpen;
            var back = focusReturn;
            focusReturn = null;
            if (back && back.focus && document.contains(back)) {
              try { back.focus({ preventScroll: true }); } catch (err) {}
            }
          }
        }).observe(el, { attributes: true, attributeFilter: ["class", "style"] });
      };
      // The dialogs sit further down this document, so wire them once the parser
      // has reached them, and again after load in case a shell clone adds more.
      var wireAll = function () { dialogIds.forEach(wire); };
      wireAll();
      if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", wireAll);
      }
      window.addEventListener("load", wireAll);

      // Tab stays inside the open dialog instead of walking into the page behind.
      document.addEventListener("keydown", function (event) {
        if (event.key !== "Tab") { return; }
        var active = document.activeElement;
        if (!active || !active.closest) { return; }
        var dialog = active.closest('[role="dialog"][aria-modal="true"]');
        if (!dialog || !isVisible(dialog)) { return; }
        var items = focusables(dialog);
        if (!items.length) { return; }
        var first = items[0];
        var last = items[items.length - 1];
        if (event.shiftKey && active === first) { event.preventDefault(); last.focus(); }
        else if (!event.shiftKey && active === last) { event.preventDefault(); first.focus(); }
      });
    })();

    // Every modal and the mobile drawer close on a backdrop click, and a keyboard
    // user has no pointer. Escape is wired once for the whole group here instead
    // of a handler per dialog: each branch only runs when that layer is open, and
    // the command palette keeps its own Escape handling.
    window.addEventListener("keydown", function (event) {
      if (event.key !== "Escape") { return; }
      var isOpen = function (id) {
        var el = document.getElementById(id);
        if (!el) { return false; }
        if (el.classList.contains("hidden")) { return false; }
        return getComputedStyle(el).display !== "none";
      };
      if (isOpen("command-palette-modal")) { return; }
      var layers = [
        ["architecture-node-modal", function () { closeNodeDeepDive(); }],
        ["whatsapp-modal", function () { closeWhatsAppPreviewModal(); }],
        ["dispatched-email-modal", function () { closeDispatchedEmailModal(); }],
        ["apk-download-modal", function () { closeApkDownloadModal(); }],
        ["mobile-drawer", function () { toggleMobileMenu(); }],
        ["landing-mobile-menu", function () { toggleLandingMobileMenu(); }]
      ];
      for (var i = 0; i < layers.length; i += 1) {
        if (isOpen(layers[i][0])) {
          event.preventDefault();
          window.__ready(layers[i][1]);
          return;
        }
      }
    });

    // The app bundles used to be loaded here on every visit, which put the whole
    // workspace bundle inside the startup window: Lighthouse attributed 37.7 KB
    // of the 43.7 KB transferred for app-inline-1.js to being unused on this
    // page. Every path that needs them already loads them: the first pointer or
    // key interaction, a control click through __ready, the copilot pill, and
    // the launch control.
  