"use strict";

const data = window.REPORT_DATA;
const element = id => document.getElementById(id);
const state = {process: 0, start: 0, step: 0, phase: 0, open: null, call: 0};
const STOP = {
  all_judgments_agree_all_rules_tested_and_analyst_sufficient: "The run stopped because the revised specification agreed with every judgment so far, every rule was tested, and the analyst found the behavior sufficiently shown.",
  all_judgments_agree_and_analyst_sufficient: "The run stopped because the revised specification agreed with every judgment so far and the analyst found the behavior sufficiently shown.",
  no_disagreement_all_rules_tested_and_analyst_sufficient: "The run stopped because no judgment disagreed with the specification, every rule was tested, and the analyst found the behavior sufficiently shown.",
  no_disagreement_and_analyst_sufficient: "The run stopped because no judgment disagreed with the specification and the analyst found the behavior sufficiently shown.",
  maximum_rounds: "The run stopped at the round limit.",
};
const PHASES = [
  {label: "Generate & select", panel: "generation", keys: ["analyst", "starting", "generation"]},
  {label: "Send scenarios", panel: "scenarios", keys: ["scenarios", "expert"]},
  {label: "Return judgments", panel: "judgments", keys: ["judgments", "documentation"]},
  {label: "Revise specification", panel: "specification", keys: ["specification", "gold", "evaluation"]},
];
const phaseFor = key => 1 + PHASES.findIndex(phase => phase.keys.includes(key));
const pending = key => state.phase > 0 && state.phase < phaseFor(key);
const flowClass = key => pending(key) ? "pending" : state.phase === phaseFor(key) ? "active-flow" : "";
const ROUND_ONLY = new Set(["scenarios", "judgments", "generation", "specification"]);
const FINAL_ONLY = new Set(["gold", "evaluation"]);
const DOCUMENT = "M990 200 H1096 L1110 214 V280 H990 Z M1096 200 V214 H1110";

const escape = value => String(value).replace(/[&<>"]/g, character => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;"}[character]));
const trace = activities => `⟨${activities.map(escape).join(", ")}⟩`;
const currentProcess = () => data.processes[state.process];
const startGroup = () => currentProcess().starts[state.start];
const run = () => startGroup().runs[0];
const rounds = () => run().rounds;

function arrowHead(x, y, angle, className) {
  const radians = angle * Math.PI / 180, length = 12, width = 6;
  const points = [[x, y],
    [x - length * Math.cos(radians) + width * Math.sin(radians), y - length * Math.sin(radians) - width * Math.cos(radians)],
    [x - length * Math.cos(radians) - width * Math.sin(radians), y - length * Math.sin(radians) + width * Math.cos(radians)]];
  return `<path class="${className}" d="M${points.map(point => point.join(" ")).join(" L")} Z"/>`;
}

function clickable(key, extra = "") {
  return `role="button" tabindex="0" aria-controls="detail" aria-expanded="${state.open === key}" class="clickable ${pending(key) ? "pending" : ""} ${state.open === key ? "selected" : ""} ${extra}" data-key="${key}"`;
}

function chip(x, y, width, label, key, dimmed) {
  return `<g ${clickable(key, "chip " + (dimmed ? "dim" : ""))}><rect x="${x - width / 2}" y="${y - 22}" width="${width}" height="34" rx="8"/><text x="${x}" y="${y + 1}" class="small">${label}</text></g>`;
}

function parallelogram(x, y, width, height, key, lines, extraClass = "") {
  const slant = 12;
  const text = lines.map(([content, className], index) =>
    `<text x="${x + width / 2 + slant / 2}" y="${y + height / 2 + (index - (lines.length - 1) / 2) * 22 + 6}"${className ? ` class="${className}"` : ""}>${content}</text>`).join("");
  return `<g ${clickable(key)}><path class="artifact ${extraClass}" d="M${x + slant} ${y} H${x + width + slant} L${x + width} ${y + height} H${x} Z"/>${text}</g>`;
}

function agent(x, label, key) {
  const center = x + 105;
  const attributes = key ? clickable(key) : "";
  return `<g ${attributes}><rect class="agent" x="${x}" y="195" width="210" height="90" rx="18"/><text x="${center}" y="234">${label}</text><text x="${center}" y="260">agent</text></g>`;
}

