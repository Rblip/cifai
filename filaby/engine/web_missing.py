"""Trace unavailable published outputs to fields in the workbook edition actually supplied.

Inputs: generated document records, submitted company sheets and committee forms.
Outputs: source locations on the published document and a disjoint count of outcomes.
1. Read the actual edition and identify the applicable company-workbook field.
2. Locate a committee value or access attempt in its original form.
3. Count published missing results and deduplicate their underlying inputs.

Each actionable missing result counts once, with aliases if the same result is
also shown on a summary card. A second count deduplicates contributing inputs
across company, country and overview pages.
Existing fields marked NOT_FOUND, empty fields and fields absent from an old
template are different observations. The latter does not prove a value exists.
"""
from collections import Counter
from pathlib import Path
import re
from openpyxl import load_workbook
from openpyxl.utils.cell import coordinate_to_tuple, range_boundaries


LABELS = {
    "old_template": "No dedicated field in submitted version",
    "not_entered": "Existing field left blank",
    "not_found": "Reported as not found",
    "conflict": "Entered information cannot support this result",
    "unselected": "Entry present but not selected",
    "missing_source": "Source or committee input unavailable",
    "unresolved": "Insufficient information to determine cause",
    "method": "Method withholds the result",
    "not_applicable": "Not applicable",
    "multiple": "More than one cause category",
    "available": "Available in the submitted inputs",
}
POSITION_COLS = {"country":"C","counterparty_country":"C","counterparty":"B","name":"B",
                 "booking_entity":"F","booking_country":"F","joint":"J","direction":"D"}
TERM_KEYS = {"early":"ending_early", "ending early":"ending_early", "change of control":"sale"}
TERM_STEPS = {"rate":0, "maturity":1, "ending_early":2, "sale":3}


def present(value):
    return value is not None and (not isinstance(value,str) or bool(value.strip()))


def recorded_missing(value):
    return isinstance(value,str) and value.strip().casefold().replace(" ","_") in ("not_found","not_disclosed")


