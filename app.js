// EcoSense Smart Waste IoT - Static GitHub Pages + Firebase v10 Modular RTDB Client
import { initializeApp } from "https://www.gstatic.com/firebasejs/10.14.1/firebase-app.js";
import {
  getDatabase,
  ref,
  onValue,
  set,
  update,
  push,
  query,
  limitToLast,
} from "https://www.gstatic.com/firebasejs/10.14.1/firebase-database.js";

// Replace apiKey and appId with your Web App values from Firebase Console -> Project Settings
const DEFAULT_FIREBASE_CONFIG = {
  apiKey: "AIzaSyAq3OaYEC_QdZUsoobCvWdvr8_5bqf3eZg",
  authDomain: "smart-waste-management-s-62bd0.firebaseapp.com",
  databaseURL: "https://smart-waste-management-s-62bd0-default-rtdb.firebaseio.com",
  projectId: "smart-waste-management-s-62bd0",
  storageBucket: "smart-waste-management-s-62bd0.firebasestorage.app",
  messagingSenderId: "811375546896",
  appId: "1:811375546896:web:3c4cf64f2e0e24e2b47095",
};

const firebaseConfig = window.FIREBASE_CONFIG || DEFAULT_FIREBASE_CONFIG;

const SEVERITIES = ["ALL", "Critical", "Warning", "Info", "Nominal"];
const NOMINAL_DEPTH_CM = 100.0;
const CAPACITY_LITERS = 1000.0;
const DEFAULT_DENSITY = 142.0;

const state = {
  binId: "bin01",
  binData: null,
  muteBuzzer: false,
  lastHeartbeatMs: null,
  historyPoints: [],
  logs: [],
  range: "12h",
  page: 1,
  limit: 5,
  severityIndex: 0,
  db: null,
  firebaseReady: false,
};

const $ = (id) => document.getElementById(id);

function showToast(message, type = "info") {
  const container = $("toast-container");
  if (!container) return;
  const el = document.createElement("div");
  const colors =
    type === "error"
      ? "bg-error text-on-error"
      : type === "success"
      ? "bg-primary text-on-primary"
      : "bg-inverse-surface text-inverse-on-surface";
  el.className = `${colors} px-4 py-2.5 rounded-lg shadow-lg font-body-sm text-body-sm flex items-center gap-2 transition-opacity duration-300`;
  el.textContent = message;
  container.appendChild(el);
  setTimeout(() => {
    el.style.opacity = "0";
    setTimeout(() => el.remove(), 300);
  }, 3200);
}

function parseTimestampMs(val) {
  if (!val) return null;
  if (typeof val === "number") {
    // Handle both seconds (10 digits) and milliseconds (13 digits)
    return val < 1e12 ? val * 1000 : val;
  }
  const parsed = Date.parse(val);
  return Number.isNaN(parsed) ? null : parsed;
}

function formatUtcTime(msOrIso) {
  const d = msOrIso ? new Date(msOrIso) : new Date();
  return d.toISOString().slice(11, 19);
}

function timeAgoText(ms) {
  if (!ms) return "waiting...";
  const diffSec = Math.max(0, Math.floor((Date.now() - ms) / 1000));
  if (diffSec < 60) return `${diffSec}s ago`;
  const mins = Math.floor(diffSec / 60);
  return `${mins}m ago`;
}

function estimateOverflowEta(fillPct, ratePctHr) {
  if (fillPct >= 99) return "Overflowing Now";
  if (!ratePctHr || ratePctHr <= 0.1) return "> 24 hrs";
  const hrsLeft = Math.max(0, (100 - fillPct) / ratePctHr);
  const h = Math.floor(hrsLeft);
  const m = Math.round((hrsLeft - h) * 60);
  return `~${h} hrs ${m} mins`;
}

