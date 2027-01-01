/* BIG DASH page script. Plain ES3 so it runs on very old phone browsers:
   no fetch, promises, let/const, arrow functions or classList.
   It (1) reloads the live part of the page every few seconds,
   (2) scales the text so everything fits the screen, (3) nudges the page a
   few pixels now and then to limit screen burn-in, (4) shows a banner if
   the server cannot be reached. Without JavaScript, a meta refresh is used. */
(function () {
  var wrap = document.getElementById('wrap');
  var live = document.getElementById('live');
  if (!wrap || !live || !window.XMLHttpRequest) { return; }
  var url = wrap.getAttribute('data-live');
  var refresh = parseInt(wrap.getAttribute('data-refresh'), 10) || 5;
  var scale = parseFloat(wrap.getAttribute('data-scale')) || 1;
  var body = document.body;
  var fails = 0;
  var busy = false;
  var size = 20;
  var lastSig = '';
  var MIN = 8, MAX = 400, MARGIN = 6;
  var RELOAD_MS = 6 * 3600 * 1000;   /* full reload now and then: old browsers leak memory */
  var started = new Date().getTime();

  function viewH() { return window.innerHeight || document.documentElement.clientHeight; }
  function viewW() { return window.innerWidth || document.documentElement.clientWidth; }
  /* Elements marked "nw" must show their whole text (no clipping). */
  function noneClipped() {
    var els = live.getElementsByTagName('*'), i, el;
    for (i = 0; i < els.length; i++) {
      el = els[i];
      if ((' ' + el.className + ' ').indexOf(' nw ') >= 0 && el.scrollWidth > el.clientWidth + 1) {
        return false;
      }
    }
    return true;
  }
  function fits() {
    return wrap.offsetHeight <= viewH() - MARGIN &&
      wrap.scrollWidth <= wrap.clientWidth + 1 && noneClipped();
  }
  function setSize(px) { body.style.fontSize = px + 'px'; }

  function largestFit() {
    var lo = MIN, hi = MAX, mid;
    while (hi - lo > 1) {
      mid = Math.floor((lo + hi) / 2);
      setSize(mid);
      if (fits()) { lo = mid; } else { hi = mid; }
    }
    return lo;
  }

  /* The server marks the card list "cauto" unless ?cols= was given. Then we
     try 1 to 4 columns, with IN/OUT side by side or stacked, and keep
     whichever layout allows the biggest text. */
  var layout = '';
  function cardList() {
    var divs = live.getElementsByTagName('div'), i;
    for (i = 0; i < divs.length; i++) {
      if ((' ' + divs[i].className + ' ').indexOf(' cards ') >= 0) { return divs[i]; }
    }
    return null;
  }
  function countCards(list) {
    var n = 0, c = list.childNodes, i;
    for (i = 0; i < c.length; i++) { if (c[i].nodeType === 1) { n++; } }
    return n;
  }
  function isAuto(list) { return list && list.className.indexOf('cauto') >= 0; }
  function applyLayout() {
    var list = cardList();
    if (isAuto(list) && layout) { list.className = 'cards cauto ' + layout; }
  }

  function fit() {
    var list = cardList(), best = 0, bestLayout = '', c, n, got, st, candidate;
    var stacks = ['', ' stack'];
    if (isAuto(list)) {
      n = Math.min(4, countCards(list));
      for (c = 1; c <= n; c++) {
        for (st = 0; st < stacks.length; st++) {
          candidate = 'c' + c + stacks[st];
          list.className = 'cards cauto ' + candidate;
          got = largestFit();
          if (got > best) { best = got; bestLayout = candidate; }
        }
      }
      layout = bestLayout || 'c1';
      applyLayout();
    } else {
      best = largestFit();
    }
    /* 5% headroom so a wider number next time does not force a refit. */
    size = Math.max(MIN, Math.floor(best * 0.95 * scale));
    setSize(size);
  }

  function signature() {
    return live.getElementsByTagName('*').length + ':' + viewW() + 'x' + viewH();
  }

  function maybeFit() {
    var sig = signature();
    if (sig !== lastSig || (scale <= 1 && !fits())) {
      lastSig = sig;
      fit();
    }
  }

  function setStale(on) {
    var c = body.className.replace(/\s*stale/g, '');
    body.className = on ? c + ' stale' : c;
  }

  function get(path, done) {
    var x = new XMLHttpRequest();
    var finished = false;
    var timer = setTimeout(function () {
      if (!finished) { finished = true; try { x.abort(); } catch (e) {} done(0, ''); }
    }, 8000);
    x.onreadystatechange = function () {
      if (x.readyState !== 4 || finished) { return; }
      finished = true;
      clearTimeout(timer);
      done(x.status, x.responseText);
    };
    x.open('GET', path + (path.indexOf('?') < 0 ? '?' : '&') + '_=' + new Date().getTime(), true);
    x.send(null);
  }

  function tick() {
    if (busy) { return; }
    busy = true;
    get(url, function (status, text) {
      busy = false;
      if (status === 200 && text) {
        fails = 0;
        setStale(false);
        if (new Date().getTime() - started > RELOAD_MS) { window.location.reload(); return; }
        live.innerHTML = text;
        applyLayout();
        maybeFit();
      } else {
        fails += 1;
        if (fails >= 3) { setStale(true); maybeFit(); }
      }
    });
  }

  function nudge() {
    wrap.style.left = Math.floor(Math.random() * 5) + 'px';
    wrap.style.top = Math.floor(Math.random() * 3) + 'px';
  }

  var resizeTimer = null;
  function onResize() {
    if (resizeTimer) { clearTimeout(resizeTimer); }
    resizeTimer = setTimeout(function () { lastSig = ''; maybeFit(); }, 250);
  }
  if (window.addEventListener) {
    window.addEventListener('resize', onResize, false);
    window.addEventListener('orientationchange', onResize, false);
  } else {
    window.onresize = onResize;
  }

  maybeFit();
  setInterval(tick, refresh * 1000);
  setInterval(function () { lastSig = ''; }, 10 * 60 * 1000);  /* regrow after a shrink */
  setInterval(nudge, 180 * 1000);
})();
