/* A static blog post (blogs/failure-analysis/ and its language versions): the contents rail built from the article's h2 and h3 heads, the replay clips that
   play while on screen, and an Enlarge button on every figure. The nav, footer and theme come from app.js. */
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

/** The contents rail in the left margin: one entry per part (h2), its subsections (h3) folded under it. */
function toc() {
  const heads = $$('.post h2[id]');
  if (!heads.length) return;
  const subs0 = (h) => { const out = []; for (let el = h.nextElementSibling; el && el.tagName !== 'H2'; el = el.nextElementSibling) if (el.tagName === 'H3' && el.id) out.push(el); return out; };
  const textOf = (el) => [...el.childNodes].filter((n) => !n.classList?.contains('num')).map((n) => n.textContent).join('').trim();
  // parts are numbered as in the outline at the top of the post (parts left out of it, such as the summary or the sources,
  // get no number; without an outline, a part without subsections gets none); subsections are lettered a, b, c
  let partNo = 0;
  const outline = $('.toc-top');
  const counted = (h) => (outline ? !!$(`a[href="#${h.id}"]`, outline) : subs0(h).length > 0);
  const nums = new Map(heads.map((h) => [h, (h.querySelector('.num')?.textContent || '').trim()]));
  heads.forEach((h) => { if (!nums.get(h) && counted(h)) nums.set(h, String(++partNo)); });
  const label = (h) => `<span class="k">${esc(nums.get(h) || '')}</span>${esc(h.dataset.short || textOf(h))}`;
  const subs = (h) => {
    const out = [];
    for (let el = h.nextElementSibling; el && el.tagName !== 'H2'; el = el.nextElementSibling) if (el.tagName === 'H3' && el.id) out.push(el);
    return out;
  };
  const items = heads.map((h) => {
    const s = subs(h);
    if (!s.length) return `<li><a href="#${h.id}">${label(h)}</a></li>`;
    return `<li class="fold"><div class="fold-head"><a href="#${h.id}">${label(h)}</a><button type="button" aria-expanded="false" aria-label="Show subsections">${s.length}</button></div>`
      + `<div class="fold-body"><ol>${s.map((x, i) => `<li><a href="#${x.id}"><span class="k">${String.fromCharCode(97 + i)}</span>${esc(x.dataset.short || textOf(x))}</a></li>`).join('')}</ol></div></li>`;
  }).join('');
  const lang = (document.documentElement.lang || 'en').slice(0, 2);
  const word = { zh: '目录', ja: '目次', ko: '목차', es: 'Contenido', fr: 'Sommaire', de: 'Inhalt' }[lang] || 'Contents';
  document.body.insertAdjacentHTML('beforeend', `<nav class="toc-rail" aria-label="${word}"><p>${word}</p><ol>${items}</ol></nav>`);
  const rail = $('.toc-rail');
  const marks = [...heads, ...$$('.post h3[id]')];
  const links = marks.flatMap((h) => $$(`a[href="#${h.id}"]`)).filter(Boolean);
  const folds = $$('.fold', rail).map((li) => ({ li, h: document.getElementById($('a', li).getAttribute('href').slice(1)), manual: null, inside: false }));
  const paint = () => folds.forEach((f) => {
    const open = f.manual ?? f.inside;
    f.li.classList.toggle('open', open);
    $('button', f.li)?.setAttribute('aria-expanded', String(open));
  });
  folds.forEach((f) => {
    $('button', f.li)?.addEventListener('click', () => { f.manual = !f.li.classList.contains('open'); paint(); });
    $('a', f.li)?.addEventListener('click', () => { f.manual = true; paint(); });
  });
  const onScroll = () => {
    const y = 120;
    let cur = null;
    for (const h of marks) if (h.getBoundingClientRect().top <= y) cur = h;
    links.forEach((a) => a.classList.toggle('on', !!(cur && a.getAttribute('href') === `#${cur.id}`)));
    folds.forEach((f) => {
      const next = heads[heads.indexOf(f.h) + 1];
      const top = f.h?.getBoundingClientRect().top ?? 1;
      const bottom = next ? next.getBoundingClientRect().top : 1e9;
      f.inside = top <= y && bottom > y;
    });
    paint();
    rail.classList.toggle('show', window.scrollY > 200);
  };
  addEventListener('scroll', onScroll, { passive: true });
  onScroll();
}

/** Replay clips play muted while on screen and pause off screen; data-rate sets the playback speed. */
function clips() {
  const io = new IntersectionObserver((es) => es.forEach((e) => { const v = e.target; if (e.isIntersecting) v.play?.().catch(() => {}); else v.pause?.(); }), { threshold: 0.35 });
  $$('video[data-auto]').forEach((v) => {
    v.muted = true; v.loop = true; v.playsInline = true;
    if (v.dataset.rate) { const r = +v.dataset.rate; v.defaultPlaybackRate = r; v.addEventListener('play', () => { v.playbackRate = r; }); }
    io.observe(v);
  });
}

/** A step list beside a clip (div.steplog in div.vlog, blogs/real-robot-trials/): the agent's steps from data-steps (a JSON
    of {steps: [{n, t, a, r, note, why}]}, t in episode seconds), cut to the clip's window data-t0..data-t1. The clip shows
    episode time t0 + currentTime * data-x; the step running at that time is highlighted and scrolled into the list's view
    (not the page's), and a click or Enter on a step seeks the clip to it. Loaded when the figure comes near the screen. */