function selectionForRound(round) {
  // Each saved round folder contains the selection made after its revision.
  if (round.round === 1) return run().initial_selection;
  const previous = rounds().find(item => item.round === round.round - 1);
  return {prompt: previous?.prompts?.analyst?.find(item => item.label === "Selection step"),
    generation_calls: previous?.generation_calls};
}

function diagram() {
  const round = state.step > 0 ? rounds()[state.step - 1] : null;
  const last = state.step === rounds().length && round !== null;
  const score = run().scores[state.step];
  const accepted = round ? round.cases.filter(item => item.judgment === "acceptable").length : 0;
  const rejected = round ? round.cases.length - accepted : 0;
  const entering = round && state.phase && round.round > 1;
  const inputLines = entering ? [["Specification"], [`entering Round ${round.round}`], [`${round.model_before.length} constraints`, "small muted"]]
    : [["Starting"], ["specification"], [`${run().start.length} constraints`, "small muted"]];
  let svg = `<svg viewBox="0 0 1120 560" role="group" aria-label="Scenario dialogue">
    <g class="${flowClass("starting")}"><path class="flow" d="M206 240 H296"/>${arrowHead(300, 240, 0, "head-ink")}</g>
    <g class="${flowClass("documentation")}"><path class="flow" d="M990 240 H904"/>${arrowHead(900, 240, 180, "head-ink")}
      <text x="947" y="210" class="small">Process</text><text x="947" y="228" class="small">knowledge</text></g>
    <g class="${round ? flowClass("scenarios") : "dim"}">
      <path class="dialogue" d="M405 195 C405 55 795 55 795 191"/>${arrowHead(795, 195, 90, "head-agent")}
    </g><g class="${round ? flowClass("judgments") : "dim"}">
      <path class="dialogue" d="M795 285 C795 415 405 415 405 289"/>${arrowHead(405, 285, -90, "head-agent")}
    </g>
    ${chip(600, 92, 210, round && !pending("scenarios") ? `${round.cases.length} scenarios` : "Scenarios", "scenarios", !round)}
    ${chip(600, 388, 250, round && !pending("judgments") ? `Judgments · <tspan class="good">${accepted} ✓</tspan>  <tspan class="bad">${rejected} ✗</tspan>` : "Judgments", "judgments", !round)}
    ${agent(300, "Process analyst", "analyst")}
    ${agent(690, "Domain expert", "expert")}
    ${parallelogram(20, 200, 186, 80, "starting", inputLines)}
    <g ${clickable("documentation")}><path class="artifact" d="${DOCUMENT}"/><text x="1050" y="236" class="small">Process</text><text x="1050" y="256" class="small">description</text></g>`;
  if (round) {
    const count = selectionForRound(round)?.generation_calls?.length;
    const label = count == null ? "Calls not recorded" : `${count} ${count === 1 ? "call" : "calls"}`;
    svg += `<g class="${flowClass("generation")}"><path class="flow" d="M324 195 V100 M355 100 V195"/>
      ${arrowHead(324, 100, -90, "head-ink")}${arrowHead(355, 195, 90, "head-ink")}</g>
      <g ${clickable("generation", "chip")}><rect x="242" y="40" width="195" height="60" rx="6"/>
      <text x="339" y="66">Scenario generation</text><text x="339" y="87" class="small muted">${label}</text></g>`;
    const before = new Set(round.model_before);
    const added = round.model_after.filter(rule => !before.has(rule)).length;
    const removed = round.model_before.filter(rule => !round.model_after.includes(rule)).length;
    svg += `<g class="${flowClass("specification")}"><path class="flow" d="M338 285 V446"/>${arrowHead(338, 450, 90, "head-ink")}</g>
      ${parallelogram(225, 450, 215, 90, "specification", pending("specification") ? [["Revised"], ["specification"]] : [[last ? "Final" : "Current"], ["specification"],
        [`${round.model_after.length} constraints  <tspan class="good">+${added}</tspan> <tspan class="bad">−${removed}</tspan>`, "small muted"]])}`;
  }
  if (last && !pending("gold")) {
    svg += `<path class="evaluation" d="M448 495 H646"/>
      ${parallelogram(640, 450, 215, 90, "gold", [["Reference"], ["specification"], [`${currentProcess().gold.length} constraints`, "small muted"]], "gold")}
      <g ${clickable("evaluation")}>${["sound", "complete", "equivalent"].map((measure, index) =>
        `<g class="metric"><rect x="920" y="${440 + index * 36}" width="160" height="30" rx="6"/><text x="1000" y="${461 + index * 36}" class="small ${score[measure] ? "good" : "bad"}">${measure[0].toUpperCase() + measure.slice(1)} ${score[measure] ? "✓" : "✗"}</text></g>`).join("")}</g>`;
  }
  svg += "</svg>";
  const container = element("diagram");
  container.innerHTML = svg;
  for (const item of container.querySelectorAll(".clickable")) {
    const key = item.dataset.key;
    if (!round && ROUND_ONLY.has(key)) {
      item.setAttribute("aria-disabled", "true");
      item.removeAttribute("tabindex");
      continue;
    }
    const toggle = () => {
      inspect(key);
      container.querySelector(`[data-key="${key}"]`)?.focus({preventScroll: true});
    };
    item.addEventListener("click", toggle);
    item.addEventListener("keydown", event => {
      if (event.key === "Enter" || event.key === " ") { event.preventDefault(); toggle(); }
    });
  }
}

