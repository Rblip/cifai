/* Run the FiLaby workbook reader, report writers and checks on this device.
   The worker loads only the static program files relative to the Pages site.
   Each selection gets a fresh in-memory directory. */
"use strict";

const runtimeURL = new URL("./runtime/", self.location.href).href;
let boot = null;
let running = false;

async function startRuntime() {
  importScripts(new URL("pyodide.js", runtimeURL).href);
  const python = await loadPyodide({indexURL:runtimeURL});
  await python.loadPackage(["openpyxl", "reportlab"]);
  const engine = await fetch(new URL("./engine.zip", self.location.href));
  if (!engine.ok) throw new Error("The calculator files could not be loaded. Reload the page and try again.");
  python.unpackArchive(await engine.arrayBuffer(), "zip", {extractDir:"/home/pyodide/filaby"});
  python.runPython([
    "import sys, shutil",
    "sys.path.insert(0, '/home/pyodide/filaby')",
    "from pages_engine import run as generate_reports"
  ].join("\n"));
  return python;
}

function copyInputs(fs, companies, committees, folder) {
  if (!Array.isArray(companies) || companies.length < 1 || companies.length > 32 ||
      !Array.isArray(committees) || committees.length > 3) {
    throw new Error("Select 1–32 company workbooks and up to three committee workbooks.");
  }
  const names = new Set();
  let total = 0;
  return [companies, committees].map(files => files.map(file => {
    const name = file.name;
    if (typeof name !== "string" || name.length > 180 || !/\.xlsx$/i.test(name) ||
        name !== name.trim() || /^(~\$|\.)/.test(name) || /[<>:"/\\|?*\x00-\x1f]/.test(name)) {
      throw new Error("Select an .xlsx workbook with a plain filename.");
    }
    const key = name.toLowerCase();
    if (names.has(key)) throw new Error("Each selected workbook needs a distinct filename.");
    names.add(key);
    const size = file.bytes?.byteLength;
    if (!Number.isInteger(size) || size < 1 || size > 8 * 1024 ** 2) {
      throw new Error(name + ": select a nonempty workbook of at most 8 MiB.");
    }
    total += size;
    if (total > 32 * 1024 ** 2) throw new Error("The selected workbooks must total at most 32 MiB.");
    const path = folder + "/" + name;
    fs.writeFile(path, new Uint8Array(file.bytes));
    return path;
  }));
}

self.onmessage = async ({data}) => {
  const {id, companies, committees} = data;
  if (running) { self.postMessage({id, error:"A calculation is already running."}); return; }
  running = true;
  let python;
  const inputs = [];
  let generate;
  try {
    if (!boot) {
      self.postMessage({id,progress:"Loading the calculator on this device…"});
      boot = startRuntime().catch(error => { boot = null; throw error; });
    }
    python = await boot;
    self.postMessage({id,progress:"Reading workbooks and generating reports and checks…"});
    const folder = "/tmp/filaby-selection";
    python.FS.mkdir(folder);
    const selections = copyInputs(python.FS, companies, committees, folder);
    for (const list of selections) inputs.push(python.toPy(list));
    generate = python.globals.get("generate_reports");
    const out = folder + "/reports";
    generate(inputs[0], inputs[1], out);
    const readJSON = name => JSON.parse(python.FS.readFile(out + "/" + name, {encoding:"utf8"}));
    const report = readJSON("report.json");
    const checker = readJSON("checker.json");
    const pdfs = Object.create(null);
    const transfers = [];
    for (const doc of report.documents) {
      if (!/^(overview|(?:company|country)-[a-z0-9-]+)$/.test(doc.id)) throw new Error("Invalid report identifier.");
      const bytes = python.FS.readFile(out + "/pdf/" + doc.id + ".pdf");
      pdfs[doc.id] = bytes;
      transfers.push(bytes.buffer);
      if (doc.pdf_publication) {
        const published = python.FS.readFile(out + "/pdf/" + doc.id + "-publication.pdf");
        pdfs[doc.id + "-publication"] = published;
        transfers.push(published.buffer);
      }
    }
    self.postMessage({id, report, checker, pdfs}, transfers);
  } catch (error) {
    // A batch can have one validation message per workbook. Keep all of
    // those messages together and omit Python's traceback.
    const text = String(error.message || error).trim();
    const validation = text.match(/^ValueError:\s*([\s\S]*)/m);
    const message = validation ? validation[1] : text.split("\n").pop();
    self.postMessage({id, error:message.replace(/^(?:ValueError|TypeError|OSError):\s*/, "")});
  } finally {
    for (const input of inputs) input.destroy();
    if (generate) generate.destroy();
    if (python) python.runPython("shutil.rmtree('/tmp/filaby-selection', ignore_errors=True)");
    running = false;
  }
};