function normalizeBinPayload(raw) {
  const data = raw || {};
  const depthCm = Number(data.nominal_depth_cm ?? NOMINAL_DEPTH_CM);
  const rawDist = data.distanceCm ?? data.distance_cm ?? data.headspace_cm ?? data.distance;
  let fillPct = data.fillPercent ?? data.fill_pct ?? data.fillPercentage ?? data.fill;

  if (fillPct === undefined && rawDist !== undefined) {
    fillPct = 100.0 * (1.0 - Number(rawDist) / Math.max(1, depthCm));
  }
  fillPct = Math.round(Math.max(0, Math.min(100, Number(fillPct ?? 0))) * 10) / 10;

  const headspaceCm =
    rawDist !== undefined
      ? Math.round(Math.max(0, Number(rawDist)) * 10) / 10
      : Math.round(depthCm * (1.0 - fillPct / 100.0) * 10) / 10;

  const density = Number(data.density_kg_m3 ?? DEFAULT_DENSITY);
  const massKg =
    data.mass_kg !== undefined
      ? Number(data.mass_kg)
      : Math.round((fillPct / 100.0) * (CAPACITY_LITERS / 1000.0) * density * 10) / 10;

  // LED state (ON / OFF) - supports ledOn (bool) or led ("ON"/"OFF")
  let ledOn = fillPct >= 70;
  const rawLed = data.ledOn !== undefined ? data.ledOn : data.led;
  if (rawLed !== undefined) {
    const v = String(rawLed).toUpperCase();
    ledOn = rawLed === true || v === "ON" || v === "1" || v === "TRUE";
  }

  // Buzzer state (ACTIVE / SILENT) - supports buzzerActive (bool) or buzzer ("ACTIVE"/"SILENT")
  let rawBuzzerActive = fillPct >= 85;
  const rawBuzzer = data.buzzerActive !== undefined ? data.buzzerActive : data.buzzer;
  if (rawBuzzer !== undefined) {
    const b = String(rawBuzzer).toUpperCase();
    rawBuzzerActive = rawBuzzer === true || b === "ACTIVE" || b === "ON" || b === "1" || b === "TRUE";
  }
  const buzzerActive = rawBuzzerActive && !state.muteBuzzer;

  const tsMs =
    parseTimestampMs(data.timestamp ?? data.updated_at ?? data.lastUpdated) || Date.now();

  return {
    id: data.id || "bin_01",
    name: data.name || "Node #SB-0492 — North Plaza Public Bin",
    protocol: data.protocol || "ESP32-WROOM • Firebase RTDB",
    sensor_array: data.sensor_array || "HC-SR04 Ultrasonic + LED/Piezo",
    gateway: data.gateway || "RTDB /bin_01",
    firmware: data.firmware || "v2.4.1-esp32",
    fill_pct: fillPct,
    headspace_cm: headspaceCm,
    mass_kg: massKg,
    density_kg_m3: density,
    rate_pct_hr: Number(data.rate_pct_hr ?? 4.8),
    battery_pct: Number(data.battery_pct ?? 94),
    battery_v: Number(data.battery_v ?? 3.92),
    rssi_dbm: Number(data.rssi_dbm ?? data.rssi ?? -68),
    ping_ms: Number(data.ping_ms ?? 18),
    led_on: ledOn,
    led_state: ledOn
      ? fillPct >= 85
        ? "RED SOLID (CRITICAL)"
        : "AMBER BLINKING (1.2Hz)"
      : "NORMAL (OFF)",
    buzzer_active: buzzerActive ? "ACTIVE" : "SILENT",
    buzzer_state: state.muteBuzzer
      ? "SILENT • Remotely Muted"
      : buzzerActive
      ? "ACTIVE • Alarm Sounding (>85%)"
      : "SILENT • Armed >85%",
    lid_state: data.lid_state || "CLOSED",
    lid_cycles: Number(data.lid_cycles ?? 0),
    temp_c: Number(data.temp_c ?? data.temperature ?? 23.4),
    humidity_pct: Number(data.humidity_pct ?? data.humidity ?? 48.2),
    ch4_ppm: Number(data.ch4_ppm ?? data.gas ?? 12),
    tilt_deg: Number(data.tilt_deg ?? 0.4),
    route_id: data.route_id || "Route #07",
    truck_id: data.truck_id || "Compactor Truck #T-14",
    truck_dist_km: Number(data.truck_dist_km ?? 4.2),
    truck_eta_min: Number(data.truck_eta_min ?? 18),
    updated_ms: tsMs,
  };
}

