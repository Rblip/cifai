"use strict";

// Inputs are the local calculator result and citation-format findings. Render all
// submitted text as text nodes so workbook quotations remain literal text.
const pages = window.FILABY_PAGES ? window.createFiLabyPagesClient(window.FILABY_PAGES) : null;
const offline = !pages && location.protocol === "file:";
const main = document.querySelector("#content");
const statusArea = document.querySelector("#status");
const picker = document.querySelector("#dataset");
const datasets = Object.fromEntries([...picker.options].map(option => [option.value,option.textContent]));
const requestedDataset = new URLSearchParams(location.search).get("dataset");
let selected = Object.hasOwn(datasets,requestedDataset) ? requestedDataset : "example";
let draftWorkbooks = {companies:[],committees:[]};
let awaitingUpload = false;
let state = {};
let loadNumber = 0;
let jobTimer;
let jobSending = false;
let explanationNumber = 0;
// D-186: the published version hides the markers and the explanations that cite workbook cells.
let publicationChoice = null;
const isPublication = () => publicationChoice ?? (selected === "example");
const MARK = "\u25CF";
function flagMark() {
  const m = element("span","flag",MARK + " ");
  m.title = "Information that must exist is missing: correct the workbook.";
  return m;
}
let message = "";
let messageIsError = false;