# 1. Identify the submitted field; preserve its original workbook and edition.
class WorkbookInputs:
    def __init__(self, company):
        self.company = company
        self.path = Path(company["path"])
        self.version = str(company.get("version","")).lstrip("v")
        # Only read report inputs. Staff and student identity sheets are excluded.
        wb = load_workbook(self.path, read_only=True, data_only=True)
        try:
            self.data = {name:list(wb[name].values) for name in
                         ("Values","Positions","Entities","Terms","Tax paid","Shared inputs") if name in wb}
        finally:
            wb.close()
        self.value_rows = {}
        for i,row in enumerate(self.data["Values"][5:],6):
            if len(row)>17 and row[6]:
                self.value_rows.setdefault((row[6],row[7] or "",str(row[8])),[]).append((i,row))
        self.calculated_values = {(v["var"], v.get("item") or "", str(v.get("year"))):v
                                  for v in company["values"]}
        self.calculated_positions = {p["id"]:p for p in company["positions"]}
        self.terms = {(r[0],r[1]):i for i,r in enumerate(self.data.get("Terms",[])[5:],6) if len(r)>7 and r[0]}
        self.positions = {r[0]:i for i,r in enumerate(self.data["Positions"][5:],6)
                          if r and re.fullmatch(r"P[1-6]",str(r[0]))}

    def resolve(self, src):
        ref = {k:v for k,v in src.items() if v is not None}
        ref.update(workbook=self.path.name, version=self.version)
        sheet,field = ref.get("sheet",""),str(ref.get("field",""))
        position = ref.get("position","")
        year = str(ref.get("year",2025))
        cell = str(ref.get("cell","")).lstrip("$").replace("$","")
        ref.pop("cell",None)
        explicit = ref.get("category") or ""
        raw = None
        observed = False
        inactive = False
        raw_quote = ""
        sheet_missing = sheet not in self.data
        known_sheet = sheet in ("Values","Positions","Entities","Terms","Tax paid","Shared inputs")
        absent = sheet_missing and known_sheet
        if sheet=="Values":
            candidates = self.value_rows.get((field,"C1" if field.startswith("cp_") else position,year),[])
            if not candidates and not position:
                candidates = self.value_rows.get((field,"C1",year),[])
            if candidates:
                active = [(i,r) for i,r in candidates if str(r[17] or "").strip().upper()=="Y"]
                entered = [(i,r) for i,r in candidates if present(r[11])]
                i,row=(active or entered or candidates)[0]
                cell,raw,observed = f"L{i}",row[11],True
                raw_quote = str(row[16] or "").casefold()
                if present(row[13]):
                    ref["submitted_source_id"]=str(row[13])
                if present(row[14]):
                    ref["submitted_page"]=row[14]
                ref.setdefault("year",int(year) if year.isdigit() else year)
                if row[7]:
                    ref["position"] = row[7]
                inactive = not any(present(r[11]) for _,r in active) and bool(entered)
                if inactive and entered[0][0] != i:
                    ref["alternate_cell"] = f"L{entered[0][0]}"
            elif field=="grp_nd_ebitda" and self.company.get("legacy"):
                absent,cell=True,""
                ref["current_cell"]="L113"
        elif sheet=="Terms":
            term=TERM_KEYS.get(field,field)
            if (position,term) in self.terms:
                cell=f"H{self.terms[position,term]}"
            if position in self.positions and term in TERM_STEPS:
                ref["current_cell"]=f"H{6+4*(int(position[1:])-1)+TERM_STEPS[term]}"
        elif sheet=="Tax paid":
            cell = "F6"
            ref["current_cell"] = cell
        elif sheet=="Positions" and position in self.positions and field in POSITION_COLS:
            cell=POSITION_COLS[field]+str(self.positions[position])
        elif sheet=="Shared inputs" and not cell and sheet in self.data:
            if field.startswith("statutory tax rate ") or field == "counterparty_country_rate" and position in self.calculated_positions:
                target = (field.rsplit(" ", 1)[-1] if field.startswith("statutory tax rate ")
                          else self.calculated_positions[position].get("country"))
                for i,r in enumerate(self.data[sheet][17:25],18):
                    if target and r and str(r[0] or "").strip().upper()==target:
                        cell=f"B{i}"
                        break
                if field.startswith("statutory tax rate ") and not cell:
                    cell, raw, observed = "A18:B25", None, True
                    ref["detail"] = f"No {target} rate is entered in the workbook’s country-rate table."
            else:
                for i,r in enumerate(self.data[sheet][5:15],6):
                    if r and str(r[0]).split(":")[0]==field:
                        cell=f"B{i}"
                        break
                if not cell and field=="tau_I" and self.company.get("legacy"):
                    # Before v0.61 there was no separate German tax rate on deductible interest.
                    absent, cell = True, "B15"
        if absent:
            if cell:
                ref["current_cell"]=cell
            cell=""
        elif not observed and cell and sheet in self.data and re.fullmatch(r"[A-Z]+\d+",cell):
            i,j=coordinate_to_tuple(cell)
            rows=self.data[sheet]
            if 0<i<=len(rows) and j<=len(rows[i-1]):
                raw,observed=rows[i-1][j-1],True

        elif not observed and sheet in self.data and re.fullmatch(r"[A-Z]+\d+:[A-Z]+\d+",cell):
            j1,i1,j2,i2 = range_boundaries(cell)
            rows = self.data[sheet]
            vals=[r[j-1] for r in rows[i1-1:i2] for j in range(j1,j2+1) if j<=len(r)]
            observed=bool(vals)
            recorded=[v for v in vals if present(v)]
            raw=(next((v for v in recorded if not recorded_missing(v)),recorded[0]) if recorded else None)

        # A figure can already be calculable from other submitted workbook inputs.
        # Check the value actually available to the publication, including zero.
        used = None
        pos = self.calculated_positions.get(position, {})
        if sheet == "Values":
            item = "C1" if field.startswith("cp_") else position
            used = self.calculated_values.get((field,item,year),{}).get("value")
            if field == "pos_end" and pos:
                used = pos["balance"].get(int(year))
            if field == "int_group" and pos and year == "2025":
                used = pos.get("interest")
        elif sheet == "Terms" and pos:
            used = (pos["terms"].get(TERM_KEYS.get(field,field)) or {}).get("value")
        elif sheet == "Tax paid":
            used = self.company.get("tax_paid")
        elif sheet == "Positions" and pos:
            if field in ("name","counterparty") and pos.get("named"):
                used = pos.get("name")
            if field in ("country","counterparty_country"):
                used = pos.get("country")
        elif sheet == "Shared inputs":
            used = self.company.get("shared",{}).get(field)
            if field.startswith("statutory tax rate "):
                used = self.company.get("country_rates",{}).get(field.rsplit(" ", 1)[-1])
            if field=="counterparty_country_rate" and pos.get("country"):
                used = self.company.get("country_rates",{}).get(pos["country"])

        # A literal country cell may be blank while the team's adjacent position
        # note explicitly records that the report does not disclose the country.
        position_note = str(pos.get("note", "")).casefold()
        identity_search = sheet == "Positions" and (
            (field in ("name","counterparty") and re.search(r"not (?:named|disclosed)|nicht offengelegt",str(raw),re.I)) or
            (field in ("country","counterparty_country") and not present(raw) and
             re.search(r"countr(?:y|ies) (?:not (?:given|stated|disclosed|reported)|(?:is|are) not (?:given|stated|disclosed|reported))",
                       position_note)))
        if explicit in ("not_applicable","method"):
            category=explicit
        elif present(used) and not recorded_missing(used) and explicit != "conflict":
            category="available"
        elif identity_search:
            category="not_found"
            ref["detail"]="The submitted position entry documents that the report did not disclose this information."
            if position in self.positions:
                ref["note_cell"]="I"+str(self.positions[position])
        elif absent:
            category="old_template" if self.company.get("legacy") else "missing_source"
        elif inactive:
            category="unselected"
        elif recorded_missing(raw):
            category="not_found"
        elif explicit in ("conflict","missing_source"):
            category=explicit
        elif explicit=="not_found" and (not present(raw) or not observed):
            category=explicit
        elif observed and not present(raw):
            category="not_entered"
        elif observed and present(raw) and (sheet=="Values" or sheet=="Positions" and pos):
            category="conflict"
        elif observed and present(raw):
            category="unresolved"
        elif explicit in LABELS and explicit!="old_template":
            category=explicit
        else:
            category="unresolved"
        if cell:
            ref["cell"]=cell
        if category=="old_template":
            ref["target_version"]="v0.61 or v0.62"
            ref["detail"]="This version had no dedicated field. A newer template can record the input if evidence is available."
        if category=="conflict" and not ref.get("detail"):
            if field=="int_group" and "financial expense" in raw_quote and "net" in raw_quote:
                ref["detail"]="The cited net financial expense covers a wider group and does not isolate interest on this counterparty."
            elif sheet=="Positions" and field in ("country","counterparty_country","name","counterparty"):
                ref["detail"]="An identity or country is entered but the workbook's note or course review does not substantiate this assignment."
            elif field=="pos_end":
                ref["detail"]="A balance is entered; the submitted position or its scope is disputed in the workbook review."
            else:
                ref["detail"]="The submitted figure, identity or source is unsuitable for this published field."
        if category=="not_found" and not ref.get("detail"):
            ref["detail"]="The submitted field records that the required disclosure was not found."
        ref.update(category=category,label=LABELS[category])
        return ref