function updateHeartbeatStatus() {
  const ms = state.lastHeartbeatMs;
  if (!ms) return;
  const diffSec = Math.max(0, Math.floor((Date.now() - ms) / 1000));
  $("node-updated-ago").textContent = `Last updated ${timeAgoText(ms)}`;

  const dot = $("online-badge-dot");
  const text = $("online-badge-text");
  if (diffSec <= 20) {
    dot.className = "w-2.5 h-2.5 rounded-full bg-primary animate-ping";
    text.className = "font-label-caps text-label-caps uppercase text-primary font-semibold";
    text.textContent = "Online • ESP32 Heartbeat OK";
  } else {
    dot.className = "w-2.5 h-2.5 rounded-full bg-error";
    text.className = "font-label-caps text-label-caps uppercase text-error font-semibold";
    text.textContent = "Offline • Heartbeat Stale";
  }
}

function renderNode(node) {
  if (!node) return;
  state.lastHeartbeatMs = node.updated_ms;

  $("header-ping").textContent = `${node.ping_ms}ms`;
  $("node-title").textContent = node.name;
  $("node-protocol").textContent = node.protocol;
  $("node-subtitle").textContent = `${node.sensor_array} • ${node.gateway}`;
  $("node-battery-pct").textContent = `${node.battery_pct}%`;
  $("node-battery-v").textContent = `(${node.battery_v.toFixed(2)}V)`;
  $("node-rssi").textContent = `${node.rssi_dbm} dBm`;
  $("node-firmware").textContent = node.firmware;
  updateHeartbeatStatus();

  const badge = $("fill-state-badge");
  if (node.fill_pct >= 85) {
    badge.textContent = "Critical State";
    badge.className =
      "inline-flex px-1.5 py-0.5 rounded-full bg-error-container text-on-error-container font-label-caps text-label-caps uppercase font-semibold";
  } else if (node.fill_pct >= 70) {
    badge.textContent = "Warning State";
    badge.className =
      "inline-flex px-1.5 py-0.5 rounded-full bg-tertiary-fixed text-on-tertiary-fixed font-label-caps text-label-caps uppercase font-semibold";
  } else {
    badge.textContent = "Nominal State";
    badge.className =
      "inline-flex px-1.5 py-0.5 rounded-full bg-primary-fixed text-on-primary-fixed font-label-caps text-label-caps uppercase font-semibold";
  }

  $("rate-to-full").textContent = `+${node.rate_pct_hr.toFixed(1)}% / hr`;

  const clamped = Math.max(8, Math.min(100, node.fill_pct));
  const gaugeBar = $("gauge-bar");
  gaugeBar.style.height = `${clamped}%`;
  if (node.fill_pct >= 85) {
    gaugeBar.className =
      "w-full rounded-xl bg-gradient-to-t from-primary via-tertiary to-error relative shadow-md transition-all duration-700 flex flex-col justify-between p-2 text-on-primary";
  } else if (node.fill_pct >= 70) {
    gaugeBar.className =
      "w-full rounded-xl bg-gradient-to-t from-primary via-tertiary to-tertiary-container relative shadow-md transition-all duration-700 flex flex-col justify-between p-2 text-on-primary";
  } else {
    gaugeBar.className =
      "w-full rounded-xl bg-gradient-to-t from-primary to-primary-container relative shadow-md transition-all duration-700 flex flex-col justify-between p-2 text-on-primary";
  }
  $("gauge-pct").textContent = `${node.fill_pct.toFixed(1)}%`;
  const liters = Math.round((node.fill_pct / 100) * CAPACITY_LITERS);
  $("gauge-liters").textContent = `${liters} L`;
  $("gauge-density").textContent = `Dens: ${Math.round(node.density_kg_m3)} kg/m³`;
  $("gauge-free-cm").textContent = `${node.headspace_cm.toFixed(1)}cm`;

  $("card-headspace").textContent = node.headspace_cm.toFixed(1);
  $("card-mass").textContent = node.mass_kg.toFixed(1);
  $("card-overflow-eta").textContent = estimateOverflowEta(node.fill_pct, node.rate_pct_hr);

  // LED ON / OFF visual status pill
  $("led-state").textContent = node.led_state;
  const ledPill = $("led-pill");
  const ledDot = $("led-dot");
  if (node.led_on) {
    ledPill.textContent = node.fill_pct >= 85 ? "ON • Bin Full Alert" : "ON • Warning";
    ledPill.className =
      node.fill_pct >= 85
        ? "font-label-caps text-label-caps px-2 py-0.5 rounded-full bg-error-container text-on-error-container font-semibold"
        : "font-label-caps text-label-caps px-2 py-0.5 rounded-full bg-tertiary-fixed text-on-tertiary-fixed font-semibold";
    ledDot.className =
      node.fill_pct >= 85
        ? "w-2.5 h-2.5 rounded-full bg-error animate-ping"
        : "w-2.5 h-2.5 rounded-full bg-tertiary animate-pulse";
  } else {
    ledPill.textContent = "OFF • Normal";
    ledPill.className =
      "font-label-caps text-label-caps px-2 py-0.5 rounded-full bg-primary-fixed text-on-primary-fixed font-semibold";
    ledDot.className = "w-2.5 h-2.5 rounded-full bg-primary";
  }

  // Buzzer ACTIVE / SILENT + Flashing Banner + Remote Silence Toggle
  $("buzzer-state").textContent = node.buzzer_state;
  const isBuzzerActive = node.buzzer_active === "ACTIVE";
  const buzzerPill = $("buzzer-pill");
  const silenceBtn = $("btn-silence");
  const banner = $("buzzer-banner");

  if (isBuzzerActive) {
    buzzerPill.textContent = "ACTIVE";
    buzzerPill.className =
      "font-label-caps text-label-caps px-2 py-0.5 rounded-full bg-error-container text-on-error-container font-semibold animate-pulse";
    banner.classList.remove("hidden");
    banner.classList.add("flex");
    $("buzzer-banner-sub").textContent = `${node.name} is at ${node.fill_pct.toFixed(1)}% (${node.headspace_cm.toFixed(1)}cm free). Piezo alarm sounding.`;
  } else {
    buzzerPill.textContent = "SILENT";
    buzzerPill.className =
      "font-label-caps text-label-caps px-2 py-0.5 rounded-full bg-surface-container text-on-surface-variant font-semibold";
    banner.classList.add("hidden");
    banner.classList.remove("flex");
  }
  silenceBtn.textContent = state.muteBuzzer ? "Unsilence" : "Silence";

  $("lid-state").textContent = `Lid State: ${node.lid_state}`;
  $("lid-cycles").textContent = `${node.lid_cycles} actuations`;

  $("env-temp").textContent = `${node.temp_c.toFixed(1)} °C`;
  $("env-humidity").textContent = `${node.humidity_pct.toFixed(1)} %`;
  $("env-ch4").textContent = `${node.ch4_ppm} ppm`;
  $("env-tilt").textContent = `${node.tilt_deg.toFixed(1)}° Z-Axis`;

  $("route-title").textContent = `${node.route_id} Collection Recommended`;
  $("route-desc").textContent = `${node.truck_id} is currently operating ${node.truck_dist_km.toFixed(1)} km away (ETA ${node.truck_eta_min}m).`;
  $("log-stream-topic").textContent = `Firebase RTDB: /${state.binId} • /controls/muteBuzzer`;
}

