/**
 * OmniRevive-OS: Browser demo session
 *
 * Gated routes (dispatch, approve, move money) accept a browser demo session or
 * an API key. This script asks for the session once on load so a visitor who
 * opens the site can use the demo without a key, and can be called again to
 * refresh it. It sends no credentials: the server issues the session only to a
 * browser navigation or same-origin fetch, which is why a script cannot mint one.
 */
(function () {
  var inflight = null;
  // The mirror is served from a different origin, where the server refuses to
  // mint a session (it only issues to same-origin browsers). Ask only when the
  // endpoint is same-origin, so the mirror makes no request it knows will fail.
  var sameOrigin = (function () {
    try {
      return new URL("https://razorrevive-os.onrender.com/api/v1/session/demo", window.location.href).origin === window.location.origin;
    } catch (e) {
      return true;
    }
  })();
  var lastIssuedAt = 0;
  var TTL_MS = 7200 * 1000;

  function requestSession() {
    if (!sameOrigin) return Promise.resolve(null);
    if (inflight) return inflight;
    inflight = fetch("https://razorrevive-os.onrender.com/api/v1/session/demo", {
      method: "GET",
      credentials: "same-origin",
      headers: { Accept: "application/json" },
    })
      .then(function (response) {
        if (!response.ok) return null;
        lastIssuedAt = Date.now();
        return response.json();
      })
      .catch(function () {
        return null;
      })
      .then(function (result) {
        inflight = null;
        return result;
      });
    return inflight;
  }

  window.__ensureDemoSession = function (force) {
    if (!force && lastIssuedAt && Date.now() - lastIssuedAt < TTL_MS - 60000) {
      return Promise.resolve(true);
    }
    return requestSession().then(function (result) {
      return Boolean(result && result.ok);
    });
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", function () {
      window.__ensureDemoSession();
    });
  } else {
    window.__ensureDemoSession();
  }
})();
