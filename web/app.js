const byId = id => document.getElementById(id);
const providers = {aks: "Azure AKS", eks: "AWS EKS"};
const dateTime = new Intl.DateTimeFormat("en-ZA", {
  timeZone: "UTC", dateStyle: "medium", timeStyle: "short",
});
const clock = new Intl.DateTimeFormat("en-ZA", {
  timeZone: "UTC", hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23",
});

let catalog;
let selection;
let activeView;
let activeRequest;

function node(tag, className, ...children) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  element.append(...children);
  return element;
}

async function getJSON(path, signal) {
  const response = await fetch(path, {signal});
  if (!response.ok) throw new Error((await response.json()).error || "Could not load data.");
  return response.json();
}

function navigate(changes) {
  const next = {...selection, ...changes};
  location.hash = new URLSearchParams(next).toString();
}

function renderCatalog() {
  const search = byId("search").value.trim().toLowerCase();
  const matches = catalog.services.filter(
    service => service.name.includes(search) || service.owner.includes(search),
  );
  const items = matches.map(service => {
    const button = node("button", "service-button", service.name);
    button.type = "button";
    button.dataset.ref = service.ref;
    button.addEventListener("click", () => navigate({ref: service.ref}));
    return node("li", "", button);
  });
  byId("services").replaceChildren(...items);
  byId("catalog-count").textContent = matches.length
    ? `${matches.length} of ${catalog.services.length} services`
    : "No matching services";
  markCurrentService();
}

function markCurrentService() {
  for (const button of byId("services").querySelectorAll("button")) {
    if (button.dataset.ref === selection?.ref) button.setAttribute("aria-current", "true");
    else button.removeAttribute("aria-current");
  }
}

function definitionList(entries) {
  return node("dl", "facts", ...entries.map(([label, value]) =>
    node("div", "", node("dt", "", label), node("dd", "", value)),
  ));
}

const rolloutLabels = {
  ready: "Ready",
  progressing: "Progressing",
  scaled_down: "Scaled down",
  awaiting_observation: "Awaiting observation",
};

function workloadRow(workload, selected) {
  const {target, cluster, replicas} = workload;
  const button = node("button", "cluster-button", target.cluster_id);
  button.type = "button";
  button.dataset.cluster = target.cluster_id;
  button.setAttribute("aria-pressed", String(selected));
  button.addEventListener("click", () => navigate({cluster: target.cluster_id}));
  const header = node("th", "", button, node("span", "provider", providers[cluster.provider] || cluster.provider));
  header.scope = "row";
  return node("tr", selected ? "is-selected" : "",
    header, node("td", "technical", target.namespace),
    node("td", "replica-value", replicas ? `${replicas.ready} / ${replicas.desired}` : "Unavailable"),
    node("td", "", node("span", `rollout ${replicas?.state || ""}`,
      replicas ? rolloutLabels[replicas.state] : "No snapshot")),
  );
}

const assessments = {
  healthy: ["Healthy", "The captured Deployment has its desired replicas ready."],
  image_pull_failure: ["Image pull failure", "The container reports ImagePullBackOff."],
  repeated_container_exit: ["Repeated container exits", "The container reports CrashLoopBackOff."],
  degraded_dependency: ["Dependency degraded", "A failed request has a linked downstream failure in the same cluster."],
  unknown: ["Inconclusive", "The capture does not establish the cause."],
};

function renderEvidence(workload) {
  const root = byId("evidence");
  byId("evidence-cluster").textContent = workload?.cluster.id || "";
  if (!workload?.incident) {
    const children = [node("p", "empty-evidence", "No incident evidence for this workload in the selected capture.")];
    for (const rollout of workload?.rollouts || []) {
      children.push(node("p", "capture-note", `Rollout ${rollout.revision} observed at ${clock.format(new Date(rollout.at))} UTC.`));
    }
    root.replaceChildren(...children);
    return;
  }
  const incident = workload.incident;
  const [label, explanation] = assessments[incident.assessment];
  const result = node("div", `finding finding-${incident.assessment}`,
    node("h3", "", label), node("p", "", explanation),
  );
  root.replaceChildren(result);
  if (incident.source_errors.length) {
    root.append(node("h3", "evidence-subhead", "Unavailable sources"),
      node("ul", "evidence-list", ...incident.source_errors.map(row =>
        node("li", "", node("strong", "", row.source), node("span", "", `HTTP ${row.status}`)),
      )),
    );
  }
  if (incident.spans.length) {
    root.append(node("h3", "evidence-subhead", "Request trace"),
      node("ol", "trace", ...incident.spans.map(span =>
        node("li", "", node("strong", "", span.operation),
          node("span", "trace-target", span.target_id),
          node("span", "trace-metrics", `HTTP ${span.http_status} / ${span.duration_ms} ms`)),
      )),
    );
  }
  if (incident.pods.length) {
    root.append(node("h3", "evidence-subhead", "Containers"),
      node("ul", "evidence-list", ...incident.pods.map(pod =>
        node("li", "", node("strong", "", pod.name),
          node("span", "", `${pod.waiting || "Running"} / ${pod.restarts} restarts`)),
      )),
    );
  }
  if (incident.events.length) {
    root.append(node("h3", "evidence-subhead", "Kubernetes events"),
      node("ul", "evidence-list", ...incident.events.map(event =>
        node("li", "", node("strong", "", `${event.reason} / ${clock.format(new Date(event.eventTime))} UTC`),
          node("span", "", event.note)),
      )),
    );
  }
}