function element(tag, className, ...children) {
  const part = document.createElement(tag);
  if (className) part.className = className;
  part.append(...children.filter(item => item !== undefined && item !== null));
  return part;
}
function link(text, href, className = "") {
  const a = element("a", className, text);
  a.href = href;
  return a;
}
function button(text, fn, className = "button") {
  const b = element("button", className, text);
  b.type = "button";
  b.addEventListener("click", fn);
  return b;
}
function marker() {
  const span = element("span", "arrow", "↗");
  span.setAttribute("aria-hidden", "true");
  return span;
}
function icon(kind) {
  const shapes = {
    company: ["M3 21h18", "M5 21V7l9-4v18", "M14 11h5v10", "M8 9v1m3-2v1m-3 4v1m3-2v1m-3 4v1"],
    country: ["M12 22S4.5 15.7 4.5 9.5a7.5 7.5 0 0 1 15 0C19.5 15.7 12 22 12 22Z", "M15 9.5a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z"],
    overview: ["M3 4h7v7H3z", "M14 4h7v7h-7z", "M3 15h7v6H3z", "M14 15h7v6h-7z"]
  };
  const box = element("span", "list-icon");
  box.setAttribute("aria-hidden", "true");
  const ns = "http://www.w3.org/2000/svg";
  const graphic = document.createElementNS(ns, "svg");
  graphic.setAttribute("viewBox", "0 0 24 24");
  for (const shape of shapes[kind] || shapes.overview) {
    const path = document.createElementNS(ns, "path");
    path.setAttribute("d", shape);
    graphic.append(path);
  }
  box.append(graphic);
  return box;
}
function collection(value) { return Array.isArray(value) ? value : value ? [value] : []; }
function present(value) { return value !== undefined && value !== null && value !== ""; }
function readable(value) {
  if (!present(value)) return "—";
  if (Array.isArray(value)) return value.map(readable).join(" · ");
  if (typeof value === "object") return Object.entries(value).map(([k,v]) => fieldLabel(k) + " " + readable(v)).join(", ");
  return String(value);
}
function fieldLabel(key) {
  const labels = {
    doc_id:"Document ID", document:"Document", pdf_file:"PDF file", source_register:"Source register",
    excel_row:"Workbook row", entered_value:"Entered value", currency:"Currency",
    company_value:"Company workbook", committee_value:"Committee workbook", in_use:"In use",
    quote:"Quoted text", team_folder:"Team folder"
  };
  const words = String(key).replaceAll("_", " ");
  return labels[key] || words.charAt(0).toUpperCase() + words.slice(1);
}
function hrefFor(doc) {
  return doc.kind === "overview" ? "#/overview" : "#/" + doc.kind + "/" + encodeURIComponent(doc.id);
}
function allDocuments() { return collection(state.report?.documents); }
function activeJob() { return state.job?.status === "running" || jobSending; }
function updateStatus() {
  const job = state.job;
  statusArea.textContent = message || (job ? job.message || (job.status === "running" ? "Working…" : "") : "");
  statusArea.classList.toggle("error", Boolean(message ? messageIsError : job?.status === "error"));
}
function announce(text, error = false) {
  message = text;
  messageIsError = error;
  updateStatus();
}
function crumbs(current, parent = "Reports", destination = "#/") {
  const nav = element("nav", "breadcrumb", link(parent, destination), element("span", "", "/"), element("span", "", current));
  nav.setAttribute("aria-label", "Breadcrumb");
  return nav;
}
function heading(name, kicker, description) {
  const block = element("header", "page-head");
  if (kicker) block.append(element("p", "eyebrow", kicker));
  block.append(element("h1", "", name));
  if (description) block.append(element("p", "", description));
  return block;
}
function disclosure(title, content) {
  const d = element("details", "disclosure");
  d.append(element("summary", "", title), element("div", "detail-content", content));
  return d;
}
function metrics(items) {
  const grid = element("div", "kpis");
  for (const m of collection(items)) {
    const submitted = typeof m.value === "object" ? m.value?.text : m.value;
    const text = present(submitted) ? submitted : m.trace?.text;
    const missing = !present(text) || /^[\s—–-]*$/.test(String(text));
    const amount = missing ? "not known" : richText(present(submitted) ? m.value : text);
    const strong = element("strong","value",amount);
    if (!isPublication() && [m.trace,m.value].some(v => v?.flag)) strong.prepend(flagMark());
    const amountLine = element("div","kpi-amount",strong);
    if (m.qualifier) amountLine.append(element("span","kpi-qualifier",richText(m.qualifier)));
    const cell = element("div","kpi",amountLine,element("span","label",m.label));
    const detail = m.detail || m.note;
    const trace = [m.trace,m,m.value,detail].find(item => item?.reason || item?.causes?.length);
    if (detail || trace) {
      const line = element("small","",richText(detail || ""));
      if (trace && !isPublication()) {
        const scope = m.qualifier?.text || m.qualifier;
        const context = scope ? m.label + ". " + scope : m.label;
        line.append(detail ? " " : "",explanation(trace,context));
      }
      cell.append(line);
    }
    grid.append(cell);
  }
  return grid;
}
function reportRow(doc, detail) {
  const a = link("", hrefFor(doc), "report-link");
  const identity = element("div", "", element("strong", "", doc.name || doc.title));
  if (detail) identity.append(element("div", "row-note", detail));
  a.append(icon(doc.kind), identity, marker());
  return a;
}
function catalogList(title, docs) {
  const list = element("div", "catalog-list");
  for (const doc of docs) {
    if (doc.kind === "overview") {
      const area = allDocuments().filter(d => d.kind === "country").map(d => d.name).join(" · ");
      const name = state.report?.year ? state.report.year + " overview" : "Read overview";
      list.append(reportRow({...doc,name},area));
    } else list.append(reportRow(doc,doc.kind === "company" ? doc.country : ""));
  }
  if (!docs.length) list.append(element("p", "helper", "No reports available."));
  return element("section", "", element("h2", "", title, element("span", "count", String(docs.length))), list);
}
function coverage(report) {
  const info = report?.coverage;
  if (!info) return null;
  const content = element("div");
  if (info.included?.length) content.append(element("p", "prose", "Included companies: " + info.included.join(", ")));
  for (const o of collection(info.omitted)) content.append(element("p", "prose", o.name + " — " + (o.reason || "Workbook unavailable.")));
  for (const n of collection(info.notes)) content.append(element("p", "prose", n));
  return content.childElementCount ? disclosure("Workbook coverage", content) : null;
}
function exampleWorkbookDownload() {
  const src = offline ? "./FiLaby_fixture_ExampleSA_corrected.xlsx" : "/api/workbook";
  const a = link("Download corrected Example S.A. workbook", src, "text-link");
  a.download = "FiLaby_fixture_ExampleSA_corrected.xlsx";
  return a;
}
function sampleWorkbookDownloads() {
  const list = element("ul");
  for (const sample of pages.workbooks) {
    const a = link(sample.label || sample.name,pages.assetURL(sample.url),"text-link");
    a.download = sample.name;
    list.append(element("li","",a));
  }
  return disclosure("Download the Spain example workbooks",element("div","sample-workbooks",list));
}
function generateButton(label = "Generate reports", className = "button primary") {
  const b = button(label, () => run("generate"), className);
  b.disabled = activeJob();
  return b;
}
function myWorkbookURL() {
  const url = new URL(location.href);
  url.searchParams.set("dataset","custom");
  url.hash = "#/";
  return url.href;
}
function uploadForm(hasReport) {
  if (offline) {
    const panel = element("section","panel",element("h2","","Use your own workbooks"),
      element("p","prose","Start FiLaby.cmd on this computer, then open the local app to choose your Excel files."));
    panel.append(element("div","controls",link("Open local app","http://127.0.0.1:8765/?dataset=custom#/","button primary")));
    return panel;
  }
  const form = element("form","upload-form");
  const fields = element("div","upload-fields");
  for (const [key,label] of [["companies","Company workbooks"],["committees","Committee workbooks (required if committee input missing from company workbook)"]]) {
    const input = element("input");
    input.type = "file";
    input.accept = ".xlsx";
    input.multiple = true;
    input.required = key === "companies";
    input.disabled = activeJob();
    input.name = key;
    // Team files can live in separate folders. Each choice adds to this
    // assessment. Selecting the same filename again uses the latest copy.
    const names = element("ul","selected-files");
    function showSelection() {
      const entries = new DataTransfer();
      names.replaceChildren();
      for (const file of draftWorkbooks[key]) {
        entries.items.add(file);
        const remove = button("Remove",() => {
          draftWorkbooks[key] = draftWorkbooks[key].filter(f => f !== file);
          showSelection();
          input.focus();
        },"text-link");
        remove.setAttribute("aria-label","Remove " + file.name);
        remove.disabled = activeJob();
        names.append(element("li","",element("span","",file.name),remove));
      }
      input.files = entries.files;
    }
    input.addEventListener("change",() => {
      const chosen = new Map(draftWorkbooks[key].map(f => [f.name.toLowerCase(),f]));
      for (const file of input.files) chosen.set(file.name.toLowerCase(),file);
      draftWorkbooks[key] = [...chosen.values()];
      showSelection();
    });
    showSelection();
    fields.append(element("div","upload-group",inputField(label,input),names));
  }
  const submit = element("button","button primary","Generate reports");
  submit.type = "submit";
  submit.disabled = activeJob();
  const description = "Choose one .xlsx workbook per company. You can add files from different folders. Company workbooks can be used on their own when Shared inputs are complete. " +
    "Add Growth, Lending or Ownership workbooks if your assessment uses committee submissions." +
    (hasReport ? " A successful run replaces the reports in My workbooks." : "");
  if (pages) form.append(element("p","prose","Your workbooks are processed in this browser tab. Download your reports before refreshing or closing it."));
  form.append(element("p","helper",description),fields,submit);
  form.addEventListener("submit",event => {
    event.preventDefault();
    const files = [...draftWorkbooks.companies,...draftWorkbooks.committees];
    if (!draftWorkbooks.companies.length) { form.reportValidity(); return; }
    if (files.some(f => !/\.xlsx$/i.test(f.name))) { announce("Choose Excel workbooks with the .xlsx extension.",true); return; }
    // Match the server's workbook limits before reading the files into browser memory.
    const oversized = files.find(f => f.size > 8 * 1024**2);
    if (oversized) { announce(oversized.name + " exceeds the 8 MiB limit per workbook.",true); return; }
    if (files.reduce((sum,f) => sum + f.size,0) > 32 * 1024**2) {
      announce("The selected workbooks exceed the 32 MiB limit per assessment.",true);
      return;
    }
    run("upload",draftWorkbooks);
  });
  if (hasReport) {
    const panel = disclosure("Choose a new workbook set",form);
    panel.open = Boolean(draftWorkbooks.companies.length || draftWorkbooks.committees.length);
    return panel;
  }
  return element("section","panel",element("h2","","Choose your workbooks"),form);
}
function home() {
  const report = state.report;
  const docs = allDocuments();
  const source = selected === "example" ? "Spain · three fictional company workbooks" : datasets[selected];
  const body = element("div","hero-text",element("div","eyebrow",source + (report?.year ? " / " + report.year : "")),
    element("h1","","FiLaby"),element("p","","Loans, deposits and tax across company groups."));
  if (selected !== "custom") {
    const choose = link(pages ? "Use my workbooks" : "Upload workbooks",myWorkbookURL(),"button primary");
    if (pages) choose.addEventListener("click",event => {
      if (event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
      event.preventDefault();
      switchDataset("custom");
    });
    const actions = element("div","hero-actions",choose);
    if (!offline) actions.append(generateButton("Generate reports","button secondary"));
    body.append(actions);
  }
  const sculpture = element("img","hero-art");
  sculpture.src = "assets/cifai.png";
  sculpture.alt = "";
  main.append(element("section","hero",body,sculpture));
  if (selected === "custom") {
    if (pages && report) main.append(element("div","controls",generateButton("Rerun reports and checks","button")));
    main.append(uploadForm(Boolean(report)));
  }
  if (report) {
    main.append(element("div","catalog",
      catalogList("Company documents",docs.filter(d => d.kind === "company")),
      catalogList("Country pages",docs.filter(d => d.kind === "country")),
      catalogList("Overview",docs.filter(d => d.kind === "overview"))));
  } else if (selected !== "custom") {
    main.append(element("section","panel",element("h2","","Reports are not available yet"),
      element("p","helper","Generate reports from the selected workbooks.")));
  }
  if (selected === "example") main.append(element("div","workspace-tools",pages ? sampleWorkbookDownloads() : exampleWorkbookDownload()));
}
// Financial reports use the same ordered paragraphs, notes and tables in both
// workbook sets. Rich text is limited to the font styles supplied by the report.
function richText(value) {
  const part = document.createDocumentFragment();
  if (value?.runs?.length) {
    for (const run of value.runs) {
      const tag = run.style === "bold" ? "strong" : run.style === "italic" ? "em" : "span";
      part.append(element(tag,"",run.text ?? ""));
    }
  } else part.append(String(value?.text ?? value ?? ""));
  return part;
}
function causeText(cause) {
  if (typeof cause === "string") return cause;
  const sourceNames = collection(cause.workbooks || cause.workbook || cause.source_workbooks || cause.source_workbook)
    .flatMap(name => String(name).split(/\s+\/\s+/))
    .map(name => String(name).split(/[\\/]/).pop());
  const located = (sheet,cell) => cell && !String(cell).includes("!") && sheet ? sheet + "!" + cell : cell;
  const input = [cause.field,cause.position,cause.year].filter(present).join(" · ");
  const sourceSheet = cause.source_sheet || cause.sheet;
  const submitted = located(sourceSheet,cause.source_cell || cause.cell);
  const target = located(cause.target_sheet || cause.sheet,cause.target_cell || cause.current_cell);
  const address = submitted ? "Submitted: " + submitted :
    (sourceNames.length && sourceSheet && cause.category !== "old_template" ? "Sheet: " + sourceSheet : "");
  const targetVersion = "v" + String(cause.target_version || "0.62").replace(/^v/,"");
  const template = target && (!submitted || target !== submitted) ? targetVersion + ": " + target : "";
  const edition = cause.version ? " (v" + String(cause.version).replace(/^v/,"") + ")" : "";
  const file = sourceNames.length ? sourceNames.join(", ") + edition : "";
  return [cause.company,input,cause.label || cause.category,file,address,template,cause.detail && displayNote(cause.detail)]
    .filter(Boolean).join(" — ");
}
function explanation(value, context = "") {
  const box = element("span","why");
  const label = button("Why?",() => {
    details.hidden = !details.hidden;
    label.setAttribute("aria-expanded",String(!details.hidden));
  },"why-toggle");
  label.setAttribute("aria-expanded","false");
  if (present(value.trace_id)) label.dataset.traceId = String(value.trace_id);
  const details = element("span","why-body", String(value.reason || ""));
  details.id = "why-" + (++explanationNumber);
  label.setAttribute("aria-controls",details.id);
  if (context) label.setAttribute("aria-label","Why? " + context);
  details.hidden = true;
  if (value.causes?.length) {
    const causeList = element("span","why-causes");
    for (const cause of value.causes) causeList.append(element("span","why-cause",causeText(cause)));
    details.append(causeList);
  }
  box.append(label,details);
  return box;
}
function reportValue(value) {
  const part = richText(value);
  if (isPublication()) return part;
  if (value && typeof value === "object" && value.flag) part.prepend(flagMark());
  if (value && typeof value === "object" && (value.reason || value.causes?.length)) part.append(" ",explanation(value,value.context));
  return part;
}
function wrapTable(table, name, publication = false) {
  const block = element("div", "table-scroll");
  block.tabIndex = 0;
  block.setAttribute("role", "region");
  block.setAttribute("aria-label", table.caption || name || "Data table");
  const data = element("table", table.headers?.length > 4 ? "wide" : "");
  if (table.caption) data.append(element("caption", "", table.caption));
  if (publication && table.widths?.length && table.widths.every(w => Number(w) > 0)) {
    const cols = element("colgroup");
    const width = table.widths.reduce((sum,w) => sum + Number(w),0);
    for (const w of table.widths) {
      const col = element("col");
      col.style.width = (100 * Number(w) / width) + "%";
      cols.append(col);
    }
    data.append(cols);
  }
  const headerRows = table.header_rows?.length ? table.header_rows : table.headers?.length ? [table.headers] : [];
  if (headerRows.length) {
    const heads = element("thead");
    for (const headers of headerRows) {
      const line = element("tr");
      for (const header of headers) {
        const col = element("th","",publication ? reportValue(header) : readable(header));
        const count = Number(header?.colspan || 1);
        col.colSpan = count;
        col.scope = count > 1 ? "colgroup" : "col";
        line.append(col);
      }
      heads.append(line);
    }
    data.append(heads);
  }
  const rows = element("tbody");
  for (const [index,row] of (table.rows || []).entries()) {
    const line = element("tr");
    const group = publication && table.row_kinds?.[index] === "group";
    if (group) {
      const heading = element("th","group-cell",reportValue(row[0]));
      heading.scope = "row";
      heading.colSpan = table.headers?.length || row.length;
      line.append(heading);
    } else {
      for (let column = 0; column < row.length; column++) {
        const value = row[column];
        const cell = element("td","",publication ? reportValue(value) : readable(value));
        const count = Number(table.spans?.[index + "," + column] || value?.colspan || 1);
        if (count > 1) cell.colSpan = count;
        line.append(cell);
        // rows retain the blank continuation cells of each multicolumn span.
        if (table.spans?.[index + "," + column]) column += count - 1;
      }
    }
    rows.append(line);
  }
  data.append(rows);
  block.append(data);
  const title = table.caption || [name,csvText(table.headers?.find(h => csvText(h)))].filter(Boolean).join(" – ") || "Data table";
  const download = button("Download table (CSV)",() => {
    // The report stores a flat header for each data column and preserves empty
    // cells under spanned headings, so the CSV has a consistent row width.
    downloadCsv(csvFilename(title),table.csvRows || [table.headers || [],...collection(table.rows)]);
  });
  download.setAttribute("aria-label","Download " + title + " (CSV)");
  const result = document.createDocumentFragment();
  result.append(block,element("div","controls",download));
  return result;
}
function jumpTo(number) {
  const target = document.getElementById("part-" + number);
  if (!target) return;
  target.scrollIntoView({block:"start"});
  target.focus({preventScroll:true});
}
function paragraph(value,note = false) {
  const part = element("p",note ? "prose note" : "prose",reportValue(value));
  if (value?.runs?.length) part.classList.add("has-runs");
  if (value?.role === "glossary") part.classList.add("glossary");
  return part;
}
// Keep the workbook order and the engine's units. These labels shorten the
// worksheet questions so the answer and its comparison fit on the same line.
const assessmentLabels = {
  A1:"Value of expected growth per share", A2:"Payout year",
  A3:"Net flow from the group in the payout year", A4:"Group loans owed in years of EBITDA",
  A5:"Interest rate on the loan or deposit used for the payout",
  A6:"Shareholders’ gain per unit paid out when cash is available",
  A7:"Shareholders’ gain per unit paid out when financing is constrained",
  B1:"Break-even group stake", B2:"Group’s actual stake in the company",
  B3:"Does the loan lower the group’s tax?",
  B4:"Tax collected abroad on interest on the largest group loan",
  B5:"Company net debt in years of EBITDA", B6:"Group net debt in years of EBITDA",
  B7:"Break-even stake when financing is constrained",
  B8:"Parent’s gain per unit received when financing is constrained",
  B9:"Loan rate minus the lender’s borrowing rate",
  C1:"Investment year", C2:"Required after-tax return if outside financing is free",
  C3:"Required after-tax return when financing is constrained",
  D1:"Home tax saving on interest paid to the group", D2:"Tax saving as a share of tax paid",
  D3:"Amount the group owes the company in years of EBITDA",
  D4:"Annual after-tax effect of a one percentage point rate change on average balances",
  D5:"That effect as a share of net income"
};

// Explain what the method needs without inferring an error from a blank answer.
// Where the report identifies a specific missing input, show that evidence too.
function assessmentReason(doc, code, rows) {
  const hints = {
    A1:"Check earnings per share, the share price, the cost of equity and the growth warnings on Parameters.",
    A2:"A payout year must be marked P or M in the label row on Parameters.",
    A3:"The net flow needs the group balances at both the start and end of the payout year.",
    A4:"Check the closing group loan balances and EBITDA on Parameters.",
    A5:"Check the interest and average balance on the loan or deposit used for the payout.",
    A6:"Check the payout year and the tax rate on deductible interest on Parameters.",
    A7:"This needs the payout year, the financing rate, the tax rate and a valid growth estimate.",
    B1:"The break-even stake needs the borrower’s tax saving and the lender’s tax on the same interest.",
    B2:"Check the stake row on Values. Enter the parent’s ownership share as a percentage from 0 to 100.",
    B3:"Compare B2 with B1. The test needs both stakes and a clear outcome across the possible values.",
    B4:"The tested loan must have a foreign lender. Check the lender’s country, interest and tax rate.",
    B5:"Check the closing loan and deposit balances, outside borrowings, cash and EBITDA.",
    B6:"Check the group’s own net debt to EBITDA ratio in the grp_nd_ebitda row on Values.",
    B7:"The test needs the loan rate, lender tax and a valid growth estimate. There is no finite threshold if the gain per unit is zero or negative.",
    B8:"This needs a payout year, the parent’s stake, the lender’s tax and a valid growth estimate.",
    B9:"Check the rate on the tested loan and the lender’s or group’s borrowing rate (rB) on Parameters.",
    C1:"An investment year must be marked I or M in the label row on Parameters.",
    C2:"Check the investment year, the tax rate and the unlevered cost of capital (rU) on Parameters.",
    C3:"Check the inputs to C2, the loan rate and the growth estimate on Parameters.",
    D1:"Check the interest paid on all group loans and the tax rate on deductible interest.",
    D2:"Divide D1 by the amount on Tax paid. Both amounts are needed and tax paid must be nonzero.",
    D3:"Check every closing deposit balance and EBITDA on Parameters.",
    D4:"The average needs year-end balances for both 2024 and 2025. Check every loan and deposit and the tax rate.",
    D5:"This needs D4 and nonzero net income for 2025."
  };
  if (code === "A1") {
    const warnings = collection(state.report.checks.review)
      .filter(r => r.company === doc.name && /^validity:/i.test(r.finding))
      .map(r => r.finding.replace(/^validity:\s*/i,"").replace(/^./,c => c.toUpperCase()));
    if (warnings.length) return "The method withholds the growth estimate. " + warnings.join(" ");
  }
  if (code === "B3" && Array.isArray(rows.find(r => r.code === "B1")?.calculator) &&
      present(rows.find(r => r.code === "B2")?.calculator)) {
    return "B1 is a range. The calculator cannot give the same yes or no answer for every possible break-even stake.";
  }
  if (["B5","D3","D4","D5"].includes(code)) {
    const years = ["D4","D5"].includes(code) ? [2024,2025] : [2025];
    const missing = collection(doc.evidence).filter(r => r.sheet === "Values" && years.includes(r.year) &&
      /amount owed at year-end/i.test(r.field) && r.value === "NOT_FOUND" && !/^amount 0:/i.test(r.note || ""));
    if (missing.length) return hints[code] + " Balances marked NOT_FOUND include " +
      missing.map(r => r.item + " in " + r.year + " (Values!L" + r.row + ")").join(", ") + ".";
  }
  const input = {B1:/^L1 · Break-even group stake$/, D1:/^Corporate income tax saved by deducting that interest · Per share$/}[code];
  const trace = input && collection(state.report.missing?.rows).find(r => r.document_id === doc.id && input.test(r.output));
  return trace?.reason || hints[code] || "Check the inputs for this row on Our results.";
}

function assessmentValue(value, row, gap = false) {
  if (!present(value)) return gap ? "—" : "Not entered";
  if (Array.isArray(value)) return value.map(v => assessmentValue(v,row)).join(" to ");
  if (typeof value !== "number") return String(value);
  if (!gap && row.unit === "year") return String(value);
  if (!gap && row.code === "B3" && (value === 1 || value === 0)) return value ? "Yes (1)" : "No (0)";
  const rate = row.unit === "fraction" || row.unit === "share";
  const amount = rate ? 100 * value : value;
  const unit = rate ? (gap || row.code === "B9" ? " pp" : "%") : "";
  const number = amount !== 0 && Math.abs(amount) < 0.0001
    ? amount.toExponential(2) : amount.toLocaleString("en-GB",{maximumFractionDigits:4});
  return number + unit;
}

function appendAssessmentResults(block, doc) {
  const rows = collection(state.report?.checks?.team).filter(r => r.company === doc.name);
  if (!rows.length) return;
  const data = [];
  const csv = [["Code","Result","Unit","Your value","Calculator","Calculator low","Calculator high","Difference","Status"]];
  for (const r of rows) {
    const applicable = r.status !== "not applicable";
    const value = applicable ? r.calculator : null;
    const range = Array.isArray(value);
    // The engine compares unrounded entries and treats floating-point noise as a match.
    const gap = !applicable || range ? null : r.status === "matches" ? 0 : r.difference;
    const label = assessmentLabels[r.code] || r.label;
    const money = r.unit === "thousands" ? doc.currency + " thousands" :
      r.unit === "currency per share" ? doc.currency : "";
    const calculator = !applicable ? "Not applicable" : present(value) ? assessmentValue(value,r) :
      {text:"Not known",reason:assessmentReason(doc,r.code,rows),context:r.code};
    const team = r.status === "team entry is text; review" ? String(r.team) + " (text)" : assessmentValue(r.team,r);
    data.push([r.code, money ? label + " (" + money + ")" : label, team, calculator, assessmentValue(gap,r,true)]);
    csv.push([r.code,label,money || r.unit,r.team,range ? null : value,
      range ? value[0] : null,range ? value[1] : null,gap,r.status]);
  }
  const comparison = element("div","assessment-comparison",
    element("h3","","Our results (A1–D5)"),
    element("p","note","Your value comes from column F. Difference is your value minus the calculator’s result. Rates are compared in percentage points (pp)."),
    wrapTable({headers:["Code","Result","Your value","Calculator","Difference"],rows:data,csvRows:csv},"Our results",true));
  block.append(comparison);
}

function sectionBody(s) {
  const block = element("section", s.new_page ? "results-section page-start" : "results-section",element("h2","",s.heading || "Results"));
  if (Array.isArray(s.blocks)) {
    const findings = s.blocks.filter(b => b.type === "finding");
    if (findings.length) block.append(metrics(findings.map(b => ({label: b.text, value: b.figure}))));
    for (const b of s.blocks) {
      if (b.type === "finding") continue;
      if (b.type === "chart" && present(b.html)) {
        // D-178: the engine's chart html; its look comes from assets/filaby-charts.css.
        const holder = element("div","chart");
        holder.innerHTML = b.html;
        block.append(holder);
      }
      else if (b.type === "table" && b.table) block.append(wrapTable(b.table,s.heading,true));
      else if (present(b.text) || b.runs?.length) block.append(paragraph(b,b.type === "note"));
    }
  } else {
    const paragraphs = collection(s.paragraphs).map(p => paragraph(p));
    const tables = collection(s.tables).map(t => wrapTable(t,s.heading,true));
    block.append(...(s.tables_first ? [...tables,...paragraphs] : [...paragraphs,...tables]));
    for (const note of collection(s.notes)) block.append(paragraph(note,true));
  }
  return block;
}
function displayNote(value) {
  // Keep the citation and filename while omitting the local folder named in a note.
  return String(value).replace(/(?:[A-Z]:[\\/]|\\\\)[^\n;"]*?[\\/]([^\\/\n;"]+\.(?:pdf|xlsx?|csv|docx?|txt))\b/gi,"$1")
    .replace(/(?:[A-Z]:[\\/]|\\\\)[^\n;"]*/gi,"[local folder]");
}
function displayFields(row) {
  const dl = element("dl");
  for (const [k,v] of Object.entries(row)) {
    if (!["claim_fingerprint","source_url"].includes(k) && present(v)) dl.append(element("dt", "", fieldLabel(k)), element("dd", "", /note$/i.test(k) ? displayNote(v) : readable(v)));
  }
  return dl;
}
function inputField(label, control, className = "field") {
  control.setAttribute("aria-label",label);
  return element("label", className, label, control);
}
function normalized(text) {
  return String(text).toLocaleLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g,"");
}
function pickerOf(values, all) {
  const s = element("select");
  if (all) s.add(new Option(all,""));
  for (const value of values) s.add(new Option(String(value),String(value)));
  return s;
}
function searchableRows(rows, mode) {
  const isIssue = mode === "inputs" || mode === "checker";
  const label = {inputs:"input issue",checker:"format issue",evidence:"source row"}[mode];
  const box = element("div","search-results");
  const search = element("input");
  search.type = "search";
  search.placeholder = isIssue ? "Find a workbook, cell or issue" : "Find a field, document or quote";
  const sheets = pickerOf([...new Set(rows.map(r => r.sheet).filter(present))].sort(),"All sheets");
  const files = [...new Set(rows.map(r => r.workbook).filter(present))].sort();
  const workbooks = isIssue && files.length > 1 ? pickerOf(files,"All workbooks") : null;
  const filters = element("div","controls",inputField("Search",search,"field search"),
    workbooks ? inputField("Workbook",workbooks) : null,inputField("Workbook sheet",sheets));
  const count = element("p","helper");
  count.setAttribute("aria-live","polite");
  const list = element("div");
  let matches = rows;
  const downloads = csvRecordControls(rows,mode,() => matches);
  const pageSize = isIssue ? 6 : 30;
  let limit = pageSize;
  const more = button("Show more",() => { limit += pageSize; refresh(); });
  const address = r => r.cell && (String(r.cell).includes("!") || !r.sheet) ? r.cell :
    [r.sheet,r.cell].filter(present).join("!");
  function refresh() {
    const find = normalized(search.value.trim());
    matches = rows.filter(r =>
      (!sheets.value || r.sheet === sheets.value) && (!workbooks?.value || r.workbook === workbooks.value) &&
      (!find || normalized(Object.values(r).map(readable).join(" ") + " " + address(r)).includes(find)));
    downloads.lastElementChild.hidden = !find && !sheets.value && !workbooks?.value;
    count.textContent = matches.length + " " + label + (matches.length === 1 ? "" : "s") +
      (matches.length > limit ? " · Showing " + limit : "");
    list.replaceChildren();
    for (const row of matches.slice(0,limit)) {
      const field = (isIssue ? row.issue : row.field) || row.item || row.document || row.doc_id || "Citation";
      const location = [row.sheet,row.row || row.excel_row].filter(present).join(" ");
      const doc = [row.document || row.doc_id,present(row.page) ? "p. " + row.page : ""].filter(Boolean).join(" · ");
      const summary = element("summary","",element("strong","",String(field)),element("span","",
        isIssue ? [row.company || row.workbook,address(row)].filter(Boolean).join(" · ") : doc || location));
      if (row.result || row.status) summary.append(element("span","tag",row.result || row.status));
      const d = element("details","finding",summary);
      d.addEventListener("toggle",() => {
        if (d.open && d.childElementCount === 1) d.append(displayFields(row));
      });
      list.append(d);
    }
    if (!matches.length) list.append(element("p","prose","No rows match these filters."));
    more.hidden = limit >= matches.length;
  }
  for (const control of [search,sheets,workbooks].filter(Boolean)) control.addEventListener("input",() => { limit=pageSize; refresh(); });
  box.append(filters,downloads,count,list,more);
  refresh();
  return box;
}
function reportPage(doc) {
  const kind = {company:"Company document",country:"Country page",overview:"Overview"}[doc.kind] || "Report";
  const article = element("article","article publication report-view");
  article.setAttribute("aria-label",kind);
  main.append(crumbs(kind),article);
  const title = doc.title || doc.name;
  const header = heading(title,"FiLaby, 2025 · pilot assessment · " + kind + " · " + datasets[selected]);   // D-168
  if (title.length > 65) header.classList.add("long-title");
  if (doc.specimen_warning) header.append(element("p","specimen-warning",richText(doc.specimen_warning)));
  const publication = isPublication();
  const pdfURL = pages ? pages.pdfURL(selected,doc,publication) : offline ?
    ((publication && doc.pdf_publication ? "./" + doc.pdf_publication : doc.pdf ? "./" + doc.pdf : "")) :
    "/api/pdf?" + new URLSearchParams({dataset:selected,report:doc.id});
  const controls = element("div","controls");
  if (pdfURL) {
    const pdf = link(publication ? "Download PDF" : "Download draft PDF",pdfURL,"button secondary");
    pdf.download = doc.id + (publication ? "" : "-draft") + ".pdf";
    controls.append(pdf);
  }
  // D-186: switch between the draft (markers, explanations) and the published version
  const toggle = element("input");
  toggle.type = "checkbox";
  toggle.checked = publication;
  toggle.addEventListener("change",() => { publicationChoice = toggle.checked; render(); });
  const toggleLabel = element("label","publication-switch",toggle," Published version");
  controls.append(toggleLabel);
  header.append(controls);
  if (!publication && doc.flags) header.append(element("p","flag-legend",flagMark(),
    "Information that must exist is missing in " + doc.flags + (doc.flags === 1 ? " place" : " places") +
    ": correct the workbook. Use “Why?” to find the cell."));
  article.append(header);
  if (doc.metrics?.length) article.append(metrics(doc.metrics));

  const body = element("div","report-body");
  const contents = element("details","report-contents");
  contents.open = window.matchMedia("(min-width:761px)").matches;
  const nav = element("nav","on-page",contents);
  nav.setAttribute("aria-label","Report contents");
  const list = element("div","report-contents-links");
  contents.append(element("summary","","On this page"),list);
  let count = 0;
  function add(block,label) {
    const n = ++count;
    block.id = "part-" + n;
    block.tabIndex = -1;
    list.append(button(label,() => {
      if (window.matchMedia("(max-width:760px)").matches) contents.open = false;
      jumpTo(n);
    },"jump"));
    body.append(block);
  }
  const intro = collection(doc.intro_blocks ?? doc.intro);
  const sections = collection(doc.sections);
  const leadPattern = /^(?:In short|Take[- ]aways)[:.]\s*/i;
  const isLead = p => leadPattern.test(String(p?.text ?? p ?? ""));
  // D-179: the overview has no lead; its take-aways stay in section 3 and its intro is shown as it is.
  const overview = doc.kind === "overview";
  const lead = overview ? undefined : (intro.find(isLead) || sections.flatMap(s => collection(s.blocks)).find(isLead));
  if (lead) {
    const value = typeof lead === "string" ? {text:lead} : {...lead};
    value.text = String(value.text || "").replace(leadPattern,"");
    if (value.runs?.length) {
      // The label may be bold or split between runs. Keep every following style.
      let skip = (lead.text.match(leadPattern) || [""])[0].length;
      value.runs = value.runs.map(r => {
        const length = Math.min(skip,r.text.length);
        skip -= length;
        return {...r,text:r.text.slice(length)};
      }).filter(r => r.text.length);
    }
    const finding = element("section","report-lead",element("h2","","In short"),paragraph(value));
    add(finding,"In short");
  }
  const context = intro.filter(p => p !== lead);
  if (context.length) {
    const detail = element("div");
    for (const p of context) detail.append(paragraph(p,p?.type === "note"));
    body.append(overview ? detail : disclosure("Scope and method",detail));
  }
  for (const s of sections) {
    const adjusted = lead && s.blocks?.includes(lead) ? {...s,blocks:s.blocks.filter(b => b !== lead)} : s;
    const block = sectionBody(adjusted);
    if (!publication && doc.kind === "company" && /^1\s+Assessment results$/i.test(s.heading)) {
      appendAssessmentResults(block,doc);
    }
    add(block,s.heading || "Results");
  }
  if (!isPublication()) for (const s of collection(doc.supplements)) add(sectionBody(s),s.heading || "Workbook detail");
  const related = element("nav","related");
  related.setAttribute("aria-label","Related reports");
  for (const ref of collection(doc.links)) {
    const other = allDocuments().find(d => d.id === ref.id);
    if (other) related.append(link(ref.label || other.name,hrefFor(other)));
  }
  if (related.childElementCount) article.append(related);
  article.append(element("div","reading",nav,body));
}
// Keep worksheet amounts numeric. Treat other leading spreadsheet formulas
// as literal workbook text when the CSV is opened in Excel or LibreOffice.
const csvNumber = "[+−-]?(?:(?:\\d{1,3}(?:,\\d{3})+|\\d+)(?:\\.\\d+)?|\\.\\d+)(?:[eE][+-]?\\d+)?%?";
const csvQuantity = new RegExp("^" + csvNumber + "(?:\\s+to\\s+" + csvNumber + ")?$","i");
function csvText(value) {
  if (value === undefined || value === null) return "";
  if (typeof value !== "object") return String(value);
  if (Object.hasOwn(value,"text")) return String(value.text ?? "");
  if (Array.isArray(value.runs)) return value.runs.map(run => run.text || "").join("");
  return JSON.stringify(value);
}
function downloadCsv(filename, rows) {
  const csv = rows.map(row => row.map(value => {
    let text = csvText(value);
    if (/^[\s\uFEFF]*[=+@\-＝＋＠－]/u.test(text) && !csvQuantity.test(text.trim())) text = "'" + text;
    return '"' + text.replaceAll('"','""') + '"';
  }).join(",")).join("\r\n") + "\r\n";
  const blob = new Blob(["\uFEFF",csv],{type:"text/csv;charset=utf-8"});
  const url = URL.createObjectURL(blob);
  const a = link("",url);
  a.download = filename;
  document.body.append(a);
  a.click();
  a.remove();
  // Give the browser time to consume a download started from a local file.
  window.setTimeout(() => URL.revokeObjectURL(url),1000);
}
function csvFilename(label) {
  const report = location.hash.split("?")[0].split("/").at(-1) || "reports";
  const name = [selected,report,label].join("-").normalize("NFKD").replace(/[\u0300-\u036f]/g,"")
    .replace(/[^a-zA-Z0-9]+/g,"-").replace(/-+$/,"").slice(0,125).toLowerCase();
  return "filaby-" + name + ".csv";
}
const checkCsvColumns = {
  inputs:["workbook","kind","company","sheet","row","cell","field","issue","code"],
  checker:["workbook","company","version","sheet","row","cell","field","doc_id","page","issue","code"],
  outputs:["document_name","document_id","section","output","category","label","reason","causes","trace_id","aliases"],
  evidence:["sheet","row","field","item","year","value","unit","document","page","quote","issuer"]
};
function csvRecordControls(rows, mode, visibleRows = null) {
  const names = {inputs:"workbook-inputs",checker:"citation-format-issues",outputs:"missing-outputs",evidence:"workbook-sources"};
  const labels = {inputs:"workbook inputs",checker:"citation-format issues",outputs:"missing outputs",evidence:"workbook sources"};
  const keys = [...new Set([...checkCsvColumns[mode],...rows.flatMap(Object.keys)])]
    .filter(key => key !== "source_url" && key !== "claim_fingerprint");
  function save(chosen,filtered) {
    const name = names[mode] + (filtered ? "-filtered" : "");
    const filename = mode==="outputs" && !filtered ? "missing-outputs.csv" : csvFilename(name);
    downloadCsv(filename,[keys,...chosen.map(r => keys.map(k => /note$/i.test(k) && present(r[k]) ? displayNote(r[k]) : r[k]))]);
  }
  const all = button("Download " + labels[mode] + " (CSV)",() => save(rows,false));
  const controls = element("div","controls",all);
  if (visibleRows) {
    const filtered = button("Download matching rows (CSV)",() => save(visibleRows(),true));
    filtered.setAttribute("aria-label","Download matching " + labels[mode] + " (CSV)");
    controls.append(filtered);
  }
  return controls;
}
function checkSection(id,title) {
  const head = element("h2","",title);
  head.id = "checks-" + id + "-title";
  const section = element("section","panel checks-section",head);
  section.id = "checks-" + id;
  section.tabIndex = -1;
  section.setAttribute("aria-labelledby",head.id);
  return section;
}
function missingOutputs(info) {
  const area = checkSection("outputs","Report figures");
  area.classList.add("missing-output-summary");
  if (!info) {
    area.append(element("p","helper","Generate reports to see which figures need an explanation."));
    return area;
  }
  const rows = collection(info.rows);
  const count = rows.length;
  area.append(element("p","helper",count ? count + (count === 1 ? " report location has" : " report locations have") +
    " a workbook or calculation explanation." : "No applicable report figures are flagged."));
  if (!count) {
    area.append(csvRecordControls(rows,"outputs"));
    return area;
  }
  const breakdown = element("div");
  const categories = new Map();
  let oldField = 0, blankField = 0, both = 0;
  for (const row of rows) {
    const category = row.label || row.category;
    if (category) categories.set(category,(categories.get(category) || 0) + 1);
    const causes = collection(row.causes);
    const old = causes.some(c => c.category === "old_template");
    const blank = causes.some(c => c.category === "not_entered");
    if (old) oldField++;
    if (blank) blankField++;
    if (old && blank) both++;
  }
  const detailCounts = element("div","missing-counts");
  if (categories.size) detailCounts.append(wrapTable({caption:"Flagged report locations",headers:["Reason","Locations"],
    rows:[...categories]},"Flagged report locations"));
  if (info.input_counts?.length) detailCounts.append(wrapTable({caption:"Distinct underlying inputs" +
    (present(info.unique_inputs) ? " (" + info.unique_inputs + ")" : ""),headers:["Reason","Inputs"],
    rows:info.input_counts.map(c => [c.label,c.count])},"Distinct underlying inputs"));
  const locations = n => n + (n === 1 ? " location" : " locations");
  breakdown.append(element("p","helper",locations(oldField) + (oldField === 1 ? " involves" : " involve") +
    " a field absent from the submitted version. " + locations(blankField) + (blankField === 1 ? " involves" : " involve") +
    " an existing field left blank. " + locations(both) + (both === 1 ? " has" : " have") + " both causes."),detailCounts);
  area.append(disclosure("Counts by reason",breakdown));
  const reasons = pickerOf([...categories.keys()].sort(),"All reasons");
  const documents = pickerOf([...new Set(rows.map(r => r.document_name).filter(Boolean))].sort(),"All reports");
  let matches = rows;
  const downloads = csvRecordControls(rows,"outputs",() => matches);
  const list = element("div");
  const found = element("p","helper");
  found.setAttribute("aria-live","polite");
  let limit = 6;
  const more = button("Show more",() => { limit+=6; refresh(); });
  function refresh() {
    list.replaceChildren();
    matches = rows.filter(r => (!reasons.value || (r.label || r.category) === reasons.value) &&
      (!documents.value || r.document_name === documents.value));
    downloads.lastElementChild.hidden = !reasons.value && !documents.value;
    found.textContent = matches.length + (matches.length === 1 ? " matching location" : " matching locations") +
      (matches.length > limit ? " · Showing " + limit : "");
    for (const r of matches.slice(0,limit)) {
      const entry = element("details","finding",element("summary","",element("strong","",r.output || "Output"),
        element("span","",r.document_name || ""),element("span","tag",r.label || r.category || "")));
      const details = element("div","missing-info",element("p","prose",r.reason || ""));
      if (r.section) details.append(element("p","helper",r.section));
      if (r.causes?.length) {
        const ul = element("ul");
        for (const cause of r.causes) ul.append(element("li","",causeText(cause)));
        details.append(ul);
      }
      const doc = allDocuments().find(d => d.id === r.document_id);
      if (doc) details.append(link(r.trace_id ? "Show in report" : "Open report",
        hrefFor(doc) + (r.trace_id ? "?why=" + encodeURIComponent(r.trace_id) : ""),"text-link"));
      entry.append(details);
      list.append(entry);
    }
    if (!matches.length) list.append(element("p","prose","No report figures match these filters."));
    more.hidden = limit >= matches.length;
  }
  for (const select of [reasons,documents]) select.addEventListener("change",() => { limit=6; refresh(); });
  area.append(element("div","controls",inputField("Reason",reasons),inputField("Report",documents)),downloads,found,list,more);
  refresh();
  return area;
}
function citationSection() {
  const area = checkSection("citations","Citation format");
  const data = state.checker;
  const checked = data?.summary && !Array.isArray(data.summary);
  if (!offline && (selected !== "custom" || state.report || data)) {
    const caption = pages ? "Rerun reports and checks" : checked ? "Recheck citations" : "Check citation format";
    const action = button(caption,() => run("check"),"button");
    action.disabled = activeJob();
    area.append(element("div","controls",action));
  }
  if (!checked) {
    area.append(element("p","helper","No saved citation-format check for this workbook set."));
    return area;
  }
  const stats = data.summary;
  area.append(element("p","helper",stats.checked_rows + (stats.checked_rows === 1 ? " row checked · " : " rows checked · ") +
    stats.flagged_rows + (stats.flagged_rows === 1 ? " row flagged" : " rows flagged")));
  const books = collection(data.workbooks);
  if (books.length) {
    const detail = element("div");
    if (data.scope) detail.append(element("p","helper",data.scope));
    detail.append(wrapTable({headers:["Workbook","Rows checked","Rows flagged","Issues"],
      rows:books.map(w => [w.company || w.workbook,w.checked_rows,w.flagged_rows,w.issues])},"Citation counts by workbook"));
    area.append(disclosure("Counts by workbook",detail));
  }
  const rows = collection(data.rows);
  area.append(rows.length ? searchableRows(rows,"checker") :
    element("p","prose",stats.checked_rows ? "All checked citation fields meet the format requirements." : "No applicable citation rows were checked."));
  if (!rows.length) area.append(csvRecordControls(rows,"checker"));
  return area;
}
function checksPage() {
  main.append(heading("Checks",datasets[selected]));
  const shortcuts = element("nav","checks-jumps");
  shortcuts.setAttribute("aria-label","Checks sections");
  for (const [section,label] of [["inputs","Workbook inputs"],["citations","Citation format"],["outputs","Report figures"]]) {
    const route = "#/checks/" + section;
    const jump = link(label,route);
    jump.addEventListener("click",event => {
      if (location.hash !== route || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      const target = document.getElementById("checks-" + section);
      target.scrollIntoView({block:"start"});
      target.focus({preventScroll:true});
    });
    shortcuts.append(jump);
  }
  main.append(shortcuts);
  const inputs = checkSection("inputs","Workbook inputs");
  const inputIssues = state.report?.input_issues;
  if (inputIssues) {
    const rows = collection(inputIssues.rows);
    inputs.append(rows.length ? searchableRows(rows,"inputs") : element("p","prose","No workbook input issues were found."));
    if (!rows.length) inputs.append(csvRecordControls(rows,"inputs"));
  } else {
    inputs.append(element("p","helper",state.report ? "Generate the reports again to check the workbook inputs." :
      "Generate reports to check the workbook inputs."));
    if (selected === "custom" && !state.report) inputs.append(link("Choose workbooks","#/","text-link"));
  }
  if (!offline && (!inputIssues || !state.checker?.summary) && (selected !== "custom" || state.report || state.checker)) {
    inputs.append(generateButton(state.report ? "Refresh reports and checks" : "Generate reports and checks","button"));
  }
  main.append(inputs,citationSection(),missingOutputs(state.report?.missing));
  const info = coverage(state.report);
  if (info) main.append(info);
}
function revealReportTrace(traceId) {
  if (!traceId) return false;
  const matches = [...main.querySelectorAll("article button[data-trace-id]")].filter(b => b.dataset.traceId === traceId);
  const button = matches.find(b => b.closest(".results-section")) || matches[0];
  if (!button) return false;
  for (let d=button.closest("details"); d; d=d.parentElement?.closest("details")) d.open = true;
  if (button.getAttribute("aria-expanded") !== "true") button.click();
  button.scrollIntoView({block:"center",inline:"nearest"});
  button.focus({preventScroll:true});
  return true;
}
function render(moveFocus = false) {
  // Hash links also work from exported files without a server or a router.
  const [route,query = ""] = location.hash.replace(/^#\/?/,"").split("?");
  const path = route.split("/");
  let kind = path[0] || "";
  const docs = allDocuments();
  const id = decodeURIComponent(path.slice(1).join("/"));
  const doc = docs.find(d => d.id === kind || (d.kind === kind && (d.id === id || d.id === kind + "-" + id)));
  main.replaceChildren();
  if (kind === "checker") {
    const canonical = new URL(location.href);
    canonical.hash = "#/checks/citations";
    history.replaceState(null,"",canonical.href);
    checksPage();
  } else if (kind === "checks") checksPage();
  else if (!kind || kind === "content") home();
  else if (doc) reportPage(doc);
  else {
    main.append(crumbs("Report unavailable"),heading("Report unavailable",datasets[selected]),
      link("Return to reports","#/","button"));
  }
  const activeTab = kind === "checker" || kind === "checks" ? "tab-checks" : "tab-reports";
  for (const tab of document.querySelectorAll(".tabs a")) {
    if (tab.id === activeTab) tab.setAttribute("aria-current","page");
    else tab.removeAttribute("aria-current");
  }
  document.title = (main.querySelector("h1")?.textContent || "FiLaby") + " · FiLaby";
  picker.value = selected;
  updateStatus();
  const section = kind === "checker" ? "citations" : kind === "checks" ? path[1] : "";
  const target = section && document.getElementById("checks-" + section);
  if (target) { target.scrollIntoView({block:"start"}); target.focus({preventScroll:true}); }
  else if (!revealReportTrace(doc && new URLSearchParams(query).get("why")) && moveFocus) {
    main.focus({preventScroll:true}); window.scrollTo(0,0);
  }
}
async function request(path,options = {}) {
  const response = await fetch(path,{cache:"no-store",...options});
  let data;
  try { data = await response.json(); } catch { throw new Error("The local FiLaby server returned an unreadable response."); }
  if (!response.ok) throw new Error(data.error || "The local FiLaby request failed.");
  return data;
}
async function sync(moveFocus = false) {
  const current = ++loadNumber;
  const oldJob = state.job;
  window.clearTimeout(jobTimer);
  try {
    const result = await request("/api/state?dataset=" + encodeURIComponent(selected));
    if (current !== loadNumber) return;
    state = result;
    if (awaitingUpload && result.job?.dataset === "custom" && result.job.status !== "running") {
      if (result.job.status === "done") draftWorkbooks = {companies:[],committees:[]};
      awaitingUpload = false;
    }
    const option = [...picker.options].find(item => item.value === selected);
    if (option?.dataset.availability && result[option.dataset.availability] === false && !state.report) {
      announce("The selected workbook folder is unavailable.",true);
    }
    // While a job runs, update the status line without interrupting an open
    // source row or resetting what the reader typed in a filter.
    if (!oldJob || oldJob.status !== "running" || state.job?.status !== "running" || moveFocus) render(moveFocus);
    else updateStatus();
    if (state.job?.status === "running") jobTimer = setTimeout(() => pollJob(current),1600);
  } catch (e) {
    if (current !== loadNumber) return;
    announce(e.message || "Cannot reach the local FiLaby server.",true);
    if (!main.querySelector("h1")) {
      main.replaceChildren(heading("Local workspace unavailable","FiLaby"),button("Try again",() => sync(true)));
    }
  }
}
async function pollJob(version) {
  if (version !== loadNumber) return;
  try {
    const data = await request("/api/job");
    if (version !== loadNumber) return;
    if (data.job?.status !== "running") { await sync(); return; }
    state.job = data.job;
    updateStatus();
  } catch {
    if (version !== loadNumber) return;
    statusArea.textContent = "Reconnecting to the local job…";
  }
  jobTimer = setTimeout(() => pollJob(version),1600);
}
function readUpload(file) {
  return new Promise((resolve,reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve({name:file.name,data:reader.result.slice(reader.result.indexOf(",")+1)});
    reader.onerror = () => reject(new Error("Could not read " + file.name + ". Choose the file again."));
    reader.readAsDataURL(file);
  });
}
async function runBrowser(files) {
  const dataset = selected;
  jobSending = true;
  picker.disabled = true;
  announce("Preparing workbooks…");
  render();
  try {
    await pages.calculate(dataset,files,progress => { if (selected === dataset) announce(progress); });
    if (dataset === "custom" && files) draftWorkbooks = {companies:[],committees:[]};
    state = pages.state(selected);
    announce("Reports and checks are ready.");
  } catch (error) {
    announce(error.message || "The workbooks could not be processed.",true);
  } finally {
    jobSending = false;
    picker.disabled = false;
    render();
  }
}
async function run(action, files) {
  if (offline || activeJob()) return;
  if (pages) return runBrowser(files);
  const atStart = selected;
  jobSending = true;
  announce(action === "check" ? "Starting citation checks…" : "Starting the report run…");
  render();
  try {
    let payload = {dataset:atStart};
    if (action === "upload") {
      const [companies,committees] = await Promise.all([
        Promise.all(files.companies.map(readUpload)),Promise.all(files.committees.map(readUpload))
      ]);
      payload = {companies,committees};
    }
    const data = await request("/api/" + action, {method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify(payload)});
    if (action === "upload") awaitingUpload = true;
    message = ""; messageIsError = false; jobSending = false;
    if (atStart !== selected || data.job?.status !== "running") { await sync(); return; }
    state.job = data.job;
    updateStatus();
    window.clearTimeout(jobTimer);
    const version = loadNumber;
    jobTimer = setTimeout(() => pollJob(version),1600);
  } catch (e) {
    jobSending = false;
    announce(e.message,true);
    render();
  }
}
function loadLocalScript(src,required) {
  return new Promise((resolve,reject) => {
    const script = document.createElement("script");
    script.src = src;
    script.onload = resolve;
    script.onerror = () => required ? reject(new Error("Cannot open " + src + ". Keep the export files together.")) : resolve();
    document.head.append(script);
  });
}
function switchDataset(next) {
  if (!Object.hasOwn(datasets,next) || (pages && activeJob())) return;
  picker.value = next;
  if (offline) {
    if (next === "custom") {
      location.assign(myWorkbookURL());
      return;
    }
    const folder = picker.selectedOptions[0].dataset.folder;
    const destination = new URL("../" + folder + "/index.html",location.href);
    if (/^#\/(?:checker|checks)(?:[/?]|$)/.test(location.hash)) destination.hash = location.hash;
    location.assign(destination.href);
    return;
  }
  selected = next;
  const locationWithDataset = new URL(location.href);
  locationWithDataset.searchParams.set("dataset",next);
  if (!/^#\/(?:checker|checks)(?:[/?]|$)/.test(location.hash)) locationWithDataset.hash = "#/";
  history.replaceState(null,"",locationWithDataset.href);
  state = {}; message = ""; messageIsError = false;
  if (pages) {
    state = pages.state(selected);
    render(true);
  } else {
    main.replaceChildren(element("p","loading","Opening " + datasets[selected] + "…"));
    sync(true);
  }
}
picker.addEventListener("change",() => switchDataset(picker.value));
window.addEventListener("hashchange",event => {
  // Moving between sections of Checks keeps the workbook, sheet and search filters.
  const before = new URL(event.oldURL).hash.split("/");
  const after = location.hash.split("/");
  if (before[1] === "checks" && after[1] === "checks" && main.querySelector("#checks-inputs")) {
    const target = document.getElementById("checks-" + after[2]);
    if (target) { target.scrollIntoView({block:"start"}); target.focus({preventScroll:true}); }
    else { main.focus({preventScroll:true}); window.scrollTo(0,0); }
  } else render(true);
});
document.querySelector(".skip").addEventListener("click",event => {event.preventDefault(); main.focus();});
async function start() {
  if (pages) {
    // The sample and custom file selection are independent. If the saved
    // example cannot load, users can still run their selected workbooks.
    await Promise.all([loadLocalScript("report-data.js",false),loadLocalScript("checker-data.js",false)]);
    pages.preload(window.FILABY_REPORT,window.FILABY_CHECKER);
    state = pages.state(selected);
    if (selected === "example" && !state.report) announce("The saved Spain reports could not be opened. Generate reports from the example workbooks.",true);
    render();
    return;
  }
  if (!offline) { await sync(); return; }
  try {
    await Promise.all([loadLocalScript("report-data.js",false),loadLocalScript("checker-data.js",false)]);
    const saved = window.FILABY_REPORT || null;
    const checker = window.FILABY_CHECKER || null;
    const savedDataset = saved?.dataset || checker?.dataset;
    if (!saved && !checker) throw new Error("The saved reports and checks are unavailable. Keep the export files together.");
    if (requestedDataset === "custom" && savedDataset !== "custom") {
      selected = "custom";
      state = {dataset:selected,report:null,checker:null,job:null};
    } else {
      selected = savedDataset || selected;
      state = {dataset:selected,report:saved,checker,job:null};
    }
    render();
  } catch (e) {
    main.replaceChildren(heading("Report unavailable","FiLaby"),element("p","notice",e.message));
  }
}
start();
