/* ShopRAG-AI — storefront, chat, orders, cancellation, returns, realtime. */
(() => {
  "use strict";

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

  const state = {
    customer: null,
    challengeId: null,
    chatSessionId: null,
    chatOpen: false,
    ws: null,
    wsAttempt: 0,
    wsTimer: null,
    products: [],
    productPage: 1,
    productPages: 1,
    categories: [],
    notifications: [],
    seenEvents: new Set(),
    pendingCancel: null,
    pendingChatLogin: false,
    lastOrderId: null,
  };

  const SUGGESTIONS = [
    "Where is my latest order?",
    "What is my payment status?",
    "Can I return an item after five days?",
    "Show products under ₹1000",
  ];

  // Always shown at the end of the chat suggestion row, whatever the bot suggests.
  const PINNED_QUESTIONS = ["Create a support ticket"];

  // ------------------------------------------------------------------ //
  // Helpers
  // ------------------------------------------------------------------ //
  function el(tag, options = {}, children = []) {
    const node = document.createElement(tag);
    if (options.className) node.className = options.className;
    if (options.text !== undefined) node.textContent = String(options.text);
    if (options.attrs) {
      Object.entries(options.attrs).forEach(([key, value]) => {
        if (value !== null && value !== undefined) node.setAttribute(key, value);
      });
    }
    if (options.on) {
      Object.entries(options.on).forEach(([event, handler]) => node.addEventListener(event, handler));
    }
    (Array.isArray(children) ? children : [children]).forEach((child) => {
      if (child === null || child === undefined) return;
      node.appendChild(typeof child === "string" ? document.createTextNode(child) : child);
    });
    return node;
  }

  function clear(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function getCookie(name) {
    return document.cookie
      .split("; ")
      .filter((row) => row.startsWith(name + "="))
      .map((row) => decodeURIComponent(row.split("=").slice(1).join("=")))[0] || "";
  }

  function toast(message, variant = "info") {
    const node = el("div", {
      className: "toast" + (variant === "error" ? " toast-error" : ""),
      text: message,
    });
    $("#toasts").appendChild(node);
    window.setTimeout(() => node.remove(), 5200);
  }

  function statusPill(status) {
    const safe = String(status || "").replace(/[^A-Z_]/gi, "").toLowerCase();
    return el("span", { className: `status-pill status-${safe}`, text: String(status || "") });
  }

  function when(value) {
    if (!value) return "—";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return String(value);
    return date.toLocaleString(undefined, {
      day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit",
    });
  }

  function dateOnly(value) {
    if (!value) return "—";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return String(value);
    return date.toLocaleDateString(undefined, { day: "2-digit", month: "short", year: "numeric" });
  }

  async function api(path, options = {}) {
    const method = options.method || "GET";
    const headers = Object.assign({ Accept: "application/json" }, options.headers || {});
    const init = { method, credentials: "same-origin", headers };
    if (options.body !== undefined) {
      headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(options.body);
    }
    if (method !== "GET" && method !== "HEAD") {
      const csrf = getCookie("sa_csrf");
      if (csrf) headers["X-CSRF-Token"] = csrf;
    }
    const response = await fetch(path, init);
    let data = null;
    try { data = await response.json(); } catch { /* empty body */ }
    if (!response.ok) {
      const error = new Error((data && data.error && data.error.message) || `Request failed (${response.status})`);
      error.status = response.status;
      error.data = data;
      throw error;
    }
    return data;
  }

  // ------------------------------------------------------------------ //
  // Modals
  // ------------------------------------------------------------------ //
  function openModal(id) {
    const modal = document.getElementById(id);
    if (!modal) return;
    $$(".modal-backdrop").forEach((open) => {
      if (open !== modal) open.hidden = true;
    });
    modal.hidden = false;
    const focusable = modal.querySelector("input, select, textarea, button");
    if (focusable) window.setTimeout(() => focusable.focus(), 30);
  }

  function closeModal(id) {
    const modal = document.getElementById(id);
    if (modal) modal.hidden = true;
  }

  function bindModals() {
    $$("[data-close]").forEach((button) => {
      button.addEventListener("click", () => closeModal(button.dataset.close));
    });
    $$(".modal-backdrop").forEach((backdrop) => {
      backdrop.addEventListener("click", (event) => {
        if (event.target === backdrop) backdrop.hidden = true;
      });
    });
    document.addEventListener("keydown", (event) => {
      if (event.key !== "Escape") return;
      const open = $$(".modal-backdrop").filter((node) => !node.hidden).pop();
      if (open) open.hidden = true;
      if (!$("#chatPanel").hidden) closeChat();
    });
  }

  // ------------------------------------------------------------------ //
  // Auth
  // ------------------------------------------------------------------ //
  async function loadMe() {
    try {
      const me = await api("/api/auth/me");
      state.customer = me.customer;
      onSignedIn(false);
    } catch (error) {
      if (error.status !== 401) console.warn("session check failed", error.message);
    }
  }

  function onSignedIn(announce = true) {
    const customer = state.customer;
    if (!customer) return;
    $("#loginBtn").hidden = true;
    $("#userChip").hidden = false;
    if ($("#ordersBtn")) $("#ordersBtn").hidden = false;
    $("#ticketsBtn").hidden = false;
    $("#notifBtn").hidden = false;
    const initials = customer.full_name.split(" ").map((part) => part[0]).slice(0, 2).join("");
    $("#profileAvatar").textContent = initials.toUpperCase();
    $("#profileAvatar").setAttribute("aria-label", `View ${customer.full_name}'s profile`);
    $("#userName").textContent = customer.full_name;
    $("#adminLink").hidden = customer.role !== "admin";
    $("#chatStatus").textContent = `Signed in as ${customer.full_name}`;
    if (announce) toast(`Signed in as ${customer.email}`);
    connectRealtime();
    loadNotifications();
  }

  function resetSignedOut() {
    state.customer = null;
    state.chatSessionId = null;
    state.notifications = [];
    state.lastOrderId = null;
    $("#loginBtn").hidden = false;
    $("#userChip").hidden = true;
    if ($("#ordersBtn")) $("#ordersBtn").hidden = true;
    $("#ticketsBtn").hidden = true;
    $("#notifBtn").hidden = true;
    $("#adminLink").hidden = true;
    $("#notifPanel").hidden = true;
    $("#notifCount").hidden = true;
    $("#chatStatus").textContent = "Sign in for account answers";
    disconnectRealtime();
    clear($("#chatMessages"));
    closeModal("ordersModal");
    closeModal("orderModal");
    closeModal("ticketsModal");
    closeModal("profileModal");
    closeModal("logoutModal");
  }

  function openLogin() {
    $("#loginForm").hidden = false;
    $("#otpForm").hidden = true;
    $("#loginEmail").value = "";
    openModal("loginModal");
  }

  async function openProfile() {
    if (!state.customer) { openLogin(); return; }
    const body = $("#profileBody");
    clear(body);
    body.appendChild(el("p", { className: "muted", text: "Loading your profile…" }));
    openModal("profileModal");
    try {
      const profile = await api("/api/auth/profile");
      clear(body);
      const grid = el("div", { className: "detail-grid" });
      grid.appendChild(detailBlock("Full name", [profile.full_name]));
      grid.appendChild(detailBlock("Email", [profile.email]));
      grid.appendChild(detailBlock("Phone", [profile.phone || "Not provided"]));
      grid.appendChild(detailBlock("Account", [profile.role === "admin" ? "Administrator" : "Customer", profile.is_active ? "Active" : "Inactive"]));
      grid.appendChild(detailBlock("Member since", [when(profile.created_at)]));
      grid.appendChild(detailBlock("Last sign in", [profile.last_login_at ? when(profile.last_login_at) : "Not available"]));
      body.appendChild(grid);
      body.appendChild(el("h3", { text: "Saved addresses" }));
      if (!profile.addresses.length) {
        body.appendChild(el("p", { className: "muted", text: "No saved addresses on this account." }));
      } else {
        const addresses = el("div", { className: "detail-grid" });
        profile.addresses.forEach((address) => {
          const lines = [address.line1, address.line2, `${address.city}, ${address.state} ${address.postal_code}`, address.country];
          if (address.phone) lines.push(`Phone: ${address.phone}`);
          if (address.is_default) lines.unshift("Default address");
          addresses.appendChild(detailBlock(address.label, lines));
        });
        body.appendChild(addresses);
      }
    } catch (error) {
      clear(body);
      body.appendChild(el("p", { className: "muted", text: error.message || "Could not load your profile." }));
    }
  }

  async function submitLogin(event) {
    event.preventDefault();
    const email = $("#loginEmail").value.trim();
    if (!email) return;
    const button = $("#loginSubmit");
    button.disabled = true;
    try {
      const result = await api("/api/auth/login", { method: "POST", body: { email } });
      state.challengeId = result.challenge_id;
      $("#loginForm").hidden = true;
      $("#otpForm").hidden = false;
      $("#otpMessage").textContent = result.demo_mode
        ? "Demo mode: the one-time code is shown here and never emailed."
        : "A one-time code was issued.";
      if (result.demo_otp) $("#otpCode").value = result.demo_otp;
      $("#otpCode").focus();
    } catch (error) {
      toast(error.message, "error");
    } finally {
      button.disabled = false;
    }
  }

  async function submitOtp(event) {
    event.preventDefault();
    if (!state.challengeId) { openLogin(); return; }
    const code = $("#otpCode").value.trim();
    const button = $("#otpSubmit");
    button.disabled = true;
    try {
      const result = await api("/api/auth/verify-otp", {
        method: "POST",
        body: { challenge_id: state.challengeId, code },
      });
      state.customer = result.customer;
      closeModal("loginModal");
      onSignedIn(true);
      if (state.pendingChatLogin) {
        state.pendingChatLogin = false;
        sendChat("Where is my latest order?");
      }
    } catch (error) {
      toast(error.message, "error");
    } finally {
      button.disabled = false;
    }
  }

  async function logout() {
    const button = $("#logoutConfirm");
    button.disabled = true;
    button.textContent = "Signing out…";
    try { await api("/api/auth/logout", { method: "POST" }); } catch (error) { console.warn(error.message); }
    resetSignedOut();
    button.disabled = false;
    button.textContent = "Sign out";
    toast("Signed out");
  }

  // ------------------------------------------------------------------ //
  // Realtime
  // ------------------------------------------------------------------ //
  function disconnectRealtime() {
    if (state.wsTimer) { window.clearTimeout(state.wsTimer); state.wsTimer = null; }
    if (state.ws) {
      state.ws.onclose = null;
      state.ws.close();
      state.ws = null;
    }
  }

  async function connectRealtime() {
    if (!state.customer) return;
    disconnectRealtime();
    try {
      const ticket = await api("/api/auth/realtime/ticket", { method: "POST" });
      const scheme = window.location.protocol === "https:" ? "wss" : "ws";
      const socket = new WebSocket(`${scheme}://${window.location.host}/ws/customer?ticket=${encodeURIComponent(ticket.ticket)}`);
      state.ws = socket;
      socket.addEventListener("open", () => { state.wsAttempt = 0; });
      socket.addEventListener("message", (event) => {
        try { handleSocketMessage(JSON.parse(event.data)); } catch (error) { console.warn("bad ws message", error); }
      });
      socket.addEventListener("close", (event) => {
        state.ws = null;
        if (!state.customer) return;
        if (event.code === 4403) { toast("Realtime rejected by origin check", "error"); return; }
        scheduleReconnect();
      });
    } catch (error) {
      if (error.status === 401) return;
      scheduleReconnect();
    }
  }

  function scheduleReconnect() {
    if (!state.customer || state.wsTimer) return;
    state.wsAttempt += 1;
    const delay = Math.min(30000, 1000 * 2 ** Math.min(state.wsAttempt, 5));
    state.wsTimer = window.setTimeout(() => {
      state.wsTimer = null;
      connectRealtime();
    }, delay);
  }

  function handleSocketMessage(message) {
    if (message.kind === "connected") return;
    if (message.kind === "replay") {
      (message.items || []).slice(0, 3).forEach((item) => registerEvent(item, false));
      return;
    }
    if (message.kind === "heartbeat" || message.kind === "pong") return;
    if (message.kind === "event") registerEvent(message, true);
  }

  function registerEvent(event, announce) {
    const key = String(event.id || event.event_id || event.occurred_at || Math.random());
    if (state.seenEvents.has(key)) return;
    state.seenEvents.add(key);
    if (state.seenEvents.size > 300) state.seenEvents = new Set(Array.from(state.seenEvents).slice(-150));

    const item = {
      id: key,
      event_type: event.type || event.event_type,
      title: event.title || event.type || "Update",
      body: event.body || "",
      order_id: event.order_id || null,
      created_at: event.occurred_at || new Date().toISOString(),
      payload: event.payload || {},
    };
    state.notifications.unshift(item);
    renderNotifications();
    if (announce) {
      toast(`${item.title}${item.body ? " — " + item.body : ""}`);
      const openOrderId = $("#orderModal").hidden ? null : $("#orderModal").dataset.orderId;
      if (openOrderId && item.order_id && openOrderId === item.order_id) openOrder(openOrderId, true);
    }
  }

  async function loadNotifications() {
    if (!state.customer) return;
    try {
      const result = await api("/api/notifications?limit=20");
      state.notifications = result.items || [];
      renderNotifications();
    } catch (error) { console.warn(error.message); }
  }

  function renderNotifications() {
    const list = $("#notifList");
    clear(list);
    const unread = state.notifications.filter((item) => !item.read).length;
    const badge = $("#notifCount");
    badge.textContent = String(unread);
    badge.hidden = unread === 0;
    if (!state.notifications.length) {
      list.appendChild(el("p", { className: "notif-item muted", text: "No updates yet." }));
      return;
    }
    state.notifications.slice(0, 20).forEach((item) => {
      const ticketNumber = item.payload && item.payload.ticket_number;
      const children = [
        el("div", { className: "notif-title", text: item.title }),
        el("div", { text: item.body || "" }),
        el("div", { className: "notif-when", text: when(item.created_at) }),
      ];
      if (ticketNumber) {
        children.push(el("button", {
          className: "link-btn notif-action", text: "View ticket", attrs: { type: "button" },
          on: {
            click: () => {
              $("#notifPanel").hidden = true;
              openTickets(ticketNumber);
            },
          },
        }));
      }
      list.appendChild(el("div", { className: "notif-item" }, children));
    });
  }

  // ------------------------------------------------------------------ //
  // Catalogue
  // ------------------------------------------------------------------ //
  function filtersFromForm() {
    return {
      q: $("#filterQuery").value.trim(),
      category: $("#filterCategory").value,
      max_price: $("#filterMaxPrice").value,
      in_stock: $("#filterInStock").checked,
    };
  }

  async function loadProducts(page = 1) {
    const filters = filtersFromForm();
    const params = new URLSearchParams();
    params.set("page", String(page));
    params.set("page_size", "12");
    if (filters.q) params.set("q", filters.q);
    if (filters.category) params.set("category", filters.category);
    if (filters.max_price) params.set("max_price", String(Math.round(Number(filters.max_price) * 100)));
    if (filters.in_stock) params.set("in_stock", "true");
    try {
      const result = await api(`/api/products?${params.toString()}`);
      state.products = result.items;
      state.productPage = result.meta.page;
      state.productPages = result.meta.total_pages;
      state.categories = result.categories || [];
      renderCategories();
      renderProducts(result.meta);
    } catch (error) {
      $("#catalogSummary").textContent = "Could not load the catalogue.";
      toast(error.message, "error");
    }
  }

  async function openProductInCatalog(productName) {
    // The product action comes from chat and carries the matched product name.
    // Apply it to the catalogue's existing search, then take the user there.
    if (window.ShopStore && window.ShopStore.showView) window.ShopStore.showView("products");
    if (productName) {
      $("#filterQuery").value = productName;
      $("#filterCategory").value = "";
      $("#filterMaxPrice").value = "";
      $("#filterInStock").checked = false;
    }
    await loadProducts(1);
    const catalog = $("#catalog");
    catalog.scrollIntoView({ behavior: "smooth", block: "start" });
    $("#filterQuery").focus({ preventScroll: true });
  }

  function renderCategories() {
    const select = $("#filterCategory");
    const current = select.value;
    const first = select.firstElementChild;
    clear(select);
    if (first) select.appendChild(first);
    state.categories.forEach((category) => {
      select.appendChild(el("option", { text: category, attrs: { value: category } }));
    });
    select.value = current;
  }

  function productThumb(product) {
    const fallback = () =>
      el("div", { className: "product-emoji", text: product.image_emoji || "📦", attrs: { "aria-hidden": "true" } });
    if (!product.image_url) return fallback();
    const img = el("img", {
      className: "product-img",
      attrs: { src: product.image_url, alt: product.name, loading: "lazy", decoding: "async" },
    });
    img.addEventListener("error", () => img.replaceWith(fallback()), { once: true });
    return img;
  }

  function renderProducts(meta) {
    const grid = $("#productGrid");
    clear(grid);
    window.ShopAssistProducts = state.products;
    $("#catalogSummary").textContent = `${meta.total} product(s) · page ${meta.page} of ${meta.total_pages}`;
    $("#productEmpty").hidden = state.products.length > 0;
    const stat = $("#statProducts");
    if (stat) stat.textContent = String(meta.total);
    state.products.forEach((product) => {
      const sizes = Array.from(new Set(product.variants.map((variant) => variant.size)));
      const askButton = el("button", {
        className: "btn btn-secondary btn-sm",
        text: "Ask AI",
        attrs: { type: "button" },
        on: { click: (event) => { event.stopPropagation(); openChat(); sendChat(`Is "${product.name}" in stock?`); } },
      });
      const detailButton = el("button", {
        className: "btn btn-ghost btn-sm",
        text: "Details",
        attrs: { type: "button" },
        on: { click: (event) => { event.stopPropagation(); document.dispatchEvent(new CustomEvent("shop:product", { detail: { product } })); } },
      });
      const card = el("article", {
        className: "product-card",
        attrs: { "data-product-id": product.id, tabindex: "0", role: "button", "aria-label": `${product.name}, ${product.price_display}` },
        on: {
          click: () => document.dispatchEvent(new CustomEvent("shop:product", { detail: { product } })),
          keydown: (event) => {
            if (event.key === "Enter" || event.key === " ") {
              event.preventDefault();
              document.dispatchEvent(new CustomEvent("shop:product", { detail: { product } }));
            }
          },
        },
      }, [
        productThumb(product),
        el("div", { className: "product-cat", text: product.category }),
        el("div", { className: "product-name", text: product.name }),
        el("div", { className: "product-price", text: product.price_display }),
        el("div", {
          className: "product-stock " + (product.in_stock ? "stock-in" : "stock-out"),
          text: product.in_stock ? `In stock · ${product.total_available} units` : "Out of stock",
        }),
        el("div", { className: "product-variants", text: sizes.length ? `Sizes: ${sizes.join(", ")}` : "" }),
        el("div", { className: "product-variants", text: product.is_returnable ? "Returnable within 7 days" : "Non-returnable" }),
        el("div", { className: "card-actions" }, [detailButton, askButton]),
      ]);
      grid.appendChild(card);
    });

    const pager = $("#catalogPager");
    if (pager) {
      clear(pager);
      if (state.productPages > 1) {
        const previous = el("button", {
          className: "btn btn-ghost btn-sm", text: "Previous", attrs: { type: "button" },
          on: { click: () => state.productPage > 1 && loadProducts(state.productPage - 1) },
        });
        previous.disabled = state.productPage <= 1;
        const next = el("button", {
          className: "btn btn-ghost btn-sm", text: "Next", attrs: { type: "button" },
          on: { click: () => state.productPage < state.productPages && loadProducts(state.productPage + 1) },
        });
        next.disabled = state.productPage >= state.productPages;
        pager.append(previous, next);
      }
    }
  }

  // ------------------------------------------------------------------ //
  // Orders
  // ------------------------------------------------------------------ //
  async function openOrders() {
    if (!state.customer) { openLogin(); return; }
    const body = $("#ordersBody");
    clear(body);
    body.appendChild(el("p", { className: "muted", text: "Loading orders…" }));
    openModal("ordersModal");
    try {
      const result = await api("/api/orders?page=1&page_size=20");
      clear(body);
      if (!result.items.length) {
        body.appendChild(el("p", { className: "muted", text: "No orders on this account yet." }));
        return;
      }
      const list = el("div", { className: "order-list" });
      result.items.forEach((order) => {
        list.appendChild(
          el("button", {
            className: "order-row", attrs: { type: "button" },
            on: { click: () => openOrder(order.id) },
          }, [
            el("div", { className: "order-row-main" }, [
              el("span", { className: "order-number", text: order.order_number }),
              el("span", { className: "order-meta", text: `${order.item_count} item(s) · ${order.total_display} · ${dateOnly(order.placed_at)}` }),
              el("span", { className: "order-meta", text: order.item_preview.join(", ") }),
            ]),
            statusPill(order.status),
          ])
        );
      });
      body.appendChild(list);
    } catch (error) {
      clear(body);
      body.appendChild(el("p", { className: "muted", text: error.message }));
    }
  }

  async function openOrder(orderId, silent = false) {
    if (!state.customer) { openLogin(); return; }
    try {
      const order = await api(`/api/orders/${orderId}`);
      state.lastOrderId = order.id;
      renderOrder(order);
      if (!silent) openModal("orderModal");
      $("#orderModal").dataset.orderId = order.id;
    } catch (error) {
      if (!silent) toast(error.message, "error");
    }
  }

  function detailBlock(title, lines) {
    const block = el("div", { className: "detail-block" }, [el("h4", { text: title })]);
    lines.forEach((line) => {
      if (line === null || line === undefined) return;
      block.appendChild(el("p", { text: line }));
    });
    return block;
  }

  function renderOrder(order) {
    $("#orderTitle").textContent = `${order.order_number}`;
    const body = $("#orderBody");
    clear(body);

    body.appendChild(
      el("div", { className: "detail-actions" }, [
        statusPill(order.status),
        el("span", { className: "muted", text: `${order.item_count} item(s) · ${order.total_display}` }),
      ])
    );

    const grid = el("div", { className: "detail-grid" });
    grid.appendChild(detailBlock("Placed", [when(order.placed_at)]));
    grid.appendChild(detailBlock("Total", [order.total_display, order.currency]));
    grid.appendChild(detailBlock("Delivered", [order.delivered_at ? when(order.delivered_at) : "Not delivered yet"]));
    grid.appendChild(detailBlock("Shipping address", [order.shipping_address]));

    (order.payments || []).forEach((payment) => {
      grid.appendChild(
        detailBlock(`Payment · ${payment.method}`, [
          `${payment.status} · ${payment.amount_display}`,
          payment.provider_reference ? `Reference: ${payment.provider_reference}` : null,
          payment.failure_reason ? `Failure: ${payment.failure_reason}` : null,
          payment.is_cod ? "Cash on delivery" : null,
        ])
      );
    });

    if (order.shipment) {
      const shipment = order.shipment;
      grid.appendChild(
        detailBlock("Shipment", [
          `${shipment.carrier} · ${shipment.tracking_number}`,
          `Status: ${shipment.status}`,
          shipment.eta ? `ETA: ${dateOnly(shipment.eta)} (estimate)` : "No ETA recorded",
          shipment.delay_reason ? `Delay: ${shipment.delay_reason}` : null,
          shipment.failed_attempts ? `Failed attempts: ${shipment.failed_attempts}` : null,
        ])
      );
    }

    (order.refunds || []).forEach((refund) => {
      grid.appendChild(
        detailBlock(`Refund ${refund.refund_number}`, [
          `${refund.status} · ${refund.amount_display}`,
          refund.reference ? `Reference: ${refund.reference}` : "Provider reference pending",
          `Estimated: ${refund.estimated_business_days} business days after approval`,
        ])
      );
    });
    body.appendChild(grid);

    body.appendChild(el("h3", { text: "Items" }));
    const itemList = el("ul", { className: "item-list" });
    order.items.forEach((item) => {
      itemList.appendChild(
        el("li", {}, [
          el("span", { text: `${item.name} · ${item.size}/${item.color} · ×${item.quantity}` }),
          el("span", { text: item.line_total_display }),
        ])
      );
    });
    body.appendChild(itemList);

    if (order.shipment && order.shipment.events.length) {
      body.appendChild(el("h3", { text: "Tracking timeline" }));
      const timeline = el("ul", { className: "timeline" });
      order.shipment.events.forEach((event) => {
        timeline.appendChild(
          el("li", {}, [
            el("div", { text: event.status.replace(/_/g, " ") + (event.reason ? ` — ${event.reason}` : "") }),
            el("div", { className: "tl-when", text: `${when(event.occurred_at)}${event.location ? " · " + event.location : ""}` }),
          ])
        );
      });
      body.appendChild(timeline);
    }

    if (order.returns && order.returns.length) {
      body.appendChild(el("h3", { text: "Returns" }));
      const list = el("ul", { className: "item-list" });
      order.returns.forEach((ret) => {
        list.appendChild(
          el("li", {}, [
            el("span", { text: `${ret.return_number} · ${ret.type} · ${ret.status}` }),
            el("span", { text: ret.pickup_slot ? dateOnly(ret.pickup_slot) : "" }),
          ])
        );
      });
      body.appendChild(list);
    }

    const actions = el("div", { className: "detail-actions" });
    if (order.can_cancel) {
      actions.appendChild(
        el("button", {
          className: "btn btn-danger btn-sm", text: "Cancel order", attrs: { type: "button" },
          on: { click: () => { closeModal("orderModal"); startCancel(order.id); } },
        })
      );
    }
    if (order.status === "DELIVERED") {
      actions.appendChild(
        el("button", {
          className: "btn btn-secondary btn-sm", text: "Return or exchange", attrs: { type: "button" },
          on: { click: () => { closeModal("orderModal"); openReturn(order.id); } },
        })
      );
    }
    actions.appendChild(
      el("button", {
        className: "btn btn-ghost btn-sm", text: "Close", attrs: { type: "button" },
        on: { click: () => closeModal("orderModal") },
      })
    );
    body.appendChild(actions);
  }

  // ------------------------------------------------------------------ //
  // Cancellation
  // ------------------------------------------------------------------ //
  async function startCancel(orderId, token, consequences) {
    if (!state.customer) { openLogin(); return; }
    try {
      if (!token) {
        const preview = await api(`/api/orders/${orderId}/cancel/preview`, { method: "POST", body: {} });
        if (!preview.eligible) { toast(preview.reason, "error"); return; }
        token = preview.confirmation_token;
        consequences = preview.consequences;
      }
      state.pendingCancel = { orderId, token };
      const list = $("#cancelConsequences");
      clear(list);
      (consequences || []).forEach((line) => list.appendChild(el("li", { text: line })));
      $("#cancelAcknowledge").checked = false;
      $("#cancelConfirm").disabled = true;
      openModal("cancelModal");
    } catch (error) {
      toast(error.message, "error");
    }
  }

  async function confirmCancel() {
    if (!state.pendingCancel) return;
    const button = $("#cancelConfirm");
    button.disabled = true;
    const key = window.crypto && window.crypto.randomUUID ? window.crypto.randomUUID() : String(Date.now());
    try {
      const result = await api(`/api/orders/${state.pendingCancel.orderId}/cancel`, {
        method: "POST",
        body: {
          confirmation_token: state.pendingCancel.token,
          reason: "Cancelled by customer from the web dialog",
          idempotency_key: key,
        },
      });
      closeModal("cancelModal");
      toast(result.message || `Order ${result.order_number} cancelled`);
      if (!$("#orderModal").hidden) openOrder(result.order_id, true);
      state.pendingCancel = null;
    } catch (error) {
      toast(error.message, "error");
    } finally {
      button.disabled = false;
    }
  }

  // ------------------------------------------------------------------ //
  // Returns
  // ------------------------------------------------------------------ //
  async function openReturn(orderId) {
    if (!state.customer) { openLogin(); return; }
    const body = $("#returnBody");
    clear(body);
    body.appendChild(el("p", { className: "muted", text: "Checking eligibility…" }));
    openModal("returnModal");
    try {
      const data = await api(`/api/orders/${orderId}/returns/eligibility`);
      clear(body);
      if (!data.eligible) {
        body.appendChild(el("p", { text: data.reason || "No item on this order is eligible for return right now." }));
        (data.items || []).forEach((item) => {
          body.appendChild(el("p", { className: "muted", text: `${item.name}: ${(item.reasons || []).join(" ") || "not eligible"}` }));
        });
        body.appendChild(
          el("button", {
            className: "btn btn-primary", text: "Ask support to review", attrs: { type: "button" },
            on: { click: () => { closeModal("returnModal"); openTicket({ category: "ORDER_ISSUE", subject: `Return eligibility for ${data.order_number}`, order_id: data.order_id }); } },
          })
        );
        return;
      }

      body.appendChild(
        el("p", {
          text: `Order ${data.order_number} · delivered ${dateOnly(data.delivered_at)} · ${data.window_days}-day window`,
        })
      );
      const form = el("form", { className: "stack", attrs: { id: "returnForm" } });
      const itemsWrap = el("div", { className: "stack" }, [el("strong", { text: "Items" })]);
      data.items.forEach((item) => {
        const checkbox = el("input", {
          attrs: { type: "checkbox", value: item.order_item_id, "data-remaining": String(item.remaining) },
        });
        checkbox.disabled = !item.eligible;
        const qty = el("input", {
          attrs: { type: "number", min: "1", max: String(item.remaining || 1), value: "1", "aria-label": `Quantity for ${item.name}` },
          className: "qty-input",
        });
        qty.disabled = !item.eligible;
        itemsWrap.appendChild(
          el("div", { className: "check" }, [
            checkbox,
            el("span", { text: `${item.name} — ${item.remaining} eligible` }),
            qty,
          ])
        );
      });
      form.appendChild(itemsWrap);
      form.appendChild(
        el("label", { className: "field" }, [
          el("span", { text: "Request type" }),
          el("select", { attrs: { id: "returnType" } }, [
            el("option", { text: "Return with refund", attrs: { value: "RETURN" } }),
            el("option", { text: "Exchange", attrs: { value: "EXCHANGE" } }),
          ]),
        ])
      );
      form.appendChild(
        el("label", { className: "field" }, [
          el("span", { text: "Reason" }),
          el("select", { attrs: { id: "returnReason" } }, [
            "Wrong size delivered", "Item arrived damaged", "Changed my mind",
            "Colour does not match the description", "Received the wrong item",
          ].map((reason) => el("option", { text: reason, attrs: { value: reason } }))),
        ])
      );
      form.appendChild(
        el("label", { className: "field" }, [
          el("span", { text: "Pickup slot (optional)" }),
          el("input", { attrs: { type: "datetime-local", id: "returnPickup" } }),
        ])
      );
      form.appendChild(
        el("button", { className: "btn btn-primary", text: "Submit request", attrs: { type: "submit" } })
      );
      form.addEventListener("submit", submitReturn);
      body.appendChild(form);
      body.dataset.orderId = orderId;
    } catch (error) {
      clear(body);
      body.appendChild(el("p", { text: error.message }));
    }
  }

  async function submitReturn(event) {
    event.preventDefault();
    const orderId = $("#returnBody").dataset.orderId;
    const selected = $$("#returnForm input[type=checkbox]:checked");
    if (!selected.length) { toast("Select at least one eligible item", "error"); return; }
    const items = selected.map((checkbox) => {
      const qty = checkbox.parentElement.querySelector(".qty-input");
      return { order_item_id: checkbox.value, quantity: Math.max(1, Number(qty.value) || 1) };
    });
    const pickupValue = $("#returnPickup").value;
    const body = {
      order_id: orderId,
      type: $("#returnType").value,
      reason: $("#returnReason").value,
      items,
      pickup_slot: pickupValue ? new Date(pickupValue).toISOString() : null,
      idempotency_key: window.crypto && window.crypto.randomUUID ? window.crypto.randomUUID() : String(Date.now()),
    };
    try {
      const result = await api("/api/returns", { method: "POST", body });
      closeModal("returnModal");
      toast(result.message || `Request ${result.return_number} created`);
    } catch (error) {
      toast(error.message, "error");
    }
  }

  // ------------------------------------------------------------------ //
  // Support tickets
  // ------------------------------------------------------------------ //
  function openTicket(prefill = {}) {
    if (!state.customer) { openLogin(); return; }
    if (prefill.category) $("#ticketCategory").value = prefill.category;
    $("#ticketSubject").value = prefill.subject || "";
    $("#ticketMessage").value = prefill.message || "";
    $("#ticketForm").dataset.orderId = prefill.order_id || "";
    openModal("ticketModal");
  }

  // Admin responses are stored on the ticket; this view is where the customer
  // reads them again, and where they can follow up on the same ticket.
  const THREAD_RE = /\n\n--- (Follow-up|Support) · ([^\n]+) ---\n/;

  function ticketThread(message) {
    const parts = String(message || "").split(THREAD_RE);
    const entries = [{ kind: "you", at: null, text: parts[0] }];
    for (let index = 1; index < parts.length; index += 3) {
      entries.push({
        kind: parts[index] === "Support" ? "support" : "you",
        at: parts[index + 1],
        text: parts[index + 2] || "",
      });
    }
    return entries;
  }

  function ticketCard(ticket) {
    const thread = el("div", { className: "ticket-thread" });
    ticketThread(ticket.message).forEach((entry) => {
      const support = entry.kind === "support";
      thread.appendChild(el("div", { className: `thread-entry${support ? " thread-admin" : ""}` }, [
        el("div", {
          className: "thread-meta",
          text: support
            ? `ShopRAG-AI support · ${entry.at}`
            : entry.at ? `You · follow-up ${entry.at}` : `You · ${when(ticket.created_at)}`,
        }),
        el("div", { className: "thread-text", text: entry.text }),
      ]));
    });
    if (ticket.admin_response) {
      thread.appendChild(el("div", { className: "thread-entry thread-admin" }, [
        el("div", { className: "thread-meta", text: `ShopRAG-AI support · ${when(ticket.responded_at)}` }),
        el("div", { className: "thread-text", text: ticket.admin_response }),
      ]));
    }

    const input = el("textarea", {
      attrs: { rows: "2", maxlength: "4000", placeholder: "Ask again about this ticket…", "aria-label": `Follow up on ${ticket.ticket_number}` },
    });
    const form = el("form", { className: "ticket-reply" }, [
      input,
      el("button", { className: "btn btn-primary btn-sm", text: "Send follow-up", attrs: { type: "submit" } }),
    ]);
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const message = input.value.trim();
      if (message.length < 5) { toast("Add a little more detail first", "error"); return; }
      try {
        const result = await api(`/api/support/tickets/${ticket.id}/reply`, {
          method: "POST", body: { message },
        });
        toast(`Follow-up added to ${result.ticket_number}`);
        openTickets(result.ticket_number);
      } catch (error) { toast(error.message, "error"); }
    });

    return el("div", {
      className: "ticket-item",
      attrs: { "data-ticket": ticket.ticket_number },
    }, [
      el("div", { className: "ticket-head" }, [
        el("strong", { text: `${ticket.ticket_number} · ${ticket.subject}` }),
        statusPill(ticket.status),
      ]),
      thread,
      form,
    ]);
  }

  async function openTickets(focusNumber = null) {
    if (!state.customer) { openLogin(); return; }
    const body = $("#ticketsBody");
    clear(body);
    body.appendChild(el("p", { className: "muted", text: "Loading your tickets…" }));
    openModal("ticketsModal");
    try {
      const result = await api("/api/support/tickets?page=1&page_size=25");
      clear(body);
      if (!result.items.length) {
        body.appendChild(el("p", { className: "empty", text: "No tickets yet. Ask the assistant or use “Create a support ticket” in the chat." }));
        return;
      }
      let target = null;
      result.items.forEach((ticket) => {
        const card = ticketCard(ticket);
        if (focusNumber && ticket.ticket_number === focusNumber) target = card;
        body.appendChild(card);
      });
      if (target) target.scrollIntoView({ block: "nearest" });
    } catch (error) {
      clear(body);
      body.appendChild(el("p", { className: "muted", text: `Could not load your tickets: ${error.message}` }));
    }
  }

  async function submitTicket(event) {
    event.preventDefault();
    const orderId = $("#ticketForm").dataset.orderId;
    try {
      const result = await api("/api/support/tickets", {
        method: "POST",
        body: {
          category: $("#ticketCategory").value,
          subject: $("#ticketSubject").value.trim(),
          message: $("#ticketMessage").value.trim(),
          order_id: orderId || null,
        },
      });
      closeModal("ticketModal");
      $("#ticketForm").reset();
      toast(`Ticket ${result.ticket_number} created`);
    } catch (error) {
      toast(error.message, "error");
    }
  }

  // ------------------------------------------------------------------ //
  // Chat
  // ------------------------------------------------------------------ //
  function openChat() {
    const panel = $("#chatPanel");
    if (!panel.hidden) return;
    panel.hidden = false;
    state.chatOpen = true;
    $("#chatLauncher").setAttribute("aria-expanded", "true");
    $("#chatLauncher").hidden = true;
    renderSuggestions();
    $("#chatInput").focus();
    if (state.customer) loadChatHistory();
  }

  function closeChat() {
    $("#chatPanel").hidden = true;
    state.chatOpen = false;
    $("#chatLauncher").hidden = false;
    $("#chatLauncher").setAttribute("aria-expanded", "false");
  }

  function renderSuggestions(items) {
    const wrap = $("#chatSuggestions");
    clear(wrap);
    const seen = new Set();
    const chips = [];
    const serverItems = Array.isArray(items) && items.length ? items : SUGGESTIONS;
    for (const raw of serverItems) {
      if (typeof raw !== "string") continue;
      const text = raw.trim();
      if (!text) continue;
      const key = text.toLowerCase();
      if (seen.has(key)) continue;
      seen.add(key);
      chips.push({ text, pinned: false });
      if (chips.length >= 4) break;
    }
    for (const raw of PINNED_QUESTIONS) {
      if (typeof raw !== "string") continue;
      const text = raw.trim();
      if (!text) continue;
      const key = text.toLowerCase();
      if (seen.has(key)) continue;
      seen.add(key);
      chips.push({ text, pinned: true });
    }
    chips.slice(0, 5).forEach(({ text, pinned }) => {
      wrap.appendChild(
        el("button", {
          className: pinned ? "suggestion suggestion-pinned" : "suggestion",
          text,
          attrs: { type: "button" },
          on: { click: () => sendChat(text) },
        })
      );
    });
  }

  async function copyText(container) {
    const value = container.innerText || "";
    try {
      await navigator.clipboard.writeText(value);
      toast("Copied");
    } catch (error) {
      toast("Copy is blocked by the browser", "error");
    }
  }

  function formatAnswer(text) {
    // Render plain answer text as paragraphs and real bullet lists.
    const fragment = document.createDocumentFragment();
    let list = null;
    String(text || "").split("\n").forEach((rawLine) => {
      const line = rawLine.trim();
      if (!line) {
        list = null;
        return;
      }
      const bullet = line.match(/^[-•*]\s+(.*)$/);
      if (bullet) {
        if (!list) {
          list = el("ul", { className: "answer-list" });
          fragment.appendChild(list);
        }
        list.appendChild(el("li", { text: bullet[1] }));
        return;
      }
      list = null;
      fragment.appendChild(el("p", { text: line }));
    });
    return fragment;
  }

  function addMessage(role, text, options = {}) {
    const isUser = role === "user";
    const row = el("div", { className: `msg msg-${isUser ? "user" : "bot"}` });
    const bubble = el("div", { className: "msg-bubble" });
    if (isUser) bubble.textContent = String(text ?? "");
    else bubble.appendChild(formatAnswer(text));
    row.appendChild(bubble);
    const meta = el("div", { className: "msg-meta" });
    const stamp = new Date().toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
    meta.appendChild(el("span", { text: stamp }));
    if (!isUser) {
      meta.appendChild(el("button", {
        className: "msg-copy", text: "Copy", attrs: { type: "button", "aria-label": "Copy this answer" },
        on: { click: () => copyText(bubble) },
      }));
    }
    if (options.retryMessage) {
      meta.appendChild(el("button", {
        className: "msg-retry", text: "Try again", attrs: { type: "button" },
        on: { click: () => sendChat(options.retryMessage) },
      }));
    }
    row.appendChild(meta);
    $("#chatMessages").appendChild(row);
    $("#chatMessages").scrollTop = $("#chatMessages").scrollHeight;
    return bubble;
  }

  function addTyping() {
    const row = el("div", { className: "msg msg-bot", attrs: { id: "typingRow" } });
    const bubble = el("div", { className: "msg-bubble" }, [
      el("span", { className: "typing" }, [el("span"), el("span"), el("span")]),
    ]);
    row.appendChild(bubble);
    $("#chatMessages").appendChild(row);
    $("#chatMessages").scrollTop = $("#chatMessages").scrollHeight;
  }

  function removeTyping() {
    const row = $("#typingRow");
    if (row) row.remove();
  }

  async function sendChat(text) {
    const message = (text || "").trim();
    if (!message) return;
    if (!state.customer) {
      state.pendingChatLogin = true;
      openLogin();
      return;
    }
    addMessage("user", message);
    $("#chatInput").value = "";
    addTyping();
    try {
      const response = await api("/api/chat/message", {
        method: "POST",
        body: { message, session_id: state.chatSessionId },
      });
      state.chatSessionId = response.session_id;
      removeTyping();
      const bubble = addMessage("bot", response.answer);
      if (response.cards && response.cards.length) renderCards(bubble, response.cards);
      if (response.actions && response.actions.length) renderActions(bubble, response.actions);
      if (response.suggested_questions && response.suggested_questions.length) {
        renderSuggestions(response.suggested_questions);
      }
      $("#chatMessages").scrollTop = $("#chatMessages").scrollHeight;
    } catch (error) {
      removeTyping();
      if (error.status === 401) {
        state.pendingChatLogin = true;
        openLogin();
        return;
      }
      addMessage("bot", `Sorry — ${error.message}`, { retryMessage: message });
    }
  }

  async function loadChatHistory() {
    try {
      const history = await api("/api/chat/history");
      if (!history.messages.length) return;
      state.chatSessionId = history.session_id;
      $("#chatMessages").replaceChildren();
      history.messages.forEach((message) => {
        if (message.role === "system") return;
        const bubble = addMessage(message.role === "user" ? "user" : "bot", message.text);
        if (message.role !== "user" && message.cards) renderCards(bubble, message.cards);
      });
    } catch (error) {
      if (error.status !== 404) console.warn(error.message);
    }
  }

  function cardShell(title, lines) {
    const card = el("div", { className: "chat-card" });
    if (title) card.appendChild(el("div", { className: "card-title", text: title }));
    (lines || []).forEach((line) => { if (line) card.appendChild(el("div", { text: line })); });
    return card;
  }

  function renderCards(bubble, cards) {
    const wrap = el("div", { className: "chat-cards" });
    cards.forEach((card) => {
      const data = card.data || {};
      if (card.type === "order") {
        const node = cardShell(data.order_number, [
          data.status_label,
          `${data.total_display} · ${data.item_count} item(s)`,
          (data.item_preview || []).join(", "),
        ]);
        if (data.id) {
          const actions = el("div", { className: "chat-actions" });
          actions.appendChild(el("button", {
            className: "btn btn-secondary btn-sm", text: "View order", attrs: { type: "button" },
            on: { click: () => openOrder(data.id) },
          }));
          node.appendChild(actions);
        }
        wrap.appendChild(node);
      } else if (card.type === "tracking") {
        const node = cardShell(`Tracking · ${data.tracking_number || ""}`, [
          `${data.carrier || ""} · ${(data.status || "").replace(/_/g, " ")}`,
          data.eta ? `ETA ${dateOnly(data.eta)} (estimate)` : "No ETA recorded",
          data.delay_reason ? `Delay: ${data.delay_reason}` : null,
        ]);
        const timeline = el("ul");
        (data.events || []).slice(-5).forEach((event) => {
          timeline.appendChild(el("li", { text: `${event.status.replace(/_/g, " ")} · ${when(event.occurred_at)}` }));
        });
        node.appendChild(timeline);
        wrap.appendChild(node);
      } else if (card.type === "payment") {
        wrap.appendChild(cardShell(`Payment · ${data.method}`, [
          `${data.status} · ${data.amount_display}`,
          data.provider_reference ? `Reference: ${data.provider_reference}` : null,
          data.failure_reason ? `Failure: ${data.failure_reason}` : null,
        ]));
      } else if (card.type === "refund") {
        wrap.appendChild(cardShell(`Refund ${data.refund_number}`, [
          `${data.status} · ${data.amount_display}`,
          data.reference ? `Provider reference: ${data.reference}` : "Provider reference pending",
          `Estimated ${data.estimated_business_days} business days after approval`,
        ]));
      } else if (card.type === "product") {
        const node = cardShell(data.name, [
          `${data.price_display} · ${data.in_stock ? "in stock (" + data.total_available + ")" : "out of stock"}`,
          (data.variants || []).map((variant) => `${variant.size}/${variant.color}`).join(", "),
        ]);
        wrap.appendChild(node);
      } else if (card.type === "cancellation_preview") {
        const node = cardShell(`Cancellation · ${data.order_number}`, [
          data.eligible ? "Eligible before dispatch" : data.reason,
        ]);
        const list = el("ul");
        (data.consequences || []).forEach((line) => list.appendChild(el("li", { text: line })));
        node.appendChild(list);
        wrap.appendChild(node);
      } else if (card.type === "return_eligibility") {
        const node = cardShell(`Return eligibility · ${data.order_number}`, [
          `Window: ${data.window_days} days from delivery`,
          data.reason || null,
        ]);
        const list = el("ul");
        (data.items || []).forEach((item) => {
          list.appendChild(el("li", { text: `${item.name} — ${item.eligible ? item.remaining + " eligible" : "not eligible"}` }));
        });
        node.appendChild(list);
        wrap.appendChild(node);
      } else if (card.type === "return") {
        wrap.appendChild(cardShell(`Return ${data.return_number}`, [
          `${data.type} · ${data.status}`,
          data.pickup_slot ? `Pickup ${when(data.pickup_slot)}` : null,
        ]));
      } else if (card.type === "sources") {
        return; // rendered by renderSources
      }
    });
    if (wrap.childElementCount) bubble.appendChild(wrap);
  }

  function renderSources(bubble, sources) {
    const wrap = el("div", { className: "source-list" });
    const single = sources.length === 1;
    sources.forEach((source, index) => {
      const where = `${source.document}${source.page ? ", page " + source.page : ""}`;
      const item = el("div", { className: "source-item" }, [
        el("div", { text: single ? `Source: ${where}` : `[${index + 1}] ${where}` }),
      ]);
      wrap.appendChild(item);
    });
    bubble.appendChild(wrap);
  }

  function renderActions(bubble, actions) {
    const wrap = el("div", { className: "chat-actions" });
    actions.forEach((action) => {
      const label = action.label || action.type;
      const button = el("button", {
        className: "btn btn-secondary btn-sm", text: label, attrs: { type: "button" },
      });
      button.addEventListener("click", () => {
        if (action.type === "open_order") openOrder(action.order_id);
        else if (action.type === "cancel_order") startCancel(action.order_id, action.confirmation_token, action.consequences);
        else if (action.type === "open_return") openReturn(action.order_id);
        else if (action.type === "create_ticket") openTicket(action);
        else if (action.type === "view_product") openProductInCatalog(action.product_name);
        else toast("This action is not available in the demo UI.", "error");
      });
      wrap.appendChild(button);
    });
    bubble.appendChild(wrap);
  }

  // ------------------------------------------------------------------ //
  // Wiring
  // ------------------------------------------------------------------ //
  function bind() {
    bindModals();
    $("#loginBtn").addEventListener("click", openLogin);
    $("#loginForm").addEventListener("submit", submitLogin);
    $("#otpForm").addEventListener("submit", submitOtp);
    $("#otpBack").addEventListener("click", openLogin);
    $("#logoutBtn").addEventListener("click", () => openModal("logoutModal"));
    $("#logoutConfirm").addEventListener("click", logout);
    $("#profileAvatar").addEventListener("click", openProfile);
    $("#userName").addEventListener("click", openProfile);
    if ($("#ordersBtn")) $("#ordersBtn").addEventListener("click", openOrders);
    $("#ticketsBtn").addEventListener("click", () => openTickets());
    $("#notifBtn").addEventListener("click", () => {
      $("#notifPanel").hidden = !$("#notifPanel").hidden;
      loadNotifications();
    });
    $("#notifClose").addEventListener("click", () => { $("#notifPanel").hidden = true; });

    $$("[data-scroll]").forEach((button) => {
      button.addEventListener("click", () => {
        const target = document.getElementById(button.dataset.scroll);
        if (target) target.scrollIntoView({ behavior: "smooth", block: "start" });
      });
    });

    $("#filterForm").addEventListener("submit", (event) => {
      event.preventDefault();
      loadProducts(1);
    });
    $("#filterReset").addEventListener("click", () => {
      $("#filterForm").reset();
      loadProducts(1);
    });

    $("#chatLauncher").addEventListener("click", openChat);
    $("#heroChatBtn").addEventListener("click", openChat);
    $("#chatClose").addEventListener("click", closeChat);
    $("#chatForm").addEventListener("submit", (event) => {
      event.preventDefault();
      sendChat($("#chatInput").value);
    });
    $("#chatInput").addEventListener("keydown", (event) => {
      if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();
        sendChat($("#chatInput").value);
      }
    });

    $("#cancelAcknowledge").addEventListener("change", (event) => {
      $("#cancelConfirm").disabled = !event.target.checked;
    });
    $("#cancelConfirm").addEventListener("click", confirmCancel);
    $("#ticketForm").addEventListener("submit", submitTicket);
  }

  // Small public API for the page shell in store.js.
  window.ShopAssist = {
    openOrder,
    openChat,
    closeChat,
    sendChat,
    openLogin,
    openTickets,
    openProductInCatalog,
    openProfile,
    loadProducts,
    filtersFromForm,
    getCustomer: () => state.customer,
    toast,
    when,
    el,
    clear,
    statusPill,
    api,
  };

  document.addEventListener("DOMContentLoaded", () => {
    bind();
    loadProducts(1);
    loadMe();
  });
})();