function renderChart(points) {
  if (!points || points.length === 0) return;

  const width = 1000;
  const height = 240;
  const coords = points.map((pt, idx) => {
    const x = points.length === 1 ? width : Math.round((idx / (points.length - 1)) * width);
    const y = Math.round(height - (Math.max(0, Math.min(100, pt.fill_pct)) / 100) * height);
    return { x, y, pt };
  });

  const linePoints = coords.map((c) => `${c.x},${c.y}`).join(" ");
  const areaPoints = `0,${height} ${linePoints} ${width},${height}`;

  $("chart-line").setAttribute("points", linePoints);
  $("chart-area").setAttribute("points", areaPoints);

  const last = coords[coords.length - 1];
  $("chart-dot-ping").setAttribute("cx", String(last.x));
  $("chart-dot-ping").setAttribute("cy", String(last.y));
  $("chart-dot").setAttribute("cx", String(last.x));
  $("chart-dot").setAttribute("cy", String(last.y));

  $("chart-tooltip-time").textContent = formatUtcTime(last.pt.recorded_ms);
  $("chart-tooltip-val").textContent = `${last.pt.fill_pct.toFixed(1)}% (${last.pt.headspace_cm.toFixed(1)}cm)`;

  const xaxis = $("chart-xaxis");
  const labelCount = Math.min(6, points.length);
  const labels = [];
  for (let i = 0; i < labelCount; i++) {
    const idx = Math.round((i / Math.max(1, labelCount - 1)) * (points.length - 1));
    const p = points[idx];
    const t = formatUtcTime(p.recorded_ms).slice(0, 5);
    const isLast = i === labelCount - 1;
    labels.push(
      `<span class="${isLast ? "text-on-surface font-semibold" : ""}">${t}${isLast ? " NOW" : ""} (${p.fill_pct.toFixed(1)}%)</span>`
    );
  }
  xaxis.innerHTML = labels.join("");
}

