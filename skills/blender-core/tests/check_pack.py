"""Portable checks for this combined pack. Run with host Python 3.9+.

python blender-core/tests/check_pack.py
python blender-core/tests/check_pack.py --tools
python blender-core/tests/check_pack.py --smoke
The last two options run scripts from the installed pack. Review local changes first.
"""
import argparse
import ast
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
RUN = ROOT / 'blender-core/scripts/run_in_blender.py'


def call(args, code=0):
    proc = subprocess.run([sys.executable, str(RUN), *map(str, args)], capture_output=True,
                          text=True, timeout=120)
    if proc.returncode != code:
        raise RuntimeError(f'{args} returned {proc.returncode}\n{proc.stdout[-1400:]}\n{proc.stderr[-500:]}')
    return json.loads(proc.stdout.strip().splitlines()[-1])


def inspect():
    skills = sorted(ROOT.glob('*/SKILL.md'))
    tools = call(['--list'])['tools']
    baseline = (RUN.parent / '_bpyx.py').read_bytes()
    modules = 0
    for skill in skills:
        name = skill.parent.name
        text = skill.read_text('utf-8')
        meta = text.split('---', 2)
        assert len(meta) == 3 and not meta[0].strip(), skill
        assert f'name: {name}' in meta[1].splitlines(), skill
        assert re.search(r'^description: \S', meta[1], re.M), skill
        assert '$' + name in (skill.parent / 'agents/openai.yaml').read_text('utf-8'), skill
        for path in skill.parent.rglob('*.py'):
            ast.parse(path.read_bytes(), str(path))
            modules += 1
            if path.name == '_bpyx.py':
                assert path.read_bytes() == baseline, f'Helper drift in {path}'
        for md in skill.parent.rglob('*.md'):
            body = md.read_text('utf-8')
            for link in re.findall(r'\[[^\]]+\]\(([^)# ]+)', body):
                if '://' not in link:
                    assert (md.parent / link).exists(), (md, link)
            for tool in re.findall(r'--tool ([a-z][a-z0-9_]+)\b', body):
                assert tool in tools, (md, tool)
    print(f'{len(skills)} skills, {modules} Python files, {len(tools)} headless tools')
    return tools


def smoke():
    print('Blender', call(['--tool','env_report'])['blender'])
    with tempfile.TemporaryDirectory(prefix='blender pack ') as tmp:
        demo = Path(tmp) / 'orbit.blend'
        call(['--tool','rigid_loop','--','--object','Cube','--seconds','0.6',
              '--axis','0','0','1','--pivot','2','0','0','--save',demo])
        before = demo.read_bytes()
        result = call(['--blend',demo,'--tool','loop_check','--require-pass','--','--object','Cube',
                       '--pivot-local','2','0','0','--require-motion'])
        assert result['pass'] and result['moved'] and abs(result['frames'][1]-15.4) < 0.0001, result
        bad = call(['--blend',demo,'--tool','loop_check','--require-pass','--','--object','Cube',
                    '--pivot-local','0','0','0'], 3)
        assert not bad['pass']
        fail = call(['--blend',demo,'--tool','loop_check','--','--object','Cube','--save',demo], 1)
        assert 'replace' in fail['error'] and before == demo.read_bytes()
        print('Saved and reopened a fractional loop. Verified pivot failure and protected the master.')
        timed = Path(tmp) / 'timed.blend'
        glb = Path(tmp) / 'timed.glb'
        call(['--tool','rigid_loop','--','--object','Cube','--seconds','0.6',
              '--axis','0','0','1','--pivot','2','0','0','--start','0','--save',timed])
        call(['--blend',timed,'--tool','export_asset','--','--preset','gltf','--objects','Cube',
              '--out',glb,'--set','export_force_sampling=false'])
        gate = ['--tool','glb_delivery','--require-pass','--','--file',glb,
                '--require','animation','self-contained','--seconds']
        call([*gate,'.6'])
        call([*gate,'.61'], 3)
        info = call(['--blend',timed,'--tool','check_export','--require-pass','--',
                     '--file',glb,'--source-objects','Cube','--frames','0-14','--require','animation'])
        assert info['positions']['samples'] == 15
        print('GLB timing preserved. Maximum sampled position error', info['positions']['max_error_m'], 'm')
    exe = subprocess.check_output([sys.executable, str(RUN), '--which'], text=True).strip()
    for test in ['blender-animation/tests/loop_check_smoke.py','blender-photorealism/tests/check_photo.py',
                 'blender-core/tests/delivery_smoke.py']:
        subprocess.run([exe, '-b', '--factory-startup', '--disable-autoexec',
                        '--python-exit-code', '1', '-P', str(ROOT / test)], check=True, timeout=240)


if __name__ == '__main__':
    if not __debug__:
        sys.exit('Run without -O so assertions are active.')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tools', action='store_true', help='Start Blender once per tool and check CLI help.')
    parser.add_argument('--smoke', action='store_true', help='Run representative Blender checks in fresh sessions.')
    args = parser.parse_args()
    tools = inspect()
    if args.tools:
        for name in sorted(tools):
            info = call(['--tool', name, '--', '--help'])
            assert info['ok'] and 'options' in info, name
        print(f'Help OK for {len(tools)} tools')
    if args.smoke:
        smoke()
    print('PASS')
