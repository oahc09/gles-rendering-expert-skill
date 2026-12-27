#!/usr/bin/env python3
"""Build a reproducible local candidate archive and install it into a new directory."""

import argparse
from ctypes.util import find_library
from hashlib import sha1, sha256
from io import BytesIO
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import sys
from tarfile import TarError, open as open_tar
from zipfile import BadZipFile, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[1]
INDEX = 'skill-package-manifest.json'
CANDIDATE_VERSION = '1.1.3'
PLAN = 'docs/GLES_Rendering_Expert_Skill_v1.1.3_Development_Plan_2026-11-28.md'
CANDIDATE_FILES = {
    PLAN, 'docs/v1.1.3/README.md', 'docs/v1.1.3/obligations.json', 'docs/v1.1.3/wallpaper-project.json',
    'docs/v1.1.3/discard-workload.json',
    'docs/v1.1.3/execution-status.md',
    'docs/v1.1.3/routing-history.md', 'docs/v1.1.3/mesa-linux.json',
    'tools/check_v113_acceptance.py', 'tools/gpu_session.py', 'tools/package_skill.py', 'tools/project_context.py',
    'tools/test_gpu_session.py',
    'tools/test_v113_evidence.py',
    'benchmarks/attachment_controls/discard.py',
    'benchmarks/workflow/strategies.py', 'benchmarks/workflow/strategy_render.py',
    'tools/experience_cases.py',
    'examples/engine_cases/godot-g03/.gitignore', 'examples/engine_cases/godot-g03/README.md',
    'examples/engine_cases/godot-g03/project.godot', 'examples/engine_cases/godot-g03/battle.tscn',
    'examples/engine_cases/godot-g03/battle.gd',
    'examples/engine_cases/filament-g06/.gitignore', 'examples/engine_cases/filament-g06/README.md',
    'examples/engine_cases/filament-g06/build.gradle', 'examples/engine_cases/filament-g06/settings.gradle',
    'examples/engine_cases/filament-g06/gradle.properties', 'examples/engine_cases/filament-g06/gradle.lockfile',
    'examples/engine_cases/filament-g06/check_readbacks.py',
    'examples/engine_cases/filament-g06/src/main/AndroidManifest.xml',
    'examples/engine_cases/filament-g06/src/main/assets/amber.gltf',
    'examples/engine_cases/filament-g06/src/main/assets/blue.gltf',
    'examples/engine_cases/filament-g06/src/main/java/org/example/gleslab/filament/ViewerActivity.java',
}


def path_for(root, name):
    path = PurePosixPath(name)
    if (not path.parts or path.is_absolute() or path.as_posix() != name or
            any(part.casefold() in {'..', '.git'} or part.endswith(('.', ' ')) or
                re.search(r'[\x00-\x1f\\:*?"<>|]', part) or
                re.fullmatch(r'(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?', part, re.I)
                for part in path.parts)):
        raise ValueError(f'invalid archive path {name!r}')
    return root.joinpath(*path.parts)


def digest(data):
    return {'size': len(data), 'sha256': sha256(data).hexdigest()}


def write(archive, name, data):
    info = ZipInfo(name, (1980, 1, 1, 0, 0, 0))
    info.create_system = 3
    info.external_attr = 0o100644 << 16
    archive.writestr(info, data)


def build(path):
    tracked = subprocess.check_output(['git', 'ls-files', '--cached', '-z'], cwd=ROOT).decode('utf-8')
    names = set(tracked.rstrip('\0').split('\0')) | CANDIDATE_FILES
    if INDEX in names or len({name.casefold() for name in names}) != len(names):
        raise ValueError('duplicate package path')
    version = re.search(r'^  version: (\S+)$', (ROOT / 'SKILL.md').read_text(encoding='utf-8'), re.M).group(1)
    files = {}
    manifest = {'schema_version': 1, 'candidate': CANDIDATE_VERSION, 'skill_version': version,
                'files': files}
    with ZipFile(path, 'x') as archive:
        for name in sorted(names):
            source = path_for(ROOT, name)
            if source.resolve(strict=True) != source or not source.is_file():
                raise ValueError(f'expected a regular source file: {name}')
            data = source.read_bytes()
            files[name] = digest(data)
            write(archive, name, data)
        write(archive, INDEX, (json.dumps(manifest, indent=2, sort_keys=True) + '\n').encode())
    with path.open('rb') as stream:
        return {'archive': str(path), 'sha256': sha256_stream(stream), **identity(manifest)}


