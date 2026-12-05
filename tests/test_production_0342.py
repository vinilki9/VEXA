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

def test_ci_builds_before_explicit_manual_production_deploy():
    jobs = yaml.safe_load(read('.github/workflows/deploy.yml'))['jobs']
    ci_steps = jobs['ci']['steps']
    labels = [x.get('name', '') for x in ci_steps]
    assert labels.index('Backend tests') < labels.index('Build Docker images on GitHub runner') < labels.index('Fresh PostgreSQL migrations and service smoke test') < labels.index('Package tested Docker images') < labels.index('Upload tested Docker images')

    deploy = jobs['deploy-production']
    assert deploy['needs'] == 'ci'
    assert "github.event_name == 'push'" in deploy['if']
    assert "workflow_dispatch" in deploy['if']
    assert "inputs.deploy_production" in deploy['if']
    assert "github.event_name == 'pull_request'" not in deploy['if']
    assert deploy['environment'] == 'production'
    deploy_steps = deploy['steps']
    assert any(step.get('name') == 'Download tested Docker images' for step in deploy_steps)
    deploy_run = next(step['run'] for step in deploy_steps if step.get('name') == 'Transfer images and deploy to VPS')
    assert '/opt/vexa-deploy/deploy.sh' in deploy_run
    assert '/opt/vexa-deploy/backup.sh' in deploy_run or 'test -x /opt/vexa-deploy/backup.sh' in deploy_run
    assert 'df -Pk /var/lib/docker' in deploy_run
    assert 'docker load -i "$archive"' in deploy_run
    assert 'scp' in deploy_run
    assert 'vexa-deploy' in deploy_run
    assert 'docker save' not in deploy_run
    assert any(step.get('name') == 'Post-deploy health verification' for step in deploy_steps)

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