function stepLogs() {
  const boxes = $$('.vlog .steplog[data-steps]');
  if (!boxes.length) return;
  const secs = (t) => `${Math.round(t).toLocaleString('en-US')} s`;
  const fill = async (box) => {
    const v = box.parentElement.querySelector('video');
    if (!v) return;
    const t0 = +box.dataset.t0 || 0, t1 = +(box.dataset.t1 || Infinity), x = +box.dataset.x || 1;
    let all;
    try { const r = await fetch(box.dataset.steps); if (!r.ok) throw new Error(r.status); all = (await r.json()).steps || []; } catch (e) { console.error(e); return; }
    let i0 = 0;
    all.forEach((s, i) => { if (s.t <= t0) i0 = i; });
    const steps = all.slice(i0).filter((s) => s.t < t1);
    if (!steps.length) return;
    const whole = i0 === 0 && steps.length === all.length;
    box.innerHTML = `<div class="sl-in"><div class="sl-head"><b>Agent steps</b><span>${whole ? `${all.length} steps` : `${steps.length} of ${all.length} steps`} · click one to jump</span></div>
      <ol class="sl-list">${steps.map((s, k) => `<li data-k="${k}" tabindex="0"${s.r ? ' class="bad"' : ''}><span class="sl-n">step ${s.n}</span><span class="sl-t">${secs(s.t)}</span>`
        + `<span class="sl-a">${esc(s.a)}</span>${s.note ? `<span class="sl-note"><span class="sl-k">note</span>${esc(s.note)}</span>` : ''}`
        + `${s.why ? `<span class="sl-why"><span class="sl-k">reasoning</span>${esc(s.why)}</span>` : ''}</li>`).join('')}</ol></div>`;
    const list = $('.sl-list', box), items = [...list.children];
    let cur = -1, quietUntil = 0, raf = 0;
    const sync = () => {
      const t = t0 + (v.currentTime || 0) * x;
      let k = 0;
      while (k + 1 < steps.length && steps[k + 1].t <= t) k++;
      if (k === cur) return;
      items[cur]?.classList.remove('on'); items[k].classList.add('on'); cur = k;
      if (Date.now() > quietUntil) {
        const top = Math.max(0, items[k].offsetTop - list.clientHeight / 3);
        list.scrollTo({ top, behavior: Math.abs(top - list.scrollTop) < 2 * list.clientHeight ? 'smooth' : 'auto' });   // a long jump (a seek) goes at once
      }
    };
    const loop = () => { sync(); raf = v.paused ? 0 : requestAnimationFrame(loop); };
    v.addEventListener('play', () => { if (!raf) loop(); });
    ['timeupdate', 'seeked', 'loadedmetadata'].forEach((ev) => v.addEventListener(ev, sync));
    // the reader scrolling the list holds the automatic scroll for a few seconds
    ['wheel', 'touchstart'].forEach((ev) => list.addEventListener(ev, () => { quietUntil = Date.now() + 4000; }, { passive: true }));
    const go = (li) => {
      const s = steps[+li.dataset.k];
      const at = Math.max(0, (s.t - t0) / x + 0.02);
      v.currentTime = Number.isFinite(v.duration) ? Math.min(at, v.duration - 0.05) : at;
      quietUntil = 0; sync();
    };
    list.addEventListener('click', (e) => { const li = e.target.closest('li'); if (li) go(li); });
    list.addEventListener('keydown', (e) => { const li = e.target.closest('li'); if (li && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); go(li); } });
    sync();
  };
  const io = new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) { io.unobserve(e.target); fill(e.target); } }), { rootMargin: '600px 0px' });
  boxes.forEach((b) => io.observe(b));
}

/** Every figure gets an Enlarge button (and opens on a click) that shows it full size in an overlay. */
function zoomFigs() {
  const ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M15 3h6v6M9 21H3v-6M21 3l-7 7M3 21l7-7"/></svg>';
  const open = (el) => {
    const ov = document.createElement('div'); ov.className = 'zoom-ov'; ov.setAttribute('role', 'dialog'); ov.setAttribute('aria-modal', 'true');
    const inner = document.createElement('div'); inner.className = 'zoom-in fig';
    const x = Object.assign(document.createElement('button'), { className: 'zoom-x', type: 'button', textContent: '×' }); x.setAttribute('aria-label', 'Close');
    const mark = document.createComment('zoom'); el.before(mark);
    inner.append(el); ov.append(x, inner); document.body.append(ov); document.documentElement.style.overflow = 'hidden';
    const close = () => { mark.replaceWith(el); ov.remove(); document.documentElement.style.overflow = ''; removeEventListener('keydown', key); };
    const key = (e) => { if (e.key === 'Escape') close(); };
    x.addEventListener('click', close); ov.addEventListener('click', (e) => { if (e.target === ov) close(); }); addEventListener('keydown', key);
    x.focus();
  };
  $$('.post .fig-body[data-fig]').forEach((fb) => {
    if (!fb.querySelector('img')) return;
    fb.classList.add('fig-zoom-host');
    const b = document.createElement('button'); b.type = 'button'; b.className = 'zoom-btn'; b.innerHTML = `${ICON}Enlarge`;
    b.addEventListener('click', (e) => { e.stopPropagation(); open(fb); });
    fb.append(b);
    fb.addEventListener('click', (e) => { if (e.target.closest('details, summary, a, button, .zoom-ov') || fb.closest('.zoom-ov')) return; open(fb); });
  });
}

toc();
clips();
stepLogs();
zoomFigs();