def tally(counter):
    return [dict(category=k, label=label, count=counter[k]) for k,label in LABELS.items() if counter[k]]


def input_identity(ref):
    # Different publication sections can label the same workbook field differently.
    location = ref.get("cell") or ref.get("current_cell")
    if location:
        if "committee" in ref.get("sheet","").casefold() and ref.get("workbook"):
            return (ref["workbook"],ref["sheet"],location,ref.get("field","") if ":" in location else "")
        return (ref.get("company",""),ref.get("sheet",""),location)
    return (ref.get("company",""),ref.get("sheet",""),ref.get("field",""),ref.get("position",""),str(ref.get("year","")))


# 2. Locate committee inputs separately from the same company's own form.
def committee_tables(committees):
    """Read each supplied role's real input cells once; keep records off the web bundle."""
    tables = {}
    for role, filename in committees.get("files",{}).items():
        path = Path(filename)
        if not path.is_file():
            continue
        book = load_workbook(path,read_only=True,data_only=True)
        try:
            if role in book:
                tables[role] = list(book[role].values)
        finally:
            book.close()
    return tables


def committee_ref(cause, committees, indexes, tables):
    """Locate the control total, access attempt or legal venue in its actual form."""
    from country import firm_match
    ref = dict(cause)
    sheet,field = ref["sheet"],ref.get("field","")
    name = ref.get("company","")
    index = indexes.get(name)
    company = index.company if index else {}
    files = committees.get("files",{})
    starts = committees.get("access_first_rows",{})
    if sheet == "CbCR access":
        # Rows before the access block are financial inputs, not evidence that
        # the user's institution visited a company website or register.
        locations, attempt_values = [], []
        publication = "publish" in field.casefold() or "location" in field.casefold()
        for role,rows in tables.items():
            first = starts.get(role)
            if not first or first>len(rows):
                continue
            candidates = [(i,r) for i,r in enumerate(rows[first-1:],first) if r and present(r[0])]
            matched = firm_match(name, set(str(r[0]) for _,r in candidates)) if candidates else None
            company_rows = [(i,r) for i,r in candidates if str(r[0])==matched]
            if company_rows:
                for i,r in company_rows:
                    column,offset = ("G",6) if publication else ("E",4)
                    attempt_values.append(r[offset] if len(r)>offset else None)
                    locations.append((Path(files[role]).name,role,f"{column}{i}"))
            else:
                first_col,last_col = ("G","G") if publication else ("A","E")
                locations.append((Path(files[role]).name,role,f"{first_col}{first}:{last_col}{len(rows)}"))
        ref["locations"] = [dict(workbook=f,sheet=r,cell=c) for f,r,c in locations]
        ref["workbook"] = " / ".join(dict.fromkeys(f for f,_,_ in locations))
        ref["cell"] = " / ".join(f"{r}!{c}" for _,r,c in locations)
        if not locations:
            category,reason = "missing_source","No supplied committee workbook contains a readable access-log table."
        elif not attempt_values:
            category,reason = "not_entered","No access-test row names the company in the supplied committee logs. Accessibility and publisher are undetermined."
        elif not any(present(v) for v in attempt_values):
            category,reason = "not_entered","The company has an access-log row but this specific publication detail or result is blank."
        else:
            category,reason = "available","The matching company access-log row records this information."
    else:
        role = sheet.split()[0].title()
        home, currency = company.get("country"), company.get("currency")
        if field.startswith("statutory tax rate "):
            role = "Ownership"
        rows = tables.get(role,[])
        cell = ref.get("cell","")
        if field=="required publication venue":
            # Use the same company country assignment as the country calculation.
            # The legal venue belongs to the ownership committee; column B holds it.
            target = str(company.get("parent_country") or "").upper()
            cell = next((f"B{i}" for i,r in enumerate(rows[20:28],21)
                         if r and str(r[0] or "").split(" ")[0].upper()==target and target), "")
        elif field.startswith("reference rate ") or field=="reference interest rate":
            target = currency or field.rsplit(" ",1)[-1].upper()
            cell = {"EUR":"C11","PLN":"C12"}.get(target,"")
        elif field.startswith("statutory tax rate "):
            target = field.rsplit(" ",1)[-1].upper()
            cell = next((f"C{i}" for i,r in enumerate(rows[37:starts.get("Ownership",len(rows)+1)-2],38)
                         if r and str(r[0] or "").strip().upper()==target), "")
            if target in ("PL","DE") and committees.get("rates",{}).get(target) is not None:
                source = "C8" if target=="PL" else "C5"
                ref["additional_source"] = dict(workbook=Path(files.get("Lending","")).name,sheet="Lending",cell=source)
        elif role=="Lending" and field in ("limit_ratio","limit_threshold") and home in ("DE","PL"):
            base = 6 if home=="DE" else 9
            cell = "C"+str(base + (field=="limit_threshold"))
        elif role=="Lending" and field in ("tau_I","tau_B"):
            if home=="PL":
                cell="C8"
            if home=="DE":
                matches = {str(r[0]):i for i,r in enumerate(rows[16:19],17) if r and present(r[0])}
                match = firm_match(name,matches)
                if match:
                    cell = ("L" if field=="tau_I" else "D")+str(matches[match])
        ref["workbook"] = Path(files[role]).name if role in files else ""
        ref["sheet"] = role+" committee"
        raw = None
        if cell and re.fullmatch(r"[A-Z]+\d+",cell):
            i,j = coordinate_to_tuple(cell)
            if i<=len(rows) and j<=len(rows[i-1]):
                raw = rows[i-1][j-1]
        if cell:
            ref["cell"]=cell
        if not rows:
            category,reason = "missing_source","The applicable committee workbook was not supplied or could not be located."
        elif (present(raw) and not recorded_missing(raw)) or ref.get("additional_source"):
            category,reason = "available","The committee form records this input."
        elif recorded_missing(raw):
            category,reason = "not_found","The committee explicitly records this input as not found."
        elif cell:
            category,reason = "not_entered","The applicable field in the supplied committee form is blank."
        else:
            category,reason = "unresolved","A matching committee row for this firm, country or field could not be identified."
    ref.update(category=category,label=LABELS[category],detail=reason)
    return ref


