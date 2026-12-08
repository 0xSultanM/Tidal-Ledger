/* WP-0.4 — Chart.js v4 wrapper (02 §3.2 series order, §4.5, §6). */
(function () {
  "use strict";

  var COLORS = ["#0F766E", "#1D4ED8", "#B45309", "#7C3AED", "#0891B2", "#4B5A69"];
  var reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function compact(value) {
    var n = Number(value) || 0;
    var abs = Math.abs(n);
    if (abs >= 1e6) return "\u09f3 " + (n / 1e6).toFixed(1).replace(/\.0$/, "") + "m";
    if (abs >= 1e3) return "\u09f3 " + (n / 1e3).toFixed(1).replace(/\.0$/, "") + "k";
    return "\u09f3 " + n.toLocaleString("en-US");
  }
  function taka(value) {
    return "\u09f3 " + Number(value).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }
  function alpha(hex, opacity) {
    var value = parseInt(hex.slice(1), 16);
    return "rgba(" + ((value >> 16) & 255) + "," + ((value >> 8) & 255) + "," + (value & 255) + "," + opacity + ")";
  }

  function findConfig(host) {
    var inline = host.querySelector('script[type="application/json"]');
    if (inline) return inline;
    var sibling = host.nextElementSibling;
    return sibling && sibling.matches('script[type="application/json"]') ? sibling : null;
  }

  function buildOptions(config, type) {
    var custom = config.options || {};
    var plugins = custom.plugins || {};
    var options = {
      responsive: true,
      maintainAspectRatio: false,
      animation: reduceMotion ? false : (custom.animation || { duration: 400 }),
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend: Object.assign(
          { position: "bottom", labels: { usePointStyle: true, boxWidth: 8, font: { size: 14 } } },
          plugins.legend
        ),
        tooltip: Object.assign({
          callbacks: {
            label: function (ctx) {
              var parsed = ctx.parsed;
              var value = typeof parsed === "object" && parsed !== null
                ? (parsed.y != null ? parsed.y : parsed.x)
                : parsed;
              var label = ctx.dataset.label || ctx.label || "";
              var text = typeof value === "number" && config.bdt !== false ? taka(value) : String(value);
              return label ? label + ": " + text : text;
            }
          }
        }, plugins.tooltip)
      }
    };
    if (type !== "doughnut" && type !== "pie") {
      options.scales = custom.scales || {};
      options.scales.x = Object.assign(
        { grid: { display: false }, ticks: { color: "#4B5A69", font: { size: 12 } } },
        options.scales.x
      );
      options.scales.y = Object.assign(
        { beginAtZero: true, grid: { color: "#DDE3E9" }, ticks: { color: "#4B5A69", font: { size: 12 }, callback: compact } },
        options.scales.y
      );
      if (type === "hbar") {
        options.indexAxis = "y";
        options.scales.x = Object.assign(options.scales.x, { beginAtZero: true, ticks: { callback: compact } });
        options.scales.y.grid = { display: false };
      } else if (config.beginAtZero === false) {
        options.scales.y.beginAtZero = false;
      }
    }
    return options;
  }

  function styleDatasets(datasets, type) {
    return (datasets || []).map(function (dataset, index) {
      var color = COLORS[index % COLORS.length];
      var copy = Object.assign({}, dataset);
      if (!copy.borderColor) copy.borderColor = color;
      if (!copy.backgroundColor) {
        if (type === "doughnut" || type === "pie") copy.backgroundColor = COLORS;
        else if (type === "line") copy.backgroundColor = alpha(color, 0.12);
        else copy.backgroundColor = color;
      }
      if (type === "line") {
        copy.borderWidth = copy.borderWidth || 2;
        copy.pointRadius = copy.pointRadius != null ? copy.pointRadius : 2;
        copy.tension = copy.tension != null ? copy.tension : 0.3;
      }
      return copy;
    });
  }

  function initOne(host) {
    var canvas = host.matches("canvas") ? host : host.querySelector("canvas");
    var dataEl = findConfig(host);
    if (!canvas || !dataEl || canvas.dataset.chartReady) return;
    var config;
    try {
      config = JSON.parse(dataEl.textContent);
    } catch (error) {
      if (window.console) console.warn("Chart config is not valid JSON:", canvas.id || host);
      return;
    }
    var type = config.type || canvas.getAttribute("data-chart-type") || "line";
    if (type === "horizontalBar") type = "hbar";
    if (window.Chart.getChart) {
      var existing = window.Chart.getChart(canvas);
      if (existing) existing.destroy();
    }
    var options = buildOptions(config, type);
    options.animation = reduceMotion ? false : options.animation;
    new window.Chart(canvas.getContext("2d"), {
      type: type === "hbar" ? "bar" : type,
      data: {
        labels: config.labels || [],
        datasets: styleDatasets(config.datasets, type)
      },
      options: options
    });
    canvas.dataset.chartReady = "1";
    var skeleton = host.querySelector("[data-chart-skeleton]");
    if (skeleton) skeleton.remove();
    var card = host.closest(".chart-card");
    if (card) card.querySelectorAll("[data-chart-skeleton]").forEach(function (node) { node.remove(); });
  }

  function initCharts(root) {
    if (typeof window.Chart === "undefined") return;
    var scope = root && root.querySelectorAll ? root : document;
    var hosts = Array.prototype.slice.call(scope.querySelectorAll("[data-chart]"));
    if (scope.matches && scope.matches("[data-chart]")) hosts.push(scope);
    hosts.forEach(initOne);
  }

  window.initCharts = initCharts;
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", function () { initCharts(document); });
  else initCharts(document);
})();