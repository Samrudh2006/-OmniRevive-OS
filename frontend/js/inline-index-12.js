
(function(){
  if(!('IntersectionObserver' in window)||(window.matchMedia&&matchMedia('(prefers-reduced-motion: reduce)').matches))return;
  var items=document.querySelectorAll('#showcase-constellation,#showcase-cedar-security,#showcase-decision-trail,#showcase-sandbox,#showcase-voice-studio,#showcase-workspace');
  if(!items.length)return;
  document.documentElement.classList.add('sr-ready');
  var io=new IntersectionObserver(function(es){es.forEach(function(e){if(e.isIntersecting){e.target.classList.add('sr-in');io.unobserve(e.target);}});},{threshold:0.08});
  items.forEach(function(el){el.classList.add('sr-item');io.observe(el);});
})();
