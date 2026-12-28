#!/usr/bin/env python3
"""Copy a checked set of local assets to or from a USB directory."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def commit():
    return subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()


def export(args):
    bundle = args.usb.resolve() / 'amdva-transfer'
    if bundle.exists():
        raise ValueError(f'搬出先が既に存在します: {bundle}')
    subprocess.run([sys.executable, str(ROOT / 'scripts/bootstrap.py'), '--check'], check=True)
    paths = list((ROOT / '.deps/src').glob('*.tar.xz'))
    paths += list((ROOT / '.deps/packages').glob('*.deb'))
    for name in ('artifacts/reid-model', 'artifacts/mobileclip-npu'):
        folder = ROOT / name
        if folder.is_dir():
            paths.extend(p for p in folder.iterdir() if p.is_file() and not p.is_symlink() and p.name != '.prepare.lock')
        else:
            print(f'省略: {name} がありません')
    demo = ROOT / 'artifacts/video-demo'
    for pattern in ('*.mxr', '*.mxr.manifest.json', '*-info.json', '*.onnx', '*.pt'):
        paths.extend(p for p in demo.glob(pattern) if p.is_file())
    if args.include_videos:
        paths.extend(p for p in (ROOT / 'videos').glob('*.mp4') if p.is_file())
        paths.extend(p for p in (ROOT / 'artifacts/video-demo').glob('*.mp4') if p.is_file())
    # These files may contain credentials and local paths: opt in explicitly.
    if args.include_config:
        paths.extend(p for p in (ROOT / 'artifacts/video-demo').glob('*.json') if p.is_file())
        paths.extend(p for p in (ROOT / 'artifacts/video-demo').glob('*.txt') if p.is_file())
    paths = sorted(set(paths))
    files = []
    bundle.mkdir(parents=True)
    for src in paths:
        if src.is_symlink():
            raise ValueError(f'シンボリックリンクはコピーできません: {src}')
        relative = src.relative_to(ROOT).as_posix()
        dest = bundle / 'files' / relative
        dest.parent.mkdir(parents=True, exist_ok=True)
        print(f'コピー: {relative}', flush=True)
        shutil.copyfile(src, dest)
        source_hash = digest(src)
        if digest(dest) != source_hash:
            raise ValueError(f'コピー後のチェックサムが一致しません: {relative}')
        files.append({'path': relative, 'size': src.stat().st_size, 'sha256': source_hash})
    (bundle / 'manifest.json').write_text(json.dumps({'version': 1, 'commit': commit(), 'files': files}, indent=2) + '\n')
    print(f'搬出完了: {bundle} ({len(files)} ファイル)')
    print('検出モデルの ONNX や重みは別途確認してコピーしてください。')
    if subprocess.run(['git', 'diff', '--quiet', 'HEAD', '--'], cwd=ROOT).returncode:
        print('注意: Git 管理ファイルに未コミットの変更があります。clone には含まれません。')


def import_bundle(args):
    bundle = (args.usb / 'amdva-transfer').resolve()
    manifest = json.loads((bundle / 'manifest.json').read_text())
    if manifest.get('version') != 1 or not isinstance(manifest.get('files'), list):
        raise ValueError('対応していないマニフェストです')
    if manifest['commit'] != commit():
        raise ValueError(f"コミットが異なります。搬出元: {manifest['commit']}、移行先: {commit()}")
    entries = []
    seen = set()
    for item in manifest['files']:
        rel = Path(item['path'])
        if rel.is_absolute() or '..' in rel.parts or not rel.parts or rel.parts[0] not in ('.deps', 'artifacts', 'videos') or rel in seen:
            raise ValueError(f'不正なパス: {rel}')
        seen.add(rel)
        src = bundle / 'files' / rel
        dest = ROOT / rel
        if not src.is_file() or src.is_symlink() or not src.resolve().is_relative_to(bundle / 'files'):
            raise ValueError(f'USB 内のファイルが不正です: {rel}')
        if src.stat().st_size != item['size'] or digest(src) != item['sha256']:
            raise ValueError(f'USB 内のファイルが破損しています: {rel}')
        if not dest.resolve().is_relative_to(ROOT):
            raise ValueError(f'コピー先がリポジトリ外です: {rel}')
        if dest.exists() and (not dest.is_file() or digest(dest) != item['sha256']):
            raise ValueError(f'異なるファイルが既にあります。上書きしません: {rel}')
        entries.append((src, dest, rel, item['sha256']))
    for src, dest, rel, expected in entries:
        if dest.exists():
            print(f'一致するため省略: {rel}')
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        print(f'コピー: {rel}', flush=True)
        with src.open('rb') as source, dest.open('xb') as target:
            shutil.copyfileobj(source, target)
        if digest(dest) != expected:
            raise ValueError(f'コピー後のチェックサムが一致しません: {rel}')
    print(f'取り込み完了: {len(entries)} ファイル')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    out = sub.add_parser('export')
    out.add_argument('usb', type=Path, help='USB のマウント先')
    out.add_argument('--include-videos', action='store_true')
    out.add_argument('--include-config', action='store_true')
    inp = sub.add_parser('import')
    inp.add_argument('usb', type=Path, help='USB のマウント先')
    args = parser.parse_args()
    if not args.usb.is_dir():
        parser.error('USB のマウント先ディレクトリが存在しません')
    try:
        (export if args.action == 'export' else import_bundle)(args)
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        print(f'エラー: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
