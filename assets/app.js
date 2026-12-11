/* AI Radar 前端：筛选、搜索、已读、收藏、详情浮层、手动添加。零依赖。 */
(() => {
  'use strict';

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const LS = {
    read: 'radar:read',
    stars: 'radar:stars',
    theme: 'radar:theme',
    local: 'radar:local',
  };

  const store = {
    get(key, fallback) {
      try {
        const raw = localStorage.getItem(key);
        return raw ? JSON.parse(raw) : fallback;
      } catch (e) {
        return fallback;
      }
    },
    set(key, value) {
      try { localStorage.setItem(key, JSON.stringify(value)); } catch (e) { /* 隐私模式忽略 */ }
    },
  };

  const state = {
    type: 'all',
    source: 'all',
    sort: 'score',
    q: '',
    items: [],
    picks: [],
    read: new Set(store.get(LS.read, [])),
    stars: new Set(store.get(LS.stars, [])),
    local: store.get(LS.local, []),
    days: [],
  };

  const GROUP_CN = {
    lab: '官方', cn: '中文', community: '社区', product: '产品',
    paper: '论文', oss: '开源', local: '本地',
  };

  const esc = (value) => String(value == null ? '' : value)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');

  function relTime(iso) {
    const ts = new Date(iso).getTime();
    if (Number.isNaN(ts)) return '';
    const diff = Date.now() - ts;
    const min = Math.floor(diff / 60000);
    if (min < 1) return '刚刚';
    if (min < 60) return min + ' 分钟前';
    const hours = Math.floor(min / 60);
    if (hours < 24) return hours + ' 小时前';
    const days = Math.floor(hours / 24);
    if (days === 1) return '昨天';
    if (days < 7) return days + ' 天前';
    const dt = new Date(iso);
    return (dt.getMonth() + 1) + '月' + dt.getDate() + '日';
  }

  function weekLabel(iso) {
    const dt = new Date(iso);
    const names = ['周日', '周一', '周二', '周三', '周四', '周五', '周六'];
    return `${dt.getMonth() + 1}月${dt.getDate()}日 ${names[dt.getDay()]}`;
  }

  function saveRead() { store.set(LS.read, Array.from(state.read)); }
  function saveStars() { store.set(LS.stars, Array.from(state.stars)); }
  function saveLocal() { store.set(LS.local, state.local); }

  /* ------------------------------------------------------------ 条目渲染 */
  function itemHTML(item) {
    const group = item.group || 'local';
    const starred = state.stars.has(item.id);
    const read = state.read.has(item.id);
    const tags = (item.tags || []).slice(0, 3)
      .map((tag) => `<span class="tag">${esc(tag)}</span>`).join('');
    const kind = item.summary_kind === 'machine'
      ? '<span class="meta-kind" title="由规则自动生成，不是翻译">机器摘要</span>'
      : '';
    const related = item.also_reported
      ? `<span class="meta-dot"></span><span>另有 ${item.also_reported} 家报道</span>`
      : '';
    const time = relTime(item.published_at);
    return `
<article class="item${read ? ' read' : ''}${starred ? ' starred' : ''}" data-id="${esc(item.id)}">
  <div class="item-time">${esc(time)}</div>
  <div class="item-body">
    <h3 class="item-title">${esc(item.title)}</h3>
    <p class="item-summary">${esc(item.summary_zh || '')}</p>
    <div class="item-meta">
      <span class="badge ${esc(group)}">${esc(item.source)}</span>
      <span class="item-time inline">${esc(time)}</span>
      <span class="meta-dot"></span><span>${esc(GROUP_CN[group] || '')}</span>
      ${tags}
      ${related}
      ${kind}
    </div>
  </div>
  <button class="star-btn" type="button" data-star="${esc(item.id)}"
          aria-label="${starred ? '取消收藏' : '收藏'}" aria-pressed="${starred}">${starred ? '★' : '☆'}</button>
</article>`;
  }

  function pickHTML(item, index) {
    return `
<article class="pick" data-id="${esc(item.id)}">
  <span class="pick-label">精选 ${String(index + 1).padStart(2, '0')}</span>
  <h3 class="pick-title">${esc(item.title)}</h3>
  <p class="pick-sum">${esc(item.summary_zh || '')}</p>
  <span class="pick-foot"><span class="badge ${esc(item.group)}">${esc(item.source)}</span>${esc(relTime(item.published_at))}</span>
</article>`;
  }

  function allItems() { return state.local.concat(state.items); }

  function filteredItems() {
    let items = allItems();
    if (state.type !== 'all') items = items.filter((item) => item.type === state.type);
    if (state.source !== 'all') items = items.filter((item) => item.source === state.source);
    const q = state.q.trim().toLowerCase();
    if (q) {
      items = items.filter((item) => [item.title, item.summary_zh, (item.tags || []).join(' '), item.source]
        .join(' ').toLowerCase().includes(q));
    }
    if (state.sort === 'time') {
      items.sort((a, b) => new Date(b.published_at) - new Date(a.published_at));
    } else {
      items.sort((a, b) => (b.score || 0) - (a.score || 0));
    }
    if (state.local.length && state.sort !== 'time') {
      const ids = new Set(state.local.map((item) => item.id));
      items.sort((a, b) => (ids.has(b.id) ? 1 : 0) - (ids.has(a.id) ? 1 : 0));
    }
    return items;
  }

  function renderStream() {
    const stream = $('#stream');
    if (!stream) return;
    const items = filteredItems();
    stream.innerHTML = items.map(itemHTML).join('');
    const empty = $('#empty');
    if (empty) empty.hidden = items.length > 0;
    const stat = $('#statLine');
    if (stat && state.q === '' && state.type === 'all' && state.source === 'all') {
      const health = window.RADAR_HEALTH || {};
      const sourceCount = (health.sources || []).length || new Set(state.items.map((i) => i.source)).size;
      stat.textContent = `${state.items.length} 条 · ${sourceCount} 个信源 · 每日 08:00 自动更新`;
    } else if (stat) {
      stat.textContent = `${items.length} 条匹配`;
    }
  }

  function renderPicks() {
    const box = $('#picks');
    if (!box) return;
    const filtering = state.q || state.type !== 'all' || state.source !== 'all';
    if (filtering) { box.innerHTML = ''; return; }
    const picks = state.picks.map((id) => state.items.find((item) => item.id === id)).filter(Boolean);
    box.innerHTML = picks.map(pickHTML).join('');
  }

  function rerender() { renderPicks(); renderStream(); }

  /* ------------------------------------------------------------ 详情浮层 */
  let modalItem = null;

  function openModal(id) {
    const item = allItems().find((entry) => entry.id === id);
    if (!item) return;
    modalItem = item;
    const modal = $('#modal');
    $('#mMeta').innerHTML = `<span class="badge ${esc(item.group || 'local')}">${esc(item.source)}</span>`
      + `<span>${esc(weekLabel(item.published_at))} · ${esc(relTime(item.published_at))}</span>`
      + (item.also_reported ? `<span>· 另有 ${item.also_reported} 家报道</span>` : '');
    $('#mTitle').textContent = item.title;
    $('#mSummary').textContent = item.summary_zh || '';
    const excerpt = (item.excerpt || '').trim();
    $('#mExcerpt').textContent = excerpt && excerpt !== item.summary_zh ? '原文摘录：' + excerpt : '';
    $('#mTags').innerHTML = (item.tags || []).map((tag) => `<span class="tag">${esc(tag)}</span>`).join('')
      + (item.summary_kind === 'machine' ? '<span class="tag">机器摘要</span>' : '');
    const related = (item.related || []).filter((rel) => rel.url);
    $('#mRelated').innerHTML = related.length
      ? `<h3>同一事件的其他来源</h3><ul>${related.map((rel) => `<li><span>${esc(rel.source)}</span><a href="${esc(rel.url)}" target="_blank" rel="noopener noreferrer">${esc(rel.title)}</a></li>`).join('')}</ul>`
      : '';
    $('#mLink').href = item.url || '#';
    syncModalButtons();
    modal.hidden = false;
    document.body.style.overflow = 'hidden';
    if (!state.read.has(item.id)) {
      state.read.add(item.id);
      saveRead();
      const row = document.querySelector(`.item[data-id="${CSS.escape(item.id)}"]`);
      if (row) row.classList.add('read');
    }
  }

  function syncModalButtons() {
    if (!modalItem) return;
    const starred = state.stars.has(modalItem.id);
    $('#mStar').textContent = starred ? '★ 已收藏' : '☆ 收藏';
    $('#mRead').textContent = state.read.has(modalItem.id) ? '已读' : '标记已读';
  }

  function closeModal() {
    $('#modal').hidden = true;
    document.body.style.overflow = '';
    modalItem = null;
  }

  function toggleStar(id) {
    if (state.stars.has(id)) state.stars.delete(id); else state.stars.add(id);
    saveStars();
    document.querySelectorAll(`.item[data-id="${CSS.escape(id)}"]`).forEach((row) => {
      const starred = state.stars.has(id);
      row.classList.toggle('starred', starred);
      const btn = row.querySelector('.star-btn');
      if (btn) {
        btn.textContent = starred ? '★' : '☆';
        btn.setAttribute('aria-pressed', String(starred));
      }
    });
    syncModalButtons();
  }

  /* ------------------------------------------------------------ 手动添加 */
  function initManual() {
    const form = $('#manualForm');
    if (!form) return;
    form.addEventListener('submit', (event) => {
      event.preventDefault();
      const input = $('#manualUrl');
      const url = input.value.trim();
      if (!url) return;
      let title = url;
      try {
        const parsed = new URL(url);
        title = parsed.hostname.replace(/^www\./, '') + parsed.pathname.slice(0, 40);
      } catch (e) { /* 保留原样 */ }
      const item = {
        id: 'local-' + Date.now(),
        title,
        url,
        source: '本地',
        group: 'local',
        type: 'event',
        tags: ['本地'],
        summary_zh: '手动添加的链接，未抓取正文。',
        summary_kind: 'local',
        published_at: new Date().toISOString(),
        score: 999,
        local: true,
      };
      state.local.unshift(item);
      saveLocal();
      input.value = '';
      rerender();
    });
  }

  /* ------------------------------------------------------------ 首页 */
  function initIndex() {
    const today = window.RADAR_TODAY;
    if (!today) return;
    state.items = today.items || [];
    state.picks = today.picks || [];

    const sourceSel = $('#sourceSel');
    if (sourceSel) {
      sourceSel.addEventListener('change', () => { state.source = sourceSel.value; rerender(); });
    }
    const sortSel = $('#sortSel');
    if (sortSel) {
      sortSel.addEventListener('change', () => { state.sort = sortSel.value; rerender(); });
    }
    $$('#typeSeg button').forEach((btn) => {
      btn.addEventListener('click', () => {
        $$('#typeSeg button').forEach((other) => other.classList.toggle('active', other === btn));
        state.type = btn.dataset.type;
        rerender();
      });
    });
    const q = $('#q');
    if (q) {
      let timer = null;
      q.addEventListener('input', () => {
        clearTimeout(timer);
        timer = setTimeout(() => { state.q = q.value; rerender(); }, 90);
      });
    }
    rerender();
  }

  /* ------------------------------------------------------------ 归档 */
  function initArchive() {
    state.days = window.RADAR_ARCHIVE || [];
    const index = window.RADAR_INDEX || [];
    const rail = $('#dates');
    if (!rail) return;
    if (!index.length) { rail.innerHTML = '<p class="hint">还没有归档。</p>'; return; }
    rail.innerHTML = index.map((day, i) => `
<button class="date-btn${i === 0 ? ' active' : ''}" type="button" data-date="${esc(day.date)}">
  <span>${esc(day.date)}</span><span class="n">${day.count}</span>
</button>`).join('');
    $('#archiveStat').textContent = index.length + ' 天';

    let cache = {};
    state.days.forEach((day) => { cache[day.date] = day; });

    async function show(date) {
      $$('.date-btn').forEach((btn) => btn.classList.toggle('active', btn.dataset.date === date));
      let day = cache[date];
      if (!day) {
        try {
          const res = await fetch(`data/${date.slice(0, 7)}/${date}.json`);
          day = await res.json();
          cache[date] = day;
        } catch (e) {
          day = null;
        }
      }
      const title = $('#dayTitle');
      const stream = $('#stream');
      const empty = $('#empty');
      if (!day) {
        title.textContent = date;
        stream.innerHTML = '';
        empty.hidden = false;
        empty.textContent = '这一天没有内嵌数据，可在 data/ 目录查看原始 JSON。';
        return;
      }
      state.items = day.items || [];
      title.textContent = `${weekLabel(day.date)} · ${day.count} 条`;
      renderStream();
    }

    rail.addEventListener('click', (event) => {
      const btn = event.target.closest('.date-btn');
      if (btn) show(btn.dataset.date);
    });
    const q = $('#q');
    if (q) q.addEventListener('input', () => { state.q = q.value; renderStream(); });
    show(index[0].date);
  }

  /* ------------------------------------------------------------ 标签 */
  function initTags() {
    const days = window.RADAR_ARCHIVE || [];
    const all = days.flatMap((day) => day.items || []);
    const counts = new Map();
    all.forEach((item) => (item.tags || []).forEach((tag) => counts.set(tag, (counts.get(tag) || 0) + 1)));
    const cloud = $('#cloud');
    const tagTitle = $('#tagTitle');
    const stream = $('#stream');
    const empty = $('#empty');
    if (!cloud) return;

    if (!counts.size) {
      cloud.innerHTML = '<p class="hint">还没有标签数据。</p>';
      return;
    }
    const sorted = Array.from(counts.entries()).sort((a, b) => b[1] - a[1]);
    cloud.innerHTML = sorted.map(([tag, count]) => `
<button class="tag-btn" type="button" data-tag="${esc(tag)}">${esc(tag)}<b>${count}</b></button>`).join('');

    function showTag(tag) {
      $$('.tag-btn').forEach((btn) => btn.classList.toggle('active', btn.dataset.tag === tag));
      state.items = all.filter((item) => (item.tags || []).includes(tag));
      state.local = [];
      tagTitle.hidden = false;
      tagTitle.textContent = `「${tag}」 · ${state.items.length} 条（近 30 天）`;
      renderStream();
    }

    cloud.addEventListener('click', (event) => {
      const btn = event.target.closest('.tag-btn');
      if (btn) showTag(btn.dataset.tag);
    });
    if (sorted.length) showTag(sorted[0][0]);
  }

  /* ------------------------------------------------------------ 全局交互 */
  function initGlobal() {
    const page = document.body.dataset.page;
    $$('.nav a').forEach((link) => {
      if (link.dataset.nav === page) link.setAttribute('aria-current', 'page');
    });

    const themeBtn = $('#themeBtn');
    if (themeBtn) {
      themeBtn.addEventListener('click', () => {
        const next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
        document.documentElement.dataset.theme = next;
        localStorage.setItem(LS.theme, next);
      });
    }

    document.addEventListener('click', (event) => {
      const star = event.target.closest('[data-star]');
      if (star) {
        event.stopPropagation();
        toggleStar(star.dataset.star);
        return;
      }
      const row = event.target.closest('.item, .pick');
      if (row) openModal(row.dataset.id);
    });

    $('#modal').addEventListener('click', (event) => {
      if (event.target.closest('[data-close]')) closeModal();
    });
    $('#mStar').addEventListener('click', () => { if (modalItem) toggleStar(modalItem.id); });
    $('#mRead').addEventListener('click', () => {
      if (!modalItem) return;
      if (state.read.has(modalItem.id)) state.read.delete(modalItem.id); else state.read.add(modalItem.id);
      saveRead();
      const row = document.querySelector(`.item[data-id="${CSS.escape(modalItem.id)}"]`);
      if (row) row.classList.toggle('read', state.read.has(modalItem.id));
      syncModalButtons();
    });

    document.addEventListener('keydown', (event) => {
      if (event.key === 'Escape') closeModal();
      if (event.key === '/' && !/input|textarea|select/i.test(document.activeElement.tagName)) {
        const q = $('#q');
        if (q) { event.preventDefault(); q.focus(); }
      }
    });

    if (state.local.length) {
      // 本地条目只在首页出现
      if (page !== 'index') state.local = [];
    }
  }

  document.addEventListener('DOMContentLoaded', () => {
    initGlobal();
    const page = document.body.dataset.page;
    if (page === 'index') { initManual(); initIndex(); }
    if (page === 'archive') initArchive();
    if (page === 'tags') initTags();
  });
})();
