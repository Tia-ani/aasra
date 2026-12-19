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

  const registerForm = document.getElementById("register-form");
  const regPhoneInput = document.getElementById("reg-phone");
  const regAreaSelect = document.getElementById("reg-area");
  const regConsentInput = document.getElementById("reg-consent");
  const regSubmitBtn = document.getElementById("reg-submit-btn");
  const regFeedback = document.getElementById("reg-feedback");
  const refreshPeopleBtn = document.getElementById("refresh-people-btn");
  const morningResetBtn = document.getElementById("morning-reset-btn");
  const morningResetFeedback = document.getElementById("morning-reset-feedback");
  const peopleStatusEl = document.getElementById("people-status");
  const peopleListEl = document.getElementById("people-list");

  const sendAlertsBtn = document.getElementById("send-alerts-btn");
  const refreshOutboxBtn = document.getElementById("refresh-outbox-btn");
  const sendAlertsFeedback = document.getElementById("send-alerts-feedback");
  const outboxStatusEl = document.getElementById("outbox-status");
  const outboxListEl = document.getElementById("outbox-list");

  const refreshReportsBtn = document.getElementById("refresh-reports-btn");
  const reportsStatusEl = document.getElementById("reports-status");
  const reportsListEl = document.getElementById("reports-list");

  let loadedShelters = [];
  let loadedPeople = [];
  let loadedReports = [];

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
    loadPeople();
    loadOutbox();
    loadReports();
  });

  clearPasscodeBtn.addEventListener("click", () => {
    sessionStorage.removeItem(PASSCODE_KEY);
    passcodeInput.value = "";
    updatePasscodeUI();
    peopleListEl.innerHTML = "";
    peopleStatusEl.textContent = "Enter the staff passcode above to view registered people.";
    peopleStatusEl.className = "status-message";
    outboxListEl.innerHTML = "";
    sendAlertsFeedback.textContent = "";
    morningResetFeedback.textContent = "";
    outboxStatusEl.textContent = "Enter the staff passcode above to view the simulated SMS outbox.";
    outboxStatusEl.className = "status-message";
    reportsListEl.innerHTML = "";
    reportsStatusEl.textContent = "Enter the staff passcode above to view incoming reports.";
    reportsStatusEl.className = "status-message";
  });

  function setStatus(message, isError = false) {
    statusEl.textContent = message;
    statusEl.className = isError ? "status-message error" : "status-message";
  }

  function bedStatus(freeBeds) {
    if (freeBeds <= 0) return { cls: "beds-none", label: "Full" };
    if (freeBeds <= 5) return { cls: "beds-low", label: "Few beds" };
    return { cls: "beds-high", label: "Beds free" };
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

      const statusInfo = bedStatus(shelter.freeBeds);
      badgeEl.className = `beds-badge ${statusInfo.cls}`;
      countEl.textContent = String(shelter.freeBeds);
      labelEl.textContent = statusInfo.label;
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

      const statusInfo = bedStatus(freeBeds);
      const badge = document.createElement("div");
      badge.className = `beds-badge ${statusInfo.cls}`;
      const count = document.createElement("strong");
      count.textContent = String(freeBeds);
      const label = document.createElement("span");
      label.textContent = statusInfo.label;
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

  function populateAreaOptions(shelters) {
    const areas = [...new Set(shelters.map((s) => s.area).filter(Boolean))].sort();
    const prev = regAreaSelect.value;
    regAreaSelect.innerHTML = "";

    const placeholder = document.createElement("option");
    placeholder.value = "";
    placeholder.textContent = areas.length ? "Select area" : "No areas available";
    regAreaSelect.appendChild(placeholder);

    areas.forEach((area) => {
      const opt = document.createElement("option");
      opt.value = area;
      opt.textContent = area;
      regAreaSelect.appendChild(opt);
    });

    if (prev && areas.includes(prev)) {
      regAreaSelect.value = prev;
    }
  }

  function statusBadgeClass(status) {
    if (status === "active") return "tag tag-ok";
    if (status === "sheltered") return "tag tag-sheltered";
    if (status === "opted_out") return "tag tag-opted-out";
    return "tag";
  }

  function findShelterName(shelterId) {
    if (!shelterId) return "Unknown shelter";
    const match = loadedShelters.find((s) => s.shelterId === shelterId);
    return match ? match.name : shelterId;
  }

  async function updatePersonStatus(person, payload, feedbackEl, buttons) {
    if (!apiBase) {
      feedbackEl.textContent = "Set API_BASE_URL in frontend/config.js to update via AWS.";
      feedbackEl.className = "card-feedback error";
      return;
    }
    if (!person.personId) {
      feedbackEl.textContent = "Missing personId — run the backfill script first.";
      feedbackEl.className = "card-feedback error";
      return;
    }

    const passcode = getPasscode() || passcodeInput.value;
    if (!passcode) {
      feedbackEl.textContent = "Enter the staff passcode above first.";
      feedbackEl.className = "card-feedback error";
      return;
    }
    if (!getPasscode() && passcodeInput.value) {
      sessionStorage.setItem(PASSCODE_KEY, passcodeInput.value);
      passcodeInput.value = "";
      updatePasscodeUI();
    }

    buttons.forEach((b) => {
      b.disabled = true;
    });
    feedbackEl.textContent = "Updating…";
    feedbackEl.className = "card-feedback";

    try {
      const res = await fetch(`${apiBase}/people/${encodeURIComponent(person.personId)}`, {
        method: "PATCH",
        headers: {
          "Content-Type": "application/json",
          "X-Staff-Passcode": passcode,
        },
        body: JSON.stringify(payload),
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

      await Promise.all([loadShelters(), loadPeople()]);
    } catch (err) {
      feedbackEl.textContent = `Network error (${err.message}).`;
      feedbackEl.className = "card-feedback error";
    } finally {
      buttons.forEach((b) => {
        b.disabled = false;
      });
    }
  }

  function renderPeople(people) {
    loadedPeople = people;
    peopleListEl.innerHTML = "";
    if (!people.length) {
      peopleStatusEl.textContent = "No registered test numbers yet.";
      peopleStatusEl.className = "status-message";
      return;
    }

    peopleStatusEl.textContent = `Showing ${people.length} registered ${people.length === 1 ? "person" : "people"} (masked).`;
    peopleStatusEl.className = "status-message";

    people.forEach((person) => {
      const card = document.createElement("article");
      card.className = "person-card";

      const topRow = document.createElement("div");
      topRow.className = "person-top";

      const left = document.createElement("div");
      const phone = document.createElement("strong");
      phone.className = "masked-phone";
      phone.textContent = person.maskedPhone;

      const meta = document.createElement("div");
      meta.className = "meta-row";

      const areaTag = document.createElement("span");
      areaTag.className = "tag";
      areaTag.textContent = person.area || "Unknown area";
      meta.appendChild(areaTag);

      const statusTag = document.createElement("span");
      statusTag.className = statusBadgeClass(person.status);
      statusTag.textContent = person.status || "active";
      meta.appendChild(statusTag);

      left.appendChild(phone);
      left.appendChild(meta);

      const consent = document.createElement("span");
      consent.className = "updated-at";
      consent.textContent = person.consentAt
        ? `Consent ${formatUpdatedAt(person.consentAt).replace(/^Updated /, "")}`
        : "";

      topRow.appendChild(left);
      topRow.appendChild(consent);
      card.appendChild(topRow);

      const feedback = document.createElement("p");
      feedback.className = "card-feedback";
      feedback.setAttribute("aria-live", "polite");

      const actionsRow = document.createElement("div");
      actionsRow.className = "person-actions";

      if (person.status === "active") {
        const shelterSelect = document.createElement("select");
        shelterSelect.className = "shelter-select";
        shelterSelect.setAttribute("aria-label", `Select shelter for ${person.maskedPhone}`);

        const sortedShelters = [...loadedShelters].sort((a, b) => {
          const aMatch = a.area === person.area ? 0 : 1;
          const bMatch = b.area === person.area ? 0 : 1;
          if (aMatch !== bMatch) return aMatch - bMatch;
          return Number(b.freeBeds || 0) - Number(a.freeBeds || 0);
        });

        sortedShelters.forEach((s) => {
          const opt = document.createElement("option");
          opt.value = s.shelterId;
          opt.textContent = `${s.name} (${s.freeBeds} free)`;
          shelterSelect.appendChild(opt);
        });

        const stayingBtn = document.createElement("button");
        stayingBtn.type = "button";
        stayingBtn.className = "btn-primary";
        stayingBtn.textContent = "Staying here";

        const optOutBtn = document.createElement("button");
        optOutBtn.type = "button";
        optOutBtn.className = "btn-danger";
        optOutBtn.textContent = "Opt out";

        stayingBtn.addEventListener("click", () => {
          if (!shelterSelect.value) {
            feedback.textContent = "Select a shelter first.";
            feedback.className = "card-feedback error";
            return;
          }
          updatePersonStatus(
            person,
            { action: "arrived", shelterId: shelterSelect.value },
            feedback,
            [stayingBtn, optOutBtn]
          );
        });

        optOutBtn.addEventListener("click", () => {
          const confirmed = window.confirm(
            `Permanently opt out ${person.maskedPhone}? Alerts will stop permanently and cannot be resumed.`
          );
          if (!confirmed) return;
          updatePersonStatus(person, { action: "opt_out" }, feedback, [stayingBtn, optOutBtn]);
        });

        actionsRow.appendChild(shelterSelect);
        actionsRow.appendChild(stayingBtn);
        actionsRow.appendChild(optOutBtn);
      } else if (person.status === "sheltered") {
        const stayingLabel = document.createElement("span");
        stayingLabel.className = "staying-label";
        stayingLabel.textContent = `Staying at ${findShelterName(person.shelterId)}`;

        const leftBtn = document.createElement("button");
        leftBtn.type = "button";
        leftBtn.className = "btn-secondary";
        leftBtn.textContent = "Left";

        const optOutBtn = document.createElement("button");
        optOutBtn.type = "button";
        optOutBtn.className = "btn-danger";
        optOutBtn.textContent = "Opt out";

        leftBtn.addEventListener("click", () => {
          updatePersonStatus(person, { action: "left" }, feedback, [leftBtn, optOutBtn]);
        });

        optOutBtn.addEventListener("click", () => {
          const confirmed = window.confirm(
            `Permanently opt out ${person.maskedPhone}? Alerts will stop permanently and cannot be resumed.`
          );
          if (!confirmed) return;
          updatePersonStatus(person, { action: "opt_out" }, feedback, [leftBtn, optOutBtn]);
        });

        actionsRow.appendChild(stayingLabel);
        actionsRow.appendChild(leftBtn);
        actionsRow.appendChild(optOutBtn);
      } else if (person.status === "opted_out") {
        const note = document.createElement("span");
        note.className = "updated-at";
        note.textContent = "Permanently opted out — no alerts will be generated.";
        actionsRow.appendChild(note);
      }

      card.appendChild(actionsRow);
      card.appendChild(feedback);
      peopleListEl.appendChild(card);
    });
  }

  async function loadPeople() {
    if (!apiBase) {
      peopleStatusEl.textContent = "Set API_BASE_URL in frontend/config.js to load registered people.";
      peopleStatusEl.className = "status-message";
      return;
    }
    const passcode = getPasscode();
    if (!passcode) {
      peopleListEl.innerHTML = "";
      peopleStatusEl.textContent = "Enter the staff passcode above to view registered people.";
      peopleStatusEl.className = "status-message";
      return;
    }

    peopleStatusEl.textContent = "Loading registered people…";
    peopleStatusEl.className = "status-message";

    try {
      const res = await fetch(`${apiBase}/people`, {
        headers: { "X-Staff-Passcode": passcode },
        cache: "no-store",
      });
      const data = await res.json().catch(() => ({}));
      if (res.status === 401) {
        peopleListEl.innerHTML = "";
        peopleStatusEl.textContent = "Unauthorized — check your staff passcode.";
        peopleStatusEl.className = "status-message error";
        return;
      }
      if (!res.ok) {
        peopleStatusEl.textContent = data.error || `Could not load people (HTTP ${res.status}).`;
        peopleStatusEl.className = "status-message error";
        return;
      }
      renderPeople(Array.isArray(data.people) ? data.people : []);
    } catch (err) {
      peopleStatusEl.textContent = `Network error (${err.message}).`;
      peopleStatusEl.className = "status-message error";
    }
  }

  registerForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!apiBase) {
      regFeedback.textContent = "Set API_BASE_URL in frontend/config.js to register via AWS.";
      regFeedback.className = "card-feedback error";
      return;
    }

    const passcode = getPasscode() || passcodeInput.value;
    if (!passcode) {
      regFeedback.textContent = "Enter the staff passcode above first.";
      regFeedback.className = "card-feedback error";
      return;
    }
    if (!getPasscode() && passcodeInput.value) {
      sessionStorage.setItem(PASSCODE_KEY, passcodeInput.value);
      passcodeInput.value = "";
      updatePasscodeUI();
    }

    if (!regConsentInput.checked) {
      regFeedback.textContent = "Consent must be ticked before registering.";
      regFeedback.className = "card-feedback error";
      return;
    }

    regSubmitBtn.disabled = true;
    regFeedback.textContent = "Registering…";
    regFeedback.className = "card-feedback";

    try {
      const res = await fetch(`${apiBase}/people`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Staff-Passcode": passcode,
        },
        body: JSON.stringify({
          phone: regPhoneInput.value.trim(),
          area: regAreaSelect.value,
          consent: regConsentInput.checked,
        }),
      });
      const data = await res.json().catch(() => ({}));

      if (res.status === 401) {
        regFeedback.textContent = "Unauthorized — check your staff passcode.";
        regFeedback.className = "card-feedback error";
        return;
      }
      if (res.status === 409) {
        regFeedback.textContent = data.error || "This phone number is already registered.";
        regFeedback.className = "card-feedback error";
        return;
      }
      if (!res.ok) {
        regFeedback.textContent = data.error || `Registration failed (HTTP ${res.status}).`;
        regFeedback.className = "card-feedback error";
        return;
      }

      const person = data.person || {};
      regFeedback.textContent = `Registered ${person.maskedPhone || "test number"} (${person.area || ""}).`;
      regFeedback.className = "card-feedback success";
      regPhoneInput.value = "";
      regConsentInput.checked = false;
      loadPeople();
    } catch (err) {
      regFeedback.textContent = `Network error (${err.message}).`;
      regFeedback.className = "card-feedback error";
    } finally {
      regSubmitBtn.disabled = false;
    }
  });

  function renderOutbox(messages) {
    outboxListEl.innerHTML = "";
    if (!messages.length) {
      outboxStatusEl.textContent = "No simulated SMS messages yet. Click 'Send alerts now' to generate them.";
      outboxStatusEl.className = "status-message";
      return;
    }

    outboxStatusEl.textContent = `Showing ${messages.length} newest simulated SMS ${messages.length === 1 ? "message" : "messages"} (max 50).`;
    outboxStatusEl.className = "status-message";

    messages.forEach((msg) => {
      const card = document.createElement("article");
      card.className = "outbox-card";

      const header = document.createElement("div");
      header.className = "outbox-header";

      const left = document.createElement("div");
      left.className = "outbox-recipient";

      const phone = document.createElement("strong");
      phone.className = "masked-phone";
      phone.textContent = msg.maskedPhone || "+91 XXXXX XXXXX";

      const areaTag = document.createElement("span");
      areaTag.className = "tag";
      areaTag.textContent = msg.area || "";

      left.appendChild(phone);
      if (msg.area) left.appendChild(areaTag);

      const time = document.createElement("span");
      time.className = "updated-at";
      time.textContent = msg.createdAt
        ? formatUpdatedAt(msg.createdAt).replace(/^Updated /, "")
        : "";

      header.appendChild(left);
      header.appendChild(time);

      const bubble = document.createElement("p");
      bubble.className = "sms-bubble";
      bubble.textContent = msg.text || "";

      card.appendChild(header);
      card.appendChild(bubble);
      outboxListEl.appendChild(card);
    });
  }

  async function loadOutbox() {
    if (!apiBase) {
      outboxStatusEl.textContent = "Set API_BASE_URL in frontend/config.js to view the outbox.";
      outboxStatusEl.className = "status-message";
      return;
    }
    const passcode = getPasscode();
    if (!passcode) {
      outboxListEl.innerHTML = "";
      outboxStatusEl.textContent = "Enter the staff passcode above to view the simulated SMS outbox.";
      outboxStatusEl.className = "status-message";
      return;
    }

    outboxStatusEl.textContent = "Loading outbox…";
    outboxStatusEl.className = "status-message";

    try {
      const res = await fetch(`${apiBase}/outbox`, {
        headers: { "X-Staff-Passcode": passcode },
        cache: "no-store",
      });
      const data = await res.json().catch(() => ({}));
      if (res.status === 401) {
        outboxListEl.innerHTML = "";
        outboxStatusEl.textContent = "Unauthorized — check your staff passcode.";
        outboxStatusEl.className = "status-message error";
        return;
      }
      if (!res.ok) {
        outboxStatusEl.textContent = data.error || `Could not load outbox (HTTP ${res.status}).`;
        outboxStatusEl.className = "status-message error";
        return;
      }
      renderOutbox(Array.isArray(data.messages) ? data.messages : []);
    } catch (err) {
      outboxStatusEl.textContent = `Network error (${err.message}).`;
      outboxStatusEl.className = "status-message error";
    }
  }

  sendAlertsBtn.addEventListener("click", async () => {
    if (!apiBase) {
      sendAlertsFeedback.textContent = "Set API_BASE_URL in frontend/config.js to trigger alerts.";
      sendAlertsFeedback.className = "card-feedback error";
      return;
    }

    const passcode = getPasscode() || passcodeInput.value;
    if (!passcode) {
      sendAlertsFeedback.textContent = "Enter the staff passcode above first.";
      sendAlertsFeedback.className = "card-feedback error";
      return;
    }
    if (!getPasscode() && passcodeInput.value) {
      sessionStorage.setItem(PASSCODE_KEY, passcodeInput.value);
      passcodeInput.value = "";
      updatePasscodeUI();
    }

    sendAlertsBtn.disabled = true;
    sendAlertsFeedback.textContent = "Generating simulated alerts…";
    sendAlertsFeedback.className = "card-feedback";

    try {
      const res = await fetch(`${apiBase}/alerts/send`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Staff-Passcode": passcode,
        },
      });
      const data = await res.json().catch(() => ({}));
      if (res.status === 401) {
        sendAlertsFeedback.textContent = "Unauthorized — check your staff passcode.";
        sendAlertsFeedback.className = "card-feedback error";
        return;
      }
      if (!res.ok) {
        sendAlertsFeedback.textContent = data.error || `Failed to send alerts (HTTP ${res.status}).`;
        sendAlertsFeedback.className = "card-feedback error";
        return;
      }

      const created = Number(data.created ?? 0);
      sendAlertsFeedback.textContent = `Created ${created} simulated SMS ${created === 1 ? "message" : "messages"} (not sent to any phone).`;
      sendAlertsFeedback.className = "card-feedback success";
      loadOutbox();
    } catch (err) {
      sendAlertsFeedback.textContent = `Network error (${err.message}).`;
      sendAlertsFeedback.className = "card-feedback error";
    } finally {
      sendAlertsBtn.disabled = false;
    }
  });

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
      loadedShelters = shelters;
      populateAreaOptions(shelters);
      renderShelters(shelters);
      if (loadedPeople.length) {
        renderPeople(loadedPeople);
      }
      if (loadedReports.length) {
        renderReports(loadedReports);
      }
    } catch (err) {
      setStatus(`Could not load shelters (${err.message}).`, true);
    }
  }

  morningResetBtn.addEventListener("click", async () => {
    if (!apiBase) {
      morningResetFeedback.textContent = "Set API_BASE_URL in frontend/config.js to run reset via AWS.";
      morningResetFeedback.className = "card-feedback error";
      return;
    }

    const passcode = getPasscode() || passcodeInput.value;
    if (!passcode) {
      morningResetFeedback.textContent = "Enter the staff passcode above first.";
      morningResetFeedback.className = "card-feedback error";
      return;
    }
    if (!getPasscode() && passcodeInput.value) {
      sessionStorage.setItem(PASSCODE_KEY, passcodeInput.value);
      passcodeInput.value = "";
      updatePasscodeUI();
    }

    morningResetBtn.disabled = true;
    morningResetFeedback.textContent = "Running morning reset…";
    morningResetFeedback.className = "card-feedback";

    try {
      const res = await fetch(`${apiBase}/reset/morning`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Staff-Passcode": passcode,
        },
      });
      const data = await res.json().catch(() => ({}));
      if (res.status === 401) {
        morningResetFeedback.textContent = "Unauthorized — check your staff passcode.";
        morningResetFeedback.className = "card-feedback error";
        return;
      }
      if (!res.ok) {
        morningResetFeedback.textContent = data.error || `Reset failed (HTTP ${res.status}).`;
        morningResetFeedback.className = "card-feedback error";
        return;
      }

      const resetCount = Number(data.reset ?? 0);
      const bedsRestored = Number(data.bedsRestored ?? 0);
      morningResetFeedback.textContent = `Morning reset complete: ${resetCount} ${
        resetCount === 1 ? "person" : "people"
      } reset to active (${bedsRestored} ${bedsRestored === 1 ? "bed" : "beds"} restored).`;
      morningResetFeedback.className = "card-feedback success";
      await Promise.all([loadShelters(), loadPeople()]);
    } catch (err) {
      morningResetFeedback.textContent = `Network error (${err.message}).`;
      morningResetFeedback.className = "card-feedback error";
    } finally {
      morningResetBtn.disabled = false;
    }
  });

  function reportStatusClass(status) {
    if (status === "new") return "tag tag-warn";
    if (status === "verified") return "tag tag-sheltered";
    if (status === "assigned") return "tag tag-ok";
    if (status === "closed") return "tag";
    return "tag";
  }

  async function updateReport(report, payload, feedbackEl, buttons) {
    if (!apiBase) {
      feedbackEl.textContent = "Set API_BASE_URL in frontend/config.js to update reports.";
      feedbackEl.className = "card-feedback error";
      return;
    }
    const passcode = getPasscode() || passcodeInput.value;
    if (!passcode) {
      feedbackEl.textContent = "Enter the staff passcode above first.";
      feedbackEl.className = "card-feedback error";
      return;
    }
    if (!getPasscode() && passcodeInput.value) {
      sessionStorage.setItem(PASSCODE_KEY, passcodeInput.value);
      passcodeInput.value = "";
      updatePasscodeUI();
    }

    buttons.forEach((b) => {
      b.disabled = true;
    });
    feedbackEl.textContent = "Updating report…";
    feedbackEl.className = "card-feedback";

    try {
      const res = await fetch(`${apiBase}/reports/${encodeURIComponent(report.reportId)}`, {
        method: "PATCH",
        headers: {
          "Content-Type": "application/json",
          "X-Staff-Passcode": passcode,
        },
        body: JSON.stringify(payload),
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
      await Promise.all([loadShelters(), loadReports()]);
    } catch (err) {
      feedbackEl.textContent = `Network error (${err.message}).`;
      feedbackEl.className = "card-feedback error";
    } finally {
      buttons.forEach((b) => {
        b.disabled = false;
      });
    }
  }

  function renderReports(reports) {
    loadedReports = reports;
    reportsListEl.innerHTML = "";
    if (!reports.length) {
      reportsStatusEl.textContent = "No reports yet.";
      reportsStatusEl.className = "status-message";
      return;
    }

    reportsStatusEl.textContent = `Showing ${reports.length} ${reports.length === 1 ? "report" : "reports"} (newest first).`;
    reportsStatusEl.className = "status-message";

    reports.forEach((report) => {
      const card = document.createElement("article");
      card.className = "report-card";

      const top = document.createElement("div");
      top.className = "person-top";

      const meta = document.createElement("div");
      meta.className = "meta-row";

      const statusTag = document.createElement("span");
      statusTag.className = reportStatusClass(report.status);
      statusTag.textContent = report.status || "new";
      meta.appendChild(statusTag);

      if (report.mapsUrl) {
        const mapsLink = document.createElement("a");
        mapsLink.className = "map-link";
        mapsLink.href = report.mapsUrl;
        mapsLink.target = "_blank";
        mapsLink.rel = "noopener noreferrer";
        mapsLink.textContent = `Open in Maps (${report.lat}, ${report.lng}) →`;
        meta.appendChild(mapsLink);
      }

      const time = document.createElement("span");
      time.className = "updated-at";
      time.textContent = report.createdAt
        ? formatUpdatedAt(report.createdAt).replace(/^Updated /, "")
        : "";

      top.appendChild(meta);
      top.appendChild(time);
      card.appendChild(top);

      if (report.note) {
        const noteP = document.createElement("p");
        noteP.className = "report-note";
        noteP.textContent = report.note;
        card.appendChild(noteP);
      }

      if (report.photoUrl) {
        const img = document.createElement("img");
        img.className = "report-photo";
        img.src = report.photoUrl;
        img.alt = "Private report photo (short-lived link)";
        img.loading = "lazy";
        card.appendChild(img);
      } else if (report.status === "closed") {
        const deletedNote = document.createElement("p");
        deletedNote.className = "updated-at";
        deletedNote.textContent = "Photo deleted when case closed.";
        card.appendChild(deletedNote);
      }

      const feedback = document.createElement("p");
      feedback.className = "card-feedback";
      feedback.setAttribute("aria-live", "polite");

      const actions = document.createElement("div");
      actions.className = "person-actions";

      if (report.status === "new") {
        const verifyBtn = document.createElement("button");
        verifyBtn.type = "button";
        verifyBtn.className = "btn-primary";
        verifyBtn.textContent = "Verify";

        const closeBtn = document.createElement("button");
        closeBtn.type = "button";
        closeBtn.className = "btn-danger";
        closeBtn.textContent = "Close & delete photo";

        verifyBtn.addEventListener("click", () => {
          updateReport(report, { action: "verify" }, feedback, [verifyBtn, closeBtn]);
        });
        closeBtn.addEventListener("click", () => {
          updateReport(report, { action: "close" }, feedback, [verifyBtn, closeBtn]);
        });

        actions.appendChild(verifyBtn);
        actions.appendChild(closeBtn);
      } else if (report.status === "verified") {
        const shelterSelect = document.createElement("select");
        shelterSelect.className = "shelter-select";
        shelterSelect.setAttribute("aria-label", "Select shelter to assign");

        const sortedShelters = [...loadedShelters].sort(
          (a, b) => Number(b.freeBeds || 0) - Number(a.freeBeds || 0)
        );
        sortedShelters.forEach((s) => {
          const opt = document.createElement("option");
          opt.value = s.shelterId;
          opt.textContent = `${s.name} (${s.freeBeds} free)`;
          shelterSelect.appendChild(opt);
        });

        const assignBtn = document.createElement("button");
        assignBtn.type = "button";
        assignBtn.className = "btn-primary";
        assignBtn.textContent = "Assign shelter";

        const closeBtn = document.createElement("button");
        closeBtn.type = "button";
        closeBtn.className = "btn-danger";
        closeBtn.textContent = "Close & delete photo";

        assignBtn.addEventListener("click", () => {
          if (!shelterSelect.value) {
            feedback.textContent = "Select a shelter first.";
            feedback.className = "card-feedback error";
            return;
          }
          updateReport(
            report,
            { action: "assign", shelterId: shelterSelect.value },
            feedback,
            [assignBtn, closeBtn]
          );
        });
        closeBtn.addEventListener("click", () => {
          updateReport(report, { action: "close" }, feedback, [assignBtn, closeBtn]);
        });

        actions.appendChild(shelterSelect);
        actions.appendChild(assignBtn);
        actions.appendChild(closeBtn);
      } else if (report.status === "assigned") {
        const assignedLabel = document.createElement("span");
        assignedLabel.className = "staying-label";
        assignedLabel.textContent = `Assigned to ${findShelterName(report.shelterId)}`;

        const closeBtn = document.createElement("button");
        closeBtn.type = "button";
        closeBtn.className = "btn-danger";
        closeBtn.textContent = "Close & delete photo";

        closeBtn.addEventListener("click", () => {
          updateReport(report, { action: "close" }, feedback, [closeBtn]);
        });

        actions.appendChild(assignedLabel);
        actions.appendChild(closeBtn);
      } else if (report.status === "closed") {
        const closedLabel = document.createElement("span");
        closedLabel.className = "updated-at";
        closedLabel.textContent = report.shelterId
          ? `Closed · assigned to ${findShelterName(report.shelterId)}`
          : "Case closed.";
        actions.appendChild(closedLabel);
      }

      card.appendChild(actions);
      card.appendChild(feedback);
      reportsListEl.appendChild(card);
    });
  }

  async function loadReports() {
    if (!apiBase) {
      reportsStatusEl.textContent = "Set API_BASE_URL in frontend/config.js to view reports.";
      reportsStatusEl.className = "status-message";
      return;
    }
    const passcode = getPasscode();
    if (!passcode) {
      reportsListEl.innerHTML = "";
      reportsStatusEl.textContent = "Enter the staff passcode above to view incoming reports.";
      reportsStatusEl.className = "status-message";
      return;
    }

    reportsStatusEl.textContent = "Loading reports…";
    reportsStatusEl.className = "status-message";

    try {
      const res = await fetch(`${apiBase}/reports`, {
        headers: { "X-Staff-Passcode": passcode },
        cache: "no-store",
      });
      const data = await res.json().catch(() => ({}));
      if (res.status === 401) {
        reportsListEl.innerHTML = "";
        reportsStatusEl.textContent = "Unauthorized — check your staff passcode.";
        reportsStatusEl.className = "status-message error";
        return;
      }
      if (!res.ok) {
        reportsStatusEl.textContent = data.error || `Could not load reports (HTTP ${res.status}).`;
        reportsStatusEl.className = "status-message error";
        return;
      }
      renderReports(Array.isArray(data.reports) ? data.reports : []);
    } catch (err) {
      reportsStatusEl.textContent = `Network error (${err.message}).`;
      reportsStatusEl.className = "status-message error";
    }
  }

  updatePasscodeUI();
  refreshBtn.addEventListener("click", loadShelters);
  refreshPeopleBtn.addEventListener("click", loadPeople);
  refreshOutboxBtn.addEventListener("click", loadOutbox);
  refreshReportsBtn.addEventListener("click", loadReports);
  loadShelters();
  loadPeople();
  loadOutbox();
  loadReports();
})();