function severityBadge(severity) {
  const styles = {
    Critical: { wrap: "bg-error-container text-on-error-container", dot: "bg-error" },
    Warning: { wrap: "bg-tertiary-fixed text-on-tertiary-fixed", dot: "bg-tertiary" },
    Nominal: { wrap: "bg-primary-fixed text-on-primary-fixed", dot: "bg-primary" },
    Info: { wrap: "bg-surface-container text-on-surface-variant", dot: "bg-secondary" },
  };
  const s = styles[severity] || styles.Info;
  return `<span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-full ${s.wrap} font-label-caps text-label-caps font-semibold">
    <span class="w-1.5 h-1.5 rounded-full ${s.dot}"></span> ${severity}
  </span>`;
}

function renderLogs() {
  const tbody = $("logs-tbody");
  const sevFilter = SEVERITIES[state.severityIndex];
  const filtered =
    sevFilter === "ALL"
      ? state.logs
      : state.logs.filter((l) => l.severity === sevFilter);

  const total = filtered.length;
  const totalPages = Math.max(1, Math.ceil(total / state.limit));
  state.page = Math.min(state.page, totalPages);
  const start = (state.page - 1) * state.limit;
  const pageItems = filtered.slice(start, start + state.limit);

  if (pageItems.length === 0) {
    tbody.innerHTML = `<tr><td colspan="6" class="py-6 text-center text-on-surface-variant">No telemetry packets match the current filter.</td></tr>`;
  } else {
    tbody.innerHTML = pageItems
      .map((row) => {
        const ts = formatUtcTime(row.created_ms);
        const ackBtn = row.acknowledged
          ? `<span class="text-primary font-label-caps text-label-caps uppercase">Acked</span>`
          : row.severity === "Warning" || row.severity === "Critical"
          ? `<button data-ack="${row.id}" class="text-primary hover:text-primary-container font-semibold font-body-sm">Acknowledge</button>`
          : `<button data-details='${encodeURIComponent(JSON.stringify(row))}' class="text-on-surface-variant hover:text-on-surface font-body-sm">Details</button>`;
        return `<tr class="hover:bg-surface-container-low/60 transition-colors">
          <td class="py-space-sm px-space-md font-data-metric-sm text-data-metric-sm font-semibold">${ts}</td>
          <td class="py-space-sm px-space-md">
            <span class="font-semibold text-on-surface block">${row.event_type}</span>
            <span class="text-[11px] text-on-surface-variant font-label-caps uppercase">${row.source}</span>
          </td>
          <td class="py-space-sm px-space-md">${severityBadge(row.severity)}</td>
          <td class="py-space-sm px-space-md font-data-metric-sm text-data-metric-sm">${row.raw_payload}</td>
          <td class="py-space-sm px-space-md"><span class="text-on-surface-variant font-medium">${row.automated_action}</span></td>
          <td class="py-space-sm px-space-md text-right">${ackBtn}</td>
        </tr>`;
      })
      .join("");
  }

  $("logs-summary").textContent = `Showing ${pageItems.length} of ${total} recorded packets`;
  $("logs-page").textContent = `Page ${state.page} of ${totalPages}`;
  $("btn-prev").disabled = state.page <= 1;
  $("btn-next").disabled = state.page >= totalPages;
}

function appendLog(eventType, source, severity, rawPayload, automatedAction) {
  const entry = {
    id: `${Date.now()}-${Math.random().toString(16).slice(2, 6)}`,
    created_ms: Date.now(),
    event_type: eventType,
    source,
    severity,
    raw_payload: rawPayload,
    automated_action: automatedAction,
    acknowledged: false,
  };
  state.logs.unshift(entry);
  if (state.logs.length > 100) state.logs.pop();
  renderLogs();
}

function recordHistoryPoint(node) {
  state.historyPoints.push({
    recorded_ms: node.updated_ms || Date.now(),
    fill_pct: node.fill_pct,
    headspace_cm: node.headspace_cm,
  });
  if (state.historyPoints.length > 48) {
    state.historyPoints.shift();
  }
  renderChart(state.historyPoints);
}

