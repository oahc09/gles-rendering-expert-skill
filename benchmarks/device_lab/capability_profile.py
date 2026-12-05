"""Project DeviceLab probe output into a v1.1.4 capability profile."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path

from evidence_v112 import json_object
import lab


def profile(raw, facts=None):
    raw_sha = sha256(raw).hexdigest()
    if facts is None:
        record = json_object(raw)
        lab.validate(record, {'platform': 'host', 'backend': 'software'})
        snapshot = record['snapshot']
        rows = [json.loads(line) for line in record['raw_probe'].splitlines()]
        device = {'name': snapshot['device'], 'os': snapshot['os'], 'os_build': snapshot['os_build'],
                  'soc': None, 'gpu_driver': None, 'abi': None, 'api_level': None}
        provenance, backend = 'software', 'software'
    else:
        rows = [json.loads(line) for line in raw.decode('utf-8-sig').splitlines() if line.strip()]
        snapshot = rows[0]['CapabilitySnapshot']
        snapshot.update(rows[1]['extended_probe'])
        snapshot['egl_extensions'] = snapshot['egl_extensions'].split()
        snapshot['limits'].update(max_texture_size=snapshot['max_texture_size'],
                                  max_color_attachments=snapshot['max_color_attachments'])
        device = {'name': facts['model'], 'os': 'Android', 'os_build': facts['build_fingerprint'],
                  'soc': facts.get('soc') or None, 'gpu_driver': None, 'abi': facts['abi'],
                  'api_level': int(facts['api_level']), 'facts_sha256': lab.digest(facts)}
        # A non-emulator property is insufficient to authenticate physical execution.
        provenance = 'emulator' if facts['qemu'] == '1' else 'unknown'
        backend = 'emulator_translator' if provenance == 'emulator' and any(
            ext.startswith('ANDROID_EMU_') for ext in snapshot['gl_extensions']) else 'unknown'
    extensions = set(snapshot['gl_extensions'])
    timer = next((row['timer_query'] for row in rows if 'timer_query' in row), None)
    if timer is not None and timer['advertised'] != ('GL_EXT_disjoint_timer_query' in extensions):
        raise ValueError('timer query result disagrees with exact extension tokens')
    if timer is not None and timer['elapsed_ns'] is not None and (
            timer['status'] != 'READY' or timer['entrypoints'] is not True
            or type(timer['elapsed_ns']) is not int or not 0 <= timer['elapsed_ns'] <= timer['host_window_ns']):
        raise ValueError('invalid timer sample')
    device.update(gpu_vendor=snapshot['gl_vendor'], gpu_reported_renderer=snapshot['gl_renderer'])
    environment = {
        'device': device, 'provenance': provenance, 'backend': backend,
        'gles': snapshot['gl_version'], 'glsl': snapshot['glsl_version'], 'egl': snapshot['egl_version'],
        'renderer': snapshot['gl_renderer'], 'gl_extensions': sorted(extensions),
        'egl_extensions': sorted(snapshot['egl_extensions']), 'limits': snapshot['limits'],
        'formats': snapshot['formats'], 'entrypoints': snapshot['function_entries'],
        'runtime_import_probes': snapshot['runtime_import_probes'],
        'attachment_features': {
            'framebuffer_fetch': sorted(token for token in extensions if 'shader_framebuffer_fetch' in token),
            'pls': sorted(token for token in extensions if 'shader_pixel_local_storage' in token),
            'multisampled_render_to_texture': sorted(token for token in extensions
                                                     if 'multisampled_render_to_texture' in token),
            'workload_probes': None,
        },
    }
    return {'schema': 'gles.gpu-capability-profile/v1', **environment,
            'environment_sha256': lab.digest(environment), 'raw_capture_sha256': raw_sha,
            'profile_created_at': datetime.now(timezone.utc).isoformat(),
            'timer_query_probe': timer, 'physical_performance': 'NOT_MEASURED'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('capture', type=Path)
    parser.add_argument('--android-facts', type=Path)
    args = parser.parse_args()
    try:
        facts = json_object(args.android_facts.read_bytes()) if args.android_facts else None
        print(json.dumps(profile(args.capture.read_bytes(), facts), indent=2))
    except (OSError, KeyError, TypeError, ValueError) as error:
        parser.exit(2, f'{error}\n')
