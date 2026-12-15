#!/usr/bin/env python3
"""Read-only national v2 build/quality gate. Suggests one next action; never builds or publishes."""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import sqlite3
import sys
import zlib

# Reuse the production-independent tools, not copies of their algorithms.
BUILDER = Path(__file__).resolve().parents[1] / 'VEXA_MAP' / 'VEXA_MAP_Builder'
sys.path.append(str(BUILDER))
import national_plan158 as planner
import map_quality159 as regional
import interregional_quality160 as interregional

SCHEMA = 'vexa.unified-map-pipeline.v1'
GROUPS = ('tiles', 'addresses', 'routes', 'entrances', 'road_objects')
EXPECTED = (ValueError, RuntimeError, OSError, sqlite3.Error, TypeError, KeyError,
            AttributeError, IndexError, OverflowError, RecursionError, EOFError, zlib.error)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def load_config(path):
    cfg = planner.read_json(Path(path))
    require(isinstance(cfg, dict) and set(cfg) == {'schema', 'plan_file', 'quality_cases', 'interregional_config'}, 'Pipeline configuration fields')
    require(cfg['schema'] == SCHEMA, 'Pipeline schema mismatch')
    require(isinstance(cfg['plan_file'], str) and cfg['plan_file'], 'Specify plan_file')
    cases = cfg['quality_cases']
    require(isinstance(cases, dict) and set(cases) == set(planner.ORDER), 'Require eight quality case references (null if not supplied)')
    require(all(v is None or isinstance(v, str) and v for v in cases.values()), 'Invalid quality case reference')
    require(cfg['interregional_config'] is None or isinstance(cfg['interregional_config'], str) and cfg['interregional_config'], 'Invalid interregional reference')
    return cfg


def budget_ok(plan):
    return (plan['workspace_bytes'] + plan['reserve_gib'] * planner.GIB <= plan['budget_gib'] * planner.GIB
            and plan['disk_free_bytes'] >= plan['reserve_gib'] * planner.GIB)


def result_entry(root, archive, row, state):
    result = row['result']
    dest = root if result['location'] == 'workspace' else archive
    require(dest is not None, 'Archive root missing')
    path = planner.local_path(dest, result['mbtiles'])
    receipt_path = planner.local_path(dest, (path.parent / 'build_report.json').relative_to(dest).as_posix())
    receipt = planner.read_json(receipt_path)
    expected = receipt['sha256']
    require(isinstance(expected, str) and planner.SHA.fullmatch(expected), 'Invalid receipt SHA-256')
    require(expected == state.get('verified_result_sha256'), 'Result receipt changed after planning')
    return {'region': planner.REGIONS[row['id']][2], 'path': str(path), 'sha256': expected}


def bind_national_config(path, entries):
    """Never pass arbitrary package paths from the separate route-case config to audit."""
    cfg = interregional.load_config(path)
    require(cfg['scope'] == 'national', 'National scope required')
    expected = {r['region']: r for r in entries}
    require(set(expected) == {r['region'] for r in cfg['packages']}, 'Different district set')
    for r in cfg['packages']:
        actual = expected[r['region']]
        require(os.path.normcase(os.path.abspath(r['path'])) == os.path.normcase(os.path.abspath(actual['path']))
                and r['sha256'] == actual['sha256'], 'Interregional path/hash differs from verified result: ' + r['region'])
    require(all(c['compare_reference'] for c in cfg['cases']), 'All national cases must compare reference routing')
    # Use only the already verified path list; route cases and snapshot are the reviewed config.
    return dict(cfg, packages=[dict(r) for r in entries])


