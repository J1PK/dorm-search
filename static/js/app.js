/**
 * 院校宿舍查询系统 - 前端逻辑
 * University Dormitory Search System - Frontend
 */

(function () {
  'use strict';

  // --- DOM References ---
  const searchForm = document.getElementById('searchForm');
  const uniInput = document.getElementById('uniName');
  const majorInput = document.getElementById('majorName');
  const searchBtn = document.getElementById('searchBtn');
  const autocompleteDropdown = document.getElementById('autocompleteDropdown');
  const resultsSection = document.getElementById('resultsSection');
  const loadingState = document.getElementById('loadingState');
  const errorState = document.getElementById('errorState');
  const errorMessage = document.getElementById('errorMessage');
  const emptyState = document.getElementById('emptyState');
  const resultContent = document.getElementById('resultContent');

  // --- State ---
  let allUniversities = [];
  let selectedUniversity = null;
  let mapInstance = null;
  let selectedAutocompleteIndex = -1;

  // --- Load university database ---
  async function loadUniversityDB() {
    try {
      const resp = await fetch('/api/universities');
      const data = await resp.json();
      allUniversities = data.universities || [];
    } catch (e) {
      console.warn('Failed to load university database:', e);
    }
  }

  // --- Dorm condition parser ---
  function parseDormConditions(snippets) {
    const text = (snippets || []).join(' ');
    const conditions = [];

    // AC
    if (/空调/.test(text)) conditions.push({label:'空调', value:'✅ 有', cls:'cond-green'});
    else if (/无空调|没.*空调/.test(text)) conditions.push({label:'空调', value:'❌ 无', cls:'cond-red'});
    else conditions.push({label:'空调', value:'—', cls:'cond-gray'});

    // Bathroom
    if (/独卫|独立卫浴|独立卫生间/.test(text)) conditions.push({label:'独卫', value:'✅ 有', cls:'cond-green'});
    else if (/公共卫浴|公共卫生间/.test(text)) conditions.push({label:'独卫', value:'❌ 无', cls:'cond-red'});
    else conditions.push({label:'独卫', value:'—', cls:'cond-gray'});

    // Room type
    const roomMatch = text.match(/(\d+)人间/);
    if (roomMatch) conditions.push({label:'人数', value: roomMatch[0], cls:'cond-blue'});
    else conditions.push({label:'人数', value:'—', cls:'cond-gray'});

    // WiFi
    if (/[Ww]ifi|[Ww]i[Ff]i|无线网|网络覆盖/.test(text)) conditions.push({label:'网络', value:'WiFi覆盖', cls:'cond-blue'});
    else conditions.push({label:'网络', value:'—', cls:'cond-gray'});

    // Cost
    const costMatch = text.match(/(\d{3,4})元[\/／年]/);
    if (costMatch) conditions.push({label:'住宿费', value: costMatch[0], cls:'cond-orange'});
    else conditions.push({label:'住宿费', value:'—', cls:'cond-gray'});

    // Security
    if (/门禁|监控|安保/.test(text)) conditions.push({label:'安全', value:'✅ 门禁', cls:'cond-green'});
    else conditions.push({label:'安全', value:'—', cls:'cond-gray'});

    return conditions;
  }

  // --- Autocomplete ---
  let suggestTimer = null;
  let remoteSuggestions = [];

  function filterUniversities(query) {
    if (!query || query.length < 1) return [];
    const q = query.toLowerCase();
    return allUniversities
      .filter(u => u.name.toLowerCase().includes(q) || u.city.includes(q) || u.province.includes(q))
      .slice(0, 8);
  }

  function showAutocomplete(matches, remoteMatches) {
    // Merge local + remote, deduplicate by name
    const seen = new Set();
    const all = [];
    for (const m of [...matches, ...(remoteMatches || remoteSuggestions)]) {
      if (!seen.has(m.name)) {
        seen.add(m.name);
        all.push(m);
      }
    }
    const display = all.slice(0, 12);

    if (!display.length) {
      autocompleteDropdown.classList.remove('active');
      return;
    }
    selectedAutocompleteIndex = -1;
    autocompleteDropdown.innerHTML = display.map((u, i) => `
      <div class="autocomplete-item" data-index="${i}">
        <span>${escapeHtml(u.name)}${u.source === 'remote' ? ' <small style="color:#94a3b8;">🔍</small>' : ''}</span>
        <span style="font-size:11px;color:#94a3b8;">${escapeHtml(u.city || u.province || '')}</span>
      </div>
    `).join('');
    autocompleteDropdown.classList.add('active');

    // Store merged list for selection
    autocompleteDropdown._matches = display;

    // Click handlers
    autocompleteDropdown.querySelectorAll('.autocomplete-item').forEach(item => {
      item.addEventListener('click', () => {
        const idx = parseInt(item.dataset.index);
        const list = autocompleteDropdown._matches || display;
        selectUniversity(list[idx]);
      });
    });
  }

  function selectUniversity(uni) {
    selectedUniversity = uni;
    uniInput.value = uni.name;
    autocompleteDropdown.classList.remove('active');
  }

  // Fetch remote suggestions (debounced)
  function fetchRemoteSuggestions(query) {
    if (!query || query.length < 1) return;
    fetch(`/api/suggest?q=${encodeURIComponent(query)}`)
      .then(r => r.json())
      .then(data => {
        remoteSuggestions = (data.suggestions || []).map(s => ({
          ...s,
          source: 'remote',
        }));
        // Re-render if input hasn't changed
        const currentQuery = uniInput.value.trim();
        if (currentQuery && query === currentQuery) {
          const localMatches = filterUniversities(currentQuery);
          showAutocomplete(localMatches, remoteSuggestions);
        }
      })
      .catch(() => { /* ignore network errors */ });
  }

  uniInput.addEventListener('input', () => {
    selectedUniversity = null;
    const query = uniInput.value.trim();
    const matches = filterUniversities(query);

    // Show local results immediately
    remoteSuggestions = [];
    showAutocomplete(matches, []);

    // Debounce remote fetch (250ms)
    clearTimeout(suggestTimer);
    if (query.length >= 2) {
      suggestTimer = setTimeout(() => fetchRemoteSuggestions(query), 250);
    }
  });

  uniInput.addEventListener('keydown', (e) => {
    const items = autocompleteDropdown.querySelectorAll('.autocomplete-item');
    if (!items.length) return;

    if (e.key === 'ArrowDown') {
      e.preventDefault();
      selectedAutocompleteIndex = Math.min(selectedAutocompleteIndex + 1, items.length - 1);
      updateAutocompleteSelection(items);
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      selectedAutocompleteIndex = Math.max(selectedAutocompleteIndex - 1, 0);
      updateAutocompleteSelection(items);
    } else if (e.key === 'Enter') {
      e.preventDefault();
      if (selectedAutocompleteIndex >= 0) {
        const list = autocompleteDropdown._matches || [];
        if (list[selectedAutocompleteIndex]) {
          selectUniversity(list[selectedAutocompleteIndex]);
        }
      }
    } else if (e.key === 'Escape') {
      autocompleteDropdown.classList.remove('active');
      selectedAutocompleteIndex = -1;
    }
  });

  function updateAutocompleteSelection(items) {
    items.forEach((item, i) => {
      item.classList.toggle('selected', i === selectedAutocompleteIndex);
    });
  }

  // Close autocomplete on outside click
  document.addEventListener('click', (e) => {
    if (!autocompleteDropdown.contains(e.target) && e.target !== uniInput) {
      autocompleteDropdown.classList.remove('active');
    }
  });

  // --- Search ---
  searchForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    const uniName = uniInput.value.trim();
    if (!uniName) return;

    await performSearch(uniName, majorInput.value.trim());
  });

  async function performSearch(university, major) {
    // Show loading
    hideAll();
    loadingState.classList.add('active');
    resultsSection.classList.add('visible');
    searchBtn.classList.add('loading');
    searchBtn.disabled = true;

    try {
      const resp = await fetch('/api/search', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ university, major })
      });

      const data = await resp.json();

      if (!resp.ok || data.error) {
        throw new Error(data.error || '搜索失败，请稍后重试');
      }

      hideAll();
      resultContent.style.display = '';
      renderResults(data);

    } catch (err) {
      hideAll();
      errorState.classList.add('active');
      errorMessage.textContent = err.message || '搜索服务暂时不可用，请稍后重试';
    } finally {
      searchBtn.classList.remove('loading');
      searchBtn.disabled = false;
    }
  }

  function hideAll() {
    loadingState.classList.remove('active');
    errorState.classList.remove('active');
    emptyState.style.display = 'none';
    resultContent.style.display = 'none';
  }

  // --- Render Results ---
  function renderResults(data) {
    renderUniversityInfo(data);
    renderDormConditions(data);
    renderCollegeInfo(data);
    renderPhotos(data);
    renderMap(data);
    renderDescription(data);
    renderSources(data);
    renderAnalysis(data);
    // Initialize map after container is visible
    setTimeout(() => initMap(data), 100);
  }

  function renderUniversityInfo(data) {
    const uni = data.university || {};
    const info = document.getElementById('uniInfo');

    info.innerHTML = `
      <div class="uni-info">
        <div class="uni-name">${escapeHtml(uni.name || data.query)}</div>
        <div class="uni-location">
          📍 ${escapeHtml(uni.province || '')} ${escapeHtml(uni.city || '')} ${escapeHtml(uni.district || '')}
        </div>
      </div>
    `;
  }

  function renderDormConditions(data) {
    const container = document.getElementById('dormConditions');
    const snippets = (data.search_results || []).map(r => r.snippet || '');
    const conditions = parseDormConditions(snippets);

    container.innerHTML = conditions.map(c => `
      <div class="dorm-field ${c.cls}">
        <span class="dorm-value">${c.value}</span>
        <span class="dorm-label">${c.label}</span>
      </div>
    `).join('');
  }

  function renderCollegeInfo(data) {
    const container = document.getElementById('collegeInfo');
    const major = data.major || '';
    const college = data.college || null;

    if (!major && !college) {
      container.parentElement.style.display = 'none';
      return;
    }
    container.parentElement.style.display = '';

    if (college && college.name) {
      container.innerHTML = `
        <div class="college-mapping">
          <span class="college-tag college-tag-major">${escapeHtml(major || '所选专业')}</span>
          <span class="college-arrow">→</span>
          <span class="college-tag college-tag-college">${escapeHtml(college.name)}</span>
        </div>
        ${college.location ? `<div class="college-loc">📍 学院位置：${escapeHtml(college.location)}</div>` : ''}
        ${college.lat && college.lng ? `<div class="college-loc-toggle">📍 在下方地图中切换查看学院位置</div>` : ''}
      `;
    } else {
      container.innerHTML = `
        <div class="college-mapping">
          <span class="college-tag college-tag-major">${escapeHtml(major || '所选专业')}</span>
          <span class="college-arrow">→</span>
          <span class="college-tag college-tag-college">信息待完善</span>
        </div>
      `;
    }
  }

  function renderPhotos(data) {
    const gallery = document.getElementById('photoGallery');
    const photos = data.photos || [];
    const sources = data.search_results || [];

    // Collect all image URLs with their source links
    let allPhotos = [...photos];

    // If we have very few photos, also extract from search result og:images
    if (allPhotos.length < 4 && sources.length) {
      for (const src of sources) {
        if (src.image && !allPhotos.includes(src.image)) {
          allPhotos.push(src.image);
        }
      }
    }

    if (!allPhotos.length) {
      gallery.innerHTML = `
        <div class="gallery-empty">
          <div class="empty-icon">🖼️</div>
          <p>暂未找到宿舍相关图片</p>
          <p style="font-size:12px;margin-top:4px;">建议点击下方来源链接查看原文中的照片</p>
        </div>
      `;
      return;
    }

    gallery.innerHTML = allPhotos.slice(0, 12).map((url, i) => `
      <div class="gallery-item" data-src="${escapeHtml(url)}" onclick="openLightbox('${escapeHtml(url)}')">
        <img src="${escapeHtml(url)}" alt="宿舍图片 ${i + 1}" loading="lazy" onerror="this.parentElement.style.display='none'">
        <div class="overlay"><span>🔍</span></div>
      </div>
    `).join('');
  }

  function renderMap(data) {
    const mapEl = document.getElementById('mapContainer');
    const uni = data.university || {};
    const college = data.college || null;

    // Store both locations as data attributes
    if (uni.lat && uni.lng) {
      mapEl.setAttribute('data-lat', uni.lat);
      mapEl.setAttribute('data-lng', uni.lng);
      mapEl.setAttribute('data-name', uni.name || data.query);
    }
    if (college && college.lat && college.lng) {
      mapEl.setAttribute('data-clat', college.lat);
      mapEl.setAttribute('data-clng', college.lng);
      mapEl.setAttribute('data-cname', college.name || '');
    }

    // Show/hide location toggle based on whether college data exists
    const toggle = document.getElementById('locToggle');
    if (college && college.lat && college.lng) {
      toggle.style.display = '';
      // Reset toggle to school
      document.getElementById('locSchool').classList.add('active');
      document.getElementById('locCollege').classList.remove('active');
      mapEl.setAttribute('data-loc-mode', 'school');
    } else {
      toggle.style.display = 'none';
    }

    if (uni.lat && uni.lng) {
      mapEl.innerHTML = '';
    } else {
      mapEl.innerHTML = '<div style="display:flex;align-items:center;justify-content:center;height:100%;color:#94a3b8;">📍 暂未获取到精确坐标，请参考地址信息</div>';
    }
  }

  function renderDescription(data) {
    const desc = document.getElementById('descText');
    const info = data.description || data.summary;

    if (info) {
      desc.innerHTML = `<div class="description-text">${escapeHtml(info)}</div>`;
    } else {
      // Collect snippets from search results
      const snippets = (data.search_results || [])
        .filter(r => r.snippet)
        .map(r => r.snippet)
        .slice(0, 3);
      if (snippets.length) {
        desc.innerHTML = `<div class="description-text">${snippets.map(s => `<p style="margin-bottom:12px;">📝 ${escapeHtml(s)}</p>`).join('')}</div>`;
      } else {
        desc.innerHTML = '<div class="analysis-empty">暂无详细描述，请查看下方来源链接获取更多信息</div>';
      }
    }
  }

  function renderSources(data) {
    const sources = document.getElementById('sourcesList');
    const results = data.search_results || [];

    if (!results.length) {
      sources.innerHTML = '<li class="source-item" style="text-align:center;color:#94a3b8;">暂无搜索结果</li>';
      return;
    }

    // Audit banner
    const auditBanner = document.getElementById('sourceAudit');
    if (results.length > 0) {
      auditBanner.style.display = '';
    }

    sources.innerHTML = results.slice(0, 8).map(r => {
      const domain = getDomain(r.url || r.link || '');
      return `
        <li class="source-item">
          <a href="${escapeHtml(r.url || r.link || '#')}" target="_blank" rel="noopener noreferrer">
            ${escapeHtml(r.title || '相关链接')} 🔗
          </a>
          ${r.snippet ? `<div class="source-snippet">${escapeHtml(r.snippet)}</div>` : ''}
          <span class="source-domain">${escapeHtml(domain)}</span>
        </li>
      `;
    }).join('');
  }

  function renderAnalysis(data) {
    const analysis = document.getElementById('analysisContent');
    const aiText = data.ai_analysis;

    if (!aiText) {
      analysis.innerHTML = `
        <span class="ai-badge">🤖 AI 分析</span>
        <div class="analysis-empty">
          钱不够作者没有接入ai模型api<br>
          <span style="font-size:12px;">可自行在之后版本开发的设置中接入</span>
        </div>
      `;
      return;
    }

    // Parse markdown-like sections
    const sections = parseAIAnalysis(aiText);
    analysis.innerHTML = `
      <span class="ai-badge">🤖 AI 智能分析</span>
      ${sections.map(s => `
        <div class="analysis-block">
          <h4>${escapeHtml(s.title)}</h4>
          <p>${escapeHtml(s.content)}</p>
        </div>
      `).join('')}
    `;
  }

  function parseAIAnalysis(text) {
    const sections = [];
    const lines = text.split('\n');
    let currentTitle = '';
    let currentContent = '';

    for (const line of lines) {
      const trimmed = line.trim();
      if (!trimmed) continue;

      // Detect section headers like "1. xxx", "### xxx", "**xxx**"
      const headerMatch = trimmed.match(/^(?:#{1,3}\s*|(?:\d+[.、)])\s*|\*\*(.+?)\*\*\s*)(.+)/);
      if (headerMatch) {
        if (currentTitle || currentContent) {
          sections.push({ title: currentTitle || '分析', content: currentContent.trim() });
        }
        currentTitle = (headerMatch[1] || headerMatch[2] || trimmed).replace(/\*+/g, '');
        currentContent = '';
      } else {
        currentContent += (currentContent ? '\n' : '') + trimmed;
      }
    }

    if (currentTitle || currentContent) {
      sections.push({ title: currentTitle || '综合评价', content: currentContent.trim() });
    }

    if (!sections.length) {
      sections.push({ title: '环境分析', content: text });
    }

    return sections;
  }

  function getDomain(url) {
    try {
      return new URL(url).hostname;
    } catch {
      return url;
    }
  }

  // --- Map ---
  function initMap(data) {
    const mapEl = document.getElementById('mapContainer');
    const mode = mapEl.getAttribute('data-loc-mode') || 'school';
    let lat, lng, name;

    if (mode === 'college') {
      lat = parseFloat(mapEl.getAttribute('data-clat'));
      lng = parseFloat(mapEl.getAttribute('data-clng'));
      name = mapEl.getAttribute('data-cname');
    }
    if (isNaN(lat) || isNaN(lng)) {
      lat = parseFloat(mapEl.getAttribute('data-lat'));
      lng = parseFloat(mapEl.getAttribute('data-lng'));
      name = mapEl.getAttribute('data-name');
    }

    if (isNaN(lat) || isNaN(lng)) return;

    // If Leaflet is not loaded, show a static message
    if (typeof L === 'undefined') {
      mapEl.innerHTML = `
        <div style="display:flex;flex-direction:column;align-items:center;justify-content:center;height:100%;gap:8px;">
          <span style="font-size:32px;">📍</span>
          <span style="font-weight:600;">${escapeHtml(name)}</span>
          <span style="color:#64748b;">坐标: ${lat.toFixed(4)}, ${lng.toFixed(4)}</span>
        </div>
      `;
      return;
    }

    if (mapInstance) {
      mapInstance.remove();
      mapInstance = null;
    }

    mapInstance = L.map(mapEl).setView([lat, lng], 15);

    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
      maxZoom: 19
    }).addTo(mapInstance);

    L.marker([lat, lng])
      .addTo(mapInstance)
      .bindPopup(`<b>${escapeHtml(name)}</b><br>${lat.toFixed(4)}, ${lng.toFixed(4)}`)
      .openPopup();

    // Invalidate size after render
    setTimeout(() => mapInstance.invalidateSize(), 200);
  }

  // --- Lightbox ---
  let lightboxEl = null;

  function getLightbox() {
    if (!lightboxEl) {
      lightboxEl = document.createElement('div');
      lightboxEl.className = 'lightbox';
      lightboxEl.innerHTML = `
        <button class="close-btn" onclick="closeLightbox()">✕</button>
        <img src="" alt="宿舍照片">
      `;
      lightboxEl.addEventListener('click', (e) => {
        if (e.target === lightboxEl || e.target.classList.contains('close-btn')) {
          closeLightbox();
        }
      });
      document.body.appendChild(lightboxEl);
    }
    return lightboxEl;
  }

  window.openLightbox = function (src) {
    const lb = getLightbox();
    lb.querySelector('img').src = src;
    lb.classList.add('active');
    document.body.style.overflow = 'hidden';
  };

  window.closeLightbox = function () {
    const lb = getLightbox();
    lb.classList.remove('active');
    document.body.style.overflow = '';
  };

  // ESC to close lightbox
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && lightboxEl && lightboxEl.classList.contains('active')) {
      closeLightbox();
    }
  });

  // --- Retry ---
  document.getElementById('retryBtn').addEventListener('click', () => {
    const uniName = uniInput.value.trim();
    if (uniName) performSearch(uniName, majorInput.value.trim());
  });

  // --- Location toggle ---
  document.getElementById('locSchool').addEventListener('click', function() {
    this.classList.add('active');
    document.getElementById('locCollege').classList.remove('active');
    const mapEl = document.getElementById('mapContainer');
    mapEl.setAttribute('data-loc-mode', 'school');
    if (mapInstance) { mapInstance.remove(); mapInstance = null; }
    initMap({});
  });
  document.getElementById('locCollege').addEventListener('click', function() {
    this.classList.add('active');
    document.getElementById('locSchool').classList.remove('active');
    const mapEl = document.getElementById('mapContainer');
    mapEl.setAttribute('data-loc-mode', 'college');
    if (mapInstance) { mapInstance.remove(); mapInstance = null; }
    initMap({});
  });

  // --- Escape HTML ---
  function escapeHtml(str) {
    if (!str) return '';
    const div = document.createElement('div');
    div.textContent = str;
    return div.innerHTML;
  }

  // --- Init ---
  loadUniversityDB();

})();
