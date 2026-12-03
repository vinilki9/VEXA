from pathlib import Path
import subprocess
import yaml

ROOT = Path(__file__).resolve().parents[1]
def read(path): return (ROOT / path).read_text()

def test_immutable_images_and_health():
    s = yaml.safe_load(read('infrastructure/compose.production.yml'))['services']
    assert s['api']['image'] == s['migrate']['image'] == s['dispatch_worker']['image']
    for k in ('api','dispatcher','platform_admin','vexa_map','dispatch_worker'):
        assert '${VEXA_IMAGE_TAG' in s[k]['image'] and s[k]['healthcheck']
    assert all(s[k].get('logging') for k in s)

def test_ci_builds_and_tests_before_manual_production_transfer():
    workflow = yaml.safe_load(read('.github/workflows/deploy.yml'))
    jobs = workflow['jobs']
    ci = jobs['ci']['steps']
    labels = [x.get('name','') for x in ci]
    assert labels.index('Backend tests') < labels.index('Build Docker images on GitHub runner') < labels.index('Fresh PostgreSQL migrations and service smoke test')
    assert 'docker save' in ci[labels.index('Package tested Docker images')]['run']
    assert ci[labels.index('Upload tested Docker images')]['uses'] == 'actions/upload-artifact@v4'

    deploy = jobs['deploy-production']
    assert deploy['needs'] == 'ci'
    assert "github.event_name == 'workflow_dispatch'" in deploy['if']
    assert 'inputs.deploy_production' in deploy['if']
    deploy_steps = deploy['steps']
    deploy_labels = [x.get('name','') for x in deploy_steps]
    transfer = deploy_steps[deploy_labels.index('Transfer tested images and deploy')]['run']
    assert 'docker load' in transfer and 'docker save' in transfer
    assert '/opt/vexa-deploy/deploy_vps.sh' in transfer

def test_deploy_backup_before_migration_no_local_build():
    s=read('tools/deploy_vps.sh')
    assert 'compose "$TARGET" build' not in s
    assert s.index('bash "$BASE/backup.sh"') < s.index('run --rm --no-deps migrate')
    assert '$before == "$after"' in s and 'down --volumes' not in s
    assert 'state/current' in read('infrastructure/vexa-backup.service')

def test_sms_and_secrets_private():
    s=yaml.safe_load(read('infrastructure/compose.production.yml'))['services']
    assert s['api']['environment']['SMS_AERO_API_KEY']=='${SMS_AERO_API_KEY:-}'
    assert s['api']['environment']['LEGAL_DISPATCH_ENFORCEMENT']=='true'
    assert set(k for k,v in s.items() if v.get('ports'))=={'gateway'}

def test_shell_syntax():
    for p in (ROOT/'tools').glob('*.sh'):
        subprocess.run(['bash','-n',str(p)],check=True)

def test_restore_targets_new_database():
    s=read('tools/restore_test.sh')
    assert 'vexa_restore_test_' in s and 'createdb' in s
    assert 'dropdb' not in s and 'pg_restore --exit-on-error' in s