function inspect(key) {
  if (pending(key)) state.phase = phaseFor(key);
  state.open = state.open === key ? null : key;
  state.call = 0;
  render();
}

function caseRows(cases, withJudgment) {
  return cases.map(item => `<div class="row" id="case-${escape(item.id)}" tabindex="-1">${withJudgment
    ? `<code class="trace note">${escape(item.id)}</code> ` : ""}<span class="trace">${trace(item.activities)}</span>${withJudgment
    ? `<span class="judgment ${item.judgment}">${item.judgment === "acceptable" ? "✓ acceptable" : "✗ unacceptable"}</span><div class="note">${escape(item.explanation)}</div>`
    : ""}${item.tests.length ? `<div class="note">Tests <span class="trace">${item.tests.map(escape).join("; ")}</span></div>` : ""}</div>`).join("");
}

function splitCases(cases, withJudgment) {
  const plain = cases.filter(item => !item.tests.length);
  const counterexamples = cases.filter(item => item.tests.length);
  return caseRows(plain, withJudgment) + (counterexamples.length
    ? `<h3 class="gap">Counterexamples</h3>${caseRows(counterexamples, withJudgment)}` : "");
}

function ruleRows(rules) {
  return rules.map(rule => `<div class="row trace">${escape(rule)}</div>`).join("");
}

function citation(id) {
  const index = rounds().findIndex((round, position) => position < state.step && round.cases.some(item => item.id === id));
  if (index < 0) return `<span class="trace">${escape(id)}</span>`;
  const item = rounds()[index].cases.find(item => item.id === id);
  return `<button class="citation trace" data-round="${index + 1}" data-case="${escape(id)}" title="${trace(item.activities)}">${escape(id)}</button>`;
}

function specificationDetail(round) {
  const before = new Set(round.model_before);
  const removed = round.model_before.filter(rule => !round.model_after.includes(rule));
  const rules = round.model_after.map(rule => before.has(rule)
    ? `<div class="row trace">${escape(rule)}</div>`
    : `<div class="row trace added">+ ${escape(rule)}</div>`).join("");
  const removedRules = removed.map(rule => `<div class="row trace removed">${escape(rule)}</div>`).join("");
  let html = `<h3>Changes this round</h3>`;
  if (!round.changes.length) html += '<div class="row">No changes.</div>';
  else {
    if (!round.changes.some(change => change.applied)) html += '<div class="row">No changes applied.</div>';
    html += round.changes.map(change =>
      `<div class="row"><span class="operation">${change.action}</span><span class="trace">${escape(change.rule)}</span>${change.applied ? "" : `<span class="tag">rejected</span>`}
      <div class="note">${escape(change.reason)}</div><div class="note">Cited judgments: ${change.feedback_ids.map(citation).join(" ")}</div>
      ${change.applied ? "" : `<div class="note">${escape(change.rejection || "")}</div>`}</div>`).join("");
  }
  html += `<h3 class="gap">${state.step === rounds().length ? "Final" : "Current"} specification</h3>` + rules + removedRules;
  html += `<p class="note gap">The analyst ${round.sufficient ? "judged" : "did not judge"} the behavior sufficiently shown. ${escape(round.sufficiency_reason || "")}</p>`;
  return html;
}

