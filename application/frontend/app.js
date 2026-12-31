const API_URL =
  window.APP_CONFIG && typeof window.APP_CONFIG.API_URL === "string"
    ? window.APP_CONFIG.API_URL.replace(/\/+$/, "")
    : "http://localhost:5000";

const TYPE_LABELS = {
  temperature: "Température",
  humidity: "Humidité",
  air_quality: "Qualité de l'air",
};

const TYPE_UNITS = {
  temperature: "°C",
  humidity: "%",
  air_quality: "AQI",
};

const TYPE_COLORS = {
  temperature: "#c2410c",
  humidity: "#1d4ed8",
  air_quality: "#0f766e",
};

let selectedType = "";
let refreshTimer = null;
const charts = {};

function showFeedback(message, isError = false) {
  const el = document.getElementById("feedback");
  el.textContent = message;
  el.classList.toggle("error", isError);
  el.classList.remove("hidden");
  clearTimeout(showFeedback._t);
  showFeedback._t = setTimeout(() => el.classList.add("hidden"), 5000);
}

function formatTime(isoString) {
  if (!isoString) return "—";
  const d = new Date(isoString);
  if (Number.isNaN(d.getTime())) return isoString;
  return d.toISOString().replace("T", " ").slice(0, 19);
}

function escapeHtml(text) {
  const div = document.createElement("div");
  div.textContent = String(text ?? "");
  return div.innerHTML;
}

function updateKpiCard(event, valueId, unit, metaId, badgeId, cardId) {
  const valueEl = document.getElementById(valueId);
  const metaEl = document.getElementById(metaId);
  const badgeEl = document.getElementById(badgeId);
  const cardEl = document.getElementById(cardId);

  if (!event) {
    valueEl.innerHTML = `-- <small>${unit}</small>`;
    metaEl.textContent = "Aucune mesure";
    badgeEl.textContent = "—";
    badgeEl.className = "tag tag-neutral";
    cardEl.classList.remove("is-anomaly");
    return;
  }

  valueEl.innerHTML = `${Number(event.value).toFixed(1)} <small>${unit}</small>`;
  metaEl.textContent = `${event.sensor_id} · ${formatTime(event.timestamp)}`;

  if (event.is_anomaly) {
    badgeEl.textContent = "Anomalie";
    badgeEl.className = "tag tag-danger";
    cardEl.classList.add("is-anomaly");
  } else {
    badgeEl.textContent = "OK";
    badgeEl.className = "tag tag-ok";
    cardEl.classList.remove("is-anomaly");
  }
}

