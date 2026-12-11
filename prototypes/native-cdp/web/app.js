const demo = {
  group: "Lab01",
  state: "behind",
  source: "4",
  replica: "3",
  replica_head: "3",
  lag: "1",
  volumes: { disk0: 4194304, disk1: 2097152 },
  source_budget: 33554432,
  source_used: 24576,
  replica_budget: 33554432,
  replica_used: 16384,
  history: [["3", "disk0", 4096, 4096], ["2", "disk1", 0, 2048], ["1", "disk0", 0, 2048]],
};
const views = {
  groups: "Gruppi di consistenza",
  topology: "Sorgente e copia",
  journal: "Journal e punti di ripristino",
};
const stateLabels = {
  aligned: "Allineata",
  behind: "In ritardo",
  mismatch: "Coerenza da verificare",
};
const numbers = new Intl.NumberFormat("it-IT");
const notice = document.querySelector("#notice");
const refreshButton = document.querySelector("#refresh");
const display = document.querySelector("#view");
const demoMode = location.protocol === "file:" || new URLSearchParams(location.search).has("demo");
let selection = "groups";
let data = demoMode ? demo : null;
let loading = false;

function el(tag, text) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  return node;
}

function table(title, headers, rows) {
  const panel = el("section");
  panel.className = "panel";
  const scroller = el("div");
  scroller.className = "table-wrap";
  const grid = el("table");
  grid.setAttribute("aria-label", title);
  const header = grid.createTHead().insertRow();
  for (const label of headers) {
    const cell = el("th", label);
    cell.scope = "col";
    header.append(cell);
  }
  const body = grid.createTBody();
  for (const row of rows) {
    const tr = body.insertRow();
    for (const value of row) {
      const cell = tr.insertCell();
      if (value instanceof Node) cell.append(value);
      else cell.textContent = value ?? "—";
    }
  }
  scroller.append(grid);
  panel.append(el("h2", title), scroller);
  return panel;
}

function journalUsage(used, budget) {
  return `${numbers.format(used)} / ${numbers.format(budget)} B`;
}

function render() {
  document.querySelector("#title").textContent = views[selection];
  display.replaceChildren();
  if (!data) return;
  if (selection === "groups") {
    const state = el("span", stateLabels[data.state]);
    state.className = `state ${data.state}`;
    display.append(table("Gruppo protetto", ["Gruppo", "Stato copia", "Modalità", "Ultimo punto verificato", "Arretrato (scritture)"], [
      [data.group, state, "Asincrona a lotti", data.replica, data.lag],
    ]));
    display.append(table("Volumi del gruppo", ["Volume", "Capacità (byte)"],
      Object.entries(data.volumes).map(([name, bytes]) => [name, numbers.format(bytes)])));
  } else if (selection === "topology") {
    display.append(table("Coppia di replica", ["Ruolo", "Ultima sequenza locale", "Journal (payload DO + UNDO)"], [
      ["Sorgente", data.source, journalUsage(data.source_used, data.source_budget)],
      ["Copia", data.replica_head, journalUsage(data.replica_used, data.replica_budget)],
    ]));
  } else if (data.state === "mismatch") {
    display.append(el("p", "Verifica la coppia di database prima di scegliere un punto di ripristino."));
  } else if (data.history.length) {
    display.append(table("Ultime scritture registrate sulla copia", ["Sequenza", "Volume", "Offset (byte)", "Lunghezza (byte)"], data.history));
  } else {
    display.append(el("p", "La copia è ferma alla sequenza 0. Il journal è vuoto."));
  }
}

async function refresh() {
  if (loading) return;
  loading = true;
  refreshButton.disabled = true;
  try {
    const reply = await fetch("/api/status", { cache: "no-store" });
    if (!reply.ok) throw new Error("Status unavailable");
    data = await reply.json();
    notice.textContent = "Stato dei database locali · sola lettura.";
  } catch {
    data = null;
    notice.textContent = "Stato indisponibile. Verifica i database e premi Aggiorna.";
  } finally {
    refreshButton.disabled = false;
    loading = false;
    render();
  }
}

for (const button of document.querySelectorAll("nav button")) {
  button.addEventListener("click", () => {
    document.querySelector("[aria-current]").removeAttribute("aria-current");
    button.setAttribute("aria-current", "page");
    selection = button.dataset.view;
    render();
  });
}

if (demoMode) {
  render();
} else {
  document.querySelector("#environment").textContent = "Laboratorio";
  notice.textContent = "Lettura del journal in corso…";
  refreshButton.hidden = false;
  refreshButton.addEventListener("click", refresh);
  refresh();
}
