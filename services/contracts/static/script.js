function showTab(tab) {
  var tabs = document.querySelectorAll('.tab');
  var contents = document.querySelectorAll('.tab-content');
  for (var i = 0; i < tabs.length; i++) tabs[i].classList.remove('active');
  for (var i = 0; i < contents.length; i++) contents[i].classList.remove('active');
  var tabMap = {contracts: 0, iceberg: 1, schema: 2, docs: 3, dq: 4};
  var idx = tabMap[tab] !== undefined ? tabMap[tab] : 0;
  tabs[idx].classList.add('active');
  document.getElementById('tab-' + tab).classList.add('active');
}

function filter() {
  var s = document.getElementById('search-input').value.toLowerCase();
  var rows = document.querySelectorAll('.pub-row');
  var shown = 0;
  for (var i = 0; i < rows.length; i++) {
    var ok = !s || rows[i].textContent.toLowerCase().indexOf(s) !== -1;
    rows[i].style.display = ok ? 'table-row' : 'none';
    if (ok) shown++;
  }
  var sections = document.querySelectorAll('.domain-section');
  for (var j = 0; j < sections.length; j++) {
    var all = sections[j].querySelectorAll('.pub-row');
    var vis = 0;
    for (var k = 0; k < all.length; k++) {
      if (all[k].style.display !== 'none') vis++;
    }
    var h = sections[j].querySelector('.domain-header');
    var t = sections[j].querySelector('.pub-table');
    if (h) h.style.display = vis > 0 ? '' : 'none';
    if (t) t.style.display = vis > 0 ? '' : 'none';
  }
  document.getElementById('filter-count').textContent = s ? shown : 'all';
}

function showPub(id) {
  var row = document.querySelector('[onclick*="' + id + '"]');
  var card = document.getElementById('pub-' + id);
  if (!row || !card) return;
  // Insert a full-width detail row (colspan=5) right after the clicked row
  var detailRow = document.createElement('tr');
  detailRow.id = 'detail-' + id;
  var cell = document.createElement('td');
  cell.colSpan = 5;
  cell.style.padding = '0';
  cell.appendChild(card);
  detailRow.appendChild(cell);
  row.parentNode.insertBefore(detailRow, row.nextSibling);
  card.style.display = 'block';
  row.style.display = 'none';
}

function hidePub(id) {
  var card = document.getElementById('pub-' + id);
  if (!card) return;
  // Move card back to the domain section
  var section = document.querySelector('.domain-section'); // safe fallback
  var detailRow = document.getElementById('detail-' + id);
  if (detailRow && detailRow.parentNode) {
    section = detailRow.closest('.domain-section') || section;
    detailRow.parentNode.removeChild(detailRow);
  }
  if (section) section.appendChild(card);
  card.style.display = 'none';
  var row = document.querySelector('[onclick*="' + id + '"]');
  if (row) row.style.display = 'table-row';
}

// ── Docs tab ──────────────────────────────────────────────────────────────

var _mermaidReady = false;

function _initMermaid(cb) {
  if (_mermaidReady) { cb(); return; }
  if (window.mermaid) { _mermaidReady = true; cb(); return; }
  var s = document.createElement('script');
  s.src = 'https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.min.js';
  s.onload = function() {
    mermaid.initialize({startOnLoad: false, theme: 'dark', securityLevel: 'loose'});
    _mermaidReady = true;
    cb();
  };
  s.onerror = function() { _mermaidReady = true; };  // mark done even on failure
  document.head.appendChild(s);
}

function toggleDoc(header) {
  var body = header.nextElementSibling;
  if (!body || !body.classList.contains('doc-body')) return;
  var isOpen = body.style.display === 'block';
  body.style.display = isOpen ? 'none' : 'block';
  header.classList.toggle('doc-open', !isOpen);
  if (!isOpen) {
    _initMermaid(function() {
      var mermaids = body.querySelectorAll('.mermaid');
      if (mermaids.length) mermaid.run({nodes: Array.from(mermaids)});
    });
  }
}

function filterDocs() {
  var s = (document.getElementById('docs-search') || {}).value;
  s = (s || '').toLowerCase();
  var cards = document.querySelectorAll('#tab-docs .doc-card');
  var sections = document.querySelectorAll('#tab-docs .docs-section-title');
  var shown = 0;

  for (var i = 0; i < cards.length; i++) {
    var text = cards[i].textContent.toLowerCase();
    var ok = !s || text.indexOf(s) !== -1;
    cards[i].style.display = ok ? '' : 'none';
    if (ok) shown++;
  }

  // Hide empty section titles
  for (var j = 0; j < sections.length; j++) {
    var next = sections[j].nextElementSibling;
    var hasVisible = false;
    while (next && !next.classList.contains('docs-section-title')) {
      if (next.classList.contains('doc-card') && next.style.display !== 'none') {
        hasVisible = true;
        break;
      }
      next = next.nextElementSibling;
    }
    sections[j].style.display = hasVisible ? '' : 'none';
  }

  var cnt = document.getElementById('docs-filter-count');
  if (cnt) cnt.textContent = s ? shown : cards.length;
}

// ── Data Quality tab ─────────────────────────────────────────────────────

function toggleDqCard(header) {
  var body = header.nextElementSibling;
  if (!body || !body.classList.contains('dq-card-body')) return;
  var isOpen = body.style.display === 'block';
  body.style.display = isOpen ? 'none' : 'block';
  header.classList.toggle('dq-open', !isOpen);
}
