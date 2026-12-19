(() => {
  'use strict';

  const IMAGE_EXT_RE = /\.(jpe?g|jfif|png|apng|webp|gif|bmp|svgz?|avif|ico|cur|tiff?|heic|heif|jxl)$/i;
  const PREFS_KEY = 'prismview-web-prefs-v1';
  const SLIDESHOW_MS = 3000;
  const DEMO_FILES = [
    { name: 'Alpine Lake.png', type: 'image/png' },
    { name: 'Desert Dunes.jpg', type: 'image/jpeg' },
    { name: 'Forest Mist.jpg', type: 'image/jpeg' },
    { name: 'Midnight Ridge.png', type: 'image/png' },
    { name: 'Prism Bubbles.webp', type: 'image/webp' },
    { name: 'Sakura Dusk.png', type: 'image/png' }
  ];

  const $ = (id) => document.getElementById(id);

  const app = $('app');
  const workspace = $('workspace');
  const stage = $('stage');
  const imageHolder = $('imageHolder');
  const image = $('image');
  const emptyState = $('emptyState');
  const errorPanel = $('errorPanel');
  const errorText = $('errorText');
  const dropOverlay = $('dropOverlay');
  const stageHint = $('stageHint');
  const infoPanel = $('infoPanel');
  const infoContent = $('infoContent');
  const filmstripPanel = $('filmstripPanel');
  const filmstrip = $('filmstrip');
  const searchInput = $('searchInput');
  const sortSelect = $('sortSelect');
  const countLabel = $('countLabel');
  const statusFile = $('statusFile');
  const statusDims = $('statusDims');
  const statusZoom = $('statusZoom');
  const btnPrev = $('btnPrev');
  const btnNext = $('btnNext');
  const btnFlipH = $('btnFlipH');
  const btnFlipV = $('btnFlipV');
  const btnInfo = $('btnInfo');
  const btnFilmstrip = $('btnFilmstrip');
  const btnSlideshow = $('btnSlideshow');
  const slideshowIcon = $('slideshowIcon');
  const btnFullscreen = $('btnFullscreen');
  const btnInstall = $('btnInstall');
  const btnSortDir = $('btnSortDir');
  const btnDemo = $('btnDemo');
  const zoomReadout = $('btnZoomReset');
  const fileInput = $('fileInput');
  const folderInput = $('folderInput');
  const toast = $('toast');

  const state = {
    entries: [],
    view: [],
    currentId: null,
    current: null,
    imgW: 0,
    imgH: 0,
    scale: 1,
    fitScale: 1,
    zoomFit: true,
    panX: 0,
    panY: 0,
    rotation: 0,
    flipH: false,
    flipV: false,
    sortBy: 'name',
    sortDesc: false,
    search: '',
    infoOpen: false,
    filmstripOpen: true,
    slideshowTimer: null,
    token: 0,
    nextId: 1,
    drag: null,
    demoLoading: false
  };

  let toastTimer = 0;
  let infoFrame = 0;
  let deferredInstallPrompt = null;

  function extOf(name) {
    const idx = name.lastIndexOf('.');
    return idx > 0 ? name.slice(idx + 1).toLowerCase() : '';
  }

  function formatBytes(bytes) {
    if (!Number.isFinite(bytes) || bytes < 0) return 'Not available';
    if (bytes < 1024) return `${bytes} B`;
    const units = ['KB', 'MB', 'GB'];
    let value = bytes;
    let unit = -1;
    do {
      value /= 1024;
      unit += 1;
    } while (value >= 1024 && unit < units.length - 1);
    return `${value.toFixed(value >= 100 ? 0 : value >= 10 ? 1 : 2)} ${units[unit]}`;
  }

  function formatDate(ms) {
    if (!ms) return 'Not available';
    try {
      return new Date(ms).toLocaleString(undefined, {
        year: 'numeric', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit'
      });
    } catch (_err) {
      return new Date(ms).toString();
    }
  }

  function gcd(a, b) {
    let x = Math.abs(a);
    let y = Math.abs(b);
    while (y) {
      const t = y;
      y = x % y;
      x = t;
    }
    return x || 1;
  }

  function showToast(message, duration = 2300) {
    window.clearTimeout(toastTimer);
    toast.textContent = message;
    toast.classList.add('show');
    toastTimer = window.setTimeout(() => toast.classList.remove('show'), duration);
  }

  function loadPrefs() {
    try {
      const raw = JSON.parse(localStorage.getItem(PREFS_KEY) || '{}');
      if (['name', 'size', 'date', 'type'].includes(raw.sortBy)) state.sortBy = raw.sortBy;
      state.sortDesc = Boolean(raw.sortDesc);
      state.infoOpen = Boolean(raw.infoOpen);
      state.filmstripOpen = raw.filmstripOpen !== false;
    } catch (_err) {
      // localStorage may be unavailable in private contexts
    }
  }

  function savePrefs() {
    try {
      localStorage.setItem(PREFS_KEY, JSON.stringify({
        sortBy: state.sortBy,
        sortDesc: state.sortDesc,
        infoOpen: state.infoOpen,
        filmstripOpen: state.filmstripOpen
      }));
    } catch (_err) {
      // ignore storage errors
    }
  }

  function isImageFile(file) {
    if (!file || !file.name) return false;
    if (file.type && file.type.startsWith('image/')) return true;
    return IMAGE_EXT_RE.test(file.name);
  }

  function sortEntries(entries) {
    const dir = state.sortDesc ? -1 : 1;
    const byName = (a, b) => a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: 'base' });
    return entries.slice().sort((a, b) => {
      let result = 0;
      if (state.sortBy === 'name') result = byName(a, b);
      else if (state.sortBy === 'size') result = a.size - b.size;
      else if (state.sortBy === 'date') result = a.mtime - b.mtime;
      else if (state.sortBy === 'type') result = a.ext.localeCompare(b.ext) || byName(a, b);
      if (result === 0) result = byName(a, b);
      return result * dir;
    });
  }

  function clearEntries() {
    state.token += 1;
    for (const entry of state.entries) {
      if (entry.url) URL.revokeObjectURL(entry.url);
    }
    state.entries = [];
    state.view = [];
    state.currentId = null;
    state.current = null;
    state.imgW = 0;
    state.imgH = 0;
    state.scale = 1;
    state.fitScale = 1;
    state.panX = 0;
    state.panY = 0;
    state.rotation = 0;
    state.flipH = false;
    state.flipV = false;
    state.zoomFit = true;
    image.onload = null;
    image.onerror = null;
    image.hidden = true;
    image.removeAttribute('src');
    image.style.width = '';
    image.style.height = '';
    imageHolder.style.transform = '';
    errorPanel.hidden = true;
    stageHint.hidden = true;
    stage.classList.remove('has-image');
    updateFlipUI();
  }

  function applyView({ selectFirst = false } = {}) {
    const query = state.search.trim().toLowerCase();
    let filtered = state.entries.filter((entry) => {
      if (!query) return true;
      return entry.name.toLowerCase().includes(query) ||
        entry.ext.includes(query) ||
        entry.relPath.toLowerCase().includes(query);
    });
    filtered = sortEntries(filtered);
    state.view = filtered;

    if (state.slideshowTimer && state.view.length < 2) setSlideshow(false);
    renderFilmstrip();
    updateCount();
    updateNavButtons();
    if (selectFirst && state.view.length) {
      selectEntry(state.view[0].id);
    } else {
      updateStatus();
      updateInfo();
    }
  }

  function updateCount() {
    if (!state.entries.length) {
      countLabel.textContent = '0 images';
    } else if (state.view.length === state.entries.length) {
      countLabel.textContent = `${state.entries.length} image${state.entries.length === 1 ? '' : 's'}`;
    } else {
      countLabel.textContent = `${state.view.length} of ${state.entries.length} images`;
    }
  }

  function updateNavButtons() {
    const disabled = state.view.length <= 1;
    btnPrev.disabled = disabled;
    btnNext.disabled = disabled;
  }

  function renderFilmstrip() {
    filmstrip.replaceChildren();
    if (!state.view.length) {
      const empty = document.createElement('div');
      empty.className = 'filmstrip-empty';
      empty.textContent = state.entries.length
        ? 'No images match your search.'
        : 'No images loaded yet. Open files, open a folder, or try the demo images.';
      filmstrip.append(empty);
      return;
    }

    const frag = document.createDocumentFragment();
    for (const entry of state.view) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'thumb';
      btn.dataset.id = String(entry.id);
      btn.title = entry.relPath && entry.relPath !== entry.name ? `${entry.name} — ${entry.relPath}` : entry.name;
      btn.setAttribute('aria-label', `Open ${entry.name}`);
      if (entry.id === state.currentId) {
        btn.classList.add('active');
        btn.setAttribute('aria-current', 'true');
      }

      const box = document.createElement('span');
      box.className = 'thumb-img';
      const thumb = document.createElement('img');
      thumb.src = entry.url;
      thumb.alt = '';
      thumb.loading = 'lazy';
      thumb.draggable = false;
      box.append(thumb);

      const label = document.createElement('span');
      label.className = 'thumb-name';
      label.textContent = entry.name;

      btn.append(box, label);
      frag.append(btn);
    }
    filmstrip.append(frag);
  }

  function updateSelectionUI() {
    for (const thumb of filmstrip.querySelectorAll('.thumb')) {
      const active = Number(thumb.dataset.id) === state.currentId;
      thumb.classList.toggle('active', active);
      if (active) thumb.setAttribute('aria-current', 'true');
      else thumb.removeAttribute('aria-current');
    }
  }

  function scrollActiveThumbIntoView() {
    const active = filmstrip.querySelector('.thumb.active');
    if (active) active.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  }

  function loadFileObjects(files, { quiet = false } = {}) {
    const list = Array.from(files || []).filter(isImageFile);
    if (!list.length) {
      showToast('No image files found');
      return;
    }
    setSlideshow(false);
    clearEntries();

    state.entries = list.map((file, index) => {
      const name = file.name || `image-${index + 1}`;
      return {
        id: state.nextId++,
        file,
        name,
        relPath: file.webkitRelativePath || '',
        size: Number.isFinite(file.size) ? file.size : 0,
        mtime: Number.isFinite(file.lastModified) ? file.lastModified : 0,
        type: file.type || '',
        ext: extOf(name),
        url: URL.createObjectURL(file),
        failed: false
      };
    });

    applyView({ selectFirst: true });
    if (!quiet) {
      showToast(`Opened ${state.entries.length} image${state.entries.length === 1 ? '' : 's'}`);
    }
  }

  function computeFitScale() {
    if (!state.imgW || !state.imgH) return 1;
    const stageW = Math.max(1, stage.clientWidth - 72);
    const stageH = Math.max(1, stage.clientHeight - 72);
    const swapped = Math.abs(state.rotation % 180) === 90;
    const w = swapped ? state.imgH : state.imgW;
    const h = swapped ? state.imgW : state.imgH;
    return Math.max(0.01, Math.min(stageW / w, stageH / h));
  }

  function applyTransform() {
    if (!state.current || state.current.failed || !state.imgW || !state.imgH) return;
    const w = Math.max(1, state.imgW * state.scale);
    const h = Math.max(1, state.imgH * state.scale);
    image.style.width = `${w}px`;
    image.style.height = `${h}px`;
    const sx = state.flipH ? -1 : 1;
    const sy = state.flipV ? -1 : 1;
    imageHolder.style.transform =
      `translate(${state.panX}px, ${state.panY}px) scale(${sx}, ${sy}) rotate(${state.rotation}deg)`;
  }

  function updateZoomUI() {
    const text = `${Math.round(state.scale * 100)}%`;
    zoomReadout.textContent = text;
    zoomReadout.title = `Current zoom ${text} — click for 100%`;
    statusZoom.textContent = state.current && state.current.failed ? '--' : text;
    scheduleInfoUpdate();
  }

  function fitView() {
    if (!state.current || state.current.failed || !state.imgW || !state.imgH) return;
    state.fitScale = computeFitScale();
    state.scale = state.fitScale;
    state.panX = 0;
    state.panY = 0;
    state.zoomFit = true;
    applyTransform();
    updateZoomUI();
    updateStatus();
  }

  function resetToActual() {
    if (!state.current || state.current.failed || !state.imgW || !state.imgH) return;
    state.fitScale = computeFitScale();
    state.scale = 1;
    state.panX = 0;
    state.panY = 0;
    state.zoomFit = Math.abs(1 - state.fitScale) < 0.001;
    applyTransform();
    updateZoomUI();
    updateStatus();
  }

  function zoomAt(clientX, clientY, factor) {
    if (!state.current || state.current.failed || !state.imgW || !state.imgH) return;
    if (!Number.isFinite(factor) || factor <= 0) return;
    const minScale = Math.max(0.005, state.fitScale * 0.1);
    const maxScale = 40;
    const oldScale = state.scale;
    const nextScale = Math.min(maxScale, Math.max(minScale, oldScale * factor));
    if (Math.abs(nextScale - oldScale) < 1e-6) return;

    const rect = stage.getBoundingClientRect();
    const px = clientX - (rect.left + rect.width / 2);
    const py = clientY - (rect.top + rect.height / 2);
    const ratio = nextScale / oldScale;
    state.panX = px - (px - state.panX) * ratio;
    state.panY = py - (py - state.panY) * ratio;
    state.scale = nextScale;
    state.zoomFit = Math.abs(nextScale - state.fitScale) < Math.max(0.0001, state.fitScale * 0.002);
    applyTransform();
    updateZoomUI();
    updateStatus();
  }

  function stepZoom(factor) {
    const rect = stage.getBoundingClientRect();
    zoomAt(rect.left + rect.width / 2, rect.top + rect.height / 2, factor);
  }

  function rotate(delta) {
    if (!state.current || state.current.failed || !state.imgW) return;
    state.rotation = ((state.rotation + delta) % 360 + 360) % 360;
    state.panX = 0;
    state.panY = 0;
    if (state.zoomFit) {
      fitView();
    } else {
      state.fitScale = computeFitScale();
      applyTransform();
      updateZoomUI();
      updateStatus();
    }
    updateInfo();
  }

  function updateFlipUI() {
    btnFlipH.setAttribute('aria-pressed', String(state.flipH));
    btnFlipV.setAttribute('aria-pressed', String(state.flipV));
  }

  function toggleFlip(axis) {
    if (!state.current || state.current.failed || !state.imgW) return;
    if (axis === 'h') state.flipH = !state.flipH;
    else state.flipV = !state.flipV;
    updateFlipUI();
    applyTransform();
    updateInfo();
  }

  function selectEntry(id) {
    const entry = state.entries.find((item) => item.id === id);
    if (!entry) return;

    state.currentId = id;
    state.current = entry;
    state.token += 1;
    const token = state.token;
    state.imgW = 0;
    state.imgH = 0;
    state.scale = 1;
    state.fitScale = 1;
    state.zoomFit = true;
    state.panX = 0;
    state.panY = 0;
    state.rotation = 0;
    state.flipH = false;
    state.flipV = false;
    updateFlipUI();

    image.onload = null;
    image.onerror = null;
    image.hidden = true;
    image.removeAttribute('src');
    image.style.width = '';
    image.style.height = '';
    imageHolder.style.transform = '';

    emptyState.hidden = true;
    errorPanel.hidden = true;
    stageHint.hidden = true;
    stage.classList.remove('has-image', 'panning');
    state.drag = null;

    updateSelectionUI();
    scrollActiveThumbIntoView();
    updateStatus();
    updateInfo();

    image.onload = () => {
      if (token !== state.token) return;
      image.onload = null;
      image.onerror = null;
      state.imgW = Math.max(1, image.naturalWidth || 1);
      state.imgH = Math.max(1, image.naturalHeight || 1);
      entry.failed = false;
      image.hidden = false;
      errorPanel.hidden = true;
      emptyState.hidden = true;
      stage.classList.add('has-image');
      stageHint.hidden = false;
      updateFlipUI();
      fitView();
      updateStatus();
      updateInfo();
    };

    image.onerror = () => {
      if (token !== state.token) return;
      image.onload = null;
      image.onerror = null;
      entry.failed = true;
      image.hidden = true;
      image.removeAttribute('src');
      image.style.width = '';
      image.style.height = '';
      imageHolder.style.transform = '';
      stage.classList.remove('has-image', 'panning');
      state.drag = null;
      errorText.textContent = `"${entry.name}" could not be decoded by this browser.`;
      errorPanel.hidden = false;
      emptyState.hidden = true;
      stageHint.hidden = true;
      updateStatus();
      updateInfo();
    };

    image.alt = entry.name;
    image.src = entry.url;
  }

  function nextImage(delta = 1) {
    if (!state.view.length) return;
    let idx = state.view.findIndex((entry) => entry.id === state.currentId);
    if (idx < 0) idx = delta > 0 ? -1 : 0;
    const nextIdx = (idx + delta + state.view.length) % state.view.length;
    const target = state.view[nextIdx];
    if (target && target.id !== state.currentId) selectEntry(target.id);
  }

  function prevImage() {
    nextImage(-1);
  }

  function setInfoOpen(open, { persist = true, refit = true } = {}) {
    state.infoOpen = Boolean(open);
    infoPanel.hidden = !state.infoOpen;
    workspace.classList.toggle('info-open', state.infoOpen);
    btnInfo.setAttribute('aria-pressed', String(state.infoOpen));
    if (state.infoOpen) updateInfo();
    if (persist) savePrefs();
    if (refit) window.requestAnimationFrame(handleResize);
  }

  function setFilmstripOpen(open, { persist = true, refit = true } = {}) {
    state.filmstripOpen = Boolean(open);
    filmstripPanel.hidden = !state.filmstripOpen;
    btnFilmstrip.setAttribute('aria-pressed', String(state.filmstripOpen));
    if (state.filmstripOpen) scrollActiveThumbIntoView();
    if (persist) savePrefs();
    if (refit) window.requestAnimationFrame(handleResize);
  }

  function updateSlideshowUI() {
    const active = Boolean(state.slideshowTimer);
    btnSlideshow.setAttribute('aria-pressed', String(active));
    btnSlideshow.classList.toggle('is-active', active);
    slideshowIcon.setAttribute('href', active ? '#i-pause' : '#i-play');
  }

  function setSlideshow(active) {
    if (active && state.view.length < 2) {
      if (state.entries.length) showToast('Open at least two images for a slideshow');
      return;
    }
    if (state.slideshowTimer) {
      window.clearInterval(state.slideshowTimer);
      state.slideshowTimer = null;
    }
    if (active) {
      state.slideshowTimer = window.setInterval(() => nextImage(1), SLIDESHOW_MS);
    }
    updateSlideshowUI();
  }

  async function toggleFullscreen() {
    try {
      if (!document.fullscreenElement) {
        if (app.requestFullscreen) await app.requestFullscreen();
        else showToast('Fullscreen is not available in this browser');
      } else if (document.exitFullscreen) {
        await document.exitFullscreen();
      }
    } catch (_err) {
      showToast('Fullscreen was blocked by the browser');
    }
  }

  function updateStatus() {
    if (!state.current) {
      statusFile.textContent = 'No image loaded';
      statusDims.textContent = '';
      statusZoom.textContent = '100%';
      return;
    }
    const idx = state.view.findIndex((entry) => entry.id === state.currentId);
    const pos = idx >= 0 ? `${idx + 1}/${state.view.length}  ` : '';
    const ext = (state.current.ext || 'image').toUpperCase();
    statusFile.textContent = `${pos}${state.current.name}  |  ${ext}`;
    if (state.current.failed) {
      statusDims.textContent = 'Decode error';
      statusZoom.textContent = '--';
    } else if (!state.imgW || !state.imgH) {
      statusDims.textContent = 'Loading...';
      statusZoom.textContent = '--';
    } else {
      statusDims.textContent = `${state.imgW} x ${state.imgH}`;
      statusZoom.textContent = `${Math.round(state.scale * 100)}%`;
    }
  }

  function scheduleInfoUpdate() {
    if (!state.infoOpen || infoFrame) return;
    infoFrame = window.requestAnimationFrame(() => {
      infoFrame = 0;
      updateInfo();
    });
  }

  function updateInfo() {
    infoContent.replaceChildren();
    if (!state.current) {
      const p = document.createElement('p');
      p.className = 'info-placeholder';
      p.textContent = 'No image selected. Open a file, open a folder, or try the demo images.';
      infoContent.append(p);
      return;
    }

    const entry = state.current;
    const rows = [];
    rows.push(['File name', entry.name]);
    if (entry.relPath && entry.relPath !== entry.name) rows.push(['Folder path', entry.relPath]);

    if (!entry.failed && state.imgW && state.imgH) {
      rows.push(['Dimensions', `${state.imgW} x ${state.imgH} px`]);
      rows.push(['Megapixels', `${((state.imgW * state.imgH) / 1e6).toFixed(2)} MP`]);
      const divisor = gcd(state.imgW, state.imgH);
      rows.push(['Aspect ratio', `${state.imgW / divisor}:${state.imgH / divisor}`]);
    }
    rows.push(['File size', formatBytes(entry.size)]);
    rows.push(['Format', (entry.ext || 'unknown').toUpperCase()]);
    rows.push(['MIME type', entry.type || 'Unknown']);
    rows.push(['Modified', formatDate(entry.mtime)]);

    if (entry.failed) {
      rows.push(['Status', 'Could not decode in this browser', true]);
    } else if (state.imgW && state.imgH) {
      rows.push(['View zoom', `${Math.round(state.scale * 100)}%${state.zoomFit ? ' (fit)' : ''}`]);
      rows.push(['Rotation', `${state.rotation} deg`]);
      const flips = [];
      if (state.flipH) flips.push('horizontal');
      if (state.flipV) flips.push('vertical');
      rows.push(['Flip', flips.length ? flips.join(' + ') : 'None']);
    }

    const frag = document.createDocumentFragment();
    for (const [label, value, isError] of rows) {
      const row = document.createElement('div');
      row.className = 'info-row';
      const l = document.createElement('span');
      l.className = 'info-label';
      l.textContent = label;
      const v = document.createElement('span');
      v.className = isError ? 'info-value error' : 'info-value';
      v.textContent = String(value);
      row.append(l, v);
      frag.append(row);
    }
    infoContent.append(frag);
  }

  function exportPng() {
    if (!state.current || state.current.failed || !state.imgW || !state.imgH) {
      showToast('Open an image before exporting');
      return;
    }
    try {
      const swapped = Math.abs(state.rotation % 180) === 90;
      const outW = swapped ? state.imgH : state.imgW;
      const outH = swapped ? state.imgW : state.imgH;
      const canvas = document.createElement('canvas');
      canvas.width = outW;
      canvas.height = outH;
      const ctx = canvas.getContext('2d');
      if (!ctx) throw new Error('Canvas unavailable');
      ctx.imageSmoothingEnabled = true;
      ctx.imageSmoothingQuality = 'high';
      ctx.translate(outW / 2, outH / 2);
      ctx.scale(state.flipH ? -1 : 1, state.flipV ? -1 : 1);
      ctx.rotate((state.rotation * Math.PI) / 180);
      ctx.drawImage(image, -state.imgW / 2, -state.imgH / 2, state.imgW, state.imgH);
      canvas.toBlob((blob) => {
        if (!blob) {
          showToast('Could not export this image');
          return;
        }
        const base = state.current.name.replace(/\.[^.]+$/, '') || 'image';
        const url = URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = url;
        link.download = `${base}-prismview.png`;
        document.body.append(link);
        link.click();
        link.remove();
        window.setTimeout(() => URL.revokeObjectURL(url), 5000);
        showToast('Exported PNG at full resolution');
      }, 'image/png');
    } catch (_err) {
      showToast('This image cannot be exported from the browser');
    }
  }

  async function readAllDirectoryEntries(reader) {
    const all = [];
    while (true) {
      const batch = await new Promise((resolve, reject) => reader.readEntries(resolve, reject));
      if (!batch.length) break;
      all.push(...batch);
    }
    return all;
  }

  async function walkEntry(entry, out) {
    if (!entry) return;
    if (entry.isFile) {
      try {
        const file = await new Promise((resolve, reject) => entry.file(resolve, reject));
        out.push(file);
      } catch (_err) {
        // skip unreadable entries
      }
    } else if (entry.isDirectory) {
      try {
        const reader = entry.createReader();
        const children = await readAllDirectoryEntries(reader);
        for (const child of children) await walkEntry(child, out);
      } catch (_err) {
        // skip unreadable directories
      }
    }
  }

  async function filesFromDataTransfer(dt) {
    const items = dt.items ? Array.from(dt.items) : [];
    const roots = items
      .map((item) => (typeof item.webkitGetAsEntry === 'function' ? item.webkitGetAsEntry() : null))
      .filter(Boolean);
    if (!roots.length) return Array.from(dt.files || []);
    const out = [];
    for (const root of roots) await walkEntry(root, out);
    return out;
  }

  async function loadDemoSet() {
    if (state.demoLoading) return;
    state.demoLoading = true;
    btnDemo.disabled = true;
    try {
      const files = await Promise.all(DEMO_FILES.map(async ({ name, type }) => {
        const response = await fetch(`../samples/${encodeURIComponent(name)}`);
        if (!response.ok) throw new Error(`Missing demo image: ${name}`);
        const blob = await response.blob();
        return new File([blob], name, { type });
      }));
      loadFileObjects(files, { quiet: true });
      showToast('Loaded the demo image set');
    } catch (_err) {
      showToast('Could not load demo images. Open images from your device instead.');
    } finally {
      state.demoLoading = false;
      btnDemo.disabled = false;
    }
  }

  function handleResize() {
    if (!state.current || state.current.failed || !state.imgW || !state.imgH) return;
    state.fitScale = computeFitScale();
    if (state.zoomFit) {
      state.scale = state.fitScale;
      state.panX = 0;
      state.panY = 0;
    }
    applyTransform();
    updateZoomUI();
    updateStatus();
  }

  function handleWheel(event) {
    if (!state.current || state.current.failed || !state.imgW) return;
    event.preventDefault();
    let delta = event.deltaY;
    if (event.deltaMode === 1) delta *= 24;
    else if (event.deltaMode === 2) delta *= 300;
    delta = Math.max(-240, Math.min(240, delta));
    if (!delta) return;
    const factor = Math.exp(-delta * 0.0018);
    zoomAt(event.clientX, event.clientY, factor);
  }

  function bindEvents() {
    $('btnOpenFiles').addEventListener('click', () => fileInput.click());
    $('btnEmptyOpen').addEventListener('click', () => fileInput.click());
    $('btnErrorOpen').addEventListener('click', () => fileInput.click());
    $('btnOpenFolder').addEventListener('click', () => folderInput.click());
    $('btnEmptyFolder').addEventListener('click', () => folderInput.click());
    btnDemo.addEventListener('click', loadDemoSet);

    fileInput.addEventListener('change', () => {
      const files = Array.from(fileInput.files || []);
      fileInput.value = '';
      if (files.length) loadFileObjects(files);
    });
    folderInput.addEventListener('change', () => {
      const files = Array.from(folderInput.files || []);
      folderInput.value = '';
      if (files.length) loadFileObjects(files);
    });

    btnPrev.addEventListener('click', prevImage);
    btnNext.addEventListener('click', () => nextImage(1));
    $('btnZoomOut').addEventListener('click', () => stepZoom(1 / 1.15));
    $('btnZoomIn').addEventListener('click', () => stepZoom(1.15));
    zoomReadout.addEventListener('click', resetToActual);
    $('btnFit').addEventListener('click', fitView);
    $('btnRotateL').addEventListener('click', () => rotate(-90));
    $('btnRotateR').addEventListener('click', () => rotate(90));
    btnFlipH.addEventListener('click', () => toggleFlip('h'));
    btnFlipV.addEventListener('click', () => toggleFlip('v'));
    $('btnExport').addEventListener('click', exportPng);

    btnFilmstrip.addEventListener('click', () => setFilmstripOpen(!state.filmstripOpen));
    btnInfo.addEventListener('click', () => setInfoOpen(!state.infoOpen));
    $('btnCloseInfo').addEventListener('click', () => setInfoOpen(false));
    btnSlideshow.addEventListener('click', () => setSlideshow(!state.slideshowTimer));
    btnFullscreen.addEventListener('click', toggleFullscreen);

    document.addEventListener('fullscreenchange', () => {
      const active = Boolean(document.fullscreenElement);
      btnFullscreen.setAttribute('aria-pressed', String(active));
      btnFullscreen.classList.toggle('is-active', active);
      window.requestAnimationFrame(handleResize);
    });

    searchInput.addEventListener('input', () => {
      state.search = searchInput.value;
      applyView();
    });
    sortSelect.addEventListener('change', () => {
      state.sortBy = sortSelect.value;
      applyView();
      savePrefs();
    });
    btnSortDir.addEventListener('click', () => {
      state.sortDesc = !state.sortDesc;
      btnSortDir.classList.toggle('desc', state.sortDesc);
      btnSortDir.title = `Sort ${state.sortDesc ? 'descending' : 'ascending'}`;
      applyView();
      savePrefs();
    });

    filmstrip.addEventListener('click', (event) => {
      const thumb = event.target.closest('.thumb');
      if (!thumb) return;
      selectEntry(Number(thumb.dataset.id));
    });
    filmstrip.addEventListener('error', (event) => {
      if (event.target && event.target.tagName === 'IMG') {
        const thumb = event.target.closest('.thumb');
        if (thumb) thumb.classList.add('broken');
      }
    }, true);

    stage.addEventListener('wheel', handleWheel, { passive: false });
    stage.addEventListener('dblclick', (event) => {
      if (!state.current || state.current.failed || !state.imgW) return;
      if (event.target.closest('button, a, input')) return;
      if (Math.abs(state.scale - state.fitScale) < 0.001) resetToActual();
      else fitView();
    });

    stage.addEventListener('pointerdown', (event) => {
      if (event.button !== 0) return;
      if (!state.current || state.current.failed || !state.imgW) return;
      if (event.target.closest('button, a, input, .error-card, .empty-card')) return;
      state.drag = {
        pointerId: event.pointerId,
        startX: event.clientX,
        startY: event.clientY,
        panX: state.panX,
        panY: state.panY
      };
      stage.classList.add('panning');
      try {
        stage.setPointerCapture(event.pointerId);
      } catch (_err) {
        // pointer capture can fail for synthetic events
      }
    });
    stage.addEventListener('pointermove', (event) => {
      const drag = state.drag;
      if (!drag || drag.pointerId !== event.pointerId) return;
      state.panX = drag.panX + (event.clientX - drag.startX);
      state.panY = drag.panY + (event.clientY - drag.startY);
      applyTransform();
    });
    const endDrag = (event) => {
      const drag = state.drag;
      if (!drag || (event && drag.pointerId !== event.pointerId)) return;
      state.drag = null;
      stage.classList.remove('panning');
      if (event) {
        try {
          stage.releasePointerCapture(event.pointerId);
        } catch (_err) {
          // already released
        }
      }
    };
    stage.addEventListener('pointerup', endDrag);
    stage.addEventListener('pointercancel', endDrag);
    stage.addEventListener('lostpointercapture', () => {
      state.drag = null;
      stage.classList.remove('panning');
    });

    window.addEventListener('resize', handleResize);

    let dragCounter = 0;
    const hasFiles = (event) => Boolean(event.dataTransfer) &&
      Array.from(event.dataTransfer.types || []).includes('Files');
    window.addEventListener('dragenter', (event) => {
      if (!hasFiles(event)) return;
      event.preventDefault();
      dragCounter += 1;
      dropOverlay.hidden = false;
    });
    window.addEventListener('dragover', (event) => {
      if (!hasFiles(event)) return;
      event.preventDefault();
      event.dataTransfer.dropEffect = 'copy';
    });
    window.addEventListener('dragleave', (event) => {
      if (!hasFiles(event)) return;
      dragCounter = Math.max(0, dragCounter - 1);
      if (dragCounter === 0) dropOverlay.hidden = true;
    });
    window.addEventListener('drop', async (event) => {
      if (!hasFiles(event)) return;
      event.preventDefault();
      dragCounter = 0;
      dropOverlay.hidden = true;
      const files = await filesFromDataTransfer(event.dataTransfer);
      if (files.length) loadFileObjects(files);
      else showToast('No image files found in that drop');
    });

    window.addEventListener('keydown', (event) => {
      const target = event.target;
      if (target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' ||
          target.tagName === 'SELECT' || target.isContentEditable)) {
        return;
      }
      if (event.ctrlKey || event.metaKey || event.altKey) return;

      let handled = true;
      switch (event.key) {
        case 'ArrowRight':
        case 'PageDown':
        case ' ':
          nextImage(1);
          break;
        case 'ArrowLeft':
        case 'PageUp':
          prevImage();
          break;
        case '+':
        case '=':
          stepZoom(1.15);
          break;
        case '-':
        case '_':
          stepZoom(1 / 1.15);
          break;
        case '0':
          fitView();
          break;
        case '1':
          resetToActual();
          break;
        case '[':
          rotate(-90);
          break;
        case ']':
          rotate(90);
          break;
        case 'h':
        case 'H':
          toggleFlip('h');
          break;
        case 'v':
        case 'V':
          toggleFlip('v');
          break;
        case 'i':
        case 'I':
          setInfoOpen(!state.infoOpen);
          break;
        case 't':
        case 'T':
          setFilmstripOpen(!state.filmstripOpen);
          break;
        case 's':
        case 'S':
          setSlideshow(!state.slideshowTimer);
          break;
        case 'f':
        case 'F':
          toggleFullscreen();
          break;
        case 'Escape':
          if (state.slideshowTimer) setSlideshow(false);
          else if (document.fullscreenElement && document.exitFullscreen) {
            document.exitFullscreen().catch(() => {});
          } else if (state.infoOpen) setInfoOpen(false);
          else handled = false;
          break;
        default:
          handled = false;
      }
      if (handled) event.preventDefault();
    });

    window.addEventListener('beforeinstallprompt', (event) => {
      event.preventDefault();
      deferredInstallPrompt = event;
      btnInstall.hidden = false;
    });
    btnInstall.addEventListener('click', async () => {
      if (!deferredInstallPrompt) return;
      deferredInstallPrompt.prompt();
      try {
        await deferredInstallPrompt.userChoice;
      } catch (_err) {
        // prompt was dismissed
      }
      deferredInstallPrompt = null;
      btnInstall.hidden = true;
    });
    window.addEventListener('appinstalled', () => {
      deferredInstallPrompt = null;
      btnInstall.hidden = true;
      showToast('PrismView Web installed as an app');
    });
  }

  function init() {
    loadPrefs();
    sortSelect.value = state.sortBy;
    btnSortDir.classList.toggle('desc', state.sortDesc);
    btnSortDir.title = `Sort ${state.sortDesc ? 'descending' : 'ascending'}`;
    bindEvents();
    setInfoOpen(state.infoOpen, { persist: false, refit: false });
    setFilmstripOpen(state.filmstripOpen, { persist: false, refit: false });
    renderFilmstrip();
    updateCount();
    updateNavButtons();
    updateZoomUI();
    updateStatus();
    updateInfo();
    updateSlideshowUI();

    if ('serviceWorker' in navigator && /^https?:$/.test(window.location.protocol)) {
      window.addEventListener('load', () => {
        navigator.serviceWorker.register('../sw.js', { scope: '../' }).catch(() => {
          // The app remains fully functional without service worker support.
        });
      });
    }
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