def committed_payloads(commit):
    if not re.fullmatch(r'[a-f0-9]{40}', commit):
        raise ValueError('a full commit SHA is required')
    if subprocess.check_output(['git', 'cat-file', '-t', commit], cwd=ROOT, text=True, timeout=20).strip() != 'commit':
        raise ValueError('source SHA must identify a commit')
    tree = subprocess.check_output(['git', 'rev-parse', f'{commit}^{{tree}}'],
                                   cwd=ROOT, text=True, timeout=20).strip()
    tracked = subprocess.check_output(['git', 'ls-tree', '-r', '--name-only', '-z', tree],
                                      cwd=ROOT, timeout=20).decode('utf-8').rstrip('\0').split('\0')
    if INDEX in tracked or len({name.casefold() for name in tracked}) != len(tracked):
        raise ValueError('duplicate package path')
    raw = subprocess.check_output(['git', 'archive', '--format=tar', commit], cwd=ROOT, timeout=120)
    with open_tar(fileobj=BytesIO(raw), mode='r:') as source:
        members = {member.name: member for member in source if not member.isdir()}
        if set(members) != set(tracked) or not all(member.isfile() for member in members.values()):
            raise ValueError('Git archive paths differ from the committed regular files')
        # export-subst would mutate tracked bytes and break source-tree binding.
        for name in tracked:
            path_for(ROOT, name)
        paths = subprocess.check_output(['git', 'ls-tree', '-r', '-z', tree],
                                        cwd=ROOT, timeout=20).decode('utf-8').rstrip('\0').split('\0')
        blobs = {line.split('\t', 1)[1]: line.split('\t', 1)[0].split()[2] for line in paths}
        payloads = {}
        for name in sorted(tracked):
            data = source.extractfile(members[name]).read()
            blob_id = sha1(b'blob ' + str(len(data)).encode() + b'\0' + data, usedforsecurity=False).hexdigest()
            if blob_id != blobs[name]:
                raise ValueError(f'Git archive bytes differ from the blob: {name}')
            payloads[name] = data
    return tree, payloads


def build_committed(path, candidate, commit, *, profile=None):
    tree, payloads = committed_payloads(commit)
    required = (CANDIDATE_FILES if candidate == '1.1.3' else CANDIDATE_FILES | {
        'docs/v1.1.4/development_plan.md', 'docs/v1.1.4/obligations.json', 'docs/v1.1.4/execution-status.md',
        'docs/v1.1.4/closure-receipt.schema.json', 'tools/check_v114_acceptance.py',
        'tools/validate_closure_receipt.py', 'benchmarks/device_lab/measurements_v114.py',
    })
    if profile is None and not required.issubset(payloads):
        raise ValueError(f'commit is missing required v{candidate} package files')
    distribution = None
    if profile is not None:
        import package_profiles
        payloads, distribution = package_profiles.dependency_contract(profile, payloads)
        candidate = distribution['version']
        distribution['policy_sha256'] = digest(Path(package_profiles.__file__).read_bytes())['sha256']
    version = re.search(r'^  version: (\S+)$', payloads['SKILL.md'].decode(), re.M)
    manifest = {'schema_version': 1, 'candidate': candidate, 'skill_version': version.group(1),
                'files': {name: digest(data) for name, data in payloads.items()}}
    if candidate in {'1.1.4', '1.1.5', '1.1.6'}:
        manifest.update(source_commit=commit, source_tree=tree)
    if distribution is not None:
        manifest['distribution'] = distribution
    with ZipFile(path, 'x') as archive:
        for name, data in payloads.items():
            write(archive, name, data)
        write(archive, INDEX, (json.dumps(manifest, indent=2, sort_keys=True) + '\n').encode())
    with path.open('rb') as stream:
        return {'archive': str(path), 'sha256': sha256_stream(stream), 'source_commit': commit,
                'source_tree': tree, **identity(manifest)}


