(() => {
  const PASSCODE_KEY = "aasra_staff_passcode";
  const VALID_TABS = ["beds", "people", "alerts", "rescue"];
  const REPORT_STEPS = ["new", "verified", "assigned", "closed"];
  const STEP_LABELS = {
    new: "New",
    verified: "Verified",
    assigned: "Assigned",
    closed: "Closed",
  };
  const CLAMP_CHAR_LIMIT = 110;

  const config = window.AASRA_CONFIG || {};
  const apiBase = (config.API_BASE_URL || "").replace(/\/+$/, "");

  // Header & auth elements
  const signinWrap = document.getElementById("signin-wrap");
  const staffWorkspace = document.getElementById("staff-workspace");
  const passcodeForm = document.getElementById("passcode-form");
  const passcodeInput = document.getElementById("passcode-input");
  const signinBtn = document.getElementById("signin-btn");
  const signinFeedback = document.getElementById("signin-feedback");
  const staffModeChip = document.getElementById("staff-mode-chip");
  const lockBtn = document.getElementById("lock-btn");

  // Summary strip & tabs
  const summaryBedsEl = document.getElementById("summary-beds");
  const summaryPeopleEl = document.getElementById("summary-people");
  const summaryReportsEl = document.getElementById("summary-reports");
  const rescueBadgeEl = document.getElementById("rescue-badge");
  const tabButtons = Array.from(document.querySelectorAll('[role="tab"]'));
  const tabPanels = {
    beds: document.getElementById("panel-beds"),
    people: document.getElementById("panel-people"),
    alerts: document.getElementById("panel-alerts"),
    rescue: document.getElementById("panel-rescue"),
  };

  // Beds tab
  const refreshBtn = document.getElementById("refresh-btn");
  const statusEl = document.getElementById("status-message");
  const listEl = document.getElementById("staff-shelter-list");

  // People tab
  const toggleRegisterBtn = document.getElementById("toggle-register-btn");
  const cancelRegisterBtn = document.getElementById("cancel-register-btn");
  const registerPanel = document.getElementById("register-panel");
  const registerForm = document.getElementById("register-form");
  const regPhoneInput = document.getElementById("reg-phone");
  const regAreaSelect = document.getElementById("reg-area");
  const regConsentInput = document.getElementById("reg-consent");
  const regSubmitBtn = document.getElementById("reg-submit-btn");
  const regFeedback = document.getElementById("reg-feedback");
  const refreshPeopleBtn = document.getElementById("refresh-people-btn");
  const peopleMoreMenu = document.getElementById("people-more-menu");
  const morningResetBtn = document.getElementById("morning-reset-btn");
  const morningResetFeedback = document.getElementById("morning-reset-feedback");
  const peopleStatusEl = document.getElementById("people-status");
  const peopleListEl = document.getElementById("people-list");

  // Alerts tab
  const sendAlertsBtn = document.getElementById("send-alerts-btn");
  const refreshOutboxBtn = document.getElementById("refresh-outbox-btn");
  const sendAlertsFeedback = document.getElementById("send-alerts-feedback");
  const outboxStatusEl = document.getElementById("outbox-status");
  const outboxListEl = document.getElementById("outbox-list");
  const outboxOlderEl = document.getElementById("outbox-older-container");

  // Rescue tab
  const refreshReportsBtn = document.getElementById("refresh-reports-btn");
  const reportsStatusEl = document.getElementById("reports-status");
  const reportsListEl = document.getElementById("reports-list");
  const reportsClosedEl = document.getElementById("reports-closed-container");

  let loadedShelters = [];
  let loadedPeople = [];
  let loadedReports = [];

  // ---------------------------------------------------------------------------
  // Passcode Gate & Lock state (no staff data loaded before validated sign-in)
  // ---------------------------------------------------------------------------
  let isSignedIn = false;

  function getPasscode() {
    return sessionStorage.getItem(PASSCODE_KEY) || "";
  }

  function showSignedOutView(errorMessage = "") {
    isSignedIn = false;
    signinWrap.hidden = false;
    staffWorkspace.hidden = true;
    staffModeChip.hidden = true;

    loadedShelters = [];
    loadedPeople = [];
    loadedReports = [];

    listEl.innerHTML = "";
    peopleListEl.innerHTML = "";
    outboxListEl.innerHTML = "";
    outboxOlderEl.innerHTML = "";
    reportsListEl.innerHTML = "";
    reportsClosedEl.innerHTML = "";
    sendAlertsFeedback.textContent = "";
    morningResetFeedback.textContent = "";
    regFeedback.textContent = "";
    summaryBedsEl.textContent = "-";
    summaryPeopleEl.textContent = "-";
    summaryReportsEl.textContent = "-";
    rescueBadgeEl.hidden = true;

    signinFeedback.textContent = errorMessage;
    signinFeedback.className = errorMessage ? "card-feedback error" : "card-feedback";
  }

  function showSignedInView(initialPeople) {
    isSignedIn = true;
    signinWrap.hidden = true;
    staffWorkspace.hidden = false;
    staffModeChip.hidden = false;
    signinFeedback.textContent = "";
    activateTab(getTabFromHash(), false);

    renderPeople(initialPeople);
    loadShelters();
    loadOutbox();
    loadReports();
  }

  async function validateAndSignIn(candidatePasscode, isSilent = false) {
    if (!apiBase) {
      showSignedOutView("API_BASE_URL is not configured.");
      return;
    }
    if (!candidatePasscode) {
      showSignedOutView(isSilent ? "" : "Enter the staff passcode.");
      return;
    }

    signinBtn.disabled = true;
    if (!isSilent) {
      signinFeedback.textContent = "Checking passcode...";
      signinFeedback.className = "card-feedback";
    }

    try {
      const res = await fetch(`${apiBase}/people`, {
        headers: { "X-Staff-Passcode": candidatePasscode },
        cache: "no-store",
      });

      if (res.status === 401) {
        sessionStorage.removeItem(PASSCODE_KEY);
        showSignedOutView(isSilent ? "" : "That passcode is not correct");
        return;
      }

      if (!res.ok) {
        showSignedOutView(isSilent ? "" : `Could not verify passcode (HTTP ${res.status}).`);
        return;
      }

      const data = await res.json().catch(() => ({}));
      sessionStorage.setItem(PASSCODE_KEY, candidatePasscode);
      passcodeInput.value = "";
      showSignedInView(Array.isArray(data.people) ? data.people : []);
    } catch (err) {
      showSignedOutView(isSilent ? "" : `Network error (${err.message}).`);
    } finally {
      signinBtn.disabled = false;
    }
  }

  passcodeForm.addEventListener("submit", (e) => {
    e.preventDefault();
    validateAndSignIn(passcodeInput.value, false);
  });

  lockBtn.addEventListener("click", () => {
    sessionStorage.removeItem(PASSCODE_KEY);
    passcodeInput.value = "";
    showSignedOutView("");
    passcodeInput.focus();
  });

  // ---------------------------------------------------------------------------
  // Tabs with URL hash persistence & keyboard navigation
  // ---------------------------------------------------------------------------
  function getTabFromHash() {
    const raw = (window.location.hash || "").replace(/^#/, "").toLowerCase();
    return VALID_TABS.includes(raw) ? raw : "beds";
  }

  function activateTab(tabName, updateHash = true) {
    const active = VALID_TABS.includes(tabName) ? tabName : "beds";
    tabButtons.forEach((btn) => {
      const isSelected = btn.dataset.tab === active;
      btn.setAttribute("aria-selected", String(isSelected));
      btn.tabIndex = isSelected ? 0 : -1;
    });
    VALID_TABS.forEach((name) => {
      if (tabPanels[name]) {
        tabPanels[name].hidden = name !== active;
      }
    });
    if (updateHash && window.location.hash !== `#${active}`) {
      window.history.replaceState(null, "", `#${active}`);
    }
  }

  tabButtons.forEach((btn, idx) => {
    btn.addEventListener("click", () => activateTab(btn.dataset.tab, true));
    btn.addEventListener("keydown", (e) => {
      let nextIdx = null;
      if (e.key === "ArrowRight") nextIdx = (idx + 1) % tabButtons.length;
      else if (e.key === "ArrowLeft") nextIdx = (idx - 1 + tabButtons.length) % tabButtons.length;
      else if (e.key === "Home") nextIdx = 0;
      else if (e.key === "End") nextIdx = tabButtons.length - 1;
      if (nextIdx !== null) {
        e.preventDefault();
        const target = tabButtons[nextIdx];
        activateTab(target.dataset.tab, true);
        target.focus();
      }
    });
  });

  window.addEventListener("hashchange", () => {
    activateTab(getTabFromHash(), false);
  });

  // ---------------------------------------------------------------------------
  // Collapsible Register Person panel
  // ---------------------------------------------------------------------------
  function setRegisterOpen(open) {
    registerPanel.hidden = !open;
    toggleRegisterBtn.setAttribute("aria-expanded", String(open));
    if (open) {
      regPhoneInput.focus();
    }
  }

  toggleRegisterBtn.addEventListener("click", () => {
    setRegisterOpen(registerPanel.hidden);
  });

  cancelRegisterBtn.addEventListener("click", () => {
    setRegisterOpen(false);
    regFeedback.textContent = "";
  });

  // ---------------------------------------------------------------------------
  // Helpers & Summary Strip
  // ---------------------------------------------------------------------------
  function updateSummary() {
    if (loadedShelters.length) {
      const totalBeds = loadedShelters.reduce((acc, s) => acc + Number(s.freeBeds || 0), 0);
      summaryBedsEl.textContent = String(totalBeds);
    } else {
      summaryBedsEl.textContent = "-";
    }

    if (getPasscode()) {
      const activeCount = loadedPeople.filter((p) => p.status === "active").length;
      summaryPeopleEl.textContent = String(activeCount);

      const openReports = loadedReports.filter((r) => r.status !== "closed").length;
      summaryReportsEl.textContent = String(openReports);
      rescueBadgeEl.textContent = String(openReports);
      rescueBadgeEl.hidden = openReports === 0;
    } else {
      summaryPeopleEl.textContent = "-";
      summaryReportsEl.textContent = "-";
      rescueBadgeEl.hidden = true;
    }
  }

  function setStatus(message, isError = false) {
    statusEl.textContent = message;
    statusEl.className = isError ? "status-message error" : "status-message";
  }

  function bedStatus(freeBeds) {
    if (freeBeds <= 0) return { cls: "beds-none", label: "Full" };
    if (freeBeds <= 5) return { cls: "beds-low", label: "Few beds" };
    return { cls: "beds-high", label: "Beds free" };
  }

  function formatTime(iso) {
    if (!iso) return "";
    const dt = new Date(iso);
    if (Number.isNaN(dt.getTime())) return "";
    return dt.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  }

  function findShelterName(shelterId) {
    if (!shelterId) return "Unknown shelter";
    const match = loadedShelters.find((s) => s.shelterId === shelterId);
    return match ? match.name : shelterId;
  }

  // ---------------------------------------------------------------------------
  // TAB 1: BEDS
  // ---------------------------------------------------------------------------
  async function saveBeds(shelter, newVal, feedbackEl, pillEl, ratioEl, saveBtn) {
    if (!apiBase) {
      feedbackEl.textContent = "Set API_BASE_URL in frontend/config.js to save to AWS.";
      feedbackEl.className = "card-feedback error";
      return;
    }

    const passcode = getPasscode();
    if (!passcode) {
      feedbackEl.textContent = "Unlock staff mode above first.";
      feedbackEl.className = "card-feedback error";
      passcodeInput.focus();
      return;
    }

    const parsed = Number(newVal);
    if (!Number.isInteger(parsed) || parsed < 0 || parsed > shelter.capacity) {
      feedbackEl.textContent = `Enter a whole number from 0 to ${shelter.capacity}.`;
      feedbackEl.className = "card-feedback error";
      return;
    }

    saveBtn.disabled = true;
    feedbackEl.textContent = "Saving...";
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
        feedbackEl.textContent = "Unauthorized - check your staff passcode.";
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

      const info = bedStatus(shelter.freeBeds);
      pillEl.className = `beds-pill ${info.cls}`;
      pillEl.textContent = `${info.label} (simulated)`;
      ratioEl.innerHTML = "";
      ratioEl.appendChild(document.createTextNode(`${shelter.freeBeds} / ${shelter.capacity}`));
      const sub = document.createElement("small");
      sub.textContent = "free / capacity";
      ratioEl.appendChild(sub);

      updateSummary();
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

    setStatus(`Showing ${shelters.length} shelters.`);

    shelters.forEach((shelter) => {
      const capacity = Number(shelter.capacity ?? 0);
      const freeBeds = Number(shelter.freeBeds ?? 0);
      const info = bedStatus(freeBeds);

      const row = document.createElement("article");
      row.className = "compact-row bed-row";

      const main = document.createElement("div");
      main.className = "row-main";

      const title = document.createElement("h3");
      title.className = "row-title";
      title.textContent = shelter.name;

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

      main.appendChild(title);
      main.appendChild(meta);

      const pill = document.createElement("span");
      pill.className = `beds-pill ${info.cls}`;
      pill.textContent = `${info.label} (simulated)`;

      const ratio = document.createElement("div");
      ratio.className = "ratio-cell";
      ratio.appendChild(document.createTextNode(`${freeBeds} / ${capacity}`));
      const ratioSub = document.createElement("small");
      ratioSub.textContent = "free / capacity";
      ratio.appendChild(ratioSub);

      const editor = document.createElement("div");
      editor.className = "bed-editor";

      const minusBtn = document.createElement("button");
      minusBtn.type = "button";
      minusBtn.className = "btn-step";
      minusBtn.textContent = "-";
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
      feedback.className = "card-feedback row-feedback";
      feedback.setAttribute("aria-live", "polite");

      saveBtn.addEventListener("click", () => {
        saveBeds(shelter, numInput.value, feedback, pill, ratio, saveBtn);
      });

      row.appendChild(main);
      row.appendChild(pill);
      row.appendChild(ratio);
      row.appendChild(editor);
      row.appendChild(feedback);
      listEl.appendChild(row);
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

  // ---------------------------------------------------------------------------
  // TAB 2: PEOPLE
  // ---------------------------------------------------------------------------
  function statusChipInfo(status) {
    if (status === "active") return { cls: "tag tag-ok", label: "Active" };
    if (status === "sheltered") return { cls: "tag tag-sheltered", label: "Sheltered" };
    if (status === "opted_out") return { cls: "tag tag-opted-out", label: "Opted out" };
    return { cls: "tag", label: status || "Active" };
  }

  async function updatePersonStatus(person, payload, feedbackEl, buttons) {
    if (!apiBase) {
      feedbackEl.textContent = "Set API_BASE_URL in frontend/config.js to update via AWS.";
      feedbackEl.className = "card-feedback error";
      return;
    }
    if (!person.personId) {
      feedbackEl.textContent = "Missing personId - run the backfill script first.";
      feedbackEl.className = "card-feedback error";
      return;
    }

    const passcode = getPasscode();
    if (!passcode) {
      feedbackEl.textContent = "Unlock staff mode above first.";
      feedbackEl.className = "card-feedback error";
      return;
    }

    buttons.forEach((b) => {
      b.disabled = true;
    });
    feedbackEl.textContent = "Updating...";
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
        feedbackEl.textContent = "Unauthorized - check your staff passcode.";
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
    updateSummary();
    peopleListEl.innerHTML = "";

    if (!people.length) {
      peopleStatusEl.textContent = "No registered test numbers yet. Click '+ Register person' to add one.";
      peopleStatusEl.className = "status-message";
      return;
    }

    peopleStatusEl.textContent = `Showing ${people.length} registered ${people.length === 1 ? "person" : "people"} (masked).`;
    peopleStatusEl.className = "status-message";

    people.forEach((person) => {
      const row = document.createElement("article");
      row.className = "compact-row person-row";

      const main = document.createElement("div");
      main.className = "row-main";

      const phone = document.createElement("strong");
      phone.className = "masked-phone";
      phone.textContent = person.maskedPhone;

      const meta = document.createElement("div");
      meta.className = "meta-row";

      const areaTag = document.createElement("span");
      areaTag.className = "tag";
      areaTag.textContent = person.area || "Unknown area";
      meta.appendChild(areaTag);

      const chipInfo = statusChipInfo(person.status);
      const statusTag = document.createElement("span");
      statusTag.className = chipInfo.cls;
      statusTag.textContent = chipInfo.label;
      meta.appendChild(statusTag);

      main.appendChild(phone);
      main.appendChild(meta);

      const actions = document.createElement("div");
      actions.className = "person-actions";

      const moreSlot = document.createElement("div");

      const feedback = document.createElement("p");
      feedback.className = "card-feedback row-feedback";
      feedback.setAttribute("aria-live", "polite");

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

        const moreDetails = document.createElement("details");
        moreDetails.className = "more-menu";
        const moreSummary = document.createElement("summary");
        moreSummary.textContent = "More";
        const popover = document.createElement("div");
        popover.className = "more-popover";
        const optOutBtn = document.createElement("button");
        optOutBtn.type = "button";
        optOutBtn.className = "btn-danger";
        optOutBtn.textContent = "Opt out permanently";
        popover.appendChild(optOutBtn);
        moreDetails.appendChild(moreSummary);
        moreDetails.appendChild(popover);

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
          moreDetails.open = false;
          const confirmed = window.confirm(
            `Permanently opt out ${person.maskedPhone}? Alerts will stop permanently and cannot be resumed.`
          );
          if (!confirmed) return;
          updatePersonStatus(person, { action: "opt_out" }, feedback, [stayingBtn, optOutBtn]);
        });

        actions.appendChild(shelterSelect);
        actions.appendChild(stayingBtn);
        moreSlot.appendChild(moreDetails);
      } else if (person.status === "sheltered") {
        const stayingLabel = document.createElement("span");
        stayingLabel.className = "staying-label";
        stayingLabel.textContent = `Staying at ${findShelterName(person.shelterId)}`;

        const leftBtn = document.createElement("button");
        leftBtn.type = "button";
        leftBtn.className = "btn-secondary";
        leftBtn.textContent = "Left";

        const moreDetails = document.createElement("details");
        moreDetails.className = "more-menu";
        const moreSummary = document.createElement("summary");
        moreSummary.textContent = "More";
        const popover = document.createElement("div");
        popover.className = "more-popover";
        const optOutBtn = document.createElement("button");
        optOutBtn.type = "button";
        optOutBtn.className = "btn-danger";
        optOutBtn.textContent = "Opt out permanently";
        popover.appendChild(optOutBtn);
        moreDetails.appendChild(moreSummary);
        moreDetails.appendChild(popover);

        leftBtn.addEventListener("click", () => {
          updatePersonStatus(person, { action: "left" }, feedback, [leftBtn, optOutBtn]);
        });

        optOutBtn.addEventListener("click", () => {
          moreDetails.open = false;
          const confirmed = window.confirm(
            `Permanently opt out ${person.maskedPhone}? Alerts will stop permanently and cannot be resumed.`
          );
          if (!confirmed) return;
          updatePersonStatus(person, { action: "opt_out" }, feedback, [leftBtn, optOutBtn]);
        });

        actions.appendChild(stayingLabel);
        actions.appendChild(leftBtn);
        moreSlot.appendChild(moreDetails);
      } else {
        const note = document.createElement("span");
        note.className = "updated-at";
        note.textContent = "Permanently opted out - no alerts will be generated.";
        actions.appendChild(note);
      }

      row.appendChild(main);
      row.appendChild(actions);
      row.appendChild(moreSlot);
      row.appendChild(feedback);
      peopleListEl.appendChild(row);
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
      peopleStatusEl.textContent = "Unlock staff mode above to view registered people.";
      peopleStatusEl.className = "status-message";
      updateSummary();
      return;
    }

    peopleStatusEl.textContent = "Loading registered people...";
    peopleStatusEl.className = "status-message";

    try {
      const res = await fetch(`${apiBase}/people`, {
        headers: { "X-Staff-Passcode": passcode },
        cache: "no-store",
      });
      const data = await res.json().catch(() => ({}));
      if (res.status === 401) {
        peopleListEl.innerHTML = "";
        peopleStatusEl.textContent = "Unauthorized - check your staff passcode.";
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

    const passcode = getPasscode();
    if (!passcode) {
      regFeedback.textContent = "Unlock staff mode above first.";
      regFeedback.className = "card-feedback error";
      return;
    }
    if (!regConsentInput.checked) {
      regFeedback.textContent = "Consent must be ticked before registering.";
      regFeedback.className = "card-feedback error";
      return;
    }

    regSubmitBtn.disabled = true;
    regFeedback.textContent = "Registering...";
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
        regFeedback.textContent = "Unauthorized - check your staff passcode.";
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

  morningResetBtn.addEventListener("click", async () => {
    if (peopleMoreMenu) peopleMoreMenu.open = false;
    if (!apiBase) {
      morningResetFeedback.textContent = "Set API_BASE_URL in frontend/config.js to run reset via AWS.";
      morningResetFeedback.className = "card-feedback error";
      return;
    }

    const passcode = getPasscode();
    if (!passcode) {
      morningResetFeedback.textContent = "Unlock staff mode above first.";
      morningResetFeedback.className = "card-feedback error";
      return;
    }

    morningResetBtn.disabled = true;
    morningResetFeedback.textContent = "Running morning reset...";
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
        morningResetFeedback.textContent = "Unauthorized - check your staff passcode.";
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

  // ---------------------------------------------------------------------------
  // TAB 3: ALERTS (Latest batch visible, older collapsed, long text clamped)
  // ---------------------------------------------------------------------------
  function buildOutboxCard(msg) {
    const card = document.createElement("article");
    card.className = "outbox-card";

    const header = document.createElement("div");
    header.className = "outbox-header";

    const left = document.createElement("div");
    left.className = "outbox-recipient";

    const phone = document.createElement("strong");
    phone.className = "masked-phone";
    phone.textContent = msg.maskedPhone || "+91 XXXXX XXXXX";
    left.appendChild(phone);

    if (msg.area) {
      const areaTag = document.createElement("span");
      areaTag.className = "tag";
      areaTag.textContent = msg.area;
      left.appendChild(areaTag);
    }

    const time = document.createElement("span");
    time.className = "updated-at";
    time.textContent = formatTime(msg.createdAt);

    header.appendChild(left);
    header.appendChild(time);
    card.appendChild(header);

    const textHi = msg.textHi || "";
    const textEn = msg.textEn || msg.text || "";

    if (textHi) {
      const isLong = textHi.length > CLAMP_CHAR_LIMIT || textEn.length > CLAMP_CHAR_LIMIT;

      const bubbleHi = document.createElement("p");
      bubbleHi.className = isLong ? "sms-bubble sms-hi clamped" : "sms-bubble sms-hi";
      bubbleHi.lang = "hi";
      bubbleHi.textContent = textHi;
      card.appendChild(bubbleHi);

      let enTextEl = null;
      if (textEn) {
        const enWrap = document.createElement("div");
        enWrap.className = "sms-en-wrap";

        const enLabel = document.createElement("span");
        enLabel.className = "sms-en-label";
        enLabel.textContent = "English";

        enTextEl = document.createElement("p");
        enTextEl.className = isLong ? "sms-en-text clamped" : "sms-en-text";
        enTextEl.textContent = textEn;

        enWrap.appendChild(enLabel);
        enWrap.appendChild(enTextEl);
        card.appendChild(enWrap);
      }

      if (isLong) {
        const toggleBtn = document.createElement("button");
        toggleBtn.type = "button";
        toggleBtn.className = "btn-link";
        toggleBtn.textContent = "Show more";
        toggleBtn.setAttribute("aria-expanded", "false");
        toggleBtn.addEventListener("click", () => {
          const clamped = bubbleHi.classList.toggle("clamped");
          if (enTextEl) enTextEl.classList.toggle("clamped", clamped);
          toggleBtn.textContent = clamped ? "Show more" : "Show less";
          toggleBtn.setAttribute("aria-expanded", String(!clamped));
        });
        card.appendChild(toggleBtn);
      }
    } else {
      const isLong = textEn.length > CLAMP_CHAR_LIMIT;
      const bubble = document.createElement("p");
      bubble.className = isLong ? "sms-bubble clamped" : "sms-bubble";
      bubble.textContent = textEn;
      card.appendChild(bubble);

      if (isLong) {
        const toggleBtn = document.createElement("button");
        toggleBtn.type = "button";
        toggleBtn.className = "btn-link";
        toggleBtn.textContent = "Show more";
        toggleBtn.setAttribute("aria-expanded", "false");
        toggleBtn.addEventListener("click", () => {
          const clamped = bubble.classList.toggle("clamped");
          toggleBtn.textContent = clamped ? "Show more" : "Show less";
          toggleBtn.setAttribute("aria-expanded", String(!clamped));
        });
        card.appendChild(toggleBtn);
      }
    }

    return card;
  }

  function renderOutbox(messages) {
    outboxListEl.innerHTML = "";
    outboxOlderEl.innerHTML = "";

    if (!messages.length) {
      outboxStatusEl.textContent = "No simulated SMS messages yet. Click 'Send alerts now' to generate them.";
      outboxStatusEl.className = "status-message";
      return;
    }

    const latestTs = new Date(messages[0].createdAt || 0).getTime();
    const latestBatch = [];
    const olderMessages = [];

    messages.forEach((msg) => {
      const ts = new Date(msg.createdAt || 0).getTime();
      if (msg.createdAt === messages[0].createdAt || (Number.isFinite(ts) && Math.abs(latestTs - ts) <= 10000)) {
        latestBatch.push(msg);
      } else {
        olderMessages.push(msg);
      }
    });

    outboxStatusEl.textContent = `Latest batch: ${latestBatch.length} simulated SMS ${
      latestBatch.length === 1 ? "message" : "messages"
    } (${formatTime(messages[0].createdAt)}).`;
    outboxStatusEl.className = "status-message";

    latestBatch.forEach((msg) => outboxListEl.appendChild(buildOutboxCard(msg)));

    if (olderMessages.length) {
      const details = document.createElement("details");
      details.className = "collapse-group";

      const summary = document.createElement("summary");
      summary.textContent = `Older messages (${olderMessages.length})`;
      details.appendChild(summary);

      const body = document.createElement("div");
      body.className = "collapse-group-body";
      olderMessages.forEach((msg) => body.appendChild(buildOutboxCard(msg)));
      details.appendChild(body);
      outboxOlderEl.appendChild(details);
    }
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
      outboxOlderEl.innerHTML = "";
      outboxStatusEl.textContent = "Unlock staff mode above to view the simulated SMS outbox.";
      outboxStatusEl.className = "status-message";
      return;
    }

    outboxStatusEl.textContent = "Loading outbox...";
    outboxStatusEl.className = "status-message";

    try {
      const res = await fetch(`${apiBase}/outbox`, {
        headers: { "X-Staff-Passcode": passcode },
        cache: "no-store",
      });
      const data = await res.json().catch(() => ({}));
      if (res.status === 401) {
        outboxListEl.innerHTML = "";
        outboxOlderEl.innerHTML = "";
        outboxStatusEl.textContent = "Unauthorized - check your staff passcode.";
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

    const passcode = getPasscode();
    if (!passcode) {
      sendAlertsFeedback.textContent = "Unlock staff mode above first.";
      sendAlertsFeedback.className = "card-feedback error";
      return;
    }

    sendAlertsBtn.disabled = true;
    sendAlertsFeedback.textContent = "Generating simulated alerts...";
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
        sendAlertsFeedback.textContent = "Unauthorized - check your staff passcode.";
        sendAlertsFeedback.className = "card-feedback error";
        return;
      }
      if (!res.ok) {
        sendAlertsFeedback.textContent = data.error || `Failed to send alerts (HTTP ${res.status}).`;
        sendAlertsFeedback.className = "card-feedback error";
        return;
      }

      const created = Number(data.created ?? 0);
      sendAlertsFeedback.textContent = `Created ${created} simulated SMS ${
        created === 1 ? "message" : "messages"
      } (not sent to any phone).`;
      sendAlertsFeedback.className = "card-feedback success";
      loadOutbox();
    } catch (err) {
      sendAlertsFeedback.textContent = `Network error (${err.message}).`;
      sendAlertsFeedback.className = "card-feedback error";
    } finally {
      sendAlertsBtn.disabled = false;
    }
  });

  // ---------------------------------------------------------------------------
  // TAB 4: RESCUE (Step bar, next valid action, closed cases collapsed)
  // ---------------------------------------------------------------------------
  function buildStepBar(currentStatus) {
    const ol = document.createElement("ol");
    ol.className = "step-bar";
    ol.setAttribute("aria-label", "Report progress");
    const currentIdx = Math.max(0, REPORT_STEPS.indexOf(currentStatus));

    REPORT_STEPS.forEach((step, idx) => {
      const li = document.createElement("li");
      li.className = "step-item";
      if (idx < currentIdx) {
        li.classList.add("done");
      } else if (idx === currentIdx) {
        li.classList.add("current");
        li.setAttribute("aria-current", "step");
      }
      li.textContent = STEP_LABELS[step];
      ol.appendChild(li);

      if (idx < REPORT_STEPS.length - 1) {
        const sep = document.createElement("li");
        sep.className = "step-sep";
        sep.setAttribute("aria-hidden", "true");
        sep.textContent = ">";
        ol.appendChild(sep);
      }
    });

    return ol;
  }

  async function updateReport(report, payload, feedbackEl, buttons) {
    if (!apiBase) {
      feedbackEl.textContent = "Set API_BASE_URL in frontend/config.js to update reports.";
      feedbackEl.className = "card-feedback error";
      return;
    }
    const passcode = getPasscode();
    if (!passcode) {
      feedbackEl.textContent = "Unlock staff mode above first.";
      feedbackEl.className = "card-feedback error";
      return;
    }

    buttons.forEach((b) => {
      b.disabled = true;
    });
    feedbackEl.textContent = "Updating report...";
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
        feedbackEl.textContent = "Unauthorized - check your staff passcode.";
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

  function buildReportCard(report) {
    const card = document.createElement("article");
    card.className = "report-card";

    card.appendChild(buildStepBar(report.status || "new"));

    const body = document.createElement("div");
    body.className = report.photoUrl ? "report-body report-body-with-thumb" : "report-body";

    if (report.photoUrl) {
      const link = document.createElement("a");
      link.className = "report-thumb-link";
      link.href = report.photoUrl;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.title = "Open full private photo in new tab";

      const img = document.createElement("img");
      img.className = "report-thumb";
      img.src = report.photoUrl;
      img.alt = "Private report photo thumbnail";
      img.loading = "lazy";
      link.appendChild(img);
      body.appendChild(link);
    }

    const detailsCol = document.createElement("div");
    detailsCol.className = "row-main";

    const meta = document.createElement("div");
    meta.className = "meta-row";

    const time = document.createElement("span");
    time.className = "updated-at";
    time.textContent = report.createdAt ? `Reported at ${formatTime(report.createdAt)}` : "";
    meta.appendChild(time);

    if (report.mapsUrl) {
      const mapsLink = document.createElement("a");
      mapsLink.className = "map-link";
      mapsLink.href = report.mapsUrl;
      mapsLink.target = "_blank";
      mapsLink.rel = "noopener noreferrer";
      mapsLink.textContent = `Open in Maps (${report.lat}, ${report.lng})`;
      meta.appendChild(mapsLink);
    }

    detailsCol.appendChild(meta);

    if (report.note) {
      const noteP = document.createElement("p");
      noteP.className = "report-note";
      noteP.textContent = report.note;
      detailsCol.appendChild(noteP);
    }

    if (report.status === "closed") {
      const closedNote = document.createElement("p");
      closedNote.className = "updated-at";
      closedNote.textContent = report.shelterId
        ? `Closed - assigned to ${findShelterName(report.shelterId)}. Photo deleted.`
        : "Closed. Photo deleted.";
      detailsCol.appendChild(closedNote);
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
      verifyBtn.textContent = "Verify report";

      const moreDetails = document.createElement("details");
      moreDetails.className = "more-menu";
      const moreSummary = document.createElement("summary");
      moreSummary.textContent = "More";
      const popover = document.createElement("div");
      popover.className = "more-popover";
      const closeBtn = document.createElement("button");
      closeBtn.type = "button";
      closeBtn.className = "btn-danger";
      closeBtn.textContent = "Close & delete photo";
      popover.appendChild(closeBtn);
      moreDetails.appendChild(moreSummary);
      moreDetails.appendChild(popover);

      verifyBtn.addEventListener("click", () => {
        updateReport(report, { action: "verify" }, feedback, [verifyBtn, closeBtn]);
      });
      closeBtn.addEventListener("click", () => {
        moreDetails.open = false;
        updateReport(report, { action: "close" }, feedback, [verifyBtn, closeBtn]);
      });

      actions.appendChild(verifyBtn);
      actions.appendChild(moreDetails);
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

      const moreDetails = document.createElement("details");
      moreDetails.className = "more-menu";
      const moreSummary = document.createElement("summary");
      moreSummary.textContent = "More";
      const popover = document.createElement("div");
      popover.className = "more-popover";
      const closeBtn = document.createElement("button");
      closeBtn.type = "button";
      closeBtn.className = "btn-danger";
      closeBtn.textContent = "Close & delete photo";
      popover.appendChild(closeBtn);
      moreDetails.appendChild(moreSummary);
      moreDetails.appendChild(popover);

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
        moreDetails.open = false;
        updateReport(report, { action: "close" }, feedback, [assignBtn, closeBtn]);
      });

      actions.appendChild(shelterSelect);
      actions.appendChild(assignBtn);
      actions.appendChild(moreDetails);
    } else if (report.status === "assigned") {
      const assignedLabel = document.createElement("span");
      assignedLabel.className = "staying-label";
      assignedLabel.textContent = `Assigned to ${findShelterName(report.shelterId)}`;

      const closeBtn = document.createElement("button");
      closeBtn.type = "button";
      closeBtn.className = "btn-primary";
      closeBtn.textContent = "Close & delete photo";

      closeBtn.addEventListener("click", () => {
        updateReport(report, { action: "close" }, feedback, [closeBtn]);
      });

      actions.appendChild(assignedLabel);
      actions.appendChild(closeBtn);
    }

    if (actions.childElementCount > 0) {
      detailsCol.appendChild(actions);
    }
    detailsCol.appendChild(feedback);

    body.appendChild(detailsCol);
    card.appendChild(body);
    return card;
  }

  function renderReports(reports) {
    loadedReports = reports;
    updateSummary();
    reportsListEl.innerHTML = "";
    reportsClosedEl.innerHTML = "";

    if (!reports.length) {
      reportsStatusEl.textContent = "No reports yet.";
      reportsStatusEl.className = "status-message";
      return;
    }

    const openReports = reports.filter((r) => r.status !== "closed");
    const closedReports = reports.filter((r) => r.status === "closed");

    if (openReports.length) {
      reportsStatusEl.textContent = `${openReports.length} open ${
        openReports.length === 1 ? "report" : "reports"
      } needing action.`;
      reportsStatusEl.className = "status-message";
      openReports.forEach((r) => reportsListEl.appendChild(buildReportCard(r)));
    } else {
      reportsStatusEl.textContent = "No open reports right now.";
      reportsStatusEl.className = "status-message";
    }

    if (closedReports.length) {
      const details = document.createElement("details");
      details.className = "collapse-group";
      const summary = document.createElement("summary");
      summary.textContent = `Closed cases (${closedReports.length})`;
      details.appendChild(summary);

      const body = document.createElement("div");
      body.className = "collapse-group-body";
      closedReports.forEach((r) => body.appendChild(buildReportCard(r)));
      details.appendChild(body);
      reportsClosedEl.appendChild(details);
    }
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
      reportsClosedEl.innerHTML = "";
      reportsStatusEl.textContent = "Unlock staff mode above to view incoming reports.";
      reportsStatusEl.className = "status-message";
      updateSummary();
      return;
    }

    reportsStatusEl.textContent = "Loading reports...";
    reportsStatusEl.className = "status-message";

    try {
      const res = await fetch(`${apiBase}/reports`, {
        headers: { "X-Staff-Passcode": passcode },
        cache: "no-store",
      });
      const data = await res.json().catch(() => ({}));
      if (res.status === 401) {
        reportsListEl.innerHTML = "";
        reportsClosedEl.innerHTML = "";
        reportsStatusEl.textContent = "Unauthorized - check your staff passcode.";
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

  // ---------------------------------------------------------------------------
  // Load Shelters & Boot
  // ---------------------------------------------------------------------------
  async function loadShelters() {
    setStatus("Loading shelters...");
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
      updateSummary();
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

  refreshBtn.addEventListener("click", loadShelters);
  refreshPeopleBtn.addEventListener("click", loadPeople);
  refreshOutboxBtn.addEventListener("click", loadOutbox);
  refreshReportsBtn.addEventListener("click", loadReports);

  // Boot: never load any staff data before validating passcode
  const existingPasscode = getPasscode();
  if (existingPasscode) {
    validateAndSignIn(existingPasscode, true);
  } else {
    showSignedOutView("");
  }
})();
