/* WP-0.4 — restrained, dependency-free interactions (02 §4, §6). */
(function () {
  "use strict";
  var reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  document.documentElement.classList.add("js");
  if (reduceMotion) document.documentElement.classList.add("is-reduced-motion");
  var FOCUSABLE = 'a[href],button:not([disabled]),input:not([disabled]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])';
  function $(sel, root) { return (root || document).querySelector(sel); }
  function $$(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = text;
    return node;
  }
  var lock = { nav: false, modal: false };
  function syncLock() { document.body.style.overflow = lock.nav || lock.modal ? "hidden" : ""; }
  /* 1. Nav drawer — body.nav-open drives CSS; .is-open mirrors it for hooks. */
  function setNav(open) {
    var sidebar = $("#app-sidebar"), backdrop = $(".app-drawer-backdrop");
    document.body.classList.toggle("nav-open", open);
    if (sidebar) sidebar.classList.toggle("is-open", open);
    if (backdrop) backdrop.classList.toggle("is-open", open);
    $$('[data-action="nav-toggle"]').forEach(function (btn) { btn.setAttribute("aria-expanded", String(open)); });
    lock.nav = open;
    syncLock();
    var first = open && sidebar && $(FOCUSABLE, sidebar);
    if (first) first.focus();
  }
  /* 2. Dropdowns — native <details> owns click; we mirror aria-expanded. */
  function initDropdowns() {
    $$("details.user-menu").forEach(function (menu) {
      var trigger = $("summary", menu);
      if (!trigger) return;
      var sync = function () { trigger.setAttribute("aria-expanded", menu.open ? "true" : "false"); };
      sync();
      menu.addEventListener("toggle", sync);
    });
  }
  function closeDropdowns(except) {
    $$("details.user-menu[open]").forEach(function (menu) { if (menu !== except) menu.open = false; });
  }
  /* 3. Toasts — 4s auto-dismiss, slide-in, explicit close. */
  function dismissToast(toast) {
    if (!toast || !toast.parentNode) return;
    var remove = function () { if (toast.parentNode) toast.remove(); };
    if (!reduceMotion && toast.animate) {
      toast.animate([{ opacity: 1 }, { opacity: 0, transform: "translateY(8px)" }], { duration: 150, easing: "ease-in" }).finished.then(remove).catch(remove);
    } else { remove(); }
  }
  function mountToast(toast, hold) {
    toast.classList.add("is-in");
    if (!reduceMotion && toast.animate) {
      toast.animate([{ opacity: 0, transform: "translateY(12px)" }, { opacity: 1, transform: "translateY(0)" }], { duration: 200, easing: "cubic-bezier(.2,.8,.25,1)" });
    }
    var timer = null;
    var arm = function () {
      clearTimeout(timer);
      if (!hold) timer = setTimeout(function () { dismissToast(toast); }, 4000);
    };
    arm();
    toast.addEventListener("mouseenter", function () { clearTimeout(timer); });
    toast.addEventListener("mouseleave", arm);
    toast.addEventListener("focusin", function () { clearTimeout(timer); });
    toast.addEventListener("focusout", arm);
    var close = $("[data-toast-close]", toast);
    if (close) close.addEventListener("click", function (event) { event.preventDefault(); dismissToast(toast); });
  }
  function showToast(message, type) {
    var stack = $(".toast-stack") || document.body.appendChild(el("div", "toast-stack"));
    var toast = el("div", "toast toast--" + (type || "success"));
    toast.setAttribute("role", "status"); toast.setAttribute("data-toast", "");
    var dot = el("span", "toast__dot"); dot.setAttribute("aria-hidden", "true");
    var close = el("button", "toast__close", "\u00d7");
    close.type = "button"; close.setAttribute("aria-label", "Dismiss"); close.setAttribute("data-toast-close", "");
    toast.appendChild(dot);
    toast.appendChild(el("span", "toast__message", message));
    toast.appendChild(close);
    stack.appendChild(toast);
    mountToast(toast);
  }
  function initToasts(root) {
    $$("[data-toast]", root).forEach(function (toast) {
      if (toast.dataset.toastBound) return;
      toast.dataset.toastBound = "1";
      mountToast(toast, !!toast.closest("[data-toast-demo]"));
    });
  }
  /* 4. Stat count-up — 0 → data-count in 600ms, once per load. */
  function countUp(node) {
    var target = parseFloat(node.getAttribute("data-count"));
    if (!isFinite(target)) return;
    var prefix = node.getAttribute("data-count-prefix") || "", suffix = node.getAttribute("data-count-suffix") || "";
    var decimals = parseInt(node.getAttribute("data-count-decimals") || "0", 10);
    var render = function (n) {
      return prefix + n.toLocaleString("en-US", { minimumFractionDigits: decimals, maximumFractionDigits: decimals }) + suffix;
    };
    if (reduceMotion) { node.textContent = render(target); return; }
    var started = null;
    var step = function (now) {
      if (started === null) started = now;
      var progress = Math.min((now - started) / 600, 1);
      node.textContent = render(target * (1 - Math.pow(1 - progress, 3)));
      if (progress < 1) window.requestAnimationFrame(step);
    };
    node.textContent = render(0);
    window.requestAnimationFrame(step);
  }
  /* 5. Skeleton fill — fetch partial/JSON, swap, >4s → Retry. */
  function retryBox(box, url) {
    box.textContent = "";
    var button = el("button", "btn btn--primary", "Retry");
    button.type = "button";
    button.addEventListener("click", function () {
      button.disabled = true; button.textContent = "Loading\u2026"; loadBox(box, url);
    });
    box.appendChild(el("p", null, "Still loading\u2026"));
    box.appendChild(button);
  }
  function loadBox(box, url) {
    if (!url) return;
    var controller = new AbortController(), timedOut = false;
    var timer = setTimeout(function () { timedOut = true; controller.abort(); retryBox(box, url); }, 4000);
    fetch(url, {
      credentials: "same-origin", cache: "no-store",
      headers: { "X-Requested-With": "XMLHttpRequest" }, signal: controller.signal
    }).then(function (response) {
      if (!response.ok) throw new Error("HTTP " + response.status);
      return response.text();
    }).then(function (body) {
      clearTimeout(timer);
      if (timedOut) return;
      var html = body;
      try {
        var data = JSON.parse(body);
        if (data && typeof data.html === "string") html = data.html;
      } catch (ignore) {}
      box.innerHTML = html;
      if (window.initCharts) window.initCharts(box);
      initBoxes(box);
      initToasts(box);
    }).catch(function () { clearTimeout(timer); if (!timedOut) retryBox(box, url); });
  }
  function initBoxes(root) {
    $$("[data-fetch]", root).forEach(function (box) {
      if (box.dataset.fetching) return;
      box.dataset.fetching = "1";
      loadBox(box, box.getAttribute("data-fetch"));
    });
  }
  /* 6. Modal / sheet — focus trap, Esc, scroll lock. */
  var openModalEl = null, lastFocus = null;
  function openModal(modal) {
    if (!modal) return;
    lastFocus = document.activeElement;
    modal.hidden = false; modal.classList.add("is-open");
    openModalEl = modal; lock.modal = true; syncLock();
    var panel = $(".modal__panel", modal);
    if (panel && panel.tabIndex < 0) panel.tabIndex = -1;
    var first = $$(FOCUSABLE, modal).filter(function (item) { return item.offsetParent !== null; })[0];
    (first || panel || modal).focus();
  }
  function closeModal(modal) {
    if (!modal) return;
    modal.hidden = true; modal.classList.remove("is-open");
    if (openModalEl === modal) openModalEl = null;
    lock.modal = false; syncLock();
    if (lastFocus && lastFocus.focus) lastFocus.focus();
  }
  function initModals(root) {
    $$("[data-modal-open]", root).forEach(function (trigger) {
      if (trigger.dataset.modalBound) return;
      trigger.dataset.modalBound = "1";
      trigger.addEventListener("click", function (event) {
        event.preventDefault();
        openModal(document.getElementById(trigger.getAttribute("data-modal-open").replace(/^#/, "")));
      });
    });
    $$("[data-modal]", root).forEach(function (modal) {
      if (modal.dataset.modalBound) return;
      modal.dataset.modalBound = "1";
      $$("[data-modal-close]", modal).forEach(function (button) {
        button.addEventListener("click", function (event) { event.preventDefault(); closeModal(modal); });
      });
    });
  }
  /* 7. CSRF-aware form POST helper (hidden token, then cookie). */
  function csrfToken(form) {
    if (form) {
      var field = form.querySelector('input[name="csrfmiddlewaretoken"]');
      if (field && field.value) return field.value;
    }
    var match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
    return match ? decodeURIComponent(match[1]) : "";
  }
  function postForm(url, data, form) {
    var body = new URLSearchParams();
    Object.keys(data || {}).forEach(function (key) { body.append(key, data[key]); });
    var token = csrfToken(form);
    if (token && !body.has("csrfmiddlewaretoken")) body.append("csrfmiddlewaretoken", token);
    var headers = { "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8", "X-Requested-With": "XMLHttpRequest" };
    if (token) headers["X-CSRFToken"] = token;
    return fetch(url, {
      method: "POST", credentials: "same-origin",
      headers: headers,
      body: body.toString()
    });
  }
  /* 8. Badge cross-fade — POST, then replace outerHTML with the response. */
  function swapElement(node) {
    var form = node.closest("form"), data = {};
    if (form) new FormData(form).forEach(function (value, key) { data[key] = value; });
    var field = node.getAttribute("data-swap-field"), value = node.getAttribute("data-swap-value");
    if (field && value !== null) data[field] = value;
    node.setAttribute("aria-busy", "true");
    postForm(node.getAttribute("data-swap"), data, form).then(function (response) {
      if (!response.ok) throw new Error("HTTP " + response.status);
      return response.text();
    }).then(function (html) {
      var holder = document.createElement("div");
      holder.innerHTML = html.trim();
      var replacement = holder.firstElementChild;
      if (!replacement) throw new Error("Empty swap response");
      var commit = function () {
        node.replaceWith(replacement);
        if (!reduceMotion && replacement.animate) replacement.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 200 });
        if (window.initCharts) window.initCharts(replacement);
        initModals(replacement);
        initBoxes(replacement);
        initToasts(replacement);
      };
      if (!reduceMotion && node.animate) {
        node.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 120 }).finished.then(commit).catch(commit);
      } else { commit(); }
    }).catch(function () {
      node.removeAttribute("aria-busy");
      showToast("Could not update the record. Please retry.", "error");
    });
  }
  /* 9. Poll — every 5s, paused while the tab is hidden. */
  var pollTicks = [];
  function initPollers(root) {
    $$("[data-poll]", root).forEach(function (host) {
      if (host.dataset.polling) return;
      host.dataset.polling = "1";
      var url = host.getAttribute("data-poll");
      var selector = host.getAttribute("data-poll-target");
      var target = selector ? document.querySelector(selector) : $("[data-poll-target]", host);
      if (!url || !target) return;
      var tick = function () {
        if (document.hidden) return;
        fetch(url, { credentials: "same-origin", cache: "no-store", headers: { "X-Requested-With": "XMLHttpRequest" } })
          .then(function (response) { if (!response.ok) throw new Error("HTTP " + response.status); return response.text(); })
          .then(function (text) {
            var value = text;
            try {
              var data = JSON.parse(text);
              value = data.value != null ? data.value : (data.text != null ? data.text : text);
            } catch (ignore) {}
            target.textContent = value;
            if (!reduceMotion && target.animate) target.animate([{ opacity: 0.35 }, { opacity: 1 }], { duration: 200 });
          }).catch(function () {});
      };
      pollTicks.push(tick);
      setInterval(tick, 5000);
    });
  }
  document.addEventListener("visibilitychange", function () {
    if (!document.hidden) pollTicks.forEach(function (tick) { tick(); });
  });
  /* 10. Delegated actions + keyboard. */
  document.addEventListener("click", function (event) {
    var toggle = event.target.closest('[data-action="nav-toggle"]');
    if (toggle) { event.preventDefault(); setNav(!document.body.classList.contains("nav-open")); return; }
    if (event.target.closest('[data-action="nav-close"]')) { event.preventDefault(); setNav(false); return; }
    var swap = event.target.closest("[data-swap]");
    if (swap) { event.preventDefault(); swapElement(swap); return; }
    var trigger = event.target.closest("[data-toast-trigger]");
    if (trigger) {
      event.preventDefault();
      showToast(trigger.getAttribute("data-toast-message") || "Saved.", trigger.getAttribute("data-toast-type") || "success");
      return;
    }
    closeDropdowns(event.target.closest("details.user-menu"));
  });
  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape") {
      if (openModalEl) { closeModal(openModalEl); return; }
      var openMenu = $("details.user-menu[open]");
      if (openMenu) {
        openMenu.open = false;
        var summary = $("summary", openMenu);
        if (summary) summary.focus();
        return;
      }
      if (document.body.classList.contains("nav-open")) setNav(false);
    }
    if (event.key === "Tab" && openModalEl) {
      var items = $$(FOCUSABLE, openModalEl).filter(function (item) { return item.offsetParent !== null; });
      if (!items.length) return;
      var first = items[0], last = items[items.length - 1];
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
    }
  });
  window.addEventListener("resize", function () {
    if (window.innerWidth >= 1024 && document.body.classList.contains("nav-open")) setNav(false);
  });
  /* Boot */
  function init(root) {
    initDropdowns();
    initToasts(root);
    $$("[data-count]", root).forEach(countUp);
    initModals(root);
    initBoxes(root);
    initPollers(root);
    if (window.initCharts) window.initCharts(root || document);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", function () { init(document); });
  else init(document);
})();