def identity(manifest):
    result = {'candidate': manifest['candidate'], 'skill_version': manifest['skill_version'],
              'files': len(manifest['files'])}
    if manifest['candidate'] in {'1.1.4', '1.1.5', '1.1.6'}:
        for key in ('source_commit', 'source_tree'):
            value = manifest[key]
            if not re.fullmatch(r'[a-f0-9]{40}', value):
                raise ValueError(f'invalid archive {key}')
            result[key] = value
    if manifest['candidate'] in {'1.1.5', '1.1.6'}:
        if manifest['candidate'] == '1.1.6' and manifest['skill_version'] != '1.1.6':
            raise ValueError('skill and profile versions differ')
        profile = manifest['distribution']
        if (profile['profile'] not in {'core', 'engineering', 'lab'} or profile['version'] != manifest['candidate']
                or profile['status'] != 'DEVELOPMENT_PREVIEW'):
            raise ValueError('invalid distribution identity')
        if not set(profile['entrypoints'].values()).issubset(manifest['files']):
            raise ValueError('distribution entrypoint missing')
        if profile['source_bytes'] != sum(row['size'] for row in manifest['files'].values()):
            raise ValueError('distribution size differs from manifest')
        # Canonical budgets mirror package_profiles.BUDGETS; a manifest may not
        # widen its own budget to pass install/check/doctor.
        budgets = {'core': 2 * 1024**2, 'engineering': 6 * 1024**2, 'lab': None}
        if profile['source_bytes_budget'] != budgets[profile['profile']]:
            raise ValueError('distribution budget differs from the canonical profile budget')
        if budgets[profile['profile']] is not None and profile['source_bytes'] > budgets[profile['profile']]:
            raise ValueError('distribution source bytes exceed the profile budget')
        result.update(profile=profile['profile'], source_bytes=profile['source_bytes'],
                      source_bytes_budget=profile['source_bytes_budget'])
    return result


def sha256_stream(stream):
    hash_value = sha256()
    for block in iter(lambda: stream.read(1024 * 1024), b''):
        hash_value.update(block)
    return hash_value.hexdigest()


def install(path, target, *, dry_run=False, expected_sha256=None):
    if expected_sha256 is not None:
        with path.open('rb') as stream:
            if sha256_stream(stream) != expected_sha256:
                raise ValueError('archive SHA-256 differs from expected receipt')
    with ZipFile(path) as archive:
        manifest_bytes = archive.read(INDEX)
        manifest = json.loads(manifest_bytes)
        files = manifest['files']
        listed = archive.namelist()
        expected = set(files) | {INDEX}
        if (manifest['schema_version'] != 1 or INDEX in files or
                not {'SKILL.md', 'LICENSE'} <= expected or set(listed) != expected or
                len({name.casefold() for name in listed}) != len(listed)):
            raise ValueError('package contents differ from manifest')
        result = identity(manifest)
        folded = {name.casefold() for name in expected}
        directories = {}
        for name, fingerprint in files.items():
            path_for(target, name)
            for parent in PurePosixPath(name).parents:
                if not parent.parts:
                    continue
                directory = parent.as_posix()
                key = directory.casefold()
                if key in folded or directories.setdefault(key, directory) != directory:
                    raise ValueError(f'archive directory conflict: {directory}')
            if archive.getinfo(name).file_size != fingerprint['size']:
                raise ValueError(f'package size mismatch: {name}')
            with archive.open(name) as data:
                if sha256_stream(data) != fingerprint['sha256']:
                    raise ValueError(f'package hash mismatch: {name}')
        if target.exists() or target.is_symlink():
            if manifest['candidate'] not in {'1.1.5', '1.1.6'} or target.is_symlink():
                raise FileExistsError(target)
            check_installation(target)
            if (target / INDEX).read_bytes() != manifest_bytes:
                raise ValueError('install target already contains a different package; use a new directory')
            return {'installed': str(target), 'status': 'ALREADY_INSTALLED', **result}
        if dry_run:
            return {'target': str(target), 'status': 'READY_TO_INSTALL', **result}
        target.mkdir()
        for name in sorted(expected):
            output = path_for(target, name)
            output.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(name) as source, output.open('xb') as stream:
                for block in iter(lambda: source.read(1024 * 1024), b''):
                    stream.write(block)
    return {'installed': str(target), **result}


def installed_inventory(root):
    """Return actual regular files and directories; do not traverse links."""
    files, directories = set(), set()
    pending = [root]
    while pending:
        with os.scandir(pending.pop()) as entries:
            for entry in entries:
                path = Path(entry.path)
                name = path.relative_to(root).as_posix()
                info = entry.stat(follow_symlinks=False)
                if (stat.S_ISLNK(info.st_mode) or
                        (getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)):
                    raise ValueError(f'installed path is a link or reparse point: {name}')
                if stat.S_ISDIR(info.st_mode):
                    directories.add(name)
                    pending.append(path)
                elif stat.S_ISREG(info.st_mode):
                    files.add(name)
                else:
                    raise ValueError(f'installed path is not a regular file or directory: {name}')
    return files, directories


