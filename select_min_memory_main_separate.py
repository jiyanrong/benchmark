#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Select MAIN-experiment minimum-memory configurations; export individual comparison tables.

Run from HH_Comparison root:
    python select_min_memory_main_separate.py

No third-party packages are required. Original Grid CSV files are read-only.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import re
import sys
import zipfile
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / 'results'
OUT = RESULTS / 'MinMemory_Main_Separate'
PER_SKETCH = OUT / 'BySketch'
PER_ENV = OUT / 'ByEnvironment'
SCENARIOS = {'Main': (Decimal('0.90'), Decimal('0.05'))}
SKETCHES = ('HeavyLocker', 'Elastic', 'WavingSketch', 'SpaceSaving')
MEMORIES = (16, 32, 64)
PHIS = ('0.001', '0.003', '0.005')
PATTERN = re.compile(
    r'^GRID_(?P<method>HEAVYLOCKER|ELASTIC|WAVING|SS)_(?P<dataset>.+?)_'
    r'(?P<budget>16|32|64)KB_phi(?P<phi>0\.\d+)'
    r'(?:_seed(?P<seed>\d+))?_results\.csv$', re.IGNORECASE
)
PREFIX = {'HEAVYLOCKER':'HeavyLocker','ELASTIC':'Elastic',
          'WAVING':'WavingSketch','SS':'SpaceSaving'}

# Store actual original CSV values unmodified in exported columns.
COMMON_FIELDS = (
    'scenario','sketch','dataset','budget_kb','phi','status',
    'f1_requirement','are_requirement','memory_bytes_derived','memory_kb_derived',
    'parameters_original','precision','recall','f1','aae','are',
    'insert_mpps','hh_query_ms','feasible_candidates','total_candidates',
    'source_file','source_line','source_sha256',
)
RAW_PARAMS = {
    'HeavyLocker': ('bucket_num','depth','hashnum','lock_thre'),
    'Elastic': ('bucket_num',),
    'WavingSketch': ('bucket_num',),
    'SpaceSaving': ('k',),
}


def decimal(text, *, required=False):
    if text is None or str(text).strip() == '':
        if required:
            raise ValueError('Required numeric field is blank')
        return None
    try:
        val = Decimal(str(text).strip())
    except InvalidOperation as exc:
        raise ValueError(f'Invalid numeric field {text!r}') from exc
    if not val.is_finite():
        raise ValueError(f'Nonfinite numeric field {text!r}')
    return val


def integer(text, name):
    val = decimal(text, required=True)
    if val != val.to_integral_value():
        raise ValueError(f'{name} must be integer, received {text!r}')
    return int(val)


