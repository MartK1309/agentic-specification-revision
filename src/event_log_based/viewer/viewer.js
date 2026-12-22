(() => {
  const element = id => document.getElementById(id);
  const data = window.REPORT_DATA;
  if (!data) return;

  const ACTION_NAMES = {keep: "Keep", relax: "Relax", stricter: "Strengthen", remove: "Remove"};
  const REFERENCE_ACTIONS = {keep: "keep", strengthen: "stricter", relax: "relax", remove: "remove"};
  const FILTERS = {
    all: ["All constraints", () => true],
    settled: ["Settled by the reference", constraint => constraint.reference.settled],
    unresolved: ["Unresolved", constraint => !constraint.reference.settled],
    differs: ["Differs from the reference", constraint => constraint.reference.settled && constraint.reference.match < 1],
    unflagged: ["Unresolved without a flag", constraint => !constraint.reference.settled && !constraint.vote.flag],
  };
  const QUOTE = /[“"]([^”"]{12,}?)[”"]/g;
  const processSelect = element("process-select");
  const filterSelect = element("filter-select");
  const constraintSelect = element("constraint-select");
  const state = {process: 0, constraint: 0, run: 0};

  function create(tag, text, className) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (className) node.className = className;
    return node;
  }

  function option(value, text) {
    const node = create("option", text);
    node.value = String(value);
    return node;
  }

  const currentProcess = () => data.processes[state.process];
  const currentConstraint = () => currentProcess().constraints[state.constraint];
  const actionName = action => ACTION_NAMES[action] ?? "No answer";
  const share = (hits, total) => `${Number.isInteger(hits) ? hits : hits.toFixed(1)}/${total} (${(100 * hits / total).toFixed(1)}%)`;

  function citedRanges(description, rationale, activities) {
    const ranges = [];
    for (const [, quote] of rationale.matchAll(QUOTE)) {
      const text = quote.trim().replace(/[.,;:]$/, "");
      if (activities.has(text)) continue;
      let start = description.indexOf(text);
      while (start !== -1) {
        ranges.push([start, start + text.length]);
        start = description.indexOf(text, start + 1);
      }
    }
    ranges.sort((first, second) => first[0] - second[0]);
    const merged = [];
    for (const range of ranges) {
      const last = merged[merged.length - 1];
      if (last && range[0] <= last[1]) last[1] = Math.max(last[1], range[1]);
      else merged.push([...range]);
    }
    return merged;
  }

  function appendMarked(node, text, offset, ranges) {
    let position = 0;
    for (const [start, end] of ranges) {
      const from = Math.max(start - offset, position);
      const to = Math.min(end - offset, text.length);
      if (to <= from) continue;
      if (from > position) node.append(text.slice(position, from));
      node.append(create("mark", text.slice(from, to)));
      position = to;
    }
    if (position < text.length) node.append(text.slice(position));
  }

  function renderDescription(process, rationale) {
    const description = process.description;
    process.activities ??= new Set(process.constraints.flatMap(constraint => constraint.traces.flatMap(trace => trace.events)));
    const ranges = citedRanges(description, rationale, process.activities);
    const blocks = [];
    let offset = 0;
    for (const block of description.split("\n\n")) {
      for (const line of block.split("\n")) {
        const heading = line.match(/^(#+) (.*)$/);
        if (heading) {
          blocks.push(create(heading[1].length <= 3 ? "h3" : "h4", heading[2]));
        } else if (line) {
          const paragraph = create("p");
          appendMarked(paragraph, line, offset, ranges);
          blocks.push(paragraph);
        }
        offset += line.length + 1;
      }
      offset += 1;
    }
    element("description").replaceChildren(...blocks);
  }

  function renderTraces(process, constraint) {
    const shownCases = constraint.traces.reduce((sum, trace) => sum + trace.count, 0);
    const distinct = constraint.traces.length + constraint.hidden_variants;
    const parts = [`${constraint.total_traces} violating cases in ${distinct} distinct traces`];
    parts.push(constraint.hidden_variants
      ? `the agent was shown ${constraint.traces.length} of them, covering ${shownCases} cases`
      : "the agent was shown all of them");
    if (constraint.traces.some(trace => trace.cut)) parts.push(`traces longer than ${process.event_limit} events were cut off`);
    element("trace-context").textContent = `${parts.join("; ")}.`;
    element("trace-list").replaceChildren(...constraint.traces.map(trace => {
      const card = create("div", undefined, "case");
      if (trace.count > 1) card.append(create("div", `${trace.count} cases`, "count"));
      card.append(create("code", `⟨${trace.events.join(", ")}${trace.cut ? ", …" : ""}⟩`, "trace"));
      return card;
    }));
  }

  function renderOptions(constraint) {
    element("offered-actions").textContent = `Available actions: ${constraint.actions.map(actionName).join(", ")}.`;
    const items = [];
    for (const [kind, options] of Object.entries(constraint.options)) {
      for (const offered of options) {
        const item = create("li");
        item.append(create("code", offered.notation), create("span", `${actionName(kind)}: ${offered.text}`, "rule-note"));
        items.push(item);
      }
    }
    element("offered-options").replaceChildren(...items);
  }

  function renderRun(constraint) {
    const run = constraint.runs[state.run];
    element("run-label").textContent = run.label;
    element("action").textContent = actionName(run.action);
    const flag = element("flag");
    flag.textContent = run.uncertain ? "Flagged as uncertain" : "Not flagged";
    flag.className = run.uncertain ? "mark flag" : "mark";
    element("replacement").hidden = !run.replacement;
    element("replacement").textContent = run.replacement ?? "";
    element("rationale").textContent = run.rationale;
    element("run-buttons").replaceChildren(...constraint.runs.map((item, index) => {
      const button = create("button");
      button.type = "button";
      button.setAttribute("aria-pressed", String(index === state.run));
      button.title = item.source;
      button.append(create("span", item.label), create("span", actionName(item.action), "run-detail"));
      if (item.uncertain) button.append(create("span", "Flagged", "run-detail flagged"));
      button.addEventListener("click", () => { state.run = index; render(); });
      return button;
    }));
    return run;
  }

  function evaluationRows(constraint) {
    const vote = constraint.vote;
    const counts = Object.entries(vote.counts).map(([action, count]) => `${actionName(action)} ${count}`).join(", ");
    const voted = vote.tied.map(actionName).join(" / ") + (vote.replacements.length ? `: ${vote.replacements.join(" / ")}` : "");
    const rows = [
      ["Votes across runs", counts],
      ["Recommendation by vote", voted + (vote.tied.length > 1 ? " (tie)" : "")],
      ["Uncertainty flags", `${vote.flagged} of ${vote.valid} runs${vote.flag ? ", flagged" : ", not flagged"}`],
    ];
    const reference = constraint.reference;
    if (reference.settled) {
      const expected = actionName(REFERENCE_ACTIONS[reference.action]) + (reference.replacements.length ? `: ${reference.replacements.join(" / ")}` : "");
      rows.push([`Expected (${reference.source})`, expected]);
      rows.push(["Vote matches expected", reference.match === 1 ? "Yes" : reference.match === 0 ? "No" : `Partly (tie, ${reference.match.toFixed(2)})`]);
    } else {
      rows.push(["Expected (description)", "Not settled, a flag is expected"]);
    }
    return rows;
  }

  function renderRows(body, rows, className) {
    body.replaceChildren(...rows.map(values => {
      const row = create("tr", undefined, className?.(values));
      values.forEach((value, index) => {
        const cell = create(index === 0 ? "th" : "td", value);
        if (index === 0) cell.setAttribute("scope", "row");
        row.append(cell);
      });
      return row;
    }));
  }

  function visibleConstraints() {
    const keep = FILTERS[filterSelect.value][1];
    return currentProcess().constraints.map((constraint, index) => [constraint, index]).filter(([constraint]) => keep(constraint));
  }

  function fillConstraintSelect() {
    const visible = visibleConstraints();
    constraintSelect.replaceChildren(...visible.map(([constraint, index]) => option(index, constraint.notation)));
    if (!visible.some(([, index]) => index === state.constraint)) state.constraint = visible.length ? visible[0][1] : 0;
    constraintSelect.value = String(state.constraint);
  }

  function writeHash() {
    const hash = [currentProcess().name, currentConstraint().notation, state.run + 1].map(encodeURIComponent).join("/");
    if (location.hash.slice(1) !== hash) history.replaceState(null, "", `#${hash}`);
  }

  function readHash() {
    const [processName, notation, run] = location.hash.slice(1).split("/").map(decodeURIComponent);
    const processIndex = data.processes.findIndex(process => process.name === processName);
    if (processIndex === -1) return;
    state.process = processIndex;
    const constraintIndex = data.processes[processIndex].constraints.findIndex(constraint => constraint.notation === notation);
    state.constraint = Math.max(constraintIndex, 0);
    const runIndex = Number(run) - 1;
    state.run = runIndex >= 0 && runIndex < currentConstraint().runs.length ? runIndex : 0;
  }

  function render() {
    const process = currentProcess();
    const constraint = currentConstraint();
    processSelect.value = String(state.process);
    constraintSelect.value = String(state.constraint);
    element("constraint-notation").textContent = constraint.notation;
    element("constraint-wording").textContent = constraint.wording;
    renderTraces(process, constraint);
    renderOptions(constraint);
    const run = renderRun(constraint);
    renderDescription(process, run.rationale);
    renderRows(element("evaluation"), evaluationRows(constraint));
    writeHash();
  }

  function processTotals(processes) {
    const totals = {settled: 0, keepAll: 0, agent: 0, settledFlagged: 0, unresolved: 0, unresolvedFlagged: 0, unflaggedRemovals: 0};
    for (const process of processes) {
      for (const constraint of process.constraints) {
        if (constraint.reference.settled) {
          totals.settled += 1;
          totals.keepAll += Number(constraint.reference.keep_all_match);
          totals.agent += constraint.reference.match;
          totals.settledFlagged += Number(constraint.vote.flag);
        } else {
          totals.unresolved += 1;
          totals.unresolvedFlagged += Number(constraint.vote.flag);
          totals.unflaggedRemovals += Number(!constraint.vote.flag && constraint.vote.tied.length === 1 && constraint.vote.tied[0] === "remove");
        }
      }
    }
    return totals;
  }

  function renderResults() {
    const synthetic = data.processes.filter(process => process.constraints.some(constraint => !constraint.reference.settled));
    const reviewed = data.processes.filter(process => !synthetic.includes(process));
    const groups = [...synthetic.map(process => [process.name, [process]]), ["Synthetic collection", synthetic], ...reviewed.map(process => [process.name, [process]])];
    const isTotal = values => values[0] === "Synthetic collection" ? "total" : undefined;
    renderRows(element("agreement-results"), groups.map(([name, processes]) => {
      const totals = processTotals(processes);
      return [name, share(totals.keepAll, totals.settled), share(totals.agent, totals.settled)];
    }), isTotal);
    renderRows(element("flag-results"), [...synthetic.map(process => [process.name, [process]]), ["Synthetic collection", synthetic]].map(([name, processes]) => {
      const totals = processTotals(processes);
      return [name, `${totals.settledFlagged}/${totals.settled}`, `${totals.unresolvedFlagged}/${totals.unresolved}`, String(totals.unflaggedRemovals)];
    }), isTotal);
  }

  processSelect.replaceChildren(...data.processes.map((process, index) => option(index, process.name)));
  filterSelect.replaceChildren(...Object.entries(FILTERS).map(([key, [label]]) => option(key, label)));
  readHash();
  fillConstraintSelect();
  processSelect.addEventListener("change", () => {
    state.process = Number(processSelect.value);
    state.constraint = 0;
    state.run = 0;
    fillConstraintSelect();
    render();
  });
  filterSelect.addEventListener("change", () => { fillConstraintSelect(); state.run = 0; render(); });
  constraintSelect.addEventListener("change", () => { state.constraint = Number(constraintSelect.value); state.run = 0; render(); });

  const tabs = Array.from(document.querySelectorAll('[role="tab"]'));
  function selectTab(active) {
    for (const tab of tabs) {
      const selected = tab === active;
      tab.setAttribute("aria-selected", String(selected));
      tab.tabIndex = selected ? 0 : -1;
      element(tab.getAttribute("aria-controls")).hidden = !selected;
    }
  }
  tabs.forEach((tab, index) => {
    tab.addEventListener("click", () => selectTab(tab));
    tab.addEventListener("keydown", event => {
      if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
      event.preventDefault();
      const next = tabs[(index + (event.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length];
      selectTab(next);
      next.focus();
    });
  });

  render();
  renderResults();
  element("load-error").hidden = true;
  element("viewer").hidden = false;
})();
