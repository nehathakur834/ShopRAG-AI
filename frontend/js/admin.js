/* ShopRAG-AI — admin dashboard. */
(() => {
  "use strict";

  const $ = (selector) => document.querySelector(selector);
  const $$ = (selector) => Array.from(document.querySelectorAll(selector));

  const state = {
    admin: null,
    adminToken: null,
    challengeId: null,
    orders: [],
    statusById: {},
  };

  function el(tag, options = {}, children = []) {
    const node = document.createElement(tag);
    if (options.className) node.className = options.className;
    if (options.text !== undefined) node.textContent = String(options.text);
    if (options.attrs) Object.entries(options.attrs).forEach(([key, value]) => {
      if (value !== null && value !== undefined) node.setAttribute(key, value);
    });
    if (options.on) Object.entries(options.on).forEach(([event, handler]) => node.addEventListener(event, handler));
    (Array.isArray(children) ? children : [children]).forEach((child) => {
      if (child === null || child === undefined) return;
      node.appendChild(typeof child === "string" ? document.createTextNode(child) : child);
    });
    return node;
  }

  function clear(node) { while (node.firstChild) node.removeChild(node.firstChild); }

  function toast(message, variant = "info") {
    const node = el("div", { className: "toast" + (variant === "error" ? " toast-error" : ""), text: message });
    $("#toasts").appendChild(node);
    window.setTimeout(() => node.remove(), 5000);
  }

  function when(value) {
    if (!value) return "—";
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleString();
  }

  function getCookie(name) {
    return document.cookie.split("; ").filter((row) => row.startsWith(name + "="))
      .map((row) => decodeURIComponent(row.split("=").slice(1).join("=")))[0] || "";
  }

  async function api(path, options = {}) {
    const method = options.method || "GET";
    const headers = Object.assign({ Accept: "application/json" }, options.headers || {});
    // Keep admin API calls tied to the admin tab's login. The storefront and
    // admin page otherwise share the same browser cookie across tabs.
    if (state.adminToken) headers.Authorization = `Bearer ${state.adminToken}`;
    const init = { method, credentials: "same-origin", headers };
    if (options.body instanceof FormData) {
      init.body = options.body;
    } else if (options.body !== undefined) {
      headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(options.body);
    }
    if (method !== "GET") {
      const csrf = getCookie("sa_csrf");
      if (csrf) headers["X-CSRF-Token"] = csrf;
    }
    const response = await fetch(path, init);
    let data = null;
    try { data = await response.json(); } catch { /* empty */ }
    if (!response.ok) {
      const error = new Error((data && data.error && data.error.message) || `Request failed (${response.status})`);
      error.status = response.status;
      error.code = data && data.error && data.error.code;
      if (error.code === "admin_required") {
        error.message = "Admin session changed. Sign in as admin and retry.";
        if (state.admin) {
          state.admin = null;
          state.adminToken = null;
          $("#adminGate").hidden = false;
          $("#adminContent").hidden = true;
          $("#adminChip").hidden = true;
          $("#adminLoginBtn").hidden = false;
          openLogin();
        }
      }
      throw error;
    }
    return data;
  }

  function openModal(id) { const node = document.getElementById(id); if (node) node.hidden = false; }
  function closeModal(id) { const node = document.getElementById(id); if (node) node.hidden = true; }

  function bindModals() {
    $$("[data-close]").forEach((button) => button.addEventListener("click", () => closeModal(button.dataset.close)));
    $$(".modal-backdrop").forEach((backdrop) => backdrop.addEventListener("click", (event) => {
      if (event.target === backdrop) backdrop.hidden = true;
    }));
  }

  // ------------------------------------------------------------------ //
  async function checkSession() {
    try {
      const me = await api("/api/auth/me");
      if (me.customer.role !== "admin") {
        toast("This account is not an administrator", "error");
        return;
      }
      state.admin = me.customer;
      signedIn();
    } catch (error) {
      if (error.status !== 401) console.warn(error.message);
    }
  }

  function signedIn() {
    $("#adminGate").hidden = true;
    $("#adminContent").hidden = false;
    $("#adminChip").hidden = false;
    $("#adminLoginBtn").hidden = true;
    $("#adminName").textContent = state.admin.full_name;
    refreshDashboard();
    loadDocuments();
    loadTickets();
    loadOrderOptions();
  }

  async function signOut() {
    try { await api("/api/auth/logout", { method: "POST" }); } catch { /* ignore */ }
    state.admin = null;
    state.adminToken = null;
    $("#adminGate").hidden = false;
    $("#adminContent").hidden = true;
    $("#adminChip").hidden = true;
    $("#adminLoginBtn").hidden = false;
  }

  async function goToStorefront(event) {
    event.preventDefault();
    const destination = event.currentTarget.href;
    try {
      // If the admin tab has its own bearer session, revoke that session.
      // Otherwise inspect the shared cookie first so a customer session in
      // another tab is not accidentally signed out.
      if (state.adminToken) {
        await api("/api/auth/logout", { method: "POST" });
        state.adminToken = null;
      } else {
        const me = await api("/api/auth/me");
        if (me.customer.role === "admin") {
          await api("/api/auth/logout", { method: "POST" });
        }
      }
    } catch { /* Continue to the storefront even if the session already expired. */ }
    window.location.assign(destination);
  }

  function openLogin() {
    $("#adminLoginForm").hidden = false;
    $("#adminOtpForm").hidden = true;
    openModal("adminLoginModal");
  }

  async function submitLogin(event) {
    event.preventDefault();
    try {
      const result = await api("/api/auth/login", { method: "POST", body: { email: $("#adminEmail").value.trim() } });
      state.challengeId = result.challenge_id;
      $("#adminLoginForm").hidden = true;
      $("#adminOtpForm").hidden = false;
      $("#adminOtpMessage").textContent = result.demo_mode ? "Demo OTP is 123456 (prefilled)." : "Code issued.";
      if (result.demo_otp) $("#adminOtpCode").value = result.demo_otp;
    } catch (error) { toast(error.message, "error"); }
  }

  async function submitOtp(event) {
    event.preventDefault();
    try {
      const result = await api("/api/auth/verify-otp", {
        method: "POST",
        body: { challenge_id: state.challengeId, code: $("#adminOtpCode").value.trim() },
      });
      if (result.customer.role !== "admin") { toast("Not an administrator account", "error"); return; }
      state.admin = result.customer;
      state.adminToken = result.access_token;
      closeModal("adminLoginModal");
      signedIn();
    } catch (error) { toast(error.message, "error"); }
  }

  // ------------------------------------------------------------------ //
  async function refreshDashboard() {
    try {
      const dashboard = await api("/api/admin/dashboard");
      renderMetrics(dashboard.metrics);
      renderEvents(dashboard.recent_events);
      $("#activeChatsPill").textContent = `Active chats (${dashboard.metrics.active_chat_window_minutes} min): ${dashboard.metrics.active_chats}`;
      $("#adminUpdated").textContent = `Updated ${when(dashboard.generated_at)}`;
      const analytics = await api("/api/admin/chatbot/analytics?window_days=7");
      renderAnalytics(analytics);
      loadOrders();
      loadAfterSales();
    } catch (error) {
      toast(error.message, "error");
    }
  }

  function renderMetrics(metrics) {
    const wrap = $("#metrics");
    clear(wrap);
    const cards = [
      ["Total orders", metrics.total_orders, `${metrics.pending_orders} pre-dispatch`],
      ["Shipped", metrics.shipped_orders, "incl. out for delivery"],
      ["Delivered", metrics.delivered_orders, `${metrics.delayed_orders} delayed`],
      ["Active chats", metrics.active_chats, `last ${metrics.active_chat_window_minutes} min`],
      ["Queries", metrics.total_queries, `${metrics.unresolved_questions} unresolved`],
      ["Open tickets", metrics.open_tickets, `${metrics.total_customers} customers`],
      ["Delivered revenue", metrics.revenue_display, "seeded demo orders"],
      ["Low stock", metrics.low_stock_variants, `${metrics.total_products} products`],
    ];
    cards.forEach(([label, value, note]) => {
      wrap.appendChild(el("div", { className: "metric" }, [
        el("div", { className: "metric-label", text: label }),
        el("div", { className: "metric-value", text: value }),
        el("div", { className: "metric-note", text: note }),
      ]));
    });
  }

  function renderEvents(events) {
    const wrap = $("#recentEvents");
    clear(wrap);
    if (!events.length) { wrap.appendChild(el("p", { className: "muted", text: "No events yet." })); return; }
    events.forEach((event) => {
      wrap.appendChild(el("div", { className: "event-item" }, [
        el("div", { className: "event-type", text: event.event_type }),
        el("div", { text: event.detail || "" }),
        el("div", { className: "event-when", text: `${event.order_number || ""} · ${event.customer_email || ""} · ${when(event.created_at)}` }),
      ]));
    });
  }

  function renderAnalytics(analytics) {
    const wrap = $("#analyticsBody");
    clear(wrap);
    $("#analyticsWindow").textContent = `${analytics.window_days} days`;
    wrap.appendChild(el("p", {
      className: "muted",
      text: `${analytics.total_queries} queries · avg confidence ${analytics.avg_confidence} · ${analytics.unresolved_questions} unresolved · ${analytics.tickets_created} tickets`,
    }));
    const bars = el("div", { className: "analytics-bars" });
    const max = Math.max(1, ...analytics.by_intent.map((row) => row.count));
    analytics.by_intent.slice(0, 8).forEach((row) => {
      const bar = el("progress", {
        className: "bar-progress",
        attrs: { max: String(max), value: String(row.count), "aria-label": `${row.intent}: ${row.count}` },
      });
      bars.appendChild(el("div", { className: "bar-row" }, [
        el("span", { text: row.intent.replace(/_/g, " ") }),
        bar,
        el("span", { text: row.count }),
      ]));
    });
    if (!analytics.by_intent.length) bars.appendChild(el("p", { className: "muted", text: "No chat traffic in this window." }));
    wrap.appendChild(bars);
  }

  // ------------------------------------------------------------------ //
  async function loadOrders() {
    const params = new URLSearchParams({ page: "1", page_size: "50" });
    const search = $("#adminOrderSearch").value.trim();
    const status = $("#adminOrderStatus").value;
    if (search) params.set("search", search);
    if (status) params.set("status", status);
    try {
      const result = await api(`/api/admin/orders?${params.toString()}`);
      state.orders = result.items;
      const body = $("#adminOrdersBody");
      clear(body);
      result.items.forEach((order) => {
        body.appendChild(el("tr", {}, [
          el("td", { text: order.order_number }),
          el("td", { text: order.customer_email }),
          el("td", {}, [
            el("span", {
              className: `status-pill status-${String(order.status || "").toLowerCase()}`,
              text: order.status,
            }),
          ]),
          el("td", { text: order.total_display }),
          el("td", { text: order.tracking_number || "—" }),
          el("td", { text: when(order.placed_at) }),
        ]));
      });
      $("#adminOrdersMeta").textContent = `${result.meta.total} order(s) · page ${result.meta.page} of ${result.meta.total_pages}`;
      populateSimulateOrders(result.items);
    } catch (error) {
      toast(error.message, "error");
    }
  }

  function populateSimulateOrders(orders) {
    const select = $("#simulateOrder");
    clear(select);
    const shippable = orders.filter((order) => order.tracking_number);
    shippable.slice(0, 40).forEach((order) => {
      select.appendChild(el("option", {
        text: `${order.order_number} — ${order.status} — ${order.tracking_number}`,
        attrs: { value: order.id },
      }));
    });
    if (!shippable.length) {
      select.appendChild(el("option", { text: "No shipments yet", attrs: { value: "" } }));
    }
  }

  async function loadOrderOptions() {
    try {
      const result = await api("/api/admin/orders?page=1&page_size=100");
      populateSimulateOrders(result.items);
    } catch (error) { console.warn(error.message); }
  }

  async function simulate(event) {
    event.preventDefault();
    const orderId = $("#simulateOrder").value;
    if (!orderId) { toast("Choose an order with a shipment", "error"); return; }
    try {
      const result = await api("/api/admin/simulate/delivery", {
        method: "POST",
        body: {
          order_id: orderId,
          status: $("#simulateStatus").value,
          reason: $("#simulateReason").value.trim() || null,
          location: "Demo hub",
        },
      });
      $("#simulateResult").textContent = `${result.status}: ${result.order_number || ""} → ${result.shipment_status || ""} (${result.message || "pushed"})`;
      toast("Simulated update recorded and pushed");
      refreshDashboard();
    } catch (error) { toast(error.message, "error"); }
  }

  // ------------------------------------------------------------------ //
  async function loadDocuments() {
    try {
      const result = await api("/api/admin/documents");
      const wrap = $("#documentList");
      clear(wrap);
      result.items.forEach((doc) => {
        const row = el("div", { className: "doc-item" }, [
          el("div", {}, [
            el("strong", { text: doc.filename }),
          ]),
          doc.indexed_at
            ? el("div", { className: "doc-meta", text: `Last updated ${when(doc.indexed_at)}` })
            : null,
          doc.error ? el("div", { className: "doc-meta", text: `Error: ${doc.error}` }) : null,
        ]);
        row.appendChild(
          el("button", {
            className: "btn btn-ghost btn-sm", text: "Delete",
            attrs: { type: "button", "aria-label": `Delete ${doc.filename}` },
            on: { click: () => deleteDocument(doc) },
          })
        );
        wrap.appendChild(row);
      });
      $("#reindexAll").dataset.empty = result.items.length ? "0" : "1";
    } catch (error) { toast(error.message, "error"); }
  }

  async function deleteDocument(doc) {
    if (!window.confirm(`Delete ${doc.filename}? This action cannot be undone.`)) return;
    try {
      await api(`/api/admin/documents/${doc.id}`, { method: "DELETE" });
      toast("Document deleted");
      loadDocuments();
      refreshDashboard();
    } catch (error) { toast(error.message, "error"); }
  }

  async function upload(event) {
    event.preventDefault();
    const input = $("#uploadFile");
    if (!input.files.length) return;
    const form = new FormData();
    form.append("file", input.files[0]);
    try {
      const result = await api("/api/admin/documents/upload", { method: "POST", body: form });
      toast(result.deduplicated ? "This file was already uploaded" : "Upload accepted — indexing in background");
      input.value = "";
      loadDocuments();
      window.setTimeout(loadDocuments, 2500);
    } catch (error) { toast(error.message, "error"); }
  }

  async function reindexAll() {
    try {
      const result = await api("/api/admin/documents/reindex", { method: "POST", body: {} });
      toast(result.message || "Index rebuilt");
      loadDocuments();
    } catch (error) { toast(error.message, "error"); }
  }

  // ------------------------------------------------------------------ //
  async function loadAfterSales() {
    try {
      const [returns, refunds] = await Promise.all([
        api("/api/admin/returns?page=1&page_size=20"),
        api("/api/admin/refunds?page=1&page_size=20"),
      ]);
      renderReturns(returns.items);
      renderRefunds(refunds.items);
    } catch (error) { toast(error.message, "error"); }
  }

  function renderReturns(items) {
    const wrap = $("#returnList");
    if (!wrap) return;
    clear(wrap);
    const pending = items.filter((item) => item.reviewable);
    if (!pending.length) {
      wrap.appendChild(el("p", { className: "muted", text: "No returns awaiting review." }));
      return;
    }
    pending.forEach((ret) => {
      const row = el("div", { className: "doc-item" }, [
        el("div", {}, [
          el("strong", { text: `${ret.return_number} · ${ret.order_number}` }),
          el("span", { className: "doc-meta", text: ` · ${ret.type} · ${ret.status.replace(/_/g, " ").toLowerCase()}` }),
        ]),
        el("div", { className: "doc-meta", text: (ret.items || []).map((item) => `${item.quantity} × ${item.product_name}`).join(", ") }),
        el("div", { className: "doc-meta", text: `Reason: ${ret.reason}` }),
      ]);
      row.appendChild(
        el("button", {
          className: "btn btn-primary btn-sm", text: "Approve",
          attrs: { type: "button", "aria-label": `Approve return ${ret.return_number}` },
          on: { click: () => approveReturn(ret) },
        })
      );
      wrap.appendChild(row);
    });
  }

  function renderRefunds(items) {
    const wrap = $("#refundList");
    if (!wrap) return;
    clear(wrap);
    if (!items.length) {
      wrap.appendChild(el("p", { className: "muted", text: "No refunds recorded." }));
      return;
    }
    items.forEach((refund) => {
      const row = el("div", { className: "doc-item" }, [
        el("div", {}, [
          el("strong", { text: `${refund.refund_number} · ${refund.order_number}` }),
          el("span", { className: "doc-meta", text: ` · ${refund.status} · ${refund.amount_display}` }),
        ]),
        el("div", {
          className: "doc-meta",
          text: refund.reference
            ? `Reference: ${refund.reference}${refund.completed_at ? " · completed " + when(refund.completed_at) : ""}`
            : `Estimated ${refund.estimated_business_days} business days after approval`,
        }),
      ]);
      if (refund.completable) {
        row.appendChild(
          el("button", {
            className: "btn btn-primary btn-sm", text: "Mark completed",
            attrs: { type: "button", "aria-label": `Mark refund ${refund.refund_number} completed` },
            on: { click: () => completeRefund(refund) },
          })
        );
      }
      wrap.appendChild(row);
    });
  }

  async function approveReturn(ret) {
    if (!window.confirm(`Approve ${ret.return_number}? A RETURN creates a refund; an EXCHANGE does not.`)) return;
    try {
      const result = await api(`/api/admin/returns/${ret.id}/approve`, {
        method: "POST",
        body: { note: "Approved in the admin dashboard" },
      });
      toast(result.refund ? `Approved — refund ${result.refund.refund_number} created` : "Exchange approved");
      loadAfterSales();
      refreshDashboard();
    } catch (error) { toast(error.message, "error"); }
  }

  async function completeRefund(refund) {
    const reference = window.prompt(
      `Provider reference for refund ${refund.refund_number}`,
      `RFND-${Date.now()}`
    );
    if (reference === null) return;
    try {
      const result = await api(`/api/admin/refunds/${refund.id}/complete`, {
        method: "POST",
        body: { reference: reference.trim() || null },
      });
      toast(`Refund ${result.refund_number} ${result.already_completed ? "was already completed" : "marked completed"}`);
      loadAfterSales();
    } catch (error) { toast(error.message, "error"); }
  }

  // ------------------------------------------------------------------ //
  async function loadTickets() {
    try {
      const result = await api("/api/admin/tickets?page=1&page_size=25");
      const wrap = $("#ticketList");
      clear(wrap);
      if (!result.items.length) { wrap.appendChild(el("p", { className: "muted", text: "No tickets." })); return; }
      result.items.forEach((ticket) => {
        const form = el("form", { className: "reply-form" }, [
          el("input", {
            attrs: { type: "text", placeholder: "Reply to customer…", maxlength: "4000", "aria-label": `Reply to ${ticket.ticket_number}` },
          }),
          el("button", { className: "btn btn-sm btn-primary", text: "Reply", attrs: { type: "submit" } }),
        ]);
        form.addEventListener("submit", async (event) => {
          event.preventDefault();
          const input = form.querySelector("input");
          if (!input.value.trim()) return;
          try {
            await api(`/api/admin/tickets/${ticket.id}/reply`, {
              method: "POST",
              body: { response: input.value.trim(), status: "RESOLVED" },
            });
            toast(`Replied to ${ticket.ticket_number}`);
            loadTickets();
          } catch (error) { toast(error.message, "error"); }
        });
        wrap.appendChild(el("div", { className: "ticket-item" }, [
          el("div", { className: "ticket-head" }, [
            el("strong", { text: `${ticket.ticket_number} · ${ticket.subject}` }),
            el("span", { className: `status-pill status-${String(ticket.status || "").toLowerCase()}`, text: ticket.status }),
          ]),
          el("div", { className: "ticket-message", text: ticket.message }),
          ticket.admin_response ? el("div", { className: "doc-meta", text: `Response: ${ticket.admin_response}` }) : null,
          form,
        ]));
      });
    } catch (error) { toast(error.message, "error"); }
  }

  document.addEventListener("DOMContentLoaded", () => {
    bindModals();
    $("#adminLoginBtn").addEventListener("click", openLogin);
    $("#gateLogin").addEventListener("click", openLogin);
    $("#adminLoginForm").addEventListener("submit", submitLogin);
    $("#adminOtpForm").addEventListener("submit", submitOtp);
    $("#adminLogout").addEventListener("click", signOut);
    $$('[data-admin-storefront]').forEach((link) => {
      link.addEventListener("click", goToStorefront);
    });
    $("#refreshDashboard").addEventListener("click", refreshDashboard);
    $("#orderFilterForm").addEventListener("submit", (event) => { event.preventDefault(); loadOrders(); });
    $("#uploadForm").addEventListener("submit", upload);
    $("#reindexAll").addEventListener("click", reindexAll);
    $("#simulateForm").addEventListener("submit", simulate);
    $("#refreshAfterSales").addEventListener("click", loadAfterSales);
    checkSession();
  });
})();
