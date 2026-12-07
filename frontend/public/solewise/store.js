/* Solewise: the demo shoe shop from the ShopWise project. Here every click is also
   reported to the anomaly detector (api/shop.py). The shop never sees any scores
   beyond the safety notice a real site would show. */
(() => {
  'use strict';

  const API = 'http://localhost:8000/api/shop';
  const $ = id => document.getElementById(id);
  const view = $('view');
  const esc = value => String(value).replace(/[&<>"']/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
  const money = n => '₹' + Number(n).toLocaleString('en-IN');
  const when = iso => new Date(iso).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' });
  const personName = username => username.startsWith('user_') ? `User ${username.slice(5)}` : username.replace(/_/g, ' ');
  const KINDS = { light: 'Visits a little', moderate: 'Visits sometimes', heavy: 'Visits a lot', night_shift: 'Works at night' };

  /* Each shop screen is one of the page types the detector learned. */
  const CATEGORY_PAGE = {
    All: '/documents', Running: '/documents/finance', Court: '/documents/hr',
    Street: '/documents/engineering', Trail: '/documents', 'Slip-on': '/documents',
  };

  const store = {
    get(key) { try { return JSON.parse(sessionStorage.getItem(key)); } catch (error) { return null; } },
    set(key, value) { try { sessionStorage.setItem(key, JSON.stringify(value)); } catch (error) { /* storage blocked */ } },
  };

  let visit = store.get('sw-visit');   // who is signed in, or null
  let category = 'All';
  let search = '';
  let sort = 'featured';
  let lastOrder = null;
  let notices = store.get('sw-notices') || [];
  let signInMessage = '';
  let quietNavigation = false;

  async function api(path, body) {
    const options = body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {};
    let response;
    try {
      response = await fetch(API + path, options);
    } catch (error) {
      $('offline').hidden = false;
      throw new Error('The shop server is not responding.');
    }
    $('offline').hidden = true;
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      const failure = new Error(typeof data.detail === 'string' ? data.detail : 'Request failed.');
      failure.status = response.status;
      throw failure;
    }
    return data;
  }

  /* Bag */
  const carts = {};
  function cart() {
    const id = visit ? visit.userId : 0;
    if (!carts[id]) carts[id] = store.get('sw-cart-' + id) || {};
    return carts[id];
  }
  function saveCart() {
    store.set('sw-cart-' + (visit ? visit.userId : 0), cart());
    updateCartCount();
  }
  const cartLines = () => products.filter(p => cart()[p.id]).map(p => ({ product: p, qty: cart()[p.id] }));
  const sizeOf = id => Number(store.get(`sw-size-${id}`)) || 8;
  function updateCartCount() {
    const total = cartLines().reduce((sum, line) => sum + line.qty, 0);
    $('cartCount').textContent = total;
    $('cartCount').hidden = !total;
  }

  let toastTimer;
  function toast(message) {
    $('toast').textContent = message;
    $('toast').classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => $('toast').classList.remove('show'), 3200);
  }

  /* The eight Solewise demo shoes, copied from the ShopWise project. colours: upper, panel, accent, sole. */
  const shoe = (id, name, category, price, was, shape, colours, summary, details) =>
    ({ id, name, category, price, was, shape, colours, summary, details });
  const products = [
    shoe('s-volt', 'Volt Runner 90', 'Running', 1499, 2999, 'runner', ['#f3f3ee', '#17181a', '#e3ff1a', '#ffffff'], 'A cushioned everyday runner with a thick, light midsole.', ['Mesh upper', 'Foam midsole', 'Lace closure']),
    shoe('s-court', 'Court Classic Low', 'Court', 999, 1699, 'low', ['#f6f5f0', '#202124', '#b9b9b2', '#efeee8'], 'A clean low-top that goes with everything.', ['Synthetic leather upper', 'Cupsole', 'Padded collar']),
    shoe('s-ridge', 'Ridge Trail GT', 'Trail', 6499, 10999, 'trail', ['#2c313a', '#59616e', '#ff7a1a', '#d5d8dc'], 'A grippy trail shoe for wet paths.', ['Ripstop upper', 'Lugged outsole', 'Toe guard']),
    shoe('s-metro', 'Metro High 88', 'Street', 1999, 3999, 'high', ['#ece8df', '#a92b22', '#161616', '#f5f2e9'], 'A high-top with a retro court shape.', ['Leather-look upper', 'Ankle support', 'Rubber cupsole']),
    shoe('s-glide', 'Glide Slip-On', 'Slip-on', 599, 999, 'slip', ['#1d1d20', '#43434a', '#e3ff1a', '#f2f2ef'], 'Step in and go, no laces.', ['Knit upper', 'Elastic side panel', 'Soft insole']),
    shoe('s-pulse', 'Pulse Knit 2', 'Running', 1299, 2099, 'runner', ['#3f5bdc', '#1b2970', '#e3ff1a', '#ffffff'], 'A breathable knit runner for short daily runs.', ['Knit upper', 'Rocker midsole', 'Pull tab']),
    shoe('s-gum', 'Gumline Skate', 'Street', 899, 1499, 'low', ['#34432f', '#586b4b', '#f1e9d6', '#b9813f'], 'A flat-soled low-top with a gum outsole.', ['Suede-look upper', 'Gum outsole', 'Reinforced toe']),
    shoe('s-summit', 'Summit Mid', 'Trail', 7199, 13999, 'mid', ['#7d5c3a', '#40301f', '#eadcc0', '#2b2b2b'], 'A mid-height boot-style trail shoe.', ['Water-resistant finish', 'Lugged outsole', 'Padded ankle']),
  ];

  /* Shoe artwork, drawn here so no outside photos are needed. */
  function shoeArt(p) {
    if (p.photo) return `<img src="${esc(p.photo)}" alt="">`;
    const [upper, panel, accent, sole] = p.colours;
    const tall = p.shape === 'high' || p.shape === 'mid';
    const top = p.shape === 'high' ? 34 : 56;
    const body = tall
      ? `M54 162 C47 124 46 ${top + 40} 56 ${top} C80 ${top - 10} 112 ${top - 6} 128 ${top + 6} C132 70 142 82 160 82 L182 72 C198 92 232 112 268 122 C322 132 358 140 366 162 Z`
      : 'M54 162 C46 132 46 102 60 82 C74 74 94 80 106 94 C122 106 142 102 158 86 L182 72 C198 92 232 112 268 122 C322 132 358 140 366 162 Z';
    const collar = tall ? `M58 ${top + 2} C80 ${top + 14} 108 ${top + 14} 127 ${top + 8}` : 'M62 85 C80 104 128 108 158 87';
    const runner = p.shape === 'runner';
    const midsole = runner
      ? 'M44 156 L368 158 C384 168 374 187 346 189 C300 198 112 200 72 193 C48 188 40 172 44 156 Z'
      : 'M50 160 L368 160 C378 168 374 182 360 185 L72 187 C56 186 46 176 50 160 Z';
    const rugged = p.shape === 'trail' || p.shape === 'mid';
    const lugs = rugged ? Array.from({ length: 10 }, (_, i) => `<path d="M${76 + i * 29} 186 h19 l-4 12 h-11 Z" fill="#171717"/>`).join('') : '';
    const laces = p.shape === 'slip'
      ? `<path d="M150 94 L196 84 C206 100 214 112 224 118 L168 124 Z" fill="${panel}"/>` + [0, 1, 2, 3].map(i => `<path d="M${164 + i * 13} ${94 - i * 2} l10 28" stroke="${accent}" stroke-width="3"/>`).join('')
      : [0, 1, 2, 3, 4].map(i => `<path d="M${180 + i * 17} ${80 + i * 9} l-17 ${15 - i}" stroke="${accent}" stroke-width="6" stroke-linecap="round"/>`).join('');
    return `<svg viewBox="30 10 360 200" aria-hidden="true">
      <ellipse cx="208" cy="199" rx="170" ry="8" fill="#000" opacity=".18"/>
      <path d="${body}" fill="${upper}" stroke="#00000055" stroke-width="2"/>
      <path d="M54 162 C47 134 47 106 58 ${tall ? top + 28 : 88} C80 104 94 130 98 162 Z" fill="${panel}"/>
      <path d="M290 162 C296 138 320 131 340 138 C357 144 365 152 366 162 Z" fill="${panel}"/>
      <path d="M98 154 C150 150 188 116 266 124 C236 138 214 160 160 162 L100 162 Z" fill="${panel}"/>
      <path d="M116 156 C160 150 192 126 240 128" fill="none" stroke="${accent}" stroke-width="7" stroke-linecap="round"/>
      <path d="M158 86 C158 64 176 54 192 64 L182 74 Z" fill="${panel}"/>
      <path d="${collar}" fill="none" stroke="#141414" stroke-width="9" stroke-linecap="round"/>
      <path d="M66 152 C120 144 230 150 356 154" fill="none" stroke="#00000040" stroke-width="2" stroke-dasharray="5 5"/>
      ${laces}${lugs}
      <path d="${midsole}" fill="${sole}" stroke="#00000055" stroke-width="2"/>
      <path d="M62 ${runner ? 176 : 172} C130 ${runner ? 188 : 176} 280 ${runner ? 186 : 176} 366 170" fill="none" stroke="${runner ? accent : '#00000033'}" stroke-width="${runner ? 5 : 2}"/>
    </svg>`;
  }

  const off = p => Math.round((1 - p.price / p.was) * 100);
  const art = (p, tag = 'a') => tag === 'a'
    ? `<a class="art" href="#/product/${esc(p.id)}" aria-label="View ${esc(p.name)}">${shoeArt(p)}</a>`
    : `<div class="art">${shoeArt(p)}</div>`;
  const prices = p => `<span><span class="price">${money(p.price)}</span><span class="was">${money(p.was)}</span></span>`;

  function renderGrid() {
    const term = search.trim().toLowerCase();
    const shown = products.filter(p => (category === 'All' || p.category === category) && (!term || p.name.toLowerCase().includes(term)));
    if (sort === 'low') shown.sort((a, b) => a.price - b.price);
    if (sort === 'off') shown.sort((a, b) => off(b) - off(a));
    $('pairCount').textContent = `${shown.length} pair${shown.length === 1 ? '' : 's'}`;
    $('grid').innerHTML = shown.length ? shown.map(p => `
      <article class="product">
        <div style="position:relative"><span class="tag">-${off(p)}%</span><span class="number">${String(products.indexOf(p) + 1).padStart(2, '0')}</span>${art(p)}</div>
        <div class="product-body">
          <p class="kind">${esc(p.category)}</p>
          <h3><a href="#/product/${esc(p.id)}">${esc(p.name)}</a></h3>
          <div class="price-row">${prices(p)}<button type="button" class="btn small" data-add="${esc(p.id)}" aria-label="Add ${esc(p.name)} to bag"><i class="ph ph-plus"></i>Add</button></div>
        </div>
      </article>`).join('') : '<p class="kind">No pair matches that.</p>';
  }

  function renderShop() {
    const categories = ['All', ...new Set(products.map(p => p.category))];
    const hero = products[0];
    const picks = [products[2], products[3], products[7]].filter(Boolean);
    view.innerHTML = `
      <section class="hero">
        <div>
          <p class="label dot">The demo sale of the year</p>
          <h1>Black<span>Friday.</span></h1>
          <p>Your daily pairs and your weekend pairs, all marked down. Made-up shoes, pretend checkout.</p>
          <button type="button" class="btn solid" data-scroll="sale">Shop the sale <i class="ph ph-arrow-up-right"></i></button>
        </div>
        <div class="hero-art">${shoeArt(hero)}<div class="burst"><small>Up to</small><strong>${Math.max(...products.map(off))}%</strong><small>off</small></div></div>
      </section>
      <div class="strip" aria-hidden="true">${categories.slice(1).map(c => `<span>${esc(c)}</span>`).join('')}</div>
      <section class="wrap" id="sale">
        <div class="section-head">
          <div><p class="label">The sale selection</p><h2>Big deals. No misses.</h2><p>Runners, courts, trail pairs and slip-ons.</p></div>
        </div>
        <div class="filters" role="group" aria-label="Filter by type">
          ${categories.map(c => `<button type="button" class="chip" data-category="${esc(c)}" aria-pressed="${c === category}">${esc(c)}</button>`).join('')}
        </div>
        <div class="toolbar">
          <input type="search" id="search" placeholder="Find your pair" aria-label="Find your pair" value="${esc(search)}">
          <p class="kind" id="pairCount"></p>
          <select id="sort" aria-label="Sort">
            <option value="featured">Featured</option><option value="low">Lowest price</option><option value="off">Biggest discount</option>
          </select>
        </div>
        <div class="products" id="grid"></div>
      </section>
      <section class="split">
        <div class="split-art">${shoeArt(products[3] || hero)}</div>
        <div class="split-copy">
          <p class="label dot">Staff picks</p>
          <h2>Built for the street.<span>Ready for the hill.</span></h2>
          ${picks.map(p => `<a class="pick" href="#/product/${esc(p.id)}">${`<span class="art">${shoeArt(p)}</span>`}<b>${esc(p.name)}</b>${prices(p)}</a>`).join('')}
        </div>
      </section>
      <section class="callout">
        <div class="wrap">
          <div><p class="label">The inside track</p><h2>First in.<br>Best pairs.</h2></div>
          <div><p>Store notices land in your inbox. No email address needed.</p><button type="button" class="btn dark" data-inbox="open">Open my inbox <i class="ph ph-arrow-up-right"></i></button></div>
        </div>
      </section>
      <section class="wrap faq">
        <div><p class="label">Good to know</p><h2>No guesswork.<br>Just good pairs.</h2></div>
        <div>
          <details><summary>Is this a real shop?</summary><p>No. It is a college demo. The shoes, prices and customers are made up.</p></details>
          <details><summary>Do I pay anything?</summary><p>No. Checkout is simulated and asks for no payment or address details.</p></details>
          <details><summary>Which sizes can I choose?</summary><p>UK 6 to 12. Pairs added from the list use UK 8; open a pair to choose another size.</p></details>
          <details><summary>Where do my actions go?</summary><p>Each click is checked on the Deviance watch screen on this computer. Nothing is saved.</p></details>
        </div>
      </section>`;
    $('sort').value = sort;
    renderGrid();
  }

  function renderProduct(p) {
    view.innerHTML = `
      <div class="wrap">
        <a class="back" href="#/">← All pairs</a>
        <section class="detail">
          <div style="position:relative"><span class="tag">-${off(p)}%</span>${art(p, 'div')}</div>
          <div>
            <p class="label">${esc(p.category)}</p>
            <h1>${esc(p.name)}</h1>
            <p>${prices(p)}</p>
            <p>${esc(p.summary)}</p>
            <ul>${p.details.map(d => `<li>${esc(d)}</li>`).join('')}</ul>
            <p class="kind">UK size</p>
            <div class="sizes" role="group" aria-label="UK size">${[6, 7, 8, 9, 10, 11, 12].map(n => `<button type="button" class="chip size" data-size="${n}" data-for="${esc(p.id)}" aria-pressed="${n === sizeOf(p.id)}">${n}</button>`).join('')}</div>
            <button type="button" class="btn solid wide" data-add="${esc(p.id)}">Add to bag <i class="ph ph-arrow-up-right"></i></button>
            <div class="extras"><button type="button" class="btn small" data-file="employee-handbook.pdf" data-label="Downloaded the size guide">Size guide (PDF)</button><button type="button" class="btn small" data-file="training-video.mp4" data-label="Downloaded the product video">Product video (84 MB)</button></div>
            <p class="notice" style="margin-top:18px">Made-up product for demonstration. Nothing will be shipped.</p>
          </div>
        </section>
      </div>`;
  }

  function renderCart() {
    const lines = cartLines();
    if (!lines.length) {
      view.innerHTML = `<div class="wrap"><div class="panel empty"><i class="ph ph-handbag"></i><h2>Your bag is empty</h2><a class="btn solid" href="#/">Shop the sale</a></div></div>`;
      return;
    }
    const total = lines.reduce((sum, l) => sum + l.product.price * l.qty, 0);
    view.innerHTML = `
      <div class="wrap">
        <h1>Your bag</h1>
        <div class="cart">
          <section class="panel">
            ${lines.map(({ product: p, qty }) => `
              <div class="line">
                ${art(p)}
                <div class="line-name"><b>${esc(p.name)}</b><small>UK ${sizeOf(p.id)} · ${money(p.price)} each</small></div>
                <div class="qty">
                  <button type="button" data-qty="${esc(p.id)}" data-step="-1" aria-label="One less ${esc(p.name)}" ${qty <= 1 ? 'disabled' : ''}>−</button>
                  <span>${qty}</span>
                  <button type="button" data-qty="${esc(p.id)}" data-step="1" aria-label="One more ${esc(p.name)}" ${qty >= 10 ? 'disabled' : ''}>+</button>
                </div>
                <b>${money(p.price * qty)}</b>
                <button type="button" class="link" data-remove="${esc(p.id)}">Remove</button>
              </div>`).join('')}
          </section>
          <section class="panel">
            <h2>Checkout</h2>
            <p class="notice"><b>Simulated checkout.</b> No payment or address details are asked for, nothing is charged and nothing is shipped.</p>
            <div class="total"><span>Total</span><span>${money(total)}</span></div>
            <button type="button" class="btn solid wide" id="placeOrder">Place simulated order</button>
          </section>
        </div>
      </div>`;
  }

  /* Reporting clicks, one after another so they arrive in order */
  let queue = Promise.resolve();
  function send(action, label) {
    if (!visit) return;
    const id = visit.id;
    queue = queue.then(async () => {
      try {
        apply(await api(`/visits/${id}/click`, { action, label: label.slice(0, 80) }));
      } catch (error) {
        if (error.status === 404 || error.status === 409) signOut(error.message);
      }
    });
  }
  const page = (path, label) => send(`page:${path}`, label);
  function download(file, label) {
    send(`file:${file}`, label);
    toast(label + ' (pretend)');
  }

  /* What the server says about this visit */
  function apply(now) {
    if (!visit || now.id !== visit.id) return;
    if (now.status === 'blocked') { signOut('The site owner ended your visit for a security check.'); return; }
    const alarmed = now.band === 'HIGHLY_UNUSUAL';
    if (alarmed && $('warn').hidden) notify('Security notice', 'We noticed unusual activity on this account.');
    $('warn').hidden = !alarmed;
  }

  function signOut(message) {
    if (!visit) return;
    visit = null;
    store.set('sw-visit', null);
    signInMessage = message;
    $('warn').hidden = true;
    $('inbox').hidden = true;
    if (location.hash === '#/signin') render();
    else location.hash = '#/signin';
  }

  /* Notices */
  function notify(title, message) {
    notices = [{ title, message, at: new Date().toISOString(), fresh: true }, ...notices].slice(0, 12);
    store.set('sw-notices', notices);
    renderInbox();
  }
  function renderInbox() {
    const unread = notices.filter(n => n.fresh).length;
    $('inboxCount').textContent = unread;
    $('inboxCount').hidden = !unread;
    $('inboxList').innerHTML = notices.length ? notices.map(n => `
      <article class="message ${n.fresh ? 'unread' : ''}">
        <h3>${esc(n.title)}</h3><p>${esc(n.message)}</p><small>${esc(when(n.at))}</small>
      </article>`).join('') : '<div class="empty"><i class="ph ph-envelope-open"></i><p>No messages yet.</p></div>';
  }
  function setInbox(open) {
    if (!$('inbox').hidden === open) return;
    $('inbox').hidden = !open;
    $('inboxBtn').setAttribute('aria-expanded', String(open));
    if (open) {
      page('/notifications', 'Opened the inbox');
      $('inboxClose').focus();
    } else {
      notices = notices.map(n => ({ ...n, fresh: false }));
      store.set('sw-notices', notices);
      renderInbox();
    }
  }

  /* Orders: made-up past ones plus whatever is placed during this visit */
  const daysAgo = n => new Date(Date.now() - n * 864e5).toISOString();
  function orders() {
    return store.get('sw-orders-' + visit.userId) || [
      { id: 'SW-1042', at: daysAgo(8), total: 999, items: [{ qty: 1, name: 'Court Classic Low · UK 8' }] },
      { id: 'SW-0988', at: daysAgo(33), total: 2098, items: [{ qty: 1, name: 'Volt Runner 90 · UK 8' }, { qty: 1, name: 'Glide Slip-On · UK 8' }] },
    ];
  }
  const orderCard = order => `
    <article class="panel order">
      <div class="order-head"><h3>Order ${esc(order.id)}</h3><span class="tag">Practice</span></div>
      <small>${esc(when(order.at))}</small>
      <p>${order.items.map(i => `${esc(i.qty)} × ${esc(i.name)}`).join('<br>')}</p>
      <b class="price">${money(order.total)}</b>
      <div class="extras"><button type="button" class="btn small" data-invoice="${esc(order.id)}">Download invoice</button></div>
    </article>`;
  function renderOrders() {
    view.innerHTML = `<div class="wrap"><h1>My orders</h1><p class="kind">All orders in this demo are made up.</p>${orders().map(orderCard).join('')}</div>`;
  }
  function renderConfirmation() {
    if (!lastOrder) { location.hash = '#/orders'; return; }
    view.innerHTML = `
      <div class="wrap">
        <div class="panel empty"><i class="ph ph-check-circle"></i><h2>Practice order placed</h2><p>No money moved and nothing will arrive.</p></div>
        <div style="margin-top:16px">${orderCard(lastOrder)}<a class="btn solid" href="#/">Keep browsing</a></div>
      </div>`;
  }
  function placeOrder() {
    const lines = cartLines();
    if (!lines.length) return;
    lastOrder = {
      id: 'SW-' + String(1100 + Math.floor(Math.random() * 800)),
      at: new Date().toISOString(),
      total: lines.reduce((sum, l) => sum + l.product.price * l.qty, 0),
      items: lines.map(l => ({ qty: l.qty, name: `${l.product.name} · UK ${sizeOf(l.product.id)}` })),
    };
    store.set('sw-orders-' + visit.userId, [lastOrder, ...orders()]);
    lines.forEach(l => delete cart()[l.product.id]);
    saveCart();
    page('/reports', `Placed a practice order of ${money(lastOrder.total)}`);
    notify('Order placed', `Practice order ${lastOrder.id} for ${money(lastOrder.total)}.`);
    location.hash = '#/confirmation';
  }

  /* The staff area an ordinary customer has no business in */
  function renderStaff() {
    view.innerHTML = `
      <div class="wrap"><div class="panel staff">
        <p class="label">Staff only</p><h1>You should not be here</h1>
        <p>This area is for Solewise staff. Your attempt has been recorded.</p>
        <div class="extras"><a class="btn" href="#/export">Open customer data export anyway</a><a class="btn" href="#/">Back to the shop</a></div>
      </div></div>`;
  }
  function renderExport() {
    view.innerHTML = `
      <div class="wrap"><div class="panel staff">
        <p class="label">Customer data export</p><h1>Take the data?</h1>
        <p>Pretend files. Nothing real is downloaded.</p>
        <div class="extras">
          <button type="button" class="btn" data-file="customer-list.csv" data-label="Downloaded the customer list">Customer list (1 MB)</button>
          <button type="button" class="btn solid" data-file="database-backup.zip" data-label="Downloaded the full customer database">Full customer database (229 MB)</button>
        </div>
      </div></div>`;
  }

  /* Signing in */
  async function renderSignIn() {
    view.innerHTML = '<p class="loading">Opening the sign-in page…</p>';
    let customers;
    try {
      customers = await api('/customers');
    } catch (error) {
      view.innerHTML = `<p class="loading">${esc(error.message)} Retrying…</p>`;
      setTimeout(() => { if (!visit) renderSignIn(); }, 4000);
      return;
    }
    if (visit) return;
    const featured = customers.filter(c => c.practice);
    view.innerHTML = `
      <section class="signin">
        <div class="signin-art">${shoeArt(products[0])}</div>
        <form class="panel" id="signinForm">
          <p class="label dot">Members' sale</p>
          <h1>Sign in</h1>
          <p class="notice" id="signinMessage" role="alert" ${signInMessage ? '' : 'hidden'}>${esc(signInMessage)}</p>
          <p class="kind">Who are you?</p>
          <div class="people" role="group" aria-label="Choose a customer">
            ${featured.map((c, i) => `<button type="button" class="chip" data-person="${c.user_id}" aria-pressed="${i === 0}">${esc(personName(c.username))}<small>${esc(KINDS[c.persona] || c.persona)}</small></button>`).join('')}
          </div>
          <label class="field">Or any other customer
            <select id="person">${customers.map(c => `<option value="${c.user_id}">${esc(personName(c.username))} · ${esc(KINDS[c.persona] || c.persona)}</option>`).join('')}</select>
          </label>
          <label class="field">Password
            <input type="password" id="password" required autocomplete="off">
          </label>
          <p class="hint">Practice password: <code>shop123</code>. Type anything else to try a wrong password.</p>
          <label class="check"><input type="checkbox" id="newDevice"> Pretend I am on a brand-new phone</label>
          <button class="btn solid wide">Sign in <i class="ph ph-arrow-up-right"></i></button>
        </form>
      </section>`;
    const select = $('person');
    const mark = () => view.querySelectorAll('[data-person]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.person === select.value)));
    view.querySelectorAll('[data-person]').forEach(b => b.addEventListener('click', () => { select.value = b.dataset.person; mark(); }));
    select.addEventListener('change', mark);
    $('signinForm').addEventListener('submit', async event => {
      event.preventDefault();
      const say = message => { $('signinMessage').textContent = message; $('signinMessage').hidden = false; };
      const userId = Number(select.value);
      try {
        const answer = await api('/login', { user_id: userId, password: $('password').value, new_device: $('newDevice').checked });
        if (!answer.ok) {
          $('password').value = '';
          say(`Wrong password. Tries so far: ${answer.visit.failed_logins}.`);
          return;
        }
        const username = customers.find(c => c.user_id === userId).username;
        visit = { id: answer.visit.id, userId, name: personName(username) };
        store.set('sw-visit', visit);
        signInMessage = '';
        category = 'All';                // a new customer starts on the full sale
        search = '';
        sort = 'featured';
        lastOrder = null;
        notices = [];
        notify('Welcome back', `${visit.name}, the Black Friday demo sale is on.`);
        quietNavigation = true;            // arriving after sign-in is not a click
        location.hash = '#/';
        apply(answer.visit);
      } catch (error) {
        say(error.message);
      }
    });
  }

  /* Screens */
  function route() {
    const [name = '', id = ''] = location.hash.replace(/^#\/?/, '').split('/');
    return { name: name || 'shop', id };
  }

  function render() {
    document.body.classList.toggle('signed-out', !visit);
    if (!visit) { renderSignIn(); return null; }
    const { name, id } = route();
    $('who').textContent = visit.name;
    updateCartCount();
    renderInbox();
    document.querySelectorAll('[data-nav]').forEach(a => a.classList.toggle('active', a.dataset.nav === name));
    const product = name === 'product' && products.find(p => p.id === id);
    if (product) renderProduct(product);
    else if (name === 'cart') renderCart();
    else if (name === 'orders') renderOrders();
    else if (name === 'confirmation') renderConfirmation();
    else if (name === 'staff') renderStaff();
    else if (name === 'export') renderExport();
    else renderShop();
    return product;
  }

  function navigate() {
    const product = render();
    window.scrollTo(0, 0);
    if (quietNavigation) { quietNavigation = false; return; }
    if (!visit) return;
    const { name } = route();
    if (product) page(CATEGORY_PAGE[product.category], `Viewed ${product.name}`);
    else if (name === 'shop' || name === 'signin') page('/dashboard', 'Opened the sale page');
    else if (name === 'cart') page('/reports/monthly', 'Opened the bag');
    else if (name === 'orders') page('/reports', 'Opened My orders');
    else if (name === 'staff') page('/admin', 'Tried to open the staff area');
    else if (name === 'export') page('/admin/exports', 'Opened the customer data export');
  }

  view.addEventListener('click', event => {
    const button = event.target.closest('button');
    if (!button || !visit) return;
    const data = button.dataset;
    if (data.category) {
      if (data.category === category) return;
      category = data.category;
      view.querySelectorAll('[data-category]').forEach(b => b.setAttribute('aria-pressed', String(b === button)));
      renderGrid();
      page(CATEGORY_PAGE[category], category === 'All' ? 'Browsed all shoes' : `Browsed ${category} shoes`);
    }
    else if (data.scroll) $(data.scroll).scrollIntoView();
    else if (data.inbox) setInbox(true);
    else if (data.size) {
      store.set(`sw-size-${data.for}`, data.size);
      view.querySelectorAll('[data-size]').forEach(b => b.setAttribute('aria-pressed', String(b === button)));
    }
    else if (data.add) {
      const product = products.find(p => p.id === data.add);
      if ((cart()[product.id] || 0) >= 10) { toast('10 pairs is the most you can add of one style.'); return; }
      cart()[product.id] = (cart()[product.id] || 0) + 1;
      saveCart();
      page('/reports/monthly', `Added ${product.name} to the bag`);
      toast(product.name + ' added to your bag');
    }
    else if (data.qty) {
      cart()[data.qty] = Math.min(10, Math.max(1, cart()[data.qty] + Number(data.step)));
      saveCart();
      page('/reports/monthly', 'Changed the bag');
      renderCart();
    }
    else if (data.remove) {
      delete cart()[data.remove];
      saveCart();
      page('/reports/monthly', 'Removed a pair from the bag');
      renderCart();
    }
    else if (data.file) download(data.file, data.label);
    else if (data.invoice) download('q1-report.pdf', `Downloaded invoice ${data.invoice}`);
    else if (button.id === 'placeOrder') placeOrder();
  });

  let searchTimer;
  view.addEventListener('input', event => {
    if (event.target.id !== 'search') return;
    search = event.target.value;
    renderGrid();
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => { if (search.trim()) page('/search', `Searched for “${search.trim()}”`); }, 900);
  });
  view.addEventListener('change', event => { if (event.target.id === 'sort') { sort = event.target.value; renderGrid(); } });

  $('inboxBtn').addEventListener('click', () => setInbox($('inbox').hidden));
  $('inboxClose').addEventListener('click', () => setInbox(false));
  document.addEventListener('keydown', event => { if (event.key === 'Escape' && !$('inbox').hidden) setInbox(false); });
  $('signOut').addEventListener('click', () => {
    api(`/visits/${visit.id}/logout`, {}).catch(() => {});
    signOut('You have signed out.');
  });

  // The site owner can end a visit from the dashboard; the shop has to notice.
  setInterval(async () => {
    if (!visit) return;
    try {
      apply(await api(`/visits/${visit.id}`));
    } catch (error) {
      if (error.status === 404) signOut('Please sign in again.');
    }
  }, 2000);

  window.addEventListener('hashchange', navigate);
  render();
})();
