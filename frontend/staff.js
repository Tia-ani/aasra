(() => {
  const PASSCODE_KEY = "aasra_staff_passcode";
  const config = window.AASRA_CONFIG || {};
  const apiBase = (config.API_BASE_URL || "").replace(/\/+$/, "");

  const passcodeForm = document.getElementById("passcode-form");
  const passcodeInput = document.getElementById("passcode-input");
  const passcodeState = document.getElementById("passcode-state");
  const clearPasscodeBtn = document.getElementById("clear-passcode-btn");
  const refreshBtn = document.getElementById("refresh-btn");
  const statusEl = document.getElementById("status-message");
  const listEl = document.getElementById("staff-shelter-list");

  function getPasscode() {
    return sessionStorage.getItem(PASSCODE_KEY) || "";
  }

  function updatePasscodeUI() {
    const saved = getPasscode();
    if (saved) {
      passcodeState.textContent = "Ready (this tab)";
      passcodeState.className = "tag tag-ok";
    } else {
      passcodeState.textContent = "Not entered";
      passcodeState.className = "tag";
    }
  }

  passcodeForm.addEventListener("submit", (e) => {
    e.preventDefault();
    const val = passcodeInput.value;
    if (!val) return;
    sessionStorage.setItem(PASSCODE_KEY, val);
    passcodeInput.value = "";
    updatePasscodeUI();
  });

  clearPasscodeBtn.addEventListener("click", () => {
    sessionStorage.removeItem(PASSCODE_KEY);
    passcodeInput.value = "";
    updatePasscodeUI();
  });

  function setStatus(message, isError = false) {
    statusEl.textContent = message;
    statusEl.className = isError ? "status-message error" : "status-message";
  }

  function bedClass(freeBeds) {
    if (freeBeds <= 0) return "beds-none";
    if (freeBeds < 5) return "beds-low";
    return "beds-high";
  }

  function formatUpdatedAt(iso) {
    if (!iso) return "";
    const dt = new Date(iso);
    if (Number.isNaN(dt.getTime())) return "";
    return `Updated ${dt.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}`;
  }

  async function saveBeds(shelter, newVal, feedbackEl, badgeEl, countEl, labelEl, updatedEl, saveBtn) {
    if (!apiBase) {
      feedbackEl.textContent = "Set API_BASE_URL in frontend/config.js to save to AWS.";
      feedbackEl.className = "card-feedback error";
      return;
    }

    const passcode = getPasscode() || passcodeInput.value;
    if (!passcode) {
      feedbackEl.textContent = "Enter the staff passcode above first.";
      feedbackEl.className = "card-feedback error";
      return;
    }

    // Store in sessionStorage if typed directly without clicking "Use passcode"
    if (!getPasscode() && passcodeInput.value) {
      sessionStorage.setItem(PASSCODE_KEY, passcodeInput.value);
      passcodeInput.value = "";
      updatePasscodeUI();
    }

    const parsed = Number(newVal);
    if (!Number.isInteger(parsed) || parsed < 0 || parsed > shelter.capacity) {
      feedbackEl.textContent = `Enter a whole number from 0 to ${shelter.capacity}.`;
      feedbackEl.className = "card-feedback error";
      return;
    }

    saveBtn.disabled = true;
    feedbackEl.textContent = "Saving…";
    feedbackEl.className = "card-feedback";

    try {
      const res = await fetch(`${apiBase}/shelters/${encodeURIComponent(shelter.shelterId)}`, {
        method: "PATCH",
        headers: {
          "Content-Type": "application/json",
          "X-Staff-Passcode": passcode,
        },
        body: JSON.stringify({ freeBeds: parsed }),
      });

      const data = await res.json().catch(() => ({}));

      if (res.status === 401) {
        feedbackEl.textContent = "Unauthorized — check your staff passcode.";
        feedbackEl.className = "card-feedback error";
        return;
      }

      if (!res.ok) {
        feedbackEl.textContent = data.error || `Update failed (HTTP ${res.status}).`;
        feedbackEl.className = "card-feedback error";
        return;
      }

      const updated = data.shelter || { ...shelter, freeBeds: parsed };
      shelter.freeBeds = Number(updated.freeBeds);
      shelter.updatedAt = updated.updatedAt;

      badgeEl.className = `beds-badge ${bedClass(shelter.freeBeds)}`;
      countEl.textContent = String(shelter.freeBeds);
      labelEl.textContent = shelter.freeBeds === 1 ? "bed free" : "beds free";
      updatedEl.textContent = formatUpdatedAt(shelter.updatedAt);

      feedbackEl.textContent = `Saved: ${shelter.freeBeds} free beds (simulated).`;
      feedbackEl.className = "card-feedback success";
    } catch (err) {
      feedbackEl.textContent = `Network error (${err.message}).`;
      feedbackEl.className = "card-feedback error";
    } finally {
      saveBtn.disabled = false;
    }
  }

  function renderShelters(shelters) {
    listEl.innerHTML = "";
    if (!shelters.length) {
      setStatus("No shelters found.");
      return;
    }

    setStatus(`Loaded ${shelters.length} shelters.`);

    shelters.forEach((shelter) => {
      const capacity = Number(shelter.capacity ?? 0);
      const freeBeds = Number(shelter.freeBeds ?? 0);

      const card = document.createElement("article");
      card.className = "shelter-card";

      const top = document.createElement("div");
      top.className = "card-top";

      const info = document.createElement("div");
      const name = document.createElement("h3");
      name.className = "shelter-name";
      name.textContent = shelter.name;

      const meta = document.createElement("div");
      meta.className = "meta-row";

      const areaTag = document.createElement("span");
      areaTag.className = "tag";
      areaTag.textContent = shelter.area;
      meta.appendChild(areaTag);

      if (shelter.nsCode) {
        const codeTag = document.createElement("span");
        codeTag.className = "tag";
        codeTag.textContent = `NS ${shelter.nsCode}`;
        meta.appendChild(codeTag);
      }

      const capTag = document.createElement("span");
      capTag.className = "tag";
      capTag.textContent = `Capacity: ${capacity} (DUSIB)`;
      meta.appendChild(capTag);

      info.appendChild(name);
      info.appendChild(meta);

      const badge = document.createElement("div");
      badge.className = `beds-badge ${bedClass(freeBeds)}`;
      const count = document.createElement("strong");
      count.textContent = String(freeBeds);
      const label = document.createElement("span");
      label.textContent = freeBeds === 1 ? "bed free" : "beds free";
      const simTag = document.createElement("small");
      simTag.textContent = "simulated";
      badge.appendChild(count);
      badge.appendChild(label);
      badge.appendChild(simTag);

      top.appendChild(info);
      top.appendChild(badge);

      const editor = document.createElement("div");
      editor.className = "bed-editor";

      const minusBtn = document.createElement("button");
      minusBtn.type = "button";
      minusBtn.className = "btn-step";
      minusBtn.textContent = "−";
      minusBtn.setAttribute("aria-label", `Decrease free beds for ${shelter.name}`);

      const numInput = document.createElement("input");
      numInput.type = "number";
      numInput.min = "0";
      numInput.max = String(capacity);
      numInput.step = "1";
      numInput.value = String(freeBeds);
      numInput.className = "bed-input";
      numInput.setAttribute("aria-label", `Simulated free beds for ${shelter.name}`);

      const plusBtn = document.createElement("button");
      plusBtn.type = "button";
      plusBtn.className = "btn-step";
      plusBtn.textContent = "+";
      plusBtn.setAttribute("aria-label", `Increase free beds for ${shelter.name}`);

      const saveBtn = document.createElement("button");
      saveBtn.type = "button";
      saveBtn.className = "btn-primary";
      saveBtn.textContent = "Save";

      minusBtn.addEventListener("click", () => {
        const cur = Number.parseInt(numInput.value || "0", 10);
        numInput.value = String(Math.max(0, Number.isNaN(cur) ? 0 : cur - 1));
      });

      plusBtn.addEventListener("click", () => {
        const cur = Number.parseInt(numInput.value || "0", 10);
        numInput.value = String(Math.min(capacity, Number.isNaN(cur) ? 0 : cur + 1));
      });

      editor.appendChild(minusBtn);
      editor.appendChild(numInput);
      editor.appendChild(plusBtn);
      editor.appendChild(saveBtn);

      const feedback = document.createElement("p");
      feedback.className = "card-feedback";
      feedback.setAttribute("aria-live", "polite");

      const updated = document.createElement("p");
      updated.className = "updated-at";
      updated.textContent = formatUpdatedAt(shelter.updatedAt);

      saveBtn.addEventListener("click", () => {
        saveBeds(shelter, numInput.value, feedback, badge, count, label, updated, saveBtn);
      });

      card.appendChild(top);
      card.appendChild(editor);
      card.appendChild(feedback);
      card.appendChild(updated);
      listEl.appendChild(card);
    });
  }

  async function loadShelters() {
    setStatus("Loading shelters…");
    listEl.innerHTML = "";
    const endpoint = apiBase ? `${apiBase}/shelters` : "../seed/shelters.json";
    try {
      const res = await fetch(endpoint, { cache: "no-store" });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      const shelters = Array.isArray(data.shelters) ? data.shelters : [];
      shelters.sort((a, b) => (a.name || "").localeCompare(b.name || ""));
      renderShelters(shelters);
    } catch (err) {
      setStatus(`Could not load shelters (${err.message}).`, true);
    }
  }

  updatePasscodeUI();
  refreshBtn.addEventListener("click", loadShelters);
  loadShelters();
})();
