#!/usr/bin/env python3
"""Generate a public, entirely fictional demonstration. Never reads private data."""
from __future__ import annotations
import calendar, copy, csv, hashlib, io, json
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal as D
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "samples"
OUTPUT = ROOT / "app/data/demo.json"
SAMPLES.mkdir(parents=True, exist_ok=True)
OUTPUT.parent.mkdir(parents=True, exist_ok=True)
PROJECTS = [("alder","Alder",60,"ALD"),("cobalt","Cobalt",30,"COB"),("pilot","Pilot",10,"PIL")]
MONTHS = [("2026-01",14800000),("2026-02",16200000),("2026-03",17600000),("2026-04",19300000),("2026-05",20700000),("2026-06",23400000)]
CATEGORIES = [
    ("hourly_labor","Recorded hourly craft labor",40,"#548fe8"),
    ("other_labor","Site staff support",10,"#90b6ed"),
    ("offsite_engineering","Offsite engineering",18,"#55b7bd"),
    ("materials_equipment","Materials and equipment",22,"#c2d5f0"),
    ("subcontract_labor","Subcontract labor",6,"#9c9cdd"),
    ("other_expenses","Travel and expenses",4,"#e4b77c")]
ROLES = [("Craft technician",100,"craft",4),("Foreman",120,"craft",1),("Apprentice",80,"craft",2),
         ("Timekeeper",60,"staff",1),("Site coordinator",100,"staff",1),("Document controller",80,"staff",1)]
FILES = {"S001":"S001_example_agreement.txt","S002":"S002_staffing_plan.txt","S003":"S003_invoice_export_q1.csv",
         "S004":"S004_invoice_export_q2.csv","S005":"S005_rate_schedule.csv","S006":"S006_support_notes.txt"}
TITLES = {"S001":"Example EPC fictional agreement","S002":"Fictional staffing and reporting plan",
          "S003":"Example EPC invoice line export — January to March","S004":"Example EPC invoice line export — April to June",
          "S005":"Example EPC fictional rate schedule","S006":"Fictional support register and workforce detail"}
TEXT = {}
def dollars(c): return float(D(c)/100)
def fmt(c): return f"{D(c)/100:.2f}"
def rnd(v): return float(D(v).quantize(D("0.0001")))
def write(sid, text):
    text=text.rstrip()+"\n"
    (SAMPLES/FILES[sid]).write_text(text,encoding="utf-8")
    TEXT[sid]=text
def csvtext(rows):
    s=io.StringIO(newline="")
    w=csv.DictWriter(s,fieldnames=list(rows[0]),lineterminator="\n")
    w.writeheader(); w.writerows(rows)
    return s.getvalue()
def ev(sid, quote, locator=None, kind="source"):
    assert quote in TEXT[sid], (sid,quote)
    if not locator:
        n=next(i for i,line in enumerate(TEXT[sid].splitlines(),1) if quote in line)
        locator=f"{'CSV row' if FILES[sid].endswith('.csv') else 'Line'} {n}"
    return dict(source_id=sid,locator=locator,quote=quote,kind=kind)

write("S001","""SYNTHETIC DEMONSTRATION — NOT AN MP MATERIALS CONTRACT
Example EPC / Example Owner
Fictional agreement EX-AGREEMENT-2026-01
Document date: 2026-01-01
Effective period: 2026-01-01 through 2026-06-30
Status: Assumed approved only within this fictional demonstration.

1. Project and purchase order scope
Alder uses purchase order DEMO-PO-ALD-001.
Cobalt uses purchase order DEMO-PO-COB-002.
Pilot uses purchase order DEMO-PO-PIL-003.
All names, identifiers, people, values, approvals and events in these six sample files are fictional.

2. Billing basis
Hourly craft and site staff charges use the approved, effective-dated role schedule in S005.
An invoice rate that differs from the effective schedule requires a recorded amendment or a documented explanation.
Offsite engineering is a service even when the originating export groups it under Material.
Materials, equipment, subcontract services and travel are separate invoice categories.
Travel reimbursement requires a receipt and project attribution; an absent receipt is an evidence gap, not proof of an invalid cost.
Equipment delivery requires a delivery record before final acceptance; an invoice is not an acceptance certificate.

3. Workflow meaning
Accepted and Authorized records are included in authorized value for this example.
Submitted and Draft records remain outside authorized value.
No workflow label in these files establishes a cash payment.
A repeated source copy must be retained for traceability and excluded from selected invoice totals.

4. Calendar work
Fictional approval HOL-DEMO-01 authorizes 24 craft technician hours on 2026-05-25 at the normal 100.00 hourly rate.
Holiday work can be authorized; the date alone is not an overbilling conclusion.

5. Analytical limits
The staffing plan is a coverage assumption, not a guaranteed utilization or production standard.
Accepted quantities, earned progress, individual attendance and payment evidence are outside this synthetic pack.
No proposed future rate may replace an approved rate for an earlier service period.
""")
write("S002","""SYNTHETIC DEMONSTRATION — FICTIONAL STAFFING PLAN
Plan date: 2026-01-01
Projects: Alder, Cobalt, Pilot
Reporting horizon: 2026-01-01 through 2026-06-30
The role roster is a fictional set of people identified in the sample, not full-time equivalent staffing.

Per-project coverage roster
Craft technician: 4 distinct fictional people
Foreman: 1 distinct fictional person
Apprentice: 2 distinct fictional people
Timekeeper: 1 distinct fictional person
Site coordinator: 1 distinct fictional person
Document controller: 1 distinct fictional person
Each project has 10 distinct people: 7 craft roles and 3 staff roles.
Across the three projects there are 30 distinct people, including 3 timekeepers and 27 other workers.
The three timekeeper assignments are part-time coverage roles; their headcount does not imply three full-time positions.

Planning assumptions
The example planning range for site staff is 20 to 30 percent of recorded onsite hours.
A different staff mix prompts a scope discussion; it does not by itself prove poor productivity or an unsupported charge.
The example has no contractual staffing-ratio penalty and no universal workers-per-timekeeper requirement.
No progress quantities or accepted production outputs are supplied in this pack.

Fictional worker identifiers
Alder: ALD-TECH-01, ALD-TECH-02, ALD-TECH-03, ALD-TECH-04, ALD-FOR-01, ALD-APP-01, ALD-APP-02, ALD-TK-01, ALD-COORD-01, ALD-DOC-01.
Cobalt: COB-TECH-01, COB-TECH-02, COB-TECH-03, COB-TECH-04, COB-FOR-01, COB-APP-01, COB-APP-02, COB-TK-01, COB-COORD-01, COB-DOC-01.
Pilot: PIL-TECH-01, PIL-TECH-02, PIL-TECH-03, PIL-TECH-04, PIL-FOR-01, PIL-APP-01, PIL-APP-02, PIL-TK-01, PIL-COORD-01, PIL-DOC-01.
""")
rate_rows=[]
for role,rate,_,_ in ROLES+[("Offsite engineer",120,"offsite",0)]:
    rate_rows.append(dict(role=role,effective_from="2026-01-01",effective_to="2026-06-30",
        straight_time_rate=f"{rate:.2f}",overtime_rate=f"{rate*1.5:.2f}",status="Approved for synthetic example",
        projects="Alder | Cobalt | Pilot",note="Fictional rates; not an MP Materials agreement"))