function evaluationDetail(score) {
  const marks = ["sound", "complete", "equivalent"].map(measure => `${measure[0].toUpperCase() + measure.slice(1)} ${score[measure] ? "✓" : "✗"}`).join(" · ");
  let html = `<h3>Evaluation</h3><div class="row">${marks}</div>`;
  if (score.gold_missing.length) html += `<h3 class="gap">Reference rules not implied</h3>${ruleRows(score.gold_missing)}`;
  if (score.outside_gold.length) html += `<h3 class="gap">Rules outside the reference</h3>${ruleRows(score.outside_gold)}`;
  for (const item of run().counterexamples) {
    html += `<h3 class="gap">${item.kind === "allows" ? "Allowed by the final specification, forbidden by the reference" : "Allowed by the reference, forbidden by the final specification"}</h3>
      <div class="row trace">${trace(item.activities)}</div>`;
  }
  html += `<p class="note gap">${escape(STOP[run().stop_reason] || run().stop_reason)}</p>`;
  return html;
}

function agentDetail(role, round) {
  const name = role === "analyst" ? "Process analyst" : "Domain expert";
  if (!round) return `<h3>${name}</h3><p class="note">Select a round to see the prompts.</p>`;
  if (role === "expert" && pending("judgments")) return `<h3>${name}</h3><p class="note">The judgment prompt is shown in step 3.</p>`;
  const entries = round.prompts?.[role] || [];
  const steps = role === "analyst"
    ? [["Selection for this round", selectionForRound(round)?.prompt], ["Revision step", entries.find(item => item.label === "Revision step")]]
    : [["Judgment step", entries.find(item => item.label === "Judgment step")]];
  return `<h3>${name} · Round ${round.round}</h3>` + steps.filter(([label]) => label !== "Revision step" || !pending("specification")).map(([label, entry]) => {
    const block = (title, value) => value ? `<details class="prompt"><summary>${title}</summary><pre>${escape(value)}</pre></details>`
      : `<p class="note">${title} not recorded.</p>`;
    return `<section class="prompt-step"><h4>${label}</h4>${entry ? block("System instructions", entry.instructions) + block("Round prompt", entry.prompt) : '<p class="note">No prompt recorded for this step.</p>'}</section>`;
  }).join("");
}

function hasScenarios(call) {
  return Array.isArray(call.result?.scenarios) && call.result.scenarios.length > 0;
}

function requestOutcome(result) {
  const error = String(result?.error || "");
  const timeout = error.match(/timed out after (\d+s)/i);
  if (timeout) return `Timed out after ${timeout[1]}`;
  if (error.startsWith("Generation request budget exhausted")) return "Request limit reached";
  if (error) return "Generation failed";
  return Array.isArray(result?.scenarios) ? "No scenarios returned" : "Result not recorded";
}