async function toggleMuteBuzzer() {
  const nextVal = !state.muteBuzzer;
  state.muteBuzzer = nextVal;
  if (state.binData) {
    renderNode(normalizeBinPayload(state.binData));
  }

  if (state.firebaseReady && state.db) {
    try {
      await set(ref(state.db, "controls/muteBuzzer"), nextVal);
      showToast(nextVal ? "Buzzer muted via /controls/muteBuzzer" : "Buzzer re-armed", "success");
    } catch (err) {
      showToast(`Firebase write failed: ${err.message}`, "error");
    }
  } else {
    showToast(nextVal ? "Buzzer muted locally (configure Firebase)" : "Buzzer re-armed locally", "info");
  }

  appendLog(
    "Remote Buzzer Silence Toggled",
    "RTDB /controls/muteBuzzer",
    "Info",
    `muteBuzzer:${nextVal}`,
    nextVal ? "Piezo Muted Remotely" : "Piezo Re-Armed"
  );
}

async function sendControlCommand(actionKey, label) {
  if (state.firebaseReady && state.db) {
    try {
      await update(ref(state.db, "controls"), {
        [actionKey]: true,
        lastCommandAt: Date.now(),
      });
      showToast(`${label} command sent to Firebase RTDB`, "success");
    } catch (err) {
      showToast(`Firebase write failed: ${err.message}`, "error");
    }
  } else {
    showToast(`${label} logged (configure Firebase to persist)`, "info");
  }

  appendLog(
    label,
    "RTDB /controls",
    "Info",
    `cmd:${actionKey} • bin:${state.binId}`,
    "Command Queued"
  );
}

function connectFirebase() {
  const isPlaceholder =
    !firebaseConfig.databaseURL || firebaseConfig.databaseURL.includes("YOUR_PROJECT_ID");

  if (isPlaceholder) {
    showToast("Set your Firebase config in app.js to connect live RTDB", "info");
    // Render clean initial state from /bin_01 defaults until configured
    const demo = normalizeBinPayload({
      distance_cm: 15.9,
      fill_pct: 84.1,
      led: "ON",
      buzzer: "SILENT",
      timestamp: Date.now(),
    });
    state.binData = demo;
    renderNode(demo);
    recordHistoryPoint(demo);
    appendLog(
      "Awaiting Firebase Config",
      "Firebase v10 SDK",
      "Info",
      "path:/bin_01 & /controls/muteBuzzer",
      "Edit firebaseConfig in app.js"
    );
    return;
  }

  const app = initializeApp(firebaseConfig);
  const db = getDatabase(app);
  state.db = db;
  state.firebaseReady = true;

  // Listen to /bin01 in real time (with fallback to /bin_01 if /bin01 is empty)
  const applySnapshot = (val, sourcePath) => {
    if (!val) return;
    state.binData = val;
    const node = normalizeBinPayload(val);
    renderNode(node);
    recordHistoryPoint(node);

    const sev = node.fill_pct >= 85 ? "Critical" : node.fill_pct >= 70 ? "Warning" : "Nominal";
    appendLog(
      "ESP32 Telemetry Frame",
      `HC-SR04 /${sourcePath}`,
      sev,
      `fill:${node.fill_pct}% • dist:${node.headspace_cm}cm • led:${node.led_on ? "ON" : "OFF"}`,
      node.buzzer_active === "ACTIVE" ? "Buzzer Alarm Active" : "Synced to RTDB"
    );
  };

  onValue(ref(db, "bin01"), (snapshot) => {
    const val = snapshot.val();
    if (val) {
      state.binId = "bin01";
      applySnapshot(val, "bin01");
    }
  });

  onValue(ref(db, "bin_01"), (snapshot) => {
    const val = snapshot.val();
    if (val && !state.binData) {
      state.binId = "bin_01";
      applySnapshot(val, "bin_01");
    }
  });

  // Listen to /controls/muteBuzzer in real time
  const muteRef = ref(db, "controls/muteBuzzer");
  onValue(muteRef, (snapshot) => {
    state.muteBuzzer = Boolean(snapshot.val());
    if (state.binData) {
      renderNode(normalizeBinPayload(state.binData));
    }
  });

  // Optional: listen to /bin_01/history if ESP32 or Cloud Function writes history
  const histQuery = query(ref(db, `${state.binId}/history`), limitToLast(48));
  onValue(histQuery, (snapshot) => {
    const val = snapshot.val();
    if (!val) return;
    const pts = Object.values(val)
      .map((p) => ({
        recorded_ms: parseTimestampMs(p.timestamp ?? p.recorded_at) || Date.now(),
        fill_pct: Number(p.fill_pct ?? 0),
        headspace_cm: Number(p.headspace_cm ?? p.distance_cm ?? 0),
      }))
      .sort((a, b) => a.recorded_ms - b.recorded_ms);
    if (pts.length > 0) {
      state.historyPoints = pts;
      renderChart(state.historyPoints);
    }
  });
}

