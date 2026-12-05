"""Inventory actual Perfetto tracks before selecting a measurement source."""
import argparse
import csv
from hashlib import sha256
import io
import json
from pathlib import Path
import re
import subprocess


def inspect(processor, trace, package):
    if not re.fullmatch(r'[A-Za-z0-9_.]+', package):
        raise ValueError('invalid Android package')

    def query(sql):
        result = subprocess.run([str(processor), str(trace), '-Q', sql],
                                capture_output=True, text=True, check=True, timeout=30)
        return list(csv.DictReader(io.StringIO(result.stdout)))

    counters = query("""
        SELECT t.name, t.type, t.unit, count(c.id) AS samples, min(c.ts) AS first_ns, max(c.ts) AS last_ns
        FROM counter_track t LEFT JOIN counter c ON t.id = c.track_id
        WHERE t.type IN ('battery_counter', 'power_rails', 'gpu_frequency', 'gpu_counter')
        GROUP BY t.id ORDER BY t.type, t.name
    """)
    frame_timeline = query("""
        SELECT p.name, count(*) AS frames FROM actual_frame_timeline_slice f
        LEFT JOIN process p USING (upid) GROUP BY p.name ORDER BY frames DESC
    """)
    process = query(f"SELECT name, pid FROM process WHERE name = '{package}' ORDER BY pid")
    scheduler = query(f"""
        SELECT t.name, count(*) AS slices FROM sched s
        JOIN thread t USING (utid) JOIN process p USING (upid)
        WHERE p.name = '{package}' GROUP BY t.utid ORDER BY slices DESC LIMIT 20
    """)
    stats = query("SELECT name, severity, value FROM stats WHERE value != 0 AND severity IN ('error','data_loss')")
    version = subprocess.check_output([str(processor), '--version'], text=True, timeout=10).strip()
    return {'schema': 'gles.perfetto-inventory/v1', 'trace_sha256': sha256(trace.read_bytes()).hexdigest(),
            'trace_processor_version': version, 'package': package, 'processes': process,
            'counters': counters, 'frame_timeline': frame_timeline, 'app_scheduler': scheduler,
            'trace_errors_or_losses': stats,
            'gpu_execution_ns': None, 'energy_joules': None, 'scope': 'TRACE_INVENTORY_ONLY'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--processor', type=Path, required=True)
    parser.add_argument('--trace', type=Path, required=True)
    parser.add_argument('--package', required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(inspect(args.processor, args.trace, args.package), indent=2))
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        parser.exit(2, f'{error}\n')
