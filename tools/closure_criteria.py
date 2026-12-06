"""Compose trusted oracle results. This module does not ingest receipt files."""
from dataclasses import dataclass
import re


@dataclass(frozen=True)
class Criterion:
    scope: str
    min_runs: int = 1


@dataclass(frozen=True)
class VerifiedEvidence:
    """Result constructed by an oracle after artifact and independent-review verification."""
    receipt_id: str
    execution_id: str
    artifact_manifest_sha256: str
    source_commit: str
    source_tree: str
    scope: str
    criterion_ids: tuple[str, ...]
    closure: str


def compose(criteria, alternatives, evidence, *, commit, tree, revoked=(), was_closed=False):
    """Each alternative is an AND of criteria. At least one alternative must pass."""
    if not criteria or not alternatives or any(not group or set(group) - criteria.keys() for group in alternatives):
        raise ValueError('invalid criterion alternatives')
    if any(type(row.min_runs) is not int or row.min_runs < 1 or not row.scope for row in criteria.values()):
        raise ValueError('invalid criterion scope or count')
    if not all(re.fullmatch(r'[0-9a-f]{40}', value) for value in (commit, tree)):
        raise ValueError('full commit and tree identities required')
    revoked = set(revoked)
    passed = {key: set() for key in criteria}
    seen = set()
    for row in evidence:
        if not isinstance(row, VerifiedEvidence):
            raise ValueError('trusted oracle result required')
        if (row.source_commit, row.source_tree) != (commit, tree):
            raise ValueError('evidence commit/tree mismatch')
        if not row.receipt_id or not row.execution_id or not re.fullmatch(r'[0-9a-f]{64}', row.artifact_manifest_sha256):
            raise ValueError('invalid evidence identity')
        keys = {('receipt', row.receipt_id), ('execution', row.execution_id),
                ('artifact', row.artifact_manifest_sha256)}
        if seen & keys:
            raise ValueError('duplicate receipt, execution or artifact')
        seen.update(keys)
        claimed = set(row.criterion_ids)
        if not claimed or len(claimed) != len(row.criterion_ids) or claimed - criteria.keys():
            raise ValueError('invalid criterion claims')
        if any(criteria[key].scope != row.scope for key in claimed):
            raise ValueError('criterion evidence scope mismatch')
        if row.closure not in {'OPEN', 'EVIDENCE_READY', 'INDEPENDENT_REVIEW_PENDING', 'CLOSED',
                               'BLOCKED', 'FAILED', 'RETRACTED', 'EXPIRED'}:
            raise ValueError('unknown oracle state')
        if row.closure == 'CLOSED' and row.receipt_id not in revoked:
            for key in claimed:
                passed[key].add(row.execution_id)
    counts = {key: len(runs) for key, runs in passed.items()}
    met = {key for key, count in counts.items() if count >= criteria[key].min_runs}
    closed = any(set(group) <= met for group in alternatives)
    return {'closure': 'CLOSED' if closed else 'OPEN', 'reopened': was_closed and not closed,
            'unique_runs_by_criterion': counts, 'met': sorted(met), 'unmet': sorted(criteria.keys() - met)}