def memory_bytes(sketch, row):
    if sketch in ('HeavyLocker','WavingSketch'):
        return integer(row['memory_bytes'], 'memory_bytes')
    if sketch == 'Elastic':
        # Hash object is outside Elastic's object_bytes and accounts for 4 bytes
        # in the prior project's logical memory accounting. light_bytes is
        # already included in object_bytes; NEVER add light_bytes again.
        return integer(row['object_bytes'], 'object_bytes') + 4
    if sketch == 'SpaceSaving':
        # Conservative *logical* memory model previously validated in project.
        # Not a measurement of malloc metadata or actual RSS.
        k = integer(row['k'], 'k')
        return 216 + 64*k + 16*((4*k)//3)
    raise ValueError(sketch)


def original_parameters(sketch, row):
    keys = RAW_PARAMS[sketch]
    return json.dumps({k:row[k] for k in keys}, ensure_ascii=False,
                      separators=(',', ':'))


def parse_filename(path, sketch):
    m = PATTERN.fullmatch(path.name)
    if not m:
        raise ValueError(f'Unrecognized filename: {path}')
    name = PREFIX[m['method'].upper()]
    if name != sketch:
        raise ValueError(f'Sketch-folder mismatch: {path}')
    budget = int(m['budget'])
    phi = str(decimal(m['phi'], required=True))
    if phi not in PHIS:
        raise ValueError(f'Unexpected phi {phi}: {path}')
    seed = m['seed']
    if sketch == 'SpaceSaving' and seed is not None:
        raise ValueError(f'Unexpected SpaceSaving seed: {path}')
    if sketch != 'SpaceSaving' and seed != '13':
        raise ValueError(f'Unexpected seed (expected 13): {path}')
    return m['dataset'], budget, phi


def rank(candidate):
    # Choose smallest logical memory, then larger F1, then smaller ARE;
    # exact original CSV physical order as deterministic final tie-breaker.
    return (candidate['mem'], -candidate['f1'], candidate['are'],
            candidate['source_file'], candidate['source_line'])


def collect():
    all_groups = {}
    global_count = 0
    for sketch in SKETCHES:
        folder = RESULTS / sketch / 'Grid'
        if not folder.is_dir():
            raise FileNotFoundError(f'Missing Grid folder: {folder}')
        files = sorted(folder.glob('*_results.csv'))
        if len(files) != 135:
            raise ValueError(f'{sketch}: found {len(files)} Grid CSVs, expected 135')
        groups = {}
        rows_count = 0
        for path in files:
            dataset, budget, phi = parse_filename(path, sketch)
            key = (sketch,dataset,budget,phi)
            if key in groups:
                raise ValueError(f'Duplicate Grid condition: {key}')
            # File content hashed for provenance; no edits made.
            raw = path.read_bytes()
            sha = hashlib.sha256(raw).hexdigest()
            group = {'total':0, 'feasible':{s:0 for s in SCENARIOS},
                     'best':{s:None for s in SCENARIOS}, 'sha':sha}
            with path.open('r',encoding='utf-8-sig',newline='') as stream:
                reader = csv.DictReader(stream)
                header = set(reader.fieldnames or ())
                # HeavyLocker writes F1/AAE/ARE with capitalized headers.
                # Preserve every original cell value without changing source files.
                f1_col = 'F1' if sketch == 'HeavyLocker' else 'f1'
                aae_col = 'AAE' if sketch == 'HeavyLocker' else 'aae'
                are_col = 'ARE' if sketch == 'HeavyLocker' else 'are'
                required = set(RAW_PARAMS[sketch]) | {
                    'precision', 'recall', aae_col, are_col,
                    'insert_mpps', 'hh_query_ms', f1_col,
                }
                if sketch in ('HeavyLocker','WavingSketch'):
                    required.add('memory_bytes')
                if sketch=='Elastic':
                    required.add('object_bytes')
                if not required.issubset(header):
                    raise ValueError(f'Missing columns {sorted(required-header)}: {path}')
                for source_line,row in enumerate(reader,start=2):
                    if not any((v or '').strip() for v in row.values() if isinstance(v,str)):
                        continue
                    if None in row:
                        raise ValueError(f'Extra CSV columns {path}:{source_line}')
                    f1=decimal(row.get(f1_col),required=True)
                    are=decimal(row.get(are_col))
                    mem=memory_bytes(sketch,row)
                    if mem<0 or mem>budget*1024:
                        raise ValueError(f'Invalid memory {mem} B for budget {budget} KB, {path}:{source_line}')
                    if f1<0 or f1>1 or (are is not None and are<0):
                        raise ValueError(f'Invalid F1/ARE {path}:{source_line}')
                    # Check file metadata where available.
                    if 'memory_kb' in row and row['memory_kb'].strip() and sketch in ('HeavyLocker','WavingSketch'):
                        if decimal(row['memory_kb'])!=budget:
                            raise ValueError(f'Budget mismatch {path}:{source_line}')
                    if 'memory_budget_kb' in row and row['memory_budget_kb'].strip():
                        if decimal(row['memory_budget_kb'])!=budget:
                            raise ValueError(f'Budget mismatch {path}:{source_line}')
                    if 'phi' in row and row['phi'].strip():
                        if decimal(row['phi'])!=decimal(phi):
                            raise ValueError(f'phi mismatch {path}:{source_line}')
                    group['total']+=1
                    rows_count+=1
                    candidate={'row':row,'f1':f1,'are':are,'mem':mem,
                               'source_file':str(path.relative_to(ROOT)).replace('\\','/'),
                               'source_line':source_line}
                    for scenario,(min_f1,max_are) in SCENARIOS.items():
                        if f1>=min_f1 and are is not None and are<=max_are:
                            group['feasible'][scenario]+=1
                            old=group['best'][scenario]
                            if old is None or rank(candidate)<rank(old):
                                group['best'][scenario]=candidate
            if group['total']==0:
                raise ValueError(f'Empty Grid CSV: {path}')
            groups[key]=group
        all_groups.update(groups)
        global_count+=rows_count
        print(f'{sketch}: {len(files)} CSV files, {rows_count} original parameter rows')
    if len(all_groups)!=540 or global_count!=218745:
        raise ValueError(f'Input size mismatch: {len(all_groups)} groups, {global_count} rows; expected 540/218745')
    # Explicitly check shared set of 135 conditions across four sketches.
    by_sketch={s:{(d,b,p) for ss,d,b,p in all_groups if ss==s} for s in SKETCHES}
    if any(by_sketch[s]!=by_sketch[SKETCHES[0]] for s in SKETCHES[1:]):
        raise ValueError('Experiment condition sets differ across sketches')
    if len(by_sketch[SKETCHES[0]])!=135:
        raise ValueError('Unexpected number of experiment conditions')
    return all_groups


def output_rows(groups, scenario):
    result=[]
    req_f1,req_are=SCENARIOS[scenario]
    for (sketch,dataset,budget,phi),group in sorted(
        groups.items(),key=lambda item:(SKETCHES.index(item[0][0]),
        item[0][2],Decimal(item[0][3]),item[0][1])):
        candidate=group['best'][scenario]
        r={name:'' for name in COMMON_FIELDS}
        r.update(scenario=scenario,sketch=sketch,dataset=dataset,
                 budget_kb=str(budget),phi=phi,
                 status='Feasible' if candidate else 'Infeasible',
                 f1_requirement=str(req_f1),are_requirement=str(req_are),
                 feasible_candidates=str(group['feasible'][scenario]),
                 total_candidates=str(group['total']))
        if candidate:
            row=candidate['row']
            r.update(memory_bytes_derived=str(candidate['mem']),
                     memory_kb_derived=str(Decimal(candidate['mem'])/Decimal(1024)),
                     parameters_original=original_parameters(sketch,row),
                     precision=row['precision'],recall=row['recall'],
                     f1=row['F1' if sketch=='HeavyLocker' else 'f1'],
                     aae=row['AAE' if sketch=='HeavyLocker' else 'aae'],
                     are=row['ARE' if sketch=='HeavyLocker' else 'are'],
                     insert_mpps=row['insert_mpps'],
                     hh_query_ms=row['hh_query_ms'],
                     source_file=candidate['source_file'],
                     source_line=str(candidate['source_line']),
                     source_sha256=group['sha'])
        result.append(r)
    return result


def write_csv(path,rows):
    with path.open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=COMMON_FIELDS)
        w.writeheader()
        w.writerows(rows)