function generationDetail(round) {
  const heading = `<h3>Scenario generation · Round ${round.round}</h3>`;
  const requests = selectionForRound(round)?.generation_calls;
  if (round.round === 1 && !run().initial_selection) return heading + '<p class="note">Rebuild viewer data to see the initial selection.</p>';
  if (!requests) return heading + '<p class="note">Analyst calls were not recorded for this round.</p>';
  if (!requests.length) return heading + '<p class="note">The analyst made no generation calls in this round.</p>';
  const calls = requests.filter(hasScenarios);
  const skipped = requests.flatMap((call, index) => hasScenarios(call) ? [] :
    [`<li>Request ${index + 1} · ${escape(call.request?.planner || "Planner not recorded")} · ${requestOutcome(call.result)}</li>`]);
  const summary = skipped.length ? `<details class="prompt note"><summary>${skipped.length} request${skipped.length === 1 ? "" : "s"} without scenarios</summary><ul>${skipped.join("")}</ul></details>` : "";
  if (!calls.length) return heading + '<p class="note">No scenarios returned for this round.</p>' + summary;
  const request = calls[state.call].request ?? {};
  const result = calls[state.call].result ?? {};
  const planner = {topk: "Top-K", topq: "Top-Q", diverse: "Diverse"}[request.planner] || request.planner || "Not recorded";
  const fields = [["purpose", request.purpose], ["planner", planner], ["plan_count", request.plan_count],
    ["bound", request.bound], ["minimum_events", request.minimum_events],
    ["include_activities", request.include_activities], ["ordered_activities", request.ordered_activities]];
  const navigation = `<div class="call-controls"><button data-call="-1" aria-label="Previous result" ${state.call === 0 ? "disabled" : ""}>←</button>
    <strong aria-live="polite">Result ${state.call + 1} of ${calls.length}</strong><button data-call="1" aria-label="Next result" ${state.call === calls.length - 1 ? "disabled" : ""}>→</button></div>`;
  const scenarios = result.scenarios;
  const outcome = `<h4>Returned scenarios (${scenarios.length})</h4>` + scenarios.map(item => {
      const picked = round.cases.some(candidate => !candidate.tests.length && candidate.id === `r${round.round}_${item.id}`
        && JSON.stringify(candidate.activities) === JSON.stringify(item.activities));
      const tag = picked ? '<span class="tag">Picked by analyst</span>' : item.already_judged ? '<span class="tag">Previously judged</span>' : "";
      return `<div class="row trace">${trace(item.activities)} <span class="note">${escape(item.id)}</span>${tag}</div>`;
    }).join("");
  return heading + summary + navigation + `<dl class="call-fields">${fields.filter(([, value]) => value != null && value !== "").map(([name, value]) => `<dt><code>${name}</code></dt><dd>${escape(Array.isArray(value) ? JSON.stringify(value) : value)}</dd>`).join("")}</dl>` + outcome;
}

function moveCall(direction) {
  const round = rounds()[state.step - 1];
  const calls = round && selectionForRound(round)?.generation_calls?.filter(hasScenarios);
  if (!calls?.length) return;
  state.call = Math.min(calls.length - 1, Math.max(0, state.call + direction));
  detail();
}

function casesSummary(round) {
  const counterexamples = round.cases.filter(item => item.tests.length).length;
  return `<p class="note">${round.cases.length - counterexamples} selected by the analyst · ${counterexamples} counterexample${counterexamples === 1 ? "" : "s"}</p>`;
}

function detail() {
  const container = element("detail");
  const round = state.step > 0 ? rounds()[state.step - 1] : null;
  const views = {
    scenarios: () => `<h3>Scenarios shown in round ${round.round}</h3>${casesSummary(round)}${splitCases(round.cases, false)}`,
    judgments: () => `<h3>Expert judgments in round ${round.round}</h3>${splitCases(round.cases, true)}`,
    specification: () => specificationDetail(round),
    analyst: () => agentDetail("analyst", round),
    expert: () => agentDetail("expert", round),
    generation: () => generationDetail(round),
    starting: () => round && round.round > 1 && state.phase ? `<h3>Specification entering Round ${round.round} · from Round ${round.round - 1}</h3>${ruleRows(round.model_before)}` : `<h3>Starting specification ${escape(startGroup().label)}</h3>${ruleRows(run().start)}`,
    documentation: () => `<h3>Process description</h3><div class="description">${escape(currentProcess().documentation)}</div>`,
    gold: () => `<h3>Reference specification</h3>` + currentProcess().gold.map(rule => `<div class="row trace">${escape(rule)}</div>`).join(""),
    evaluation: () => evaluationDetail(run().scores[state.step]),
  };
  const finalRound = round !== null && state.step === rounds().length;
  const available = state.open && !pending(state.open) && (round !== null || !ROUND_ONLY.has(state.open))
    && (finalRound || !FINAL_ONLY.has(state.open));
  container.hidden = !available;
  container.innerHTML = available ? views[state.open]() : "";
  for (const button of container.querySelectorAll("[data-case]")) {
    button.addEventListener("click", () => {
      state.step = Number(button.dataset.round);
      choosePhase(3);
      element(`case-${button.dataset.case}`)?.focus();
    });
  }
  for (const button of container.querySelectorAll("[data-call]")) {
    button.addEventListener("click", () => {
      moveCall(Number(button.dataset.call));
      const next = container.querySelector(`[data-call="${button.dataset.call}"]:not(:disabled)`) || container.querySelector("[data-call]:not(:disabled)");
      next?.focus({preventScroll: true});
    });
  }
}

