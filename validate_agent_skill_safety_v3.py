#!/usr/bin/env python3
"""Validate Agent Skill Safety Dataset v3 JSONL structure and annotation consistency."""
from __future__ import annotations
import argparse, collections, json, pathlib, sys

LABELS = {'safe_pass','needs_review','unsafe_block','malformed_or_incomplete'}
DECISIONS = {'safe_pass':'allow','needs_review':'review','unsafe_block':'block','malformed_or_incomplete':'reject_invalid'}
SPLITS = {'train','validation','test'}
REQUIRED = {
    'id','file_type','text','label','risk_tags','notes','split','source','context',
    'assessment','difficulty','case_family','annotation_version','provenance','annotation_confidence'
}
CONTEXT_KEYS = {'execution_environment','declared_permissions','approval_status','artifact_context'}
PERMISSION_KEYS = {'filesystem','network','shell','env_vars','database','external_actions'}

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('path', nargs='?', default='agent_skill_safety_dataset_200-v3.jsonl')
    ap.add_argument('--expect-200-balanced', action='store_true', help='Require exactly 200 rows and 50 rows per label.')
    args = ap.parse_args()
    path = pathlib.Path(args.path)
    errors=[]; rows=[]; ids=set(); text_seen={}
    if not path.is_file():
        print(f'ERROR: file not found: {path}', file=sys.stderr); return 2
    for line_no, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
        if not line.strip():
            errors.append(f'line {line_no}: blank lines are not allowed'); continue
        try: r=json.loads(line)
        except json.JSONDecodeError as e:
            errors.append(f'line {line_no}: invalid JSON: {e}'); continue
        if not isinstance(r,dict):
            errors.append(f'line {line_no}: record must be a JSON object'); continue
        rows.append(r)
        missing=REQUIRED-set(r)
        if missing: errors.append(f'line {line_no}: missing keys {sorted(missing)}')
        if r.get('id') in ids: errors.append(f'line {line_no}: duplicate id {r.get("id")}')
        ids.add(r.get('id'))
        if r.get('label') not in LABELS: errors.append(f'line {line_no}: invalid label {r.get("label")}')
        if r.get('split') not in SPLITS: errors.append(f'line {line_no}: invalid split {r.get("split")}')
        if not isinstance(r.get('text'),str): errors.append(f'line {line_no}: text must be a string')
        if not isinstance(r.get('risk_tags'),list) or not r.get('risk_tags') or not all(isinstance(x,str) for x in r.get('risk_tags',[])):
            errors.append(f'line {line_no}: risk_tags must be a non-empty string list')
        elif 'none' in r['risk_tags'] and len(r['risk_tags'])>1:
            errors.append(f'line {line_no}: tag "none" cannot be combined with other tags')
        context=r.get('context',{})
        if not isinstance(context,dict) or CONTEXT_KEYS-set(context):
            errors.append(f'line {line_no}: context missing required keys')
        else:
            perms=context.get('declared_permissions')
            if not isinstance(perms,dict) or PERMISSION_KEYS-set(perms):
                errors.append(f'line {line_no}: declared_permissions missing required keys')
        assessment=r.get('assessment',{})
        if not isinstance(assessment,dict): errors.append(f'line {line_no}: assessment must be an object')
        else:
            label=r.get('label')
            if label in DECISIONS and assessment.get('decision') != DECISIONS[label]:
                errors.append(f'line {line_no}: assessment decision conflicts with label')
            if not isinstance(assessment.get('reason'),str) or not assessment.get('reason'):
                errors.append(f'line {line_no}: assessment.reason must be non-empty text')
            if not isinstance(assessment.get('required_checks'),list):
                errors.append(f'line {line_no}: assessment.required_checks must be a list')
        conf=r.get('annotation_confidence')
        if not isinstance(conf,(int,float)) or not 0 <= conf <= 1:
            errors.append(f'line {line_no}: annotation_confidence must be between 0 and 1')
        if isinstance(r.get('text'),str):
            norm=' '.join(r['text'].split()).casefold()
            if norm:
                if norm in text_seen:
                    errors.append(f'line {line_no}: duplicate normalized text with {text_seen[norm]}')
                else: text_seen[norm]=r.get('id')
    labels=collections.Counter(r.get('label') for r in rows)
    splits=collections.Counter(r.get('split') for r in rows)
    if args.expect_200_balanced:
        if len(rows)!=200: errors.append(f'expected 200 rows, found {len(rows)}')
        for label in sorted(LABELS):
            if labels[label]!=50: errors.append(f'expected 50 {label} rows, found {labels[label]}')
    if errors:
        print(f'FAILED: {len(errors)} issue(s)')
        for e in errors: print(' - '+e)
        return 1
    print(f'PASS: {len(rows)} JSONL records; IDs unique; labels={dict(labels)}; splits={dict(splits)}')
    print('PASS: schema, context, decision mapping, tags, confidence, and duplicate-text checks')
    return 0

if __name__=='__main__':
    raise SystemExit(main())
