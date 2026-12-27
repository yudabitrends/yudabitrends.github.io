// Fragment navigation and all reading views work without JavaScript.
(() => {
  const index = document.getElementById('papers');
  const topics = [...index.querySelectorAll('.topic')];
  const search = document.getElementById('query');
  const matches = document.getElementById('matches');
  const empty = document.getElementById('empty');
  const normalize = text => text.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
  const entries = topics.map(topic => {
    const heading = topic.querySelector('h3').textContent;
    const papers = [...topic.querySelectorAll('.studies li')].map(item => ({
      // A collection's headline describes one result. Search by field across all its papers.
      item, text: ' ' + normalize(topic.dataset.area + ' ' + item.textContent)
    }));
    return { topic, heading, papers };
  });

  function filter() {
    const words = location.hash === '#papers' ? normalize(search.value).split(' ') : [];
    let total = 0;
    for (const { topic, papers } of entries) {
      let count = 0;
      for (const { item, text } of papers) {
        item.hidden = !words.every(word => text.includes(' ' + word));
        if (!item.hidden) count++;
      }
      topic.hidden = count === 0;
      topic.querySelector('.paper-count').firstChild.nodeValue =
        count + (count === 1 ? ' paper ' : ' papers ');
      total += count;
    }
    matches.textContent = total + (total === 1 ? ' paper' : ' papers');
    empty.hidden = total > 0;
  }

  const back = document.querySelector('.back-topic');
  function updateView() {
    const target = document.getElementById(location.hash.slice(1));
    const note = target?.matches('.paper');
    const topic = target?.matches('.topic');
    if (note) {
      const parent = entries.find(({ topic }) => topic.querySelector('.references a[href="#' + target.id + '"]'));
      back.href = parent ? '#' + parent.topic.id : '#research';
      back.querySelector('span').textContent = parent?.heading || 'All contributions';
    }
    const label = topic ? target.querySelector('h3').textContent :
      note ? target.querySelector('h3 span:last-child').textContent : target === index ? 'All papers' : '';
    document.title = label ? label + ' · Yuda Bi' : 'Yuda Bi';
    document.querySelector('.site-footer > a').href = label ? location.hash : '#top';
    const current = target === index || note ? '.papers-link' : target?.id === 'about' ? '.about-link' : '.research-link';
    document.querySelectorAll('.masthead [aria-current], .view [aria-current]').forEach(a => a.removeAttribute('aria-current'));
    document.querySelector(current).setAttribute('aria-current', 'page');
    document.querySelector(target === index ? '.list-link' : '.grid-link').setAttribute('aria-current', 'page');
    filter();
  }

  index.querySelector('.find').hidden = false;
  search.addEventListener('input', filter);
  document.getElementById('clear').addEventListener('click', () => {
    search.value = '';
    filter();
    search.focus();
  });
  window.addEventListener('hashchange', updateView);
  updateView();
})();

// A decorative wireframe of overlapping peaks. All coordinates are illustrative.
(() => {
  const host = document.getElementById('landscape');
  const peak = (x, y) => Math.exp(-x*x - y*y);
  function point(u, v) {
    const z = 115 * peak((u-.28)/.134, (v-.47)/.27)
            + 146 * peak((u-.63)/.15, (v-.39)/.27)
            + 64 * peak((u-.76)/.136, (v-.72)/.2);
    return [6 + 465*u + 122*v, 153 - 24*u + 103*v - z];
  }
  const xy = p => p.map(c => c.toFixed(1)).join(' ');
  const lines = [];
  const nx = 72, ny = 36;
  for (let k = 0; k <= ny; k++) {
    const v = k/ny;
    const row = [], cross = [];
    for (let j = 0; j <= nx; j++) {
      const u = j/nx;
      row.push(xy(point(u, v)));
      if (k) cross.push('M' + xy(point(u, (k-1)/ny)) + 'L' + xy(point(u, v)));
    }
    const opacity = Math.min(1, .16 + 3*Math.min(v, 1-v));
    lines.push('<path fill="#fff" d="M' + row.join('L') + 'V266H0Z"/>',
      '<path opacity="' + opacity + '" stroke="#234dd5" stroke-width=".98" d="M' + row.join('L') + '"/>',
      '<path opacity="' + (.64*opacity) + '" stroke="#3157da" stroke-width=".76" d="' + cross.join('') + '"/>');
  }
  for (const [u,v] of [[.28,.47],[.63,.39],[.765,.686]]) {
    const [x,y] = point(u,v);
    const floor = 153-24*u+103*v;
    lines.push('<path stroke="#f15923" stroke-width="1.25" stroke-dasharray="3 4" d="M'+x+' '+y+'V'+floor+'"/>',
      '<circle cx="'+x+'" cy="'+floor+'" r="2.8" fill="#f15923"/>',
      '<circle cx="'+x+'" cy="'+y+'" r="5.5" stroke="#fff" stroke-width="1.8" fill="#f15923"/>');
  }
  host.innerHTML = '<svg viewBox="0 0 600 264" fill="none" xmlns="http://www.w3.org/2000/svg"><defs><linearGradient id="fade"><stop stop-color="white" stop-opacity="0"/><stop offset=".19" stop-color="white"/><stop offset=".82" stop-color="white"/><stop offset="1" stop-color="white" stop-opacity="0"/></linearGradient><mask id="edge"><rect width="600" height="264" fill="url(#fade)"/></mask></defs><g mask="url(#edge)">' + lines.join('') + '</g></svg>';
})();
