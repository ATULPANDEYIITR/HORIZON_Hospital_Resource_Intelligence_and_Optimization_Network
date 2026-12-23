"use strict";

(() => {
  const state = {
    token: "",
    hospitals: [],
    inventory: [],
    demands: [],
    lastPlan: null
  };

  const $ = (selector) => document.querySelector(selector);

  function showNotice(message, kind = "info") {
    const notice = $("#notice");
    notice.textContent = message;
    notice.className = `notice notice-${kind}`;
    notice.hidden = !message;
  }

  function setConnection(message, connected = false) {
    const target = $("#connection-state");
    target.textContent = message;
    target.className = connected ? "connection-state is-connected" : "connection-state";
  }

  async function request(path, options = {}) {
    const headers = new Headers(options.headers || {});
    if (state.token) headers.set("Authorization", `Bearer ${state.token}`);
    if (options.body !== undefined) headers.set("Content-Type", "application/json");
    const response = await fetch(path, { ...options, headers, cache: "no-store" });
    const raw = await response.text();
    let payload = null;
    try { payload = raw ? JSON.parse(raw) : null; }
    catch { throw new Error(`The server returned invalid JSON (HTTP ${response.status}).`); }
    if (!response.ok) throw new Error(payload?.error || `Request failed (HTTP ${response.status}).`);
    return payload;
  }

  function node(tag, text, className) {
    const element = document.createElement(tag);
    if (text !== undefined && text !== null) element.textContent = String(text);
    if (className) element.className = className;
    return element;
  }

  function cell(row, value, className) {
    row.appendChild(node("td", value ?? "—", className));
  }

  function renderEmpty(tbody, columns, message) {
    const row = node("tr");
    const td = node("td", message, "empty");
    td.colSpan = columns;
    row.appendChild(td);
    tbody.replaceChildren(row);
  }

  function renderResources(resources = []) {
    const container = $("#resource-cards");
    if (!resources.length) {
      container.replaceChildren(node("p", "No inventory has been recorded yet.", "empty"));
      return;
    }
    const fragment = document.createDocumentFragment();
    resources.forEach((item) => {
      const card = node("article", undefined, "resource-card");
      card.append(node("span", item.resource_type.replaceAll("_", " "), "resource-name"));
      card.append(node("strong", `${item.available.toLocaleString()} ${item.unit} available`, "resource-value"));
      card.append(node("small", `${item.quantity.toLocaleString()} total · ${item.reserved.toLocaleString()} reserved · ${item.min_reserve.toLocaleString()} safety reserve`));
      fragment.append(card);
    });
    container.replaceChildren(fragment);
  }

  function renderHospitals() {
    const body = $("#hospital-rows");
    if (!state.hospitals.length) return renderEmpty(body, 3, "No hospitals registered.");
    const fragment = document.createDocumentFragment();
    state.hospitals.forEach((hospital) => {
      const row = node("tr");
      cell(row, hospital.code, "code-cell");
      cell(row, hospital.name);
      cell(row, hospital.region);
      fragment.append(row);
    });
    body.replaceChildren(fragment);
  }

  function renderInventory() {
    const body = $("#inventory-rows");
    if (!state.inventory.length) return renderEmpty(body, 4, "No inventory recorded.");
    const fragment = document.createDocumentFragment();
    state.inventory.forEach((item) => {
      const row = node("tr");
      cell(row, item.hospital_code || item.hospital_name || item.hospital_id);
      cell(row, item.resource_type);
      cell(row, `${item.quantity} ${item.unit}`);
      cell(row, `${item.quantity - item.reserved - item.min_reserve} ${item.unit}`, "available-cell");
      fragment.append(row);
    });
    body.replaceChildren(fragment);
  }

  function renderDemands() {
    const body = $("#demand-rows");
    if (!state.demands.length) return renderEmpty(body, 6, "No demands recorded.");
    const names = new Map(state.hospitals.map((item) => [item.id, item.code]));
    const fragment = document.createDocumentFragment();
    state.demands.forEach((demand) => {
      const row = node("tr");
      cell(row, names.get(demand.hospital_id) || demand.hospital_id);
      cell(row, demand.resource_type);
      cell(row, `${demand.quantity} ${demand.unit}`);
      cell(row, demand.priority);
      const statusCell = node("td");
      statusCell.append(node("span", demand.status, `pill ${demand.status === "open" ? "pill-open" : "pill-closed"}`));
      row.append(statusCell);
      const actionCell = node("td");
      if (demand.status === "open") {
        const close = node("button", "Close", "button button-small button-muted");
        close.type = "button";
        close.dataset.closeDemand = demand.id;
        actionCell.append(close);
      } else {
        actionCell.textContent = "—";
      }
      row.append(actionCell);
      fragment.append(row);
    });
    body.replaceChildren(fragment);
  }

  function fillHospitalSelects() {
    for (const selector of ["#inventory-hospital", "#demand-hospital"]) {
      const select = $(selector);
      const current = select.value;
      const placeholder = node("option", "Choose a hospital");
      placeholder.value = "";
      const options = state.hospitals.map((hospital) => {
        const option = node("option", `${hospital.code} · ${hospital.name}`);
        option.value = hospital.id;
        return option;
      });
      select.replaceChildren(placeholder, ...options);
      if (state.hospitals.some((hospital) => hospital.id === current)) select.value = current;
    }
  }

  function renderPlan(plan) {
    const container = $("#plan-output");
    if (!plan) {
      container.replaceChildren(node("p", "Generate a dry-run plan to review possible transfers.", "empty"));
      $("#plan-status").textContent = "No plan generated";
      return;
    }
    $("#plan-status").textContent = `Saved · ${plan.run_id.slice(0, 8)}`;
    const fragment = document.createDocumentFragment();
    const totals = node("div", undefined, "plan-totals");
    totals.append(
      node("span", `${plan.demand_count} demands`),
      node("span", `${plan.allocations.length} suggested transfers`),
      node("span", `${plan.unallocated_count} unallocated`)
    );
    fragment.append(totals);

    if (plan.resource_summary?.length) {
      const summary = node("div", undefined, "resource-summary");
      plan.resource_summary.forEach((item) => {
        const block = node("div", undefined, "resource-summary-item");
        block.append(
          node("strong", `${item.resource_type} · ${item.unit}`),
          node("span", `${item.allocated_quantity} / ${item.requested_quantity} allocated`),
          node("small", `${Math.round(item.fulfillment_rate * 100)}% fulfilled · ${item.unfilled_quantity} unfilled`)
        );
        summary.append(block);
      });
      fragment.append(summary);
    }
    const heading = node("h3", "Suggested transfers");
    fragment.append(heading);
    if (!plan.allocations.length) {
      fragment.append(node("p", "No transferable stock was available for these open demands.", "empty"));
    } else {
      const list = node("div", undefined, "transfer-list");
      plan.allocations.forEach((item) => {
        const line = node("div", undefined, "transfer-line");
        line.append(
          node("strong", `${item.quantity} ${item.unit} ${item.resource_type}`),
          node("span", `${item.from_hospital_code}  →  ${item.to_hospital_code}`)
        );
        list.append(line);
      });
      fragment.append(list);
    }
    fragment.append(node("p", "Dry-run only. No inventory was reserved or moved.", "disclaimer"));
    container.replaceChildren(fragment);
  }

  function renderRuns(runs) {
    const container = $("#run-history");
    if (!runs.length) return container.replaceChildren(node("p", "No saved plans yet.", "empty"));
    const fragment = document.createDocumentFragment();
    runs.forEach((run) => {
      const button = node("button", undefined, "history-item");
      button.type = "button";
      button.dataset.planningRun = run.id;
      const left = node("span", undefined, "history-main");
      left.append(
        node("strong", `Run ${run.id.slice(0, 8)}`),
        node("small", new Date(run.generated_at).toLocaleString())
      );
      button.append(
        left,
        node("span", `${run.allocation_count} transfers · ${run.unallocated_count} unallocated`, "history-meta")
      );
      fragment.append(button);
    });
    container.replaceChildren(fragment);
  }

  function renderAudit(events) {
    const container = $("#audit-history");
    if (!events.length) return container.replaceChildren(node("p", "No activity recorded.", "empty"));
    const fragment = document.createDocumentFragment();
    events.forEach((event) => {
      const item = node("div", undefined, "audit-item");
      const main = node("div", undefined, "history-main");
      main.append(
        node("strong", event.event_type.replaceAll(".", " · ")),
        node("small", `${event.entity_type} · ${event.entity_id}`)
      );
      item.append(main, node("time", new Date(event.created_at).toLocaleString()));
      fragment.append(item);
    });
    container.replaceChildren(fragment);
  }

  function updateMetrics(summary, runs, events) {
    $("#metric-hospitals").textContent = summary.hospital_count;
    $("#metric-demands").textContent = summary.open_demand_count;
    $("#metric-runs").textContent = summary.planning_run_count;
    $("#metric-events").textContent = summary.audit_event_count;
    renderResources(summary.resources);
  }

  async function refresh() {
    setConnection("Connecting…");
    const [health, summary, hospitals, inventory, demands, runs, events] = await Promise.all([
      request("/readyz"),
      request("/api/v1/summary"),
      request("/api/v1/hospitals"),
      request("/api/v1/inventory"),
      request("/api/v1/demands"),
      request("/api/v1/planning-runs?limit=8"),
      request("/api/v1/audit-events?limit=10")
    ]);
    if (health.status !== "ready") throw new Error("HORIZON database is not ready.");
    state.hospitals = hospitals.hospitals;
    state.inventory = inventory.inventory;
    state.demands = demands.demands;
    fillHospitalSelects();
    renderHospitals();
    renderInventory();
    renderDemands();
    renderRuns(runs.planning_runs);
    renderAudit(events.events);
    updateMetrics(summary, runs.planning_runs, events.events);
    setConnection("Connected · database ready", true);
    showNotice("");
  }

  async function loadPlanningRun(id) {
    const record = await request(`/api/v1/planning-runs/${encodeURIComponent(id)}`);
    state.lastPlan = record.plan;
    renderPlan(record.plan);
  }

  async function generatePlan() {
    const plan = await request("/api/v1/optimize", { method: "POST" });
    state.lastPlan = plan;
    renderPlan(plan);
    await refresh();
    showNotice("Dry-run plan saved. No inventory was changed.", "success");
  }

  function formValue(form, name) {
    return form.elements.namedItem(name).value;
  }

  async function submitHospital(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const payload = {
      code: formValue(form, "code"),
      name: formValue(form, "name"),
      region: formValue(form, "region")
    };
    await request("/api/v1/hospitals", {
      method: "POST",
      headers: { "Idempotency-Key": `hospital-${crypto.randomUUID()}` },
      body: JSON.stringify(payload)
    });
    form.reset();
    await refresh();
    showNotice("Hospital registered.", "success");
  }

  async function submitInventory(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const hospitalId = formValue(form, "hospital_id");
    const resource = formValue(form, "resource_type");
    const payload = {
      quantity: Number(formValue(form, "quantity")),
      reserved: Number(formValue(form, "reserved")),
      min_reserve: Number(formValue(form, "min_reserve")),
      unit: formValue(form, "unit")
    };
    await request(`/api/v1/hospitals/${encodeURIComponent(hospitalId)}/inventory/${encodeURIComponent(resource)}`, {
      method: "PUT", body: JSON.stringify(payload)
    });
    await refresh();
    showNotice("Inventory updated and recorded in activity history.", "success");
  }

  async function submitDemand(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const payload = {
      hospital_id: formValue(form, "hospital_id"),
      resource_type: formValue(form, "resource_type"),
      quantity: Number(formValue(form, "quantity")),
      priority: Number(formValue(form, "priority")),
      unit: formValue(form, "unit")
    };
    await request("/api/v1/demands", {
      method: "POST",
      headers: { "Idempotency-Key": `demand-${crypto.randomUUID()}` },
      body: JSON.stringify(payload)
    });
    form.reset();
    await refresh();
    showNotice("Demand created.", "success");
  }

  async function handleTableAction(event) {
    const button = event.target.closest("[data-close-demand]");
    if (!button) return;
    button.disabled = true;
    await request(`/api/v1/demands/${encodeURIComponent(button.dataset.closeDemand)}`, {
      method: "PATCH", body: JSON.stringify({ status: "closed" })
    });
    await refresh();
    showNotice("Demand closed and recorded in activity history.", "success");
  }

  async function runAction(action) {
    try {
      showNotice("");
      await action();
    } catch (error) {
      showNotice(error.message || "The operation could not be completed.", "error");
      setConnection("Connection or request error");
    }
  }

  $("#connect-button").addEventListener("click", () => runAction(async () => {
    state.token = $("#api-token").value.trim();
    await refresh();
    showNotice("Connected. The token is held in page memory only.", "success");
  }));
  $("#refresh-button").addEventListener("click", () => runAction(refresh));
  $("#plan-button").addEventListener("click", () => runAction(generatePlan));
  $("#hospital-form").addEventListener("submit", (event) => runAction(() => submitHospital(event)));
  $("#inventory-form").addEventListener("submit", (event) => runAction(() => submitInventory(event)));
  $("#demand-form").addEventListener("submit", (event) => runAction(() => submitDemand(event)));
  $("#demand-rows").addEventListener("click", (event) => runAction(() => handleTableAction(event)));
  $("#run-history").addEventListener("click", (event) => {
    const button = event.target.closest("[data-planning-run]");
    if (button) runAction(() => loadPlanningRun(button.dataset.planningRun));
  });

  runAction(refresh);
})();