def check_installation(root):
    entry = root.lstat()
    if (not stat.S_ISDIR(entry.st_mode) or
            (getattr(entry, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)):
        raise ValueError('installed root is not a regular directory')
    root = root.resolve(strict=True)
    manifest_path = root / INDEX
    info = manifest_path.lstat()
    if (not stat.S_ISREG(info.st_mode) or
            (getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)):
        raise ValueError('installed package manifest is not a regular file')
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    files = manifest['files']
    if (manifest['schema_version'] != 1 or not isinstance(files, dict) or INDEX in files or
            not {'SKILL.md', 'LICENSE'} <= files.keys() or
            len({name.casefold() for name in [*files, INDEX]}) != len(files) + 1):
        raise ValueError('invalid package manifest')
    expected_dirs = set()
    for name in files:
        path_for(root, name)
        expected_dirs.update(parent.as_posix() for parent in PurePosixPath(name).parents if parent.parts)
    expected = set(files) | {INDEX}
    actual, actual_dirs = installed_inventory(root)
    if actual != expected or actual_dirs != expected_dirs:
        missing = sorted((expected - actual) | (expected_dirs - actual_dirs))
        extra = sorted((actual - expected) | (actual_dirs - expected_dirs))
        raise ValueError(f'installed package contents differ from manifest: missing={missing[:8]!r}, extra={extra[:8]!r}')
    for name, fingerprint in files.items():
        path = path_for(root, name)
        if path.resolve(strict=True) != path or not path.is_file():
            raise ValueError(f'installed path is not a regular file: {name}')
        if path.stat().st_size != fingerprint['size']:
            raise ValueError(f'installed file size mismatch: {name}')
        with path.open('rb') as stream:
            if sha256_stream(stream) != fingerprint['sha256']:
                raise ValueError(f'installed file hash mismatch: {name}')
    return {'status': 'PACKAGE_VERIFIED', **identity(manifest)}


def doctor(root):
    from package_profiles import document_targets, index_targets

    verified = check_installation(root)
    root = root.resolve(strict=True)
    manifest = json.loads((root / INDEX).read_text(encoding='utf-8'))
    profile = manifest.get('distribution')
    if not profile:
        return verified
    files = manifest['files']
    deferred = set(profile['lab_or_other_profile_refs'])
    for name in profile['doc_sources']:
        if name not in files:
            raise ValueError(f'profile documentation missing: {name}')
        for ref in document_targets(name, (root / name).read_bytes()):
            if not (ref in files or ref in deferred or (root / ref).is_dir()):
                raise ValueError(f'unresolved installed reference: {name} -> {ref}')
    refs = set(index_targets((root / 'references/skill-index.json').read_bytes()))
    if missing := refs - files.keys() - (deferred if profile['profile'] == 'core' else set()):
        raise ValueError(f'unresolved installed route: {sorted(missing)}')
    prerequisites = profile['external_dependencies']
    software = None
    if 'software_first_run' in prerequisites:
        software = ('AVAILABLE' if sys.platform.startswith('linux') and find_library('EGL')
                    and find_library('GLESv2') else 'BLOCKED')
    return {**verified, 'status': 'PROFILE_CHECKED', 'entrypoints': profile['entrypoints'],
            'external_dependencies': prerequisites, 'software_first_run': software,
            'deferred_refs': sorted(deferred), 'checked_documents': len(profile['doc_sources']),
            'checked_route_refs': len(refs)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest='command', required=True)
    builder = subcommands.add_parser('build')
    builder.add_argument('archive', type=Path)
    builder.add_argument('--candidate', choices=['1.1.3', '1.1.4'], default=CANDIDATE_VERSION)
    builder.add_argument('--commit')
    builder.add_argument('--profile', choices=['core', 'engineering', 'lab'])
    installer = subcommands.add_parser('install')
    installer.add_argument('archive', type=Path)
    installer.add_argument('new_directory', type=Path)
    installer.add_argument('--dry-run', action='store_true')
    installer.add_argument('--expected-sha256')
    subcommands.add_parser('check').add_argument('installed_directory', type=Path)
    subcommands.add_parser('doctor').add_argument('installed_directory', type=Path)
    args = parser.parse_args()
    try:
        if args.command == 'build':
            if (args.candidate == '1.1.4' or args.profile) and args.commit is None:
                raise ValueError('this package requires --commit')
            if args.profile and args.candidate != CANDIDATE_VERSION:
                raise ValueError('--profile selects the distribution version from the selected commit')
            result = (build_committed(args.archive, args.candidate,
                                      args.commit, profile=args.profile)
                      if args.commit is not None else build(args.archive))
        elif args.command == 'install':
            result = install(args.archive, args.new_directory, dry_run=args.dry_run,
                             expected_sha256=args.expected_sha256)
        elif args.command == 'doctor':
            result = doctor(args.installed_directory)
        else:
            result = check_installation(args.installed_directory)
    except (OSError, ValueError, KeyError, TarError, BadZipFile, subprocess.SubprocessError) as error:
        parser.exit(2, f'{error}\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    sys.exit(main())