function renderTarget(workload) {
  const root = byId("target");
  if (!workload) {
    root.replaceChildren();
    return;
  }
  const {target, cluster, resource_version, logs, log_count} = workload;
  const section = node("section", "panel target-detail",
    node("div", "panel-heading", node("h2", "", "Selected workload"),
      node("span", "technical", `${target.namespace}/${target.name}`)),
    definitionList([
      ["Cluster", cluster.id],
      ["Change route", cluster.change_mode === "ams-rfc" ? "AMS request for change" : "Direct"],
      ["Deployment UID", node("span", "technical", target.uid)],
      ["Resource version", resource_version ?? "Unavailable in capture"],
    ]),
  );
  const details = node("details", "sample-logs", node("summary", "", `Sample telemetry logs (${log_count})`));
  if (logs.length) {
    details.append(node("p", "", "Independent sample, outside this incident capture."),
      node("ul", "log-list", ...logs.map(row =>
        node("li", "", node("time", "", `${dateTime.format(new Date(row.at))} UTC`),
          node("span", "technical", `${row.severity} / ${row.code}`)),
      )),
    );
  } else {
    details.append(node("p", "", "No sample logs for this workload."));
  }
  section.append(details);
  root.replaceChildren(section);
}

function render(view) {
  const focusedCluster = document.activeElement?.dataset.cluster;
  const workload = view.workloads.find(row => row.cluster.id === selection.cluster) || view.workloads[0];
  byId("service-name").textContent = view.service.name;
  byId("owner").replaceChildren("Owned by ", node("strong", "", view.service.owner.split("/").at(-1)));
  byId("capture-time").textContent = `${dateTime.format(new Date(view.window.start))} UTC`;
  const rows = view.workloads.map(row => workloadRow(row, row === workload));
  if (!rows.length) {
    const cell = node("td", "", "No registered deployments.");
    cell.colSpan = 4;
    rows.push(node("tr", "", cell));
  }
  byId("workloads").replaceChildren(...rows);
  renderTarget(workload);
  renderEvidence(workload);
  byId("workspace").hidden = false;
  byId("evidence-workspace").hidden = false;
  byId("announcement").textContent = `${view.service.name}, capture ${selection.case}${workload ? `, cluster ${workload.cluster.id}` : ""}`;
  if (focusedCluster) {
    [...byId("workloads").querySelectorAll("button")]
      .find(button => button.dataset.cluster === focusedCluster)?.focus();
  }
}

async function selectFromURL() {
  const params = new URLSearchParams(location.hash.slice(1));
  const ref = catalog.services.find(service => service.ref === params.get("ref"))?.ref
    || catalog.default_target.entity_ref;
  const caseId = catalog.cases.find(row => row.id === params.get("case"))?.id || catalog.default_case;
  selection = {ref, case: caseId, cluster: params.get("cluster") || catalog.default_target.cluster_id};
  byId("capture").value = caseId;
  markCurrentService();
  byId("error").hidden = true;
  activeRequest?.abort();
  if (activeView?.service.ref === ref && activeView.caseId === caseId) {
    byId("loading").hidden = true;
    render(activeView);
    return;
  }
  const request = new AbortController();
  activeRequest = request;
  byId("evidence-workspace").hidden = true;
  byId("loading").textContent = "Loading deployment evidence…";
  byId("loading").hidden = false;
  try {
    const query = new URLSearchParams({ref, case: caseId});
    const view = await getJSON(`/api/service?${query}`, request.signal);
    if (request.signal.aborted) return;
    activeView = {...view, caseId};
    render(activeView);
  } catch (error) {
    if (request.signal.aborted) return;
    byId("error").textContent = error.message;
    byId("error").hidden = false;
  } finally {
    if (!request.signal.aborted) byId("loading").hidden = true;
  }
}

async function start() {
  catalog = await getJSON("/api/catalog");
  byId("capture").replaceChildren(...catalog.cases.map(row => {
    const option = node("option", "", `Capture ${row.id}`);
    option.value = row.id;
    return option;
  }));
  byId("capture").addEventListener("change", event => navigate({case: event.target.value}));
  byId("search").addEventListener("input", renderCatalog);
  window.addEventListener("hashchange", () => { if (location.hash !== "#main") selectFromURL(); });
  renderCatalog();
  await selectFromURL();
}

start().catch(error => {
  byId("loading").hidden = true;
  byId("error").textContent = error.message;
  byId("error").hidden = false;
});