# Minimal, fully portable XLSX writer using built-in Python standard library.
# Store ALL original values as Excel text so 15+ digit metric precision is not
# rounded by Excel, consistent with the pre-existing strict exporter.
def excel_column(n):
    ans=''
    while n:
        n,rem=divmod(n-1,26)
        ans=chr(65+rem)+ans
    return ans


def xml_t(s):
    s=str(s)
    return xml_escape(''.join(ch for ch in s if ch in ('\t','\n','\r') or ord(ch)>=32))


def make_sheet_xml(rows):
    parts=['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
           '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">',
           '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>',
           '<cols>']
    for i,col in enumerate(COMMON_FIELDS,1):
        width = 48 if col=='parameters_original' else 52 if col=='source_file' else 24 if col=='source_sha256' else 19
        parts.append(f'<col min="{i}" max="{i}" width="{width}" customWidth="1"/>')
    parts.append('</cols><sheetData>')
    for idx, values in enumerate([list(COMMON_FIELDS)]+[[row[f] for f in COMMON_FIELDS] for row in rows],1):
        parts.append(f'<row r="{idx}">')
        for j,v in enumerate(values,1):
            if v is None or v=='':
                continue
            cell=f'{excel_column(j)}{idx}'
            style=' s="1"' if idx==1 else ''
            parts.append(f'<c r="{cell}" t="inlineStr"{style}><is><t>{xml_t(v)}</t></is></c>')
        parts.append('</row>')
    parts.append('</sheetData><autoFilter ref="A1:'+excel_column(len(COMMON_FIELDS))+str(len(rows)+1)+'"/></worksheet>')
    return ''.join(parts)


