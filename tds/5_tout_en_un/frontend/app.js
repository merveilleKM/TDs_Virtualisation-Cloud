const API_URL = (window.APP_CONFIG && window.APP_CONFIG.API_URL) || "http://localhost:5000";

const valeurEl = document.getElementById("valeur");
const statusEl = document.getElementById("status");

async function callApi(endpoint, method = "GET") {
  statusEl.textContent = "Chargement…";
  try {
    const res = await fetch(`${API_URL}${endpoint}`, { method });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    valeurEl.textContent = data.compteur;
    statusEl.textContent = "OK";
  } catch (err) {
    statusEl.textContent = `Erreur : ${err.message}`;
  }
}

document.getElementById("btn-incr").addEventListener("click", () => callApi("/incr", "POST"));
document.getElementById("btn-decr").addEventListener("click", () => callApi("/decr", "POST"));
document.getElementById("btn-refresh").addEventListener("click", () => callApi("/cpt"));

// Chargement initial
callApi("/cpt");