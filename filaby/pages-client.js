"use strict";

// Browser-only workbooks and computed results live in this tab. The only fetches
// in this client read the public sample files bundled with this page.
window.createFiLabyPagesClient = function(config) {
  const saved = new Map();
  let selectedFiles;
  let worker;
  let pending;
  let nextId = 0;

  function assetURL(path) {
    const url = new URL(path,document.baseURI);
    if (url.origin !== location.origin || !["https:","http:","file:"].includes(url.protocol)) {
      throw new Error("The requested sample file is outside this site.");
    }
    return url.href;
  }
  function ensureWorker() {
    if (worker) return worker;
    if (location.protocol === "file:") throw new Error("Open this calculator through HTTP or HTTPS to generate reports in your browser.");
    worker = new Worker(new URL("./pages-worker.js",document.baseURI));
    worker.onmessage = event => {
      const data = event.data;
      if (!pending || data?.id !== pending.id) return;
      if (data.progress) { pending.onProgress(String(data.progress)); return; }
      const job = pending;
      pending = null;
      if (data.error) job.reject(new Error(String(data.error)));
      else if (!Array.isArray(data.report?.documents) || !data.checker?.summary || !data.pdfs) {
        job.reject(new Error("The calculator returned incomplete reports. Run the calculation again."));
      } else job.resolve(data);
    };
    worker.onerror = event => {
      const job = pending;
      pending = null;
      worker.terminate();
      worker = null;
      if (job) job.reject(new Error(event.message || "The calculator could not start. Reload the page and try again."));
    };
    return worker;
  }
  async function sampleFiles() {
    const files = await Promise.all(config.workbooks.map(async sample => {
      const response = await fetch(assetURL(sample.url));
      if (!response.ok) throw new Error("Could not read the sample workbook " + sample.name + ".");
      return {group:sample.group,file:new File([await response.blob()],sample.name)};
    }));
    return {companies:files.filter(x => x.group==="company").map(x => x.file),
      committees:files.filter(x => x.group==="committee").map(x => x.file)};
  }
  async function calculate(dataset, selection, onProgress) {
    const files = dataset === "example" ? await sampleFiles() : selection || selectedFiles;
    if (!files?.companies.length) throw new Error("Choose at least one company workbook.");
    const read = async file => ({name:file.name,bytes:await file.arrayBuffer()});
    const [companies,committees] = await Promise.all([Promise.all(files.companies.map(read)),Promise.all(files.committees.map(read))]);
    const client = ensureWorker();
    if (pending) throw new Error("A calculation is already running.");
    const id = ++nextId;
    const result = await new Promise((resolve,reject) => {
      pending = {id,resolve,reject,onProgress};
      try {
        client.postMessage({id,companies,committees},[...companies,...committees].map(f => f.bytes));
      } catch (error) {
        pending = null;
        reject(error);
      }
    });
    result.report.dataset = dataset;
    result.checker.dataset = dataset;
    const pdfs = new Map();
    try {
      for (const doc of result.report.documents) {
        const bytes = result.pdfs[doc.id];
        if (!bytes?.byteLength) throw new Error("The calculator could not create the PDF for " + doc.title + ".");
        pdfs.set(doc.id,URL.createObjectURL(new Blob([bytes],{type:"application/pdf"})));
        const published = result.pdfs[doc.id + "-publication"];
        if (published?.byteLength) pdfs.set(doc.id + "-publication",URL.createObjectURL(new Blob([published],{type:"application/pdf"})));
      }
    } catch (error) {
      for (const url of pdfs.values()) URL.revokeObjectURL(url);
      throw error;
    }
    for (const url of saved.get(dataset)?.pdfs?.values() || []) URL.revokeObjectURL(url);
    saved.set(dataset,{report:result.report,checker:result.checker,pdfs});
    if (dataset === "custom") selectedFiles = files;
  }
  return {
    preload(report,checker) { saved.set("example",{report,checker}); },
    state(dataset) {
      const current = saved.get(dataset);
      return {dataset,report:current?.report || null,checker:current?.checker || null,job:null};
    },
    pdfURL(dataset,doc,publication = false) {
      const pdfs = saved.get(dataset)?.pdfs;
      return (publication && pdfs?.get(doc.id + "-publication")) || pdfs?.get(doc.id) ||
        (dataset==="example" && doc.pdf ? assetURL(doc.pdf) : "");
    },
    workbooks:config.workbooks,
    assetURL,
    calculate
  };
};
