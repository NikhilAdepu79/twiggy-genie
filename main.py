
let token = '', lastConfirmation = '', history = [];

function log(s) {
  document.getElementById('trace').innerText = s;
}

function readable(value) {
  if (value === null || value === undefined) return '';
  if (typeof value === 'string') return value;
  try {
    return JSON.stringify(value, null, 2);
  } catch (_) {
    return String(value);
  }
}

function msg(s, who = 'bot') {
  const d = document.createElement('div');
  d.className = 'msg ' + (who === 'user' ? 'user' : '');
  d.textContent = typeof s === 'string' ? s : readable(s);
  document.getElementById('chat').appendChild(d);
  d.scrollIntoView({ behavior: 'smooth', block: 'end' });
}

async function api(path, method = 'GET', body) {
  const r = await fetch(path, {
    method,
    headers: {
      'Content-Type': 'application/json',
      'Authorization': 'Bearer ' + token
    },
    body: body !== undefined ? JSON.stringify(body) : undefined
  });

  const raw = await r.text();
  let data;

  try {
    data = raw ? JSON.parse(raw) : {};
  } catch (_) {
    data = { detail: raw || 'Empty server response' };
  }

  if (!r.ok) {
    const detail = data.detail ?? data.error ?? data.message ?? `HTTP ${r.status}`;
    throw new Error(typeof detail === 'string' ? detail : readable(detail));
  }

  return data;
}

async function setToken() {
  token = document.getElementById('token').value.trim();

  if (!token) {
    msg('Please paste your bearer token first.');
    return;
  }

  try {
    await refresh();
    history = [];
    lastConfirmation = '';
    msg('Connected. Your profile and cart are loaded.');
  } catch (e) {
    msg(e.message);
  }
}

async function refresh() {
  const c = await api('/api/cart');
  const cart = document.getElementById('cart');

  if (!c.items || c.items.length === 0) {
    cart.innerText = 'Cart is empty';
    return;
  }

  cart.innerHTML = c.items.map(x => `
    <div class="cartline">
      ${x.quantity} × ${x.dish}<br>
      <span class="muted">${x.restaurant} · ₹${x.line_total}</span>
    </div>
  `).join('') + `<h3>Total ₹${c.total}</h3>`;
}

async function send() {
  const q = document.getElementById('q').value.trim();
  if (!q) return;

  msg(q, 'user');
  document.getElementById('q').value = '';

  try {
    if (!token) throw new Error('Connect a token first.');

    history.push({ role: 'user', content: q });

    const agent = await api('/api/agent/status');

    // LLM-enabled conversational agent
    if (agent.enabled) {
      const result = await api('/api/chat', 'POST', {
        messages: history
      });

      const reply = result.reply || result.error || result;

      history.push({
        role: 'assistant',
        content: typeof reply === 'string' ? reply : readable(reply)
      });

      log((result.tool_trace || [])
        .map(x => `${x.tool} [${x.status}]`)
        .join('\n') || 'No tools called');

      msg(reply);
      await refresh();
      return;
    }

    // Deterministic fallback
    if (/^(something nice|make it two|anything|surprise me)$/i.test(q)) {
      msg('What cuisine or dish would you prefer, and is there a budget I should follow?');
      return;
    }

    const budget =
      (q.match(/(?:under|below|within)\s*₹?\s*(\d+)/i) || [])[1];

    const cuisine =
      (q.match(/(south indian|north indian|chinese|italian|pizza|biryani)/i) || [])[1];

    const veg = /vegetarian|\bveg\b/i.test(q);

    const maxEta =
      (q.match(/(\d+)\s*minutes?/i) || [])[1];

    log('search_restaurants → GET /api/restaurants');

    const searchResult = await api(
      '/api/restaurants?' + new URLSearchParams({
        veg_only: String(veg),
        max_price: budget || '',
        max_eta: maxEta || '',
        cuisine: cuisine || ''
      })
    );

    const restaurants = Array.isArray(searchResult)
      ? searchResult
      : (searchResult.restaurants ||
         searchResult.results ||
         searchResult.items ||
         []);

    if (!Array.isArray(restaurants)) {
      throw new Error('Unexpected restaurant response: ' + readable(searchResult));
    }

    if (restaurants.length === 0) {
      msg('No restaurants found. Try changing your budget or food preference.');
      return;
    }

    const r = restaurants[0];

    log('get_menu → GET /api/restaurants/' + r.id + '/menu');

    const menu = await api(
      '/api/restaurants/' + encodeURIComponent(r.id) + '/menu'
    );

    const dishes = Array.isArray(menu.dishes) ? menu.dishes : [];

    const dish = dishes.find(x =>
      (!budget || x.price <= Number(budget)) &&
      (!/spicy/i.test(q) || x.spice_level >= 3)
    );

    if (!dish) {
      msg('No suitable safe dish found in this restaurant. Try another request.');
      return;
    }

    log('add_to_cart → POST /api/cart/items');

    const cart = await api('/api/cart/items', 'POST', {
      dish_id: dish.id,
      quantity: 1
    });

    await refresh();

    msg(
      `Suggested: ${dish.name} at ${r.name}.
Price: ₹${dish.price}.
Estimated time: ${dish.prep_minutes + r.travel_minutes} minutes.
Added to your cart for review.
${cart.requires_extra_approval ? 'Your cart exceeds ₹2,000 and needs additional approval.' : ''}`
    );

  } catch (e) {
    log('Error: ' + e.message);
    msg('Error: ' + e.message);
  }
}

async function preview(approveOver2000 = false) {
  try {
    log('preview_order → POST /api/orders/preview');

    const p = await api('/api/orders/preview', 'POST', {
      approve_over_2000: approveOver2000
    });

    if (p.requires_extra_approval) {
      msg(p.message);
      return;
    }

    lastConfirmation = p.confirmation_id;

    msg(
      `Cart preview:
Items: ${p.cart.item_count}
Total: ₹${p.cart.total}
Confirmation valid for 10 minutes.

Select "Yes, place order" to proceed.`
    );

  } catch (e) {
    msg(e.message);
  }
}

async function place() {
  try {
    if (!lastConfirmation) {
      throw new Error('Preview the cart first.');
    }

    log('place_order → POST /api/orders');

    const order = await api('/api/orders', 'POST', {
      confirmation_id: lastConfirmation
    });

    lastConfirmation = '';
    await refresh();

    msg(`Order ${order.order_id} placed. Status: ${order.status}.`);

  } catch (e) {
    msg(e.message);
  }
}