rate_rows.append(dict(role="Foreman",effective_from="2026-08-01",effective_to="2026-12-31",
    straight_time_rate="132.00",overtime_rate="198.00",status="Draft proposal only",projects="Alder | Cobalt | Pilot",
    note="Not effective or approved for the January to June sample"))
write("S005",csvtext(rate_rows))

lines=[]; invoices=[]; quarter={"S003":[],"S004":[]}
cat_names={k:n for k,n,_,_ in CATEGORIES}
def state(month,pid):
    if month<="2026-03": return "Accepted"
    if month=="2026-04" or pid=="alder": return "Authorized"
    if month=="2026-06" and pid=="pilot": return "Draft"
    return "Submitted"

for month,mc in MONTHS:
    year,mm=map(int,month.split("-"))
    end=date(year,mm,calendar.monthrange(year,mm)[1])
    for idx,(pid,pname,share,short) in enumerate(PROJECTS,1):
        amount=mc*share//100
        iid=f"DEMO-{short}-{month.replace('-','')}"
        ino=f"EX-{short}-{month[2:].replace('-','')}"
        sid="S003" if mm<=3 else "S004"
        po=f"DEMO-PO-{short}-{idx:03d}"
        specs=[]
        for cid,cname,pct,_ in CATEGORIES:
            cc=amount*pct//100
            if cid=="hourly_labor":
                specs += [(cid,"Craft technician",cc*50//100,100,"Recorded craft technician services"),
                          (cid,"Foreman",cc*30//100,120,"Recorded foreman services"),
                          (cid,"Apprentice",cc*20//100,80,"Recorded apprentice services")]
                if pid=="cobalt" and month=="2026-05":
                    specs[-2]=(cid,"Foreman",cc*30//100-252000,120,"Recorded foreman services at scheduled rate")
                    specs.append((cid,"Foreman",252000,126,"Rate illustration: 20.00 foreman hours at 126.00"))
            elif cid=="other_labor":
                specs += [(cid,"Timekeeper",cc*30//100,60,"Part-time timekeeper coverage"),
                          (cid,"Site coordinator",cc*50//100,100,"Site coordination services"),
                          (cid,"Document controller",cc*20//100,80,"Document control services")]
            elif cid=="offsite_engineering":
                specs.append((cid,"Offsite engineer",cc,120,"Offsite engineering service; legacy category Material"))
            else:
                desc={"materials_equipment":"Materials and equipment delivery","subcontract_labor":"Subcontract service package","other_expenses":"Travel and reimbursable expenses"}[cid]
                if pid=="cobalt" and month=="2026-06" and cid=="other_expenses": desc="Travel package TRV-COB-06; receipts pending"
                if pid=="pilot" and month=="2026-06" and cid=="materials_equipment": desc="Equipment package EQ-PIL-06; delivery record pending"
                specs.append((cid,"",cc,None,desc))
        assert sum(s[2] for s in specs)==amount
        start=len(quarter[sid])+2
        for lineno,(cid,role,cents,rate,desc) in enumerate(specs,1):
            hours=D(cents)/100/D(rate) if rate else D(0)
            assert not rate or hours==hours.quantize(D("0.0001"))
            row=dict(record_id=f"{iid}-L{lineno:02d}",invoice_id=iid,invoice_number=ino,revision="original",selected="true",
                project_id=pid,project=pname,supplier="Example EPC",po=po,invoice_date=end.isoformat(),
                period_start=f"{month}-01",period_end=end.isoformat(),line_number=lineno,category_id=cid,category=cat_names[cid],
                raw_category="Labor" if cid in {"hourly_labor","other_labor"} else "Material",
                description=desc,role=role,hours=f"{hours:.4f}" if rate else "",rate=f"{rate:.2f}" if rate else "",
                amount=fmt(cents),state=state(month,pid),record_basis="Entirely fictional demonstration")
            quarter[sid].append(row)
            lines.append({**row,"source_id":sid,"source_row":len(quarter[sid])+1,"cents":cents,"decimal_hours":hours})
        stop=len(quarter[sid])+1
        invoices.append(dict(id=iid,source_id=sid,invoice_number=ino,project=pid,project_name=pname,folder_project=pname,
            amount=dollars(amount),amount_cents=amount,date=end.isoformat(),due_date=(end+timedelta(days=30)).isoformat(),
            period_end=end.isoformat(),service_period=f"{month}-01 to {end.isoformat()}",version_status="Selected synthetic record",
            selected=True,version_note="Fictional invoice represented by CSV line items. No payment is asserted.",
            revision=None,credit=False,po=po,page_count=0,format="CSV",filename=FILES[sid],path=f"samples/{FILES[sid]}",
            billing_scope="Six fictional cost categories",credit_matches_uploaded_base=None,crossfoot_difference=0.0,
            locator=f"CSV rows {start}–{stop}",row_start=start,row_end=stop,evidence=[],
            limits=["A CSV export record is not an issued invoice PDF.","All counterparties and values are fictional."]))
original=next(i for i in invoices if i["id"]=="DEMO-ALD-202606")
copy_start=len(quarter["S004"])+2
for row in list(quarter["S004"]):
    if row["invoice_id"]==original["id"]:
        repeated={**row,"record_id":row["record_id"]+"-COPY","invoice_id":original["id"]+"-COPY",
            "revision":"repeated-source-copy","selected":"false","state":"Repeated copy excluded"}
        quarter["S004"].append(repeated)
copy_end=len(quarter["S004"])+1
repeated=copy.deepcopy(original)
repeated.update(id=original["id"]+"-COPY",selected=False,version_status="Repeated source copy",
    version_note="Same fictional invoice repeated in the export. Excluded once from selected totals; not evidence of a duplicate payment.",
    revision="repeated-source-copy",locator=f"CSV rows {copy_start}–{copy_end}",row_start=copy_start,row_end=copy_end)
invoices.append(repeated)
for sid in ("S003","S004"): write(sid,csvtext(quarter[sid]))
for inv in invoices:
    row=TEXT[inv["source_id"]].splitlines()[inv["row_start"]-1]
    inv["evidence"]=[ev(inv["source_id"],row,inv["locator"])]

def scope_lines(pid=None): return [r for r in lines if pid is None or r["project_id"]==pid]
def scope_invoices(pid=None): return [i for i in invoices if pid is None or i["project"]==pid]
def role_totals(pid=None):
    out=[]
    for role,rate,family,people in ROLES:
        rows=[r for r in scope_lines(pid) if r["role"]==role]
        cents=sum(r["cents"] for r in rows)
        out.append(dict(role=role,hours=rnd(sum((r["decimal_hours"] for r in rows),D(0))),
            cost=dollars(cents),cost_cents=cents,people=people*(1 if pid else 3)))
    return sorted(out,key=lambda x:x["cost"],reverse=True)
def weekly_rows(pid=None):
    out=[]
    for month,starts in [("2026-04",[6,13,20,27]),("2026-05",[4,11,18,25]),("2026-06",[1,8,15,22])]:
        rows=[r for r in scope_lines(pid) if r["period_start"].startswith(month) and r["category_id"] in {"hourly_labor","other_labor"}]
        craft=sum((r["decimal_hours"] for r in rows if r["category_id"]=="hourly_labor"),D(0))
        staff=sum((r["decimal_hours"] for r in rows if r["category_id"]=="other_labor"),D(0))
        tkh=sum((r["decimal_hours"] for r in rows if r["role"]=="Timekeeper"),D(0))
        tkc=sum(r["cents"] for r in rows if r["role"]=="Timekeeper")
        cents=sum(r["cents"] for r in rows)
        # Assign the one-hour rate-illustration difference to the May 18 bucket.
        adj=D(1) if month=="2026-05" and pid in {None,"cobalt"} else D(0)
        for day in starts:
            ch=(craft+adj)/4-(adj if day==18 else 0)
            tk=1 if pid else 3
            people=10 if pid else 30
            out.append(dict(week=f"{month}-{day:02d}",hours=rnd(ch+staff/4),people=people,timekeepers=tk,
                timekeeper_hours=rnd(tkh/4),timekeeper_cost=dollars(tkc//4),craft_hours=rnd(ch),
                staff_hours=rnd(staff/4),workers_per_timekeeper=(people-tk)/tk,cost=dollars(cents//4),
                partial_week=month=="2026-04" and day==27))
    return out
def cat_totals(pid=None):
    out=[]
    for cid,name,_,color in CATEGORIES:
        cents=sum(r["cents"] for r in scope_lines(pid) if r["category_id"]==cid)
        out.append(dict(id=cid,name=name,value=dollars(cents),value_cents=cents,color=color))
    return out
def state_totals(pid=None):
    out=[]
    for s in ("Accepted","Authorized","Submitted","Draft"):
        rows=[r for r in scope_lines(pid) if r["state"]==s]
        if rows:
            cents=sum(r["cents"] for r in rows)
            out.append(dict(name=s,value=dollars(cents),value_cents=cents,rows=len(rows)))
    return out
def monthly_rows(pid=None):
    out=[]
    for month,_ in MONTHS:
        rows=[r for r in scope_lines(pid) if r["period_start"].startswith(month)]
        sums={k:0 for k in ("labor","greenville","materials","other","total")}
        for row in rows:
            key="labor" if row["category_id"] in {"hourly_labor","other_labor"} else "greenville" if row["category_id"]=="offsite_engineering" else "materials" if row["category_id"]=="materials_equipment" else "other"
            sums[key]+=row["cents"]; sums["total"]+=row["cents"]
        out.append(dict(month=month,**{k:dollars(v) for k,v in sums.items()},cents=sums,rows=len(rows),
            date_basis="Fictional invoice service month; all selected workflow states",partial_month=False))
    return out
def metric_totals(pid=None):
    rows=scope_lines(pid); inv=scope_invoices(pid)
    cents=dict(gross_allocations=sum(r["cents"] for r in rows),
        authorized=sum(r["cents"] for r in rows if r["state"] in {"Accepted","Authorized"}),
        authorized_unaccepted=sum(r["cents"] for r in rows if r["state"]=="Authorized"),accepted_other=0,
        invoice_selected=sum(i["amount_cents"] for i in inv if i["selected"]),
        invoice_raw=sum(i["amount_cents"] for i in inv),
        invoice_versions_excluded=sum(i["amount_cents"] for i in inv if not i["selected"]),credits=0)
    hours=sum((r["decimal_hours"] for r in rows if r["category_id"] in {"hourly_labor","other_labor"}),D(0))
    return {**{k:dollars(v) for k,v in cents.items()},**{k+"_cents":v for k,v in cents.items()},
        "people":10 if pid else 30,"po_count":1 if pid else 3,"po_lines":6 if pid else 18,"record_count":len(rows),
        "hours":rnd(hours),"billable_hours":rnd(hours),"invoice_files":2,"selected_invoice_files":2,"credit_files":0,
        "invoice_count":sum(i["selected"] for i in inv),"invoice_version_count":len(inv)}

holiday_records=[]
for person,pid in [("ALD-TECH-01","alder"),("ALD-TECH-02","alder"),("COB-TECH-01","cobalt"),("PIL-TECH-01","pilot")]:
    holiday_records.append(dict(person=person,role="Craft technician",project=pid,date="2026-05-25",
        hours=6.0,cost=600.0,state=state("2026-05",pid),source_id="S006",locator=""))
support=[
"SYNTHETIC DEMONSTRATION — FICTIONAL SUPPORT REGISTER",
"As of: 2026-07-02. All source statements below are invented examples.",
"This pack contains six source files: three TXT files and three CSV files.",
"There are 18 selected fictional invoices, represented by 181 selected line items, plus one repeated invoice copy containing 10 lines.",
"Selected invoice and allocation total: 1120000.00 USD. Raw invoice-version total: 1260400.00 USD.",
"The invoice CSVs are line exports, not scanned or issued invoice PDFs.",
"","Exception and support notes",
"RATE-COB-05: Cobalt invoice EX-COB-2605 includes 20.00 foreman hours at 126.00, totaling 2520.00. The approved sample rate is 120.00. No amendment is included. The rate difference is 120.00; payment and recoverability are not established.",
"TRV-COB-06: Cobalt invoice EX-COB-2606 includes 2808.00 of travel expenses. Receipt attachments are not included in this sample pack.",
"EQ-PIL-06: Pilot invoice EX-PIL-2606 includes 5148.00 for an equipment package. Its delivery record and final acceptance certificate are not included.",
"COPY-ALD-06: EX-ALD-2606 appears twice in S004. The second occurrence is a repeated business invoice copy for 140400.00, explicitly marked selected=false. Exclude that occurrence from selected totals; no second payment is asserted.",
"CATEGORY-01: Offsite engineering totals 201600.00 across January to June. It appears under the legacy Material label but is analytically classified as engineering services.",
"STAFF-01: The sample records 1400.00 site staff hours within 5879.00 total onsite hours; that is 23.81 percent. The coverage roster includes 3 part-time timekeepers and 27 other workers. No earned-output quantities are provided.",
"HOL-DEMO-01: The fictional owner approved 24.00 craft technician hours for 2026-05-25 at 100.00 per hour, totaling 2400.00. This approval is assumed within the example; no badge-event log or payment record is supplied.",
"","Financial scope and controls",
"Month totals, USD: 2026-01=148000.00; 2026-02=162000.00; 2026-03=176000.00; 2026-04=193000.00; 2026-05=207000.00; 2026-06=234000.00.",
"Project totals, USD: Alder=672000.00; Cobalt=336000.00; Pilot=112000.00.",
"Category totals, USD: craft=448000.00; site staff=112000.00; offsite engineering=201600.00; materials/equipment=246400.00; subcontract labor=67200.00; travel/expenses=44800.00.",
"Workforce role totals cover onsite craft and site staff only. Offsite engineering service hours are excluded from the identified onsite workforce.",
"Weekly rows cover twelve supplied reporting buckets from 2026-04-06 through 2026-06-28, not the entire six-month invoice period. April 27 ends April 30 and is a partial bucket. No onsite hours are assigned outside the four supplied buckets in each Q2 month.",
"Weekly Q2 onsite cost is 317000.00; six-month onsite cost is 560000.00. The weekly series is a subset, not an alternate total for the portfolio.",
"Worker headcounts are the fictional coverage roster for each bucket, not full-time equivalents or badge-confirmed attendance.",
"","Onsite role totals (six months)","project,role,hours,cost,distinct_people"]
for pid,pname,_,_ in PROJECTS:
    for r in role_totals(pid):
        support.append(f"{pname},{r['role']},{r['hours']:.4f},{r['cost']:.2f},{r['people']}")
support += ["","Weekly onsite reporting buckets","project,week,hours,people,timekeepers,timekeeper_hours,timekeeper_cost,craft_hours,staff_hours,workers_per_timekeeper,cost,partial_week"]
for pid,pname,_,_ in PROJECTS:
    for r in weekly_rows(pid):
        support.append(f"{pname},{r['week']},{r['hours']:.4f},{r['people']},{r['timekeepers']},{r['timekeeper_hours']:.4f},{r['timekeeper_cost']:.2f},{r['craft_hours']:.4f},{r['staff_hours']:.4f},{r['workers_per_timekeeper']:.1f},{r['cost']:.2f},{str(r['partial_week']).lower()}")
support += ["","Holiday detail — subset of the May 25 weekly records","person,project,date,role,hours,cost,approval"]
for r in holiday_records:
    r["locator"]=f"Line {len(support)+1}"
    support.append(f"{r['person']},{r['project']},2026-05-25,Craft technician,6.00,600.00,HOL-DEMO-01")
write("S006","\n".join(support))
def holiday(pid=None):
    rows=[r for r in holiday_records if pid is None or r["project"]==pid]
    week=next(w for w in weekly_rows(pid) if w["week"]=="2026-05-25")
    hours=sum(r["hours"] for r in rows); amount=sum(r["cost"] for r in rows)
    states=defaultdict(lambda:[0,0])
    for r in rows:
        states[r["state"]][0]+=int(r["cost"]*100);states[r["state"]][1]+=1
    return dict(name="Illustrative Memorial Day approval",date="2026-05-25",week_start="2026-05-25",week_end="2026-05-31",
        hours=hours,people=len(rows),amount=amount,amount_cents=int(amount*100),craft_hours=hours,staff_hours=0.0,
        straight_time_hours=hours,overtime_hours=0.0,double_time_hours=0.0,
        states=[dict(name=k,value=dollars(v[0]),value_cents=v[0],rows=v[1]) for k,v in states.items()],records=rows,
        week=dict(hours=week["hours"],people=week["people"],amount=week["cost"],
            daily=[dict(date="2026-05-25",hours=hours,people=len(rows),cost=amount,craft_hours=hours,staff_hours=0.0)]),
        limit="Fictional approval illustrates why a holiday date alone is not an exception. Only the holiday has daily detail; remaining weekly hours have no daily breakdown. No raw badge events or payment proof are included.")

findings=[]
def finding(fid,title,cls,priority,pids,summary,explanation,implication,refs,limits,cents,label,category):
    findings.append(dict(id=fid,title=title,classification=cls,priority=priority,applicable_project_ids=pids,
        summary=summary,explanation=explanation,implication=implication,evidence=refs,
        limits=["Entirely fictional illustrative case."]+limits,amount=dollars(cents) if cents is not None else None,
        amount_cents=cents,amount_label=label,project=" / ".join(p[1] for p in PROJECTS if p[0] in pids),
        category=category,review_classification=cls,next_action="Inspect the linked evidence and its stated scope.",
        status="Illustrative",scope_note="Sample evidence only; not a finding about MP Materials or a real contractor."))
finding("DEMO-01","One foreman line differs from the effective rate","source_conflict","high",["cobalt"],
"Twenty May hours use 126.00 per hour while the approved sample schedule specifies 120.00.",
"The selected line is 2520.00. Applying the approved fictional rate to its 20.00 hours produces 2400.00, a 120.00 difference. A draft August rate does not apply to May service.",
"An effective-date and approval check distinguishes a measurable rate difference from an unexplained total-cost movement.",
[ev("S004","Rate illustration: 20.00 foreman hours at 126.00"),
 ev("S005","Foreman,2026-01-01,2026-06-30,120.00,180.00,Approved for synthetic example"),
 ev("S006","No amendment is included. The rate difference is 120.00; payment and recoverability are not established.")],
["An amendment outside this pack could explain the line.","A rate difference is not a demonstrated payment or recoverable saving."],
12000,"Illustrative rate difference","Effective rates")
finding("DEMO-02","Cobalt travel support is incomplete","evidence_gap","high",["cobalt"],
"The June travel package contains 2808.00 without the required receipts in the supplied sample.",
"The invoice export identifies the travel package and amount. The support register explicitly records that receipt attachments are absent.",
"Connect the charge to the required evidence before reaching a conclusion on its allowability.",
[ev("S004","Travel package TRV-COB-06; receipts pending"),
 ev("S001","Travel reimbursement requires a receipt and project attribution; an absent receipt is an evidence gap, not proof of an invalid cost."),
 ev("S006","Receipt attachments are not included in this sample pack.")],
["Missing support in this pack does not establish that no receipt exists."],280800,"Charge awaiting source support","Expense support")
finding("DEMO-03","Offsite engineering sits inside the legacy material label","observation","medium",["alder","cobalt","pilot"],
"201600.00, or 18 percent of selected portfolio value, is an engineering service under a legacy Material label.",
"The analytical view reclassifies the service using its line description. Recorded portfolio value remains 1120000.00; only its analytical category changes.",
"A service-versus-physical-goods distinction makes the cost mix more useful without changing the ledger total.",
[ev("S001","Offsite engineering is a service even when the originating export groups it under Material."),
 ev("S003","Offsite engineering service; legacy category Material"),
 ev("S006","Offsite engineering totals 201600.00 across January to June.")],
["This is a category interpretation, not a saving or billing exception.","Offsite engineer hours are outside the onsite workforce roster."],
20160000,"Service value reclassified","Cost composition")
finding("DEMO-04","Staffing coverage needs an hours-based interpretation","observation","medium",["alder","cobalt","pilot"],
"Three part-time timekeeper roles support 27 other workers; site staff account for 23.81 percent of onsite hours.",
"The fictional planning range is 20 to 30 percent of recorded onsite hours. The observed share is inside that range. Headcount alone overlooks the part-time coverage basis.",
"Compare staff hours, scope and progress measures before treating a roster ratio as a productivity result.",
[ev("S002","The three timekeeper assignments are part-time coverage roles; their headcount does not imply three full-time positions."),
 ev("S002","The example planning range for site staff is 20 to 30 percent of recorded onsite hours."),
 ev("S006","The sample records 1400.00 site staff hours within 5879.00 total onsite hours; that is 23.81 percent.")],
["The range is a fictional planning assumption, not a contractual penalty threshold.","No accepted-output or earned-progress data is supplied."],
3360000,"Timekeeper cost in sample","Staffing plan and role mix")
finding("DEMO-05","A repeated invoice copy is excluded once","validated","low",["alder"],
"The June Alder invoice appears twice in the export; one 140400.00 copy is explicitly excluded from selected totals.",
"The raw invoice-version total is 1260400.00. Removing the repeated copy yields 1120000.00, equal to selected allocation value in this controlled example.",
"Version selection preserves both source occurrences while preventing an inflated comparison total.",
[ev("S006","EX-ALD-2606 appears twice in S004."),
 ev("S004","DEMO-ALD-202606-COPY,EX-ALD-2606,repeated-source-copy,false",f"CSV rows {copy_start}–{copy_end}"),
 ev("S001","A repeated source copy must be retained for traceability and excluded from selected invoice totals.")],
["The duplicate is a source occurrence, not evidence that a second payment occurred."],
14040000,"Repeated copy excluded","Invoice version control")
finding("DEMO-06","Pilot equipment acceptance evidence is absent","evidence_gap","medium",["pilot"],
"The June equipment package is recorded at 5148.00, but no delivery record or final acceptance certificate is supplied.",
"The fictional agreement requires delivery support before final acceptance. The package remains in Draft state; no accepted or paid status is inferred.",
"A document-to-milestone link makes the evidence gap visible alongside the charge and its workflow state.",
[ev("S004","Equipment package EQ-PIL-06; delivery record pending"),
 ev("S001","Equipment delivery requires a delivery record before final acceptance; an invoice is not an acceptance certificate."),
 ev("S006","Its delivery record and final acceptance certificate are not included.")],
["A missing attachment does not establish that equipment was not delivered.","The sample has no asset commissioning or payment history."],
514800,"Draft equipment package","Delivery and acceptance")
finding("DEMO-07","Holiday hours have an explicit approval in the example","validated","low",["alder","cobalt","pilot"],
"Four fictional technicians record 24 hours on May 25, matching the assumed holiday-work approval.",
"The supporting approval states 24 hours at 100.00 per hour. Holiday detail totals 2400.00. This explains the calendar flag within the stated scope.",
"A holiday signal becomes useful when the application retrieves the relevant work authorization and rate basis.",
[ev("S001","Fictional approval HOL-DEMO-01 authorizes 24 craft technician hours on 2026-05-25 at the normal 100.00 hourly rate."),
 ev("S006","The fictional owner approved 24.00 craft technician hours for 2026-05-25 at 100.00 per hour, totaling 2400.00.")],
["The approval is invented for the demonstration.","No badge-event log confirms physical attendance and no payment record is present."],
240000,"Illustrative authorized holiday labor","Calendar and work authorization")

manifest=[]; documents=[]
for sid,filename in FILES.items():
    path=SAMPLES/filename
    is_csv=path.suffix==".csv"
    kind="agreement" if sid=="S001" else "invoice" if sid in {"S003","S004"} else "reference" if sid in {"S002","S005"} else "supporting"
    dtype={"S001":"agreement","S002":"staffing_plan","S003":"invoice_export","S004":"invoice_export","S005":"rate_schedule","S006":"support_register"}[sid]
    manifest.append(dict(id=sid,relative_path=filename,kind=kind,project="portfolio",filename=filename))
    csvrows=list(csv.reader(io.StringIO(TEXT[sid]))) if is_csv else []
    documents.append(dict(id=sid,source_id=sid,name=filename,title=TITLES[sid],path=f"samples/{filename}",
        type=path.suffix[1:].upper(),format=path.suffix[1:].upper(),document_type=dtype,category=kind,
        project="portfolio",project_name="Fictional sample portfolio",applicability="Fictional Alder, Cobalt and Pilot only",
        bytes=path.stat().st_size,sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        page_count=0,pages=0,sheet_count=0,sheets=[],duplicate_of=None,
        review_status="Generated and validated synthetic source",low_text_pages=[],ocr_pages=[],
        extraction_note="UTF-8 text; no scan or OCR. CSV row numbers include the header." if is_csv else "UTF-8 text with line-number locators.",
        dates="2026-01-01 through 2026-06-30",approval_evidence="Fictional example assumptions only",
        csv_rows=max(0,len(csvrows)-1),csv_columns=len(csvrows[0]) if csvrows else 0))
manifest_bytes=(json.dumps(manifest,indent=2)+"\n").encode()
(SAMPLES/"manifest.json").write_bytes(manifest_bytes)
projects=[]
for pid,pname,_,_ in PROJECTS:
    m=metric_totals(pid)
    projects.append(dict(id=pid,name=pname,value=m["gross_allocations"],value_cents=m["gross_allocations_cents"],
        rows=m["record_count"],hours=m["hours"],people=m["people"],po_count=m["po_count"],
        metrics=m,categories=cat_totals(pid),states=state_totals(pid)))
metrics=metric_totals(); weekly=weekly_rows(); roles=role_totals()

snapshot={
"schema_version":"1.0",
"meta":dict(id="public-synthetic-demo",name="Fictional portfolio demonstration",mode="demo",as_of="2026-07-02",
    period_start="2026-01-01",period_end="2026-06-30",currency="USD",
    description="Entirely fictional demonstration created from six public sample TXT/CSV files. Alder, Cobalt, Pilot, Example EPC, people, identifiers, values and findings are invented. This is not MP Materials operating data.",
    source_collection="Six generated synthetic TXT/CSV sources",date_basis="Selected invoice service month; weekly workforce subset stated separately",
    month_label="Invoice service month",latest_source_edit="2026-07-02",
    privacy="Public synthetic data. No private records were used to generate this fixture."),
"coverage":dict(files=6,unique_contents=6,pdf_files=0,workbooks=0,sheets=0,hidden_sheets=0,pdf_pages=0,unique_pdf_pages=0,
    invoice_files=2,invoice_pages=0,agreement_files=1,unique_agreement_pdfs=0,records=len(lines),
    source_columns=len(quarter["S003"][0]),blank_rows_excluded=0,all_files_reviewed=True,all_sheets_profiled=True,
    validation_status="Synthetic arithmetic and evidence locators validated",
    review_method="Deterministic generation from fictional constants. Amounts reconcile across month, project, category and workflow state. Every evidence quotation is checked against an actual sample file.",
    limits=["Six source files only; manifest and demo JSON are metadata, not additional evidence files.",
        "Two invoice CSV exports contain 18 selected invoices and one repeated copy; these are not issued invoice PDFs.",
        "No confidential, real customer or real employee data is included.",
        "No raw badge events, bank payments, production quantities or accepted progress are supplied.",
        "The twelve weekly workforce buckets cover Q2 only; the financial view spans six months."],
    csv_files=3,txt_files=3,csv_raw_invoice_line_count=191,csv_selected_invoice_line_count=181),
"metrics":metrics,
"breakdown":dict(categories=cat_totals(),monthly=monthly_rows(),projects=projects,states=state_totals(),
    monthly_by_project={pid:monthly_rows(pid) for pid,_,_,_ in PROJECTS},monthly_label="Selected invoice service month (fictional)"),
"workforce":dict(weekly=weekly,roles=roles,holiday=holiday(),daily_outliers=[],
    weekly_by_project={pid:weekly_rows(pid) for pid,_,_,_ in PROJECTS},
    roles_by_project={pid:role_totals(pid) for pid,_,_,_ in PROJECTS},
    holiday_by_project={pid:holiday(pid) for pid,_,_,_ in PROJECTS},
    daily_outliers_basis="No complete person-day or person-week ledger is supplied. Individual time outlier screening is not available in this fixture.",
    timekeeper_totals=dict(people=3,hours=560.0,cost=33600.0),
    weekly_hours_over80_count=0,max_weekly_hours=0.0,daily_hours_over24_count=0,
    outlier_screen_status="Not evaluated: aggregate role rows only",
    weekly_period_start="2026-04-06",weekly_period_end="2026-06-28",
    weekly_scope_note="Twelve Q2 reporting buckets. Weekly onsite cost totals 317000.00, a subset of six-month onsite cost 560000.00. Role totals cover the full six months."),
"findings":findings,
"invoices":invoices,
"documents":documents,
"project_mapping":[dict(po=f"DEMO-PO-{short}-{idx:03d}",project=pid,project_name=pname,status="Explicit fictional mapping",
    basis="The synthetic agreement names this project and purchase order.",
    evidence=[ev("S001",f"{pname} uses purchase order DEMO-PO-{short}-{idx:03d}.")])
    for idx,(pid,pname,_,short) in enumerate(PROJECTS,1)],
"definitions":dict(
    monetary_units="USD. Values and identifiers are fictional.",
    money_arithmetic="All reconciliations use integer cents; display values are dollar numbers.",
    gross_allocations="Selected synthetic invoice lines across every supplied workflow state. Equal to selected invoice totals by construction, not cash paid.",
    authorized="Synthetic Accepted plus Authorized line values. Authorization does not establish a payment.",
    accepted_other="Zero in this fixture: every Accepted row is also included in authorized value.",
    invoice_selected="Sum of 18 selected fictional invoice versions represented by two CSV exports.",
    invoice_versions_excluded="One repeated June Alder source copy. Excluded from selected totals without asserting duplicate payment.",
    credits="No credit notes are supplied in this synthetic example.",
    monthly="Six complete invoice service months, January to June 2026. These are not payment dates.",
    monthly_labor="Onsite craft plus site staff. The legacy schema key greenville holds fictional offsite engineering, not a real location in this demo.",
    analytical_categories="Six mutually exclusive categories derived from selected fictional invoice line descriptions.",
    hours="5879 recorded onsite craft and site staff hours over six months. Offsite service hours are excluded.",
    billable_hours="Same scope as recorded onsite hours in this fixture.",
    people="30 distinct fictional roster IDs across three projects. Not full-time equivalents or physical attendance.",
    workforce="Six-month role totals plus twelve Q2 weekly buckets. The weekly subset total is not the full-period financial total.",
    timekeepers="Three fictional part-time coverage roles. Workers per timekeeper excludes timekeepers from the numerator.",
    outliers="No complete individual-day time ledger exists. An empty outlier list means not evaluated.",
    project_mapping="Explicit project-to-PO mapping stated in the fictional agreement.",
    findings="Seven source-checked illustrative cases. Associated amounts have different meanings and must not be added into savings.",
    coverage="Six physical source files: three TXT and three CSV. 181 selected invoice-line records plus 10 repeated-copy rows and eight rate-schedule rows."),
"limitations":[
    "Every operational value, person, supplier, project, approval and finding in this fixture is fictional.",
    "Public company context is a separate, cited dataset. Fictional project facts do not describe the public company's sites.",
    "Six source files contain 18 selected invoice records and one repeated copy; they are not 19 separate invoice documents.",
    "Workflow authorization is not payment. No paid amount, recoverable saving or financial loss is established.",
    "Weekly workforce data covers Q2 only and contains aggregate role coverage, not raw attendance.",
    "No accepted output, earned progress, full individual time ledger or raw badge events are supplied.",
    "Missing evidence is a pack-coverage issue, not proof that an event or document does not exist.",
    "The agreement and approvals are fabricated demonstration documents, not real legal instruments."],
"validation":dict(status="passed",gross_source_decimal_usd="1120000.00",gross_cents=metrics["gross_allocations_cents"],
    category_cents=sum(r["value_cents"] for r in cat_totals()),monthly_cents=sum(r["cents"]["total"] for r in monthly_rows()),
    project_cents=sum(r["value_cents"] for r in projects),state_cents=sum(r["value_cents"] for r in state_totals()),
    source_rows_excluded_as_blank=[],subcent_source_rows=[],invoice_file_count=2,retained_invoice_files=2,
    invoice_count=18,invoice_version_count=19,document_count=6,finding_count=len(findings),daily_outliers=0,
    source_manifest_sha256=hashlib.sha256(manifest_bytes).hexdigest())
}
# Verify meaningful financial, evidence and period-scope invariants.
expected=112000000
assert len(lines)==181
assert sum(len(v) for v in quarter.values())==191
assert len(invoices)==19 and sum(i["selected"] for i in invoices)==18
assert metrics["gross_allocations_cents"]==expected
for key in ("category_cents","monthly_cents","project_cents","state_cents"):
    assert snapshot["validation"][key]==expected,key
assert metrics["invoice_raw_cents"]-metrics["invoice_versions_excluded_cents"]==metrics["invoice_selected_cents"]==expected
assert sum(r["cost_cents"] for r in roles)==56000000
assert sum(D(str(r["hours"])) for r in roles)==D("5879")
assert sum(D(str(r["cost"])) for r in weekly)==D("317000")
assert sum(D(str(r["hours"])) for r in weekly)==D("3327.5")
assert len(weekly)==12 and len(snapshot["breakdown"]["monthly"])==6
for i in range(12):
    assert sum(D(str(snapshot["workforce"]["weekly_by_project"][p][i]["cost"])) for p,_,_,_ in PROJECTS)==D(str(weekly[i]["cost"]))
    assert sum(D(str(snapshot["workforce"]["weekly_by_project"][p][i]["hours"])) for p,_,_,_ in PROJECTS)==D(str(weekly[i]["hours"]))
for f in findings:
    for e in f["evidence"]: assert e["quote"] in TEXT[e["source_id"]]
assert sum(r["cost"] for r in holiday_records)==2400
OUTPUT.write_text(json.dumps(snapshot,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
print(json.dumps(dict(fixture=str(OUTPUT.relative_to(ROOT)),source_files=6,selected_invoices=18,invoice_versions=19,
    selected_line_records=len(lines),findings=len(findings),months=6,weeks=12,total_usd=metrics["gross_allocations"],validation="passed"),indent=2))