def write_xlsx(path, sheets):
    if not sheets:
        raise ValueError('Excel cannot have zero worksheets')
    for name, subset in sheets:
        if not subset:
            raise ValueError(f'Empty worksheet: {name}')
        if len(name)>31:
            raise ValueError(f'Worksheet name too long: {name}')
    types='''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'''
    types+=''.join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' for i in range(1,len(sheets)+1))
    types+='</Types>'
    workbook='<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
    workbook+=''.join(f'<sheet name="{xml_t(name)}" sheetId="{i}" r:id="rId{i}"/>' for i,(name,_) in enumerate(sheets,1))
    workbook+='</sheets></workbook>'
    rels='<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    rels+=''.join(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in range(1,len(sheets)+1))
    rels+='</Relationships>'
    # Spreadsheet markup styles, header fill + bold font.
    styles='''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font></fonts>
<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FF243B53"/><bgColor indexed="64"/></patternFill></fill></fills>
<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>
<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
<cellXfs count="2"><xf numFmtId="49" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/><xf numFmtId="49" fontId="1" fillId="2" borderId="0" xfId="0" applyFill="1" applyFont="1" applyNumberFormat="1"/></cellXfs>
</styleSheet>'''
    root_rels='''<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>'''
    with zipfile.ZipFile(path,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        z.writestr('[Content_Types].xml',types)
        z.writestr('_rels/.rels',root_rels)
        z.writestr('xl/workbook.xml',workbook)
        z.writestr('xl/_rels/workbook.xml.rels',rels)
        z.writestr('xl/styles.xml',styles)
        for i,(_,subset) in enumerate(sheets,1):
            z.writestr(f'xl/worksheets/sheet{i}.xml',make_sheet_xml(subset))
    # Basic XLSX structural verification.
    with zipfile.ZipFile(path) as z:
        if z.testzip() is not None:
            raise ValueError(f'Corrupt xlsx output: {path}')
        assert len([n for n in z.namelist() if n.startswith('xl/worksheets/sheet')])==len(sheets)


def main():
    print('Read-only scan of original Grid CSV files ...', flush=True)
    groups=collect()
    expected_main={'HeavyLocker':121,'Elastic':135,'WavingSketch':135,'SpaceSaving':51}
    for sketch,expected in expected_main.items():
        actual=sum(groups[k]['best']['Main'] is not None for k in groups if k[0]==sketch)
        if actual!=expected:
            raise ValueError(f'{sketch}: main feasibility count {actual}, expected {expected}. Check source CSVs.')
    rows=output_rows(groups,'Main')
    if len(rows)!=540:
        raise ValueError(f'Expected 540 output conditions; got {len(rows)}')
    # Avoid overwriting the prior three-scenario results.
    PER_SKETCH.mkdir(parents=True,exist_ok=True)
    PER_ENV.mkdir(parents=True,exist_ok=True)
    write_csv(OUT/'MinMemory_Main_All.csv',rows)
    for sketch in SKETCHES:
        sketch_rows=[r for r in rows if r['sketch']==sketch]
        print(f'{sketch}: {sum(r["status"]=="Feasible" for r in sketch_rows)}/135 feasible')
        for budget in MEMORIES:
            for phi in PHIS:
                part=[r for r in sketch_rows if r['budget_kb']==str(budget) and r['phi']==phi]
                assert len(part)==15, (sketch,budget,phi,len(part))
                stem=f'{sketch}_{budget}KB_phi{phi}'
                write_csv(PER_SKETCH/(stem+'.csv'),part)
                write_xlsx(PER_SKETCH/(stem+'.xlsx'), [('Optimal',part)])
    for budget in MEMORIES:
        for phi in PHIS:
            part=[r for r in rows if r['budget_kb']==str(budget) and r['phi']==phi]
            assert len(part)==60, (budget,phi,len(part))
            # One sheet contains all 4 sketches x 15 datasets,
            # and four additional tabs make side-by-side browsing easier.
            sheets=[('AllSketches',sorted(part,key=lambda r:(r['dataset'],SKETCHES.index(r['sketch']))))]
            sheets.extend((sketch,[r for r in part if r['sketch']==sketch]) for sketch in SKETCHES)
            stem=f'AllSketches_{budget}KB_phi{phi}'
            write_csv(PER_ENV/(stem+'.csv'),sheets[0][1])
            write_xlsx(PER_ENV/(stem+'.xlsx'),sheets)
    print('\nDone: MAIN ONLY (F1 >= 0.90, ARE <= 0.05).')
    print('BySketch: 36 CSV + 36 XLSX, each 15 dataset records')
    print('ByEnvironment: 9 CSV + 9 XLSX, each 60 records (4 sketches x 15 datasets)')
    print('Combined: MinMemory_Main_All.csv, 540 experiment-condition records')
    print('Destination:',OUT)
    print('Source Grid CSVs and prior result folders are unchanged.')
    print('Original metric/parameter values are copied verbatim; only logical memory is derived.')

if __name__=='__main__':
    try:
        main()
    except Exception as e:
        print(f'ERROR: {e}', file=sys.stderr)
        sys.exit(1)