def run(root, cfg, *, archive_root=None, verify=False, regional_timeout=300, national_timeout=900):
    root = planner.safe_root(root)
    archive = planner.safe_root(archive_root) if archive_root else None
    plan_cfg = planner.config(planner.local_path(root, cfg['plan_file']))
    # Validate all referenced control-file paths before heavy scans, even if not yet used.
    case_paths = {rid: planner.local_path(root, value) if value else None for rid, value in cfg['quality_cases'].items()}
    national_path = planner.local_path(root, cfg['interregional_config']) if cfg['interregional_config'] else None
    require(type(regional_timeout) is int and 1 <= regional_timeout <= 3600 and type(national_timeout) is int and 1 <= national_timeout <= 3600, 'Audit timeout 1..3600 seconds')
    plan = planner.plan(root, plan_cfg, archive_root=archive, verify=verify)
    command = plan.pop('next_builder_argv', None)
    report = {'schema': SCHEMA, 'read_only': True, 'plan': plan, 'regional_reviews': [],
              'interregional_review': None, 'quality_verified_packages': [], 'next_builder_argv': None, 'next_region': None,
              'ready_for_manual_review': False, 'production_approved': False,
              'national_routing_certified': False, 'coverage_verified': False,
              'hard_disk_quota': False}
    stamps = {}
    entries = []

    def finish(action, region=None, reason=None, argv=None):
        # Recheck the previously audited bytes' identity and disk inventory before
        # suggesting the next step. This is not a lock or a filesystem quota.
        for path, before in stamps.items():
            require(regional.stamp(path) == before, 'Map changed during pipeline: ' + path.name)
        used, pending = planner.inventory(root)
        free = planner.shutil.disk_usage(root).free
        report['final_workspace_bytes'] = used
        report['final_disk_free_bytes'] = free
        report['final_pending_paths'] = pending
        if pending:
            action, reason, argv = 'inspect_staging', 'Unresolved staging paths', None
        elif used + plan['reserve_gib']*planner.GIB > plan['budget_gib']*planner.GIB or free < plan['reserve_gib']*planner.GIB:
            action, reason, argv = 'free_space', 'Budget or physical reserve exhausted', None
        elif argv is not None:
            allowance = min(plan['budget_gib']*planner.GIB-used-plan['reserve_gib']*planner.GIB,
                            free-plan['reserve_gib']*planner.GIB)
            if allowance // planner.GIB < plan['allowed_growth_bytes'] // planner.GIB:
                action, reason, argv = 'recheck_plan', 'Allowed growth decreased; rerun immediately before build', None
        report.update(next_action=action, next_region=region, next_builder_argv=argv,
                      reason=reason, ready_for_manual_review=action == 'manual_acceptance_review')
        return report

    if plan['pending_paths']:
        return finish('inspect_staging', reason='Unresolved staging paths')
    if not budget_ok(plan):
        return finish('free_space', reason='Budget or physical reserve exhausted')
    if not verify:
        return finish('verify_plan', region=plan['next_region'], reason='Run --verify for hashes and quality gates')
    if plan_cfg['snapshot_label'] == 'SET_REVIEWED_SOURCE_SNAPSHOT':
        return finish('review_source_snapshot', reason='Set the reviewed common source label')

    for row, state in zip(plan_cfg['regions'], plan['regions']):
        rid = row['id']
        if state['status'] != 'local_package_verified':
            if state['status'] == 'ready' and plan['next_region'] == rid and command:
                # Earlier quality reviews may take minutes. Rehash the next
                # inputs immediately before handing out a manual build command.
                try:
                    for field in ('pbf', 'mbtiles'):
                        source = planner.local_path(root, row[field])
                        require(planner.fingerprint(source) == row[field+'_sha256'], 'Next input changed: '+field)
                    planner.check_base(planner.local_path(root, row['mbtiles']), rid)
                except EXPECTED as exc:
                    return finish('resolve_plan', rid, str(exc))
                return finish('build_next', rid, argv=command)
            return finish('resolve_plan', rid, '; '.join(state['reasons']) or state['status'])
        try:
            entry = result_entry(root, archive, row, state)
            path = Path(entry['path'])
            before = regional.stamp(path)
            require(before[:2] not in {s[:2] for s in stamps.values()}, 'Duplicate physical result file')
            stamps[path] = before
            path_cases = case_paths[rid]
            cases = regional.load_cases(path_cases) if path_cases else None
            review = regional.audit(path, entry['region'], entry['sha256'], cases, regional_timeout)
            require(review.get('region') == entry['region'] and review.get('sha256') == entry['sha256'], 'Quality result identity mismatch')
            report['regional_reviews'].append(review)
            if not review['ok']:
                return finish('repair_regional_quality', rid, 'Regional checks failed')
            if not cases or not all(cases.get(k) for k in GROUPS) or not review['reviewed_case_groups_present']:
                return finish('supply_regional_cases', rid, 'All five reviewed case groups required before advancing')
            if len(review['cases']) != sum(len(cases[k]) for k in GROUPS) or not all(c['ok'] for c in review['cases']):
                return finish('repair_regional_quality', rid, 'Incomplete or failed reviewed cases')
            entries.append(entry)
            report['quality_verified_packages'].append(dict(entry))
        except EXPECTED as exc:
            return finish('repair_regional_quality', rid, str(exc))

    if national_path is None:
        return finish('prepare_interregional_review', reason='Supply reviewed national snapshot and control routes; marking must be performed separately')
    try:
        cfg160 = bind_national_config(national_path, entries)
        review = interregional.audit(cfg160, national_timeout)
        report['interregional_review'] = review
        if not (review['ok'] and review['all_selected_districts_have_reviewed_endpoints'] and len(review['pairs']) == 28
                and len(review['cases']) == len(cfg160['cases']) and all(c['ok'] and c['reference_checked'] for c in review['cases'])):
            return finish('repair_interregional_quality', reason='National pair or route checks incomplete/failed')
        require({(p['region'], p['sha256']) for p in review['packages']} == {(p['region'], p['sha256']) for p in entries}, 'Interregional result identity mismatch')
    except EXPECTED as exc:
        return finish('repair_interregional_quality', reason=str(exc))
    return finish('manual_acceptance_review', reason='Local v2 checks passed; real coverage, visual/device tests and release approval remain separate')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', required=True, type=Path)
    p.add_argument('--config', required=True, type=Path)
    p.add_argument('--archive-root', type=Path)
    p.add_argument('--verify', action='store_true')
    p.add_argument('--regional-timeout', type=int, default=300)
    p.add_argument('--national-timeout', type=int, default=900)
    a = p.parse_args()
    try:
        r = run(a.root, load_config(a.config), archive_root=a.archive_root, verify=a.verify,
                regional_timeout=a.regional_timeout, national_timeout=a.national_timeout)
    except EXPECTED as exc:
        r = {'schema': SCHEMA, 'read_only': True, 'next_action': 'rejected', 'reason': str(exc),
             'ready_for_manual_review': False, 'production_approved': False, 'national_routing_certified': False}
    print(json.dumps(r, ensure_ascii=False, indent=2))
    raise SystemExit(0 if r['next_action'] in ('verify_plan', 'build_next', 'manual_acceptance_review') else 2)


if __name__ == '__main__':
    main()
