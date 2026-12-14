/* ShopRAG-AI storefront shell — views, catalogue extras, product detail.
   Runs after app.js. Uses window.ShopAssist for shared helpers. */
(() => {
  "use strict";

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

  const VIEWS = ["home", "products", "categories", "assistant", "orders", "cart", "profile"];
  const AUTH_VIEWS = new Set(["orders", "profile"]);
  let currentView = "home";
  let featured = [];
  let categories = [];

  const SA = () => window.ShopAssist || null;
  const api = (path) => (SA() ? SA().api(path) : Promise.reject(new Error("App not ready")));

  function el(tag, className, text, children) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (Array.isArray(text)) {
      children = text;
      text = undefined;
    }
    if (text !== undefined && text !== null) node.textContent = String(text);
    (children || []).forEach((child) => child && node.appendChild(child));
    return node;
  }

  function statusPill(status) {
    const safe = String(status || "").replace(/[^A-Z_]/gi, "").toLowerCase();
    const node = el("span", `status-pill status-${safe}`, status);
    return node;
  }

  // ---------------------------------------------------------------- //
  // Views
  // ---------------------------------------------------------------- //
  function setActive(name) {
    $$("[data-view]").forEach((node) => {
      node.classList.toggle("is-active", node.dataset.view === name && node.classList.contains("nav-item"));
    });
    $$(".m-nav-item").forEach((node) => node.classList.toggle("is-active", node.dataset.view === name));
  }

  function showView(name) {
    if (!VIEWS.includes(name)) name = "home";
    const app = SA();
    if (AUTH_VIEWS.has(name) && app && !app.getCustomer()) {
      app.openLogin();
      return;
    }
    currentView = name;
    VIEWS.forEach((view) => {
      const section = document.getElementById(`view-${view}`);
      if (section) section.hidden = view !== name;
    });
    setActive(name);
    closeMobileNav();
    window.scrollTo({ top: 0, behavior: "smooth" });
    if (name === "orders") loadOrdersView();
    if (name === "profile") loadProfileView();
    if (name === "categories") {
      if (categories.length) renderCategories();
      else loadCategories();
    }
    if (name === "home" && !featured.length) loadFeatured();
  }

  if (!window.ShopStore) window.ShopStore = { showView };

  // ---------------------------------------------------------------- //
  // Mobile menu
  // ---------------------------------------------------------------- //
  function closeMobileNav() {
    const wrap = $("#mobileNavWrap");
    const toggle = $("#menuToggle");
    if (wrap) wrap.hidden = true;
    if (toggle) {
      toggle.setAttribute("aria-expanded", "false");
      toggle.setAttribute("aria-label", "Open menu");
    }
  }

  function bindMenu() {
    const toggle = $("#menuToggle");
    const wrap = $("#mobileNavWrap");
    if (!toggle || !wrap) return;
    toggle.addEventListener("click", () => {
      const open = wrap.hidden;
      wrap.hidden = !open;
      toggle.setAttribute("aria-expanded", String(open));
      toggle.setAttribute("aria-label", open ? "Close menu" : "Open menu");
    });
  }

  // ---------------------------------------------------------------- //
  // Home: featured products + stats
  // ---------------------------------------------------------------- //
  function productMedia(product, className) {
    if (product.image_url) {
      const img = el("img", className);
      img.src = product.image_url;
      img.alt = product.name;
      img.loading = "lazy";
      img.addEventListener("error", () => {
        img.replaceWith(el("div", className === "product-img" ? "product-emoji" : "product-emoji", product.image_emoji || "📦"));
      }, { once: true });
      return img;
    }
    return el("div", "product-emoji", product.image_emoji || "📦");
  }

  function renderFeatured() {
    const grid = $("#featuredGrid");
    if (!grid) return;
    grid.replaceChildren();
    featured.slice(0, 4).forEach((product) => {
      const card = el("article", "product-card", null, [
        productMedia(product),
        el("div", "product-cat", product.category),
        el("div", "product-name", product.name),
        el("div", "product-price", product.price_display),
        el("div", product.in_stock ? "product-stock stock-in" : "product-stock stock-out",
          product.in_stock ? `In stock · ${product.total_available} units` : "Out of stock"),
        el("div", "card-actions", null, [
          el("button", "btn btn-ghost btn-sm", "Details"),
          el("button", "btn btn-secondary btn-sm", "Ask AI"),
        ]),
      ]);
      const buttons = card.querySelectorAll("button");
      buttons[0].type = "button";
      buttons[1].type = "button";
      buttons[0].addEventListener("click", (event) => { event.stopPropagation(); openProduct(product); });
      buttons[1].addEventListener("click", (event) => {
        event.stopPropagation();
        if (SA()) { SA().openChat(); SA().sendChat(`Is "${product.name}" in stock?`); }
      });
      card.addEventListener("click", () => openProduct(product));
      grid.appendChild(card);
    });
  }

  async function loadFeatured() {
    try {
      const result = await api("/api/products?page=1&page_size=4");
      featured = result.items || [];
      categories = (result.categories || []).slice();
      renderFeatured();
      renderCategories();
      const statProducts = $("#statProducts");
      if (statProducts && result.meta) statProducts.textContent = String(result.meta.total);
      const statCategories = $("#statCategories");
      if (statCategories && categories.length) statCategories.textContent = String(categories.length);
    } catch (error) {
      const grid = $("#featuredGrid");
      if (grid) grid.appendChild(el("p", "empty", "Could not load featured products."));
    }
  }

  // ---------------------------------------------------------------- //
  // Categories
  // ---------------------------------------------------------------- //
  function renderCategories() {
    const grid = $("#categoryGrid");
    if (!grid) return;
    grid.replaceChildren();
    categories.forEach((category) => {
      const card = el("button", "category-card", null, [
        el("strong", null, category),
        el("span", null, "Browse this category"),
      ]);
      card.type = "button";
      card.addEventListener("click", () => {
        const select = $("#filterCategory");
        if (select) select.value = category;
        showView("products");
        if (SA()) SA().loadProducts(1);
      });
      grid.appendChild(card);
    });
  }

  async function loadCategories() {
    try {
      const result = await api("/api/products?page=1&page_size=1");
      categories = result.categories || [];
      renderCategories();
    } catch (error) {
      const grid = $("#categoryGrid");
      if (grid) grid.appendChild(el("p", "empty", "Could not load categories."));
    }
  }

  // ---------------------------------------------------------------- //
  // Product detail
  // ---------------------------------------------------------------- //
  function openProduct(product) {
    if (!product) return;
    const body = $("#productBody");
    if (!body) return;
    const title = $("#productTitle");
    if (title) title.textContent = product.name;
    body.replaceChildren();

    const specs = el("div", "spec-list");
    const addSpec = (label, value) => {
      if (!value) return;
      specs.appendChild(el("div", "spec-row", null, [el("span", null, label), el("span", null, value)]));
    };
    addSpec("Category", product.category);
    addSpec("Price", product.price_display);
    addSpec("Stock", product.in_stock ? `${product.total_available} units available` : "Out of stock");
    addSpec("Return policy", product.is_returnable ? "Returnable within 7 days of delivery" : "Not returnable");
    const sizes = Array.from(new Set((product.variants || []).map((variant) => variant.size)));
    const colors = Array.from(new Set((product.variants || []).map((variant) => variant.color)));
    addSpec("Sizes", sizes.join(", "));
    addSpec("Colours", colors.join(", "));

    const actions = el("div", "hero-actions");
    const ask = el("button", "btn btn-primary", "Ask AI about this product");
    ask.type = "button";
    ask.addEventListener("click", () => {
      document.getElementById("productModal").hidden = true;
      if (SA()) { SA().openChat(); SA().sendChat(`Is "${product.name}" in stock?`); }
    });
    const find = el("button", "btn btn-secondary", "Find in catalogue");
    find.type = "button";
    find.addEventListener("click", () => {
      document.getElementById("productModal").hidden = true;
      if (SA()) SA().openProductInCatalog(product.name);
    });
    actions.append(ask, find);

    body.appendChild(el("div", "product-detail", null, [
      el("div", "product-detail-media", null, [productMedia(product)]),
      el("div", null, [
        el("div", "product-detail-cat", product.category),
        el("h3", null, product.name),
        el("p", "product-detail-price", product.price_display),
        el("p", "product-detail-desc", product.description || "No description in the catalogue."),
        specs,
        actions,
      ]),
    ]));

    const modal = document.getElementById("productModal");
    if (modal) {
      modal.hidden = false;
      const focusable = modal.querySelector("button");
      if (focusable) window.setTimeout(() => focusable.focus(), 30);
    }
  }

  // ---------------------------------------------------------------- //
  // Orders view
  // ---------------------------------------------------------------- //
  async function loadOrdersView() {
    const body = $("#ordersViewBody");
    if (!body) return;
    body.replaceChildren(el("p", "muted", "Loading orders…"));
    try {
      const result = await api("/api/orders?page=1&page_size=20");
      body.replaceChildren();
      if (!result.items.length) {
        body.appendChild(el("p", "empty", "No orders on this account yet."));
        return;
      }
      const list = el("div", "order-list");
      result.items.forEach((order) => {
        const row = el("button", "order-row", null, [
          el("div", "order-row-main", null, [
            el("span", "order-number", order.order_number),
            el("span", "order-meta", `${order.item_count} item(s) · ${order.total_display} · ${new Date(order.placed_at).toLocaleDateString()}`),
            el("span", "order-meta", (order.item_preview || []).join(", ")),
          ]),
          statusPill(order.status),
        ]);
        row.type = "button";
        row.addEventListener("click", () => { if (SA()) SA().openOrder(order.id); });
        list.appendChild(row);
      });
      body.appendChild(list);
    } catch (error) {
      body.replaceChildren(el("p", "empty", error.message || "Could not load orders."));
    }
  }

  // ---------------------------------------------------------------- //
  // Profile view
  // ---------------------------------------------------------------- //
  function detailBlock(title, lines) {
    const block = el("div", "detail-block", null, [el("h4", null, title)]);
    (lines || []).forEach((line) => {
      if (line === null || line === undefined) return;
      block.appendChild(el("p", null, line));
    });
    return block;
  }

  async function loadProfileView() {
    const body = $("#profileViewBody");
    if (!body) return;
    body.replaceChildren(el("p", "muted", "Loading your profile…"));
    try {
      const profile = await api("/api/auth/profile");
      const grid = el("div", "detail-grid", null, [
        detailBlock("Full name", [profile.full_name]),
        detailBlock("Email", [profile.email]),
        detailBlock("Phone", [profile.phone || "Not provided"]),
        detailBlock("Account", [profile.role === "admin" ? "Administrator" : "Customer", profile.is_active ? "Active" : "Inactive"]),
        detailBlock("Member since", [SA() ? SA().when(profile.created_at) : profile.created_at]),
        detailBlock("Last sign in", [profile.last_login_at ? (SA() ? SA().when(profile.last_login_at) : profile.last_login_at) : "Not available"]),
      ]);
      body.replaceChildren(grid);

      body.appendChild(el("h3", null, "Saved addresses"));
      if (!profile.addresses || !profile.addresses.length) {
        body.appendChild(el("p", "muted", "No saved addresses on this account."));
      } else {
        const addresses = el("div", "detail-grid");
        profile.addresses.forEach((address) => {
          const lines = [address.line1, address.line2, `${address.city}, ${address.state} ${address.postal_code}`, address.country];
          if (address.phone) lines.push(`Phone: ${address.phone}`);
          if (address.is_default) lines.unshift("Default address");
          addresses.appendChild(detailBlock(address.label, lines));
        });
        body.appendChild(addresses);
      }

      body.appendChild(el("h3", null, "Support"));
      const button = el("button", "btn btn-ghost", "My support tickets");
      button.type = "button";
      button.addEventListener("click", () => { if (SA()) SA().openTickets(); });
      body.appendChild(button);
    } catch (error) {
      body.replaceChildren(el("p", "empty", error.message || "Could not load your profile."));
    }
  }

  // ---------------------------------------------------------------- //
  // Sorting (this page only)
  // ---------------------------------------------------------------- //
  function bindSort() {
    const select = $("#sortSelect");
    if (!select) return;
    select.addEventListener("change", () => {
      const grid = $("#productGrid");
      const products = (window.ShopAssistProducts || []).slice();
      if (!grid || !products.length) return;
      const mode = select.value;
      if (mode === "price-asc") products.sort((a, b) => a.price_minor - b.price_minor);
      if (mode === "price-desc") products.sort((a, b) => b.price_minor - a.price_minor);
      if (mode === "name-asc") products.sort((a, b) => a.name.localeCompare(b.name));
      const byId = new Map(products.map((product) => [product.id, product]));
      const cards = new Map(
        Array.from(grid.querySelectorAll("[data-product-id]")).map((card) => [card.dataset.productId, card])
      );
      grid.replaceChildren();
      products.forEach((product) => {
        const card = cards.get(product.id);
        if (card) grid.appendChild(card);
      });
      if (!grid.childElementCount) {
        byId.forEach((product) => {
          const card = document.querySelector(`[data-product-id="${product.id}"]`);
          if (card) grid.appendChild(card);
        });
      }
    });
  }

  // ---------------------------------------------------------------- //
  // Wiring
  // ---------------------------------------------------------------- //
  function bind() {
    bindMenu();
    bindSort();

    document.addEventListener("click", (event) => {
      const target = event.target.closest("[data-view]");
      if (!target) return;
      if (target.tagName === "A" && target.getAttribute("href") && target.dataset.view === "home") {
        event.preventDefault();
      }
      showView(target.dataset.view);
    });

    document.addEventListener("shop:product", (event) => openProduct(event.detail && event.detail.product));

    const assistantOpen = $("#assistantOpenBtn");
    if (assistantOpen) assistantOpen.addEventListener("click", () => { if (SA()) SA().openChat(); });

    const refresh = $("#ordersRefresh");
    if (refresh) refresh.addEventListener("click", loadOrdersView);

    $$("[data-demo-email]").forEach((chip) => {
      chip.addEventListener("click", () => {
        const email = $("#loginEmail");
        if (email) {
          email.value = chip.dataset.demoEmail;
          email.focus();
        }
      });
    });

    // Signing out while on a private view goes back home.
    const logoutConfirm = $("#logoutConfirm");
    if (logoutConfirm) {
      logoutConfirm.addEventListener("click", () => {
        window.setTimeout(() => {
          if (AUTH_VIEWS.has(currentView)) showView("home");
        }, 50);
      });
    }

    const loginBtn = $("#loginBtn");
    if (loginBtn) loginBtn.addEventListener("click", () => showView("home"));
  }

  document.addEventListener("DOMContentLoaded", () => {
    bind();
    loadFeatured();
    // If the page was opened with a hash on a hidden view, show it.
    if (window.location.hash === "#catalog") showView("products");
  });
})();