# 3. Collect the report locations rendered with a Why explanation. Tables and
# summary cards can reuse the same result. Record each logical result once in
# its document and keep the other display locations as links to that result.
def annotate_missing(documents, companies, committees):
    indexes = {c["name"]: WorkbookInputs(c) for c in companies}
    tables = committee_tables(committees)
    rows, unique = [], {}
    excluded = {"available", "method", "not_applicable"}

    def resolve(cause, doc):
        index = indexes.get(cause.get("company", doc["name"]))
        if cause.get("sheet")=="CbCR access" or "committee" in cause.get("sheet","").lower():
            return committee_ref(cause,committees,indexes,tables)
        if index:
            return index.resolve(dict(cause,company=index.company["name"]))
        ref = dict(cause)
        category = ref.get("category") or "unresolved"
        ref.update(category=category,label=LABELS.get(category,LABELS["unresolved"]))
        return ref

    def display(value):
        return value.get("text","") if isinstance(value,dict) else str(value or "")

    def visit(value, section, label):
        if not isinstance(value,dict) or not (value.get("reason") or value.get("causes")):
            return
        label = value.get("output") or label
        location = {"section":section,"output":label}
        previous_id = value.pop("trace_id",None)
        existing = by_object.get(id(value)) or previous_ids.get(previous_id)
        if existing:
            value["trace_id"] = existing["trace_id"]
            if location != {k:existing[k] for k in ("section","output")} and location not in existing["aliases"]:
                existing["aliases"].append(location)
            return
        refs = {}
        # Preserve resolved known inputs separately from blockers, including
        # cited, usable zeros. A second audit of this bundle yields the same rows.
        for cause in value.get("causes",[]) + value.get("available_inputs",[]):
            ref = resolve(cause,doc)
            refs.setdefault(input_identity(ref), ref)
        available = [r for r in refs.values() if r["category"]=="available"]
        other = [r for r in refs.values() if r["category"]!="available"]
        if available:
            value["available_inputs"] = available
        categories = {r["category"] for r in other}
        category = "multiple" if len(categories)>1 else next(iter(categories), "available" if available else "unresolved")
        value.update(causes=other,category=category,label=LABELS[category])
        reason = value.get("reason") or value.get("text") or "See the listed workbook inputs."
        value["reason"] = reason
        blockers = [r for r in other if r["category"] not in excluded and r.get("sheet")]
        role = value.get("trace_role")
        if not blockers or role in ("disclosure","information"):
            return
        # A trace-only field historically described valid results. Producers
        # mark a subtotal, restricted list or incomplete funding result when
        # identified missing inputs do prevent complete coverage.
        if value.get("trace_only") and role != "partial":
            return
        categories = {r["category"] for r in blockers}
        category = next(iter(categories)) if len(categories)==1 else "multiple"
        # Separate results may depend on the exact same input; do not merge on
        # source fields alone. Group aliases only for the same trace object/ID.
        trace_id = f"why-{len(rows)-document_start+1}"
        value["trace_id"] = trace_id
        row = dict(document_id=doc["id"],document_name=doc["name"],**location,reason=reason,
                   category=category,label=LABELS[category],causes=blockers,trace_id=trace_id,aliases=[])
        by_object[id(value)] = row
        if previous_id:
            previous_ids[previous_id] = row
        rows.append(row)
        for ref in blockers:
            unique.setdefault(input_identity(ref),ref)

    def visit_table(table, section):
        headers = table.get("headers",[])
        for header_row in table.get("header_rows") or [headers]:
            for header in header_row:
                visit(header,section,display(header) or "Table heading")
        for i,row in enumerate(table.get("rows",[]),1):
            label = display(row[0]) or f"Row {i}"
            for j,cell in enumerate(row):
                header = display(headers[j]) if j<len(headers) else ""
                visit(cell,section,f"{label} · {header}" if header else label)

    for doc in documents:
        by_object, previous_ids = {}, {}
        document_start = len(rows)
        intro = doc.get("intro_blocks",doc.get("intro",[]))
        for i,block in enumerate(intro if isinstance(intro,list) else [intro],1):
            visit(block,"Introduction",f"Introduction, paragraph {i}")
        for sec in doc.get("sections",[])+doc.get("supplements",[]):
            section = sec.get("heading") or "Workbook detail"
            if isinstance(sec.get("blocks"),list):
                for i,block in enumerate(sec["blocks"],1):
                    if block.get("type")=="table":
                        visit_table(block["table"],section)
                    else:
                        visit(block,section,f"Paragraph or note {i}")
            else:
                for kind in ("paragraphs","notes"):
                    for i,block in enumerate(sec.get(kind,[]),1):
                        visit(block,section,f"{'Paragraph' if kind=='paragraphs' else 'Note'} {i}")
                for table in sec.get("tables",[]):
                    visit_table(table,section)
        for metric in doc.get("metrics",[]):
            # The browser displays the first available explanation on a card.
            for trace in (metric.get("trace"),metric,metric.get("value"),metric.get("detail")):
                if isinstance(trace,dict) and (trace.get("reason") or trace.get("causes")):
                    visit(trace,"Summary",metric["label"])
                    break

    counts = tally(Counter(row["category"] for row in rows))
    return dict(rows=rows, counts=counts, total=len(rows), applicable=len(rows),
                unique_inputs=len(unique), input_counts=tally(Counter(r["category"] for r in unique.values())))
