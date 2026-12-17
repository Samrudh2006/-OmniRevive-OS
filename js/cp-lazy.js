// Mounts the landing page's control-plane replica when a visitor scrolls near
// it. The replica is 439 of the document's 1759 nodes; shipping it in the
// initial HTML made the browser lay out and paint it on arrival. The markup
// lives in #cp-template and its initialiser is inline-index-6.js, which is
// appended only once the markup is in the document, because it queries #cp as
// it runs.
(function () {
  var sentinel = document.getElementById("cp-sentinel");
  var template = document.getElementById("cp-template");
  if (!sentinel || !template) return;

  var mounted = false;
  function mount() {
    if (mounted) return;
    mounted = true;
    var frag = template.content.cloneNode(true);
    sentinel.parentNode.insertBefore(frag, sentinel);
    sentinel.parentNode.removeChild(sentinel);
    var script = document.createElement("script");
    script.src = "/-OmniRevive-OS/js/inline-index-6.js?v=1";
    script.defer = false;
    document.body.appendChild(script);
  }

  if (!("IntersectionObserver" in window)) { mount(); return; }
  var io = new IntersectionObserver(function (entries) {
    for (var i = 0; i < entries.length; i += 1) {
      if (entries[i].isIntersecting) { io.disconnect(); mount(); return; }
    }
  }, { rootMargin: "200px 0px" });
  io.observe(sentinel);
})();