function wireEvents() {
  $("zone-select").addEventListener("change", (e) => {
    state.binId = e.target.value;
    showToast(`Switched view to /${state.binId}`, "info");
  });

  $("range-switcher").addEventListener("click", (e) => {
    const btn = e.target.closest("button");
    if (!btn) return;
    state.range = btn.textContent.trim();
    for (const b of $("range-switcher").querySelectorAll("button")) {
      const active = b === btn;
      b.className = active
        ? "px-space-sm py-1 rounded bg-surface-container font-body-sm text-body-sm font-semibold text-primary shadow-sm"
        : "px-space-sm py-1 rounded font-body-sm text-body-sm text-on-surface-variant hover:text-on-surface transition-colors";
    }
    renderChart(state.historyPoints);
  });

  $("btn-silence").addEventListener("click", toggleMuteBuzzer);
  $("btn-banner-silence").addEventListener("click", toggleMuteBuzzer);
  $("btn-chirp").addEventListener("click", () => sendControlCommand("testChirp", "Test Chirp"));
  $("btn-recalibrate").addEventListener("click", () =>
    sendControlCommand("recalibrate", "Recalibrate Sensor")
  );
  $("btn-dispatch").addEventListener("click", () =>
    sendControlCommand("dispatchPickup", "Dispatch Pickup")
  );

  $("btn-filter").addEventListener("click", () => {
    state.severityIndex = (state.severityIndex + 1) % SEVERITIES.length;
    state.page = 1;
    $("filter-label").textContent = `Filter: ${SEVERITIES[state.severityIndex]}`;
    renderLogs();
  });

  $("btn-export").addEventListener("click", () => {
    const blob = new Blob([JSON.stringify(state.logs, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${state.binId}-telemetry-logs.json`;
    a.click();
    URL.revokeObjectURL(url);
  });

  $("btn-prev").addEventListener("click", () => {
    if (state.page > 1) {
      state.page -= 1;
      renderLogs();
    }
  });
  $("btn-next").addEventListener("click", () => {
    state.page += 1;
    renderLogs();
  });

  $("logs-tbody").addEventListener("click", (e) => {
    const ackBtn = e.target.closest("[data-ack]");
    if (ackBtn) {
      const id = ackBtn.getAttribute("data-ack");
      const item = state.logs.find((l) => l.id === id);
      if (item) item.acknowledged = true;
      renderLogs();
      showToast("Alert acknowledged", "success");
      return;
    }

    const detailsBtn = e.target.closest("[data-details]");
    if (detailsBtn) {
      const row = JSON.parse(decodeURIComponent(detailsBtn.getAttribute("data-details")));
      $("modal-body").textContent = JSON.stringify(row, null, 2);
      $("details-modal").classList.remove("hidden");
      $("details-modal").classList.add("flex");
    }
  });

  $("modal-close").addEventListener("click", () => {
    $("details-modal").classList.add("hidden");
    $("details-modal").classList.remove("flex");
  });
}

function init() {
  const updateClock = () => {
    $("utc-clock").textContent = `${new Date().toISOString().slice(11, 19)} UTC`;
    updateHeartbeatStatus();
  };
  updateClock();
  setInterval(updateClock, 1000);

  // Set zone selector to /bin01 (and /bin_01)
  const select = $("zone-select");
  select.innerHTML = `<option value="bin01">Zone 4B - Central Compactor 03 (/bin01)</option><option value="bin_01">Zone 4B - Legacy Path (/bin_01)</option>`;
  select.value = "bin01";

  wireEvents();
  connectFirebase();
}

init();