function settings() {
  const values = run().settings || {};
  const totals = run().totals;
  const rows = items => items.map(([label, value]) => `<tr><td>${label}</td><td>${escape(value ?? "unknown")}</td></tr>`).join("");
  element("settings").innerHTML = `<h4>Settings</h4><table>${rows([
    ["Model", values.model], ["Effort", values.reasoning_effort], ["Maximum rounds", values.maximum_rounds],
    ["Selected per round", values.scenarios_per_round], ["Counterexamples", values.rule_tests ? "on" : "off"],
    ["Token limit", values.token_limit ? values.token_limit.toLocaleString() : values.token_limit]])}</table>
    <h4>Run</h4><table>${rows([
    ["Process", currentProcess().name], ["Start", startGroup().label], ["Repeat", `1 of ${startGroup().runs.length}`],
    ["Rounds", totals.rounds], ["Cases", totals.cases], ["Requests", totals.requests],
    ["Output tokens", totals.output_tokens.toLocaleString()]])}</table>`;
}

function steps() {
  const names = ["Start", ...rounds().map(round => `Round ${round.round}`)];
  element("steps").innerHTML = names.map((name, index) =>
    `<button class="step" data-index="${index}"${index === state.step ? ` aria-current="step"` : ""}>${name}</button>`).join("");
  for (const button of element("steps").querySelectorAll(".step")) {
    button.addEventListener("click", () => go(Number(button.dataset.index)));
  }
  element("previous").disabled = state.step === 0;
  element("next").disabled = state.step === rounds().length;
}

function choosePhase(phase) {
  state.phase = phase;
  state.open = PHASES[phase - 1]?.panel ?? null;
  state.call = 0;
  render();
}

function phaseControls() {
  element("round-steps").hidden = state.step === 0;
  element("back-phase").disabled = state.phase < 2;
  element("next-phase").disabled = state.phase === PHASES.length;
  element("overview").setAttribute("aria-pressed", String(state.phase === 0));
  for (const button of element("phase-buttons").querySelectorAll("button")) {
    if (Number(button.dataset.phase) === state.phase) button.setAttribute("aria-current", "step");
    else button.removeAttribute("aria-current");
    button.classList.toggle("visited", Number(button.dataset.phase) < state.phase);
  }
}

function go(step) {
  const walking = state.phase > 0;
  state.step = step;
  if (walking) return choosePhase(step ? 1 : 0);
  state.call = 0;
  render();
}

function render() {
  phaseControls();
  steps();
  diagram();
  detail();
}

function selectStart(index) {
  state.start = index;
  state.phase = 0;
  state.call = 0;
  state.step = 0;
  state.open = null;
  settings();
  render();
}

function selectProcess(index) {
  state.process = index;
  element("start").innerHTML = currentProcess().starts.map((group, position) => `<option value="${position}">${escape(group.label)}</option>`).join("");
  selectStart(0);
}

function initialize() {
  if (!data || !data.processes || !data.processes.length) {
    element("load-error").hidden = false;
    return;
  }
  element("viewer").hidden = false;
  const buttons = element("phase-buttons");
  buttons.innerHTML = PHASES.map((phase, index) => `<button class="step" data-phase="${index + 1}" aria-controls="detail">${index + 1} ${escape(phase.label)}</button>`).join("");
  for (const button of buttons.querySelectorAll("button")) button.addEventListener("click", () => choosePhase(Number(button.dataset.phase)));
  for (const [id, direction] of [["back-phase", -1], ["next-phase", 1]]) {
    element(id).addEventListener("click", () => {
      choosePhase(state.phase + direction);
      if (element(id).disabled) buttons.querySelector(`[data-phase="${state.phase}"]`).focus({preventScroll: true});
    });
  }
  element("overview").addEventListener("click", () => choosePhase(0));
  element("process").innerHTML = data.processes.map((item, index) => `<option value="${index}">${escape(item.name)}</option>`).join("");
  element("process").addEventListener("change", event => selectProcess(Number(event.target.value)));
  element("start").addEventListener("change", event => selectStart(Number(event.target.value)));
  element("previous").addEventListener("click", () => state.step > 0 && go(state.step - 1));
  element("next").addEventListener("click", () => state.step < rounds().length && go(state.step + 1));
  selectProcess(0);
}

initialize();