function buildOrUpdateChart(type, events) {
  const canvas = document.getElementById(`chart-${type}`);
  if (!canvas || typeof Chart === "undefined") return;

  const filtered = events
    .filter((e) => e.type === type)
    .slice(0, 25)
    .reverse();

  const labels = filtered.map((e) => formatTime(e.timestamp).slice(11));
  const data = filtered.map((e) => e.value);
  const pointColors = filtered.map((e) =>
    e.is_anomaly ? "#b91c1c" : TYPE_COLORS[type]
  );

  if (!charts[type]) {
    charts[type] = new Chart(canvas, {
      type: "line",
      data: {
        labels,
        datasets: [
          {
            label: TYPE_LABELS[type],
            data,
            borderColor: TYPE_COLORS[type],
            backgroundColor: "transparent",
            borderWidth: 1.75,
            pointBackgroundColor: pointColors,
            pointBorderColor: pointColors,
            pointRadius: 3,
            tension: 0.15,
            fill: false,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { display: false },
        },
        scales: {
          x: {
            ticks: { color: "#636c76", maxTicksLimit: 6, font: { size: 11 } },
            grid: { display: false },
          },
          y: {
            ticks: { color: "#636c76", font: { size: 11 } },
            grid: { color: "#edf0f3" },
          },
        },
      },
    });
  } else {
    charts[type].data.labels = labels;
    charts[type].data.datasets[0].data = data;
    charts[type].data.datasets[0].pointBackgroundColor = pointColors;
    charts[type].data.datasets[0].pointBorderColor = pointColors;
    charts[type].update("none");
  }
}

function renderEventsTable(events) {
  const tbody = document.getElementById("events-tbody");
  const visible = selectedType
    ? events.filter((e) => e.type === selectedType)
    : events;

  if (!visible.length) {
    tbody.innerHTML =
      '<tr><td colspan="5" class="empty">Aucune mesure enregistrée.</td></tr>';
    return;
  }

  tbody.innerHTML = visible
    .slice(0, 50)
    .map(
      (e) => `
      <tr>
        <td>${escapeHtml(formatTime(e.timestamp))}</td>
        <td><code>${escapeHtml(e.sensor_id)}</code></td>
        <td>${escapeHtml(TYPE_LABELS[e.type] || e.type)}</td>
        <td>${Number(e.value).toFixed(1)} ${escapeHtml(TYPE_UNITS[e.type] || e.unit)}</td>
        <td>
          <span class="tag ${e.is_anomaly ? "tag-danger" : "tag-ok"}">
            ${e.is_anomaly ? "Anomalie" : "OK"}
          </span>
        </td>
      </tr>`
    )
    .join("");
}

function renderAlertsTable(alerts) {
  const tbody = document.getElementById("alerts-tbody");
  document.getElementById("alerts-count-badge").textContent = `${alerts.length} alerte(s)`;

  if (!alerts.length) {
    tbody.innerHTML =
      '<tr><td colspan="5" class="empty">Aucune anomalie détectée.</td></tr>';
    return;
  }

  tbody.innerHTML = alerts
    .slice(0, 50)
    .map(
      (a) => `
      <tr>
        <td>${escapeHtml(formatTime(a.timestamp))}</td>
        <td><code>${escapeHtml(a.sensor_id)}</code></td>
        <td>${escapeHtml(TYPE_LABELS[a.type] || a.type)}</td>
        <td><strong>${Number(a.value).toFixed(1)} ${escapeHtml(TYPE_UNITS[a.type] || a.unit)}</strong></td>
        <td>${escapeHtml(a.anomaly_reason || "Hors seuil")}</td>
      </tr>`
    )
    .join("");
}

async function fetchJson(path) {
  const res = await fetch(`${API_URL}${path}`);
  if (!res.ok) throw new Error(`HTTP ${res.status} sur ${path}`);
  return res.json();
}

async function refreshAll() {
  const statusBadge = document.getElementById("status-badge");
  try {
    const [health, latestData, eventsData, alertsData, statsData] =
      await Promise.all([
        fetchJson("/api/health").catch(() => ({ status: "degraded" })),
        fetchJson("/api/events/latest"),
        fetchJson("/api/events?limit=100"),
        fetchJson("/api/alerts?limit=50"),
        fetchJson("/api/stats"),
      ]);

    if (health.status === "ok") {
      statusBadge.textContent = "API OK";
      statusBadge.className = "status-pill status-ok";
    } else {
      statusBadge.textContent = "Dégradé";
      statusBadge.className = "status-pill status-warn";
    }

    const latest = latestData.latest || {};
    updateKpiCard(
      latest.temperature,
      "kpi-temp-value",
      "°C",
      "kpi-temp-meta",
      "kpi-temp-badge",
      "kpi-temperature"
    );
    updateKpiCard(
      latest.humidity,
      "kpi-hum-value",
      "%",
      "kpi-hum-meta",
      "kpi-hum-badge",
      "kpi-humidity"
    );
    updateKpiCard(
      latest.air_quality,
      "kpi-air-value",
      "AQI",
      "kpi-air-meta",
      "kpi-air-badge",
      "kpi-air"
    );

    const totalEvents = statsData.total_events ?? 0;
    document.getElementById("kpi-alerts-value").textContent =
      statsData.total_alerts ?? 0;
    document.getElementById("kpi-total-events").textContent =
      `${totalEvents} mesure${totalEvents > 1 ? "s" : ""}`;

    const events = eventsData.events || [];
    const alerts = alertsData.alerts || [];

    buildOrUpdateChart("temperature", events);
    buildOrUpdateChart("humidity", events);
    buildOrUpdateChart("air_quality", events);
    renderEventsTable(events);
    renderAlertsTable(alerts);
  } catch (err) {
    statusBadge.textContent = "Hors ligne";
    statusBadge.className = "status-pill status-err";
    showFeedback(`API injoignable (${API_URL || "/"}): ${err.message}`, true);
  }
}

async function sendTestEvent() {
  const types = [
    { type: "temperature", unit: "celsius", min: 5, max: 42 },
    { type: "humidity", unit: "percent", min: 15, max: 90 },
    { type: "air_quality", unit: "aqi", min: 20, max: 180 },
  ];
  const pick = types[Math.floor(Math.random() * types.length)];
  const value = Number((pick.min + Math.random() * (pick.max - pick.min)).toFixed(1));
  const payload = {
    sensor_id: `sensor-00${1 + Math.floor(Math.random() * 5)}`,
    type: pick.type,
    value,
    unit: pick.unit,
    timestamp: new Date().toISOString(),
  };

  try {
    const res = await fetch(`${API_URL}/api/events`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    showFeedback(
      `Mesure envoyée : ${payload.sensor_id} — ${TYPE_LABELS[payload.type]} = ${payload.value} ${TYPE_UNITS[payload.type]}`
    );
    setTimeout(refreshAll, 900);
  } catch (err) {
    showFeedback(`Erreur d'envoi : ${err.message}`, true);
  }
}

function setupAutoRefresh() {
  const toggle = document.getElementById("auto-refresh");
  if (refreshTimer) clearInterval(refreshTimer);
  if (toggle.checked) {
    refreshTimer = setInterval(refreshAll, 5000);
  }
}

document.getElementById("btn-refresh").addEventListener("click", refreshAll);
document.getElementById("btn-simulate").addEventListener("click", sendTestEvent);
document.getElementById("auto-refresh").addEventListener("change", setupAutoRefresh);

document.getElementById("category-tabs").addEventListener("click", (e) => {
  const btn = e.target.closest(".tab");
  if (!btn) return;
  document.querySelectorAll("#category-tabs .tab").forEach((t) => t.classList.remove("active"));
  btn.classList.add("active");
  selectedType = btn.dataset.type || "";
  refreshAll();
});

refreshAll();
setupAutoRefresh();
