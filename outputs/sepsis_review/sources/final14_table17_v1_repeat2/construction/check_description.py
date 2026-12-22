import json
import sys
import hashlib
from collections import Counter
from pathlib import Path

ROOT = Path('.')
OUT = Path(__file__).parent
sys.path.insert(0, str(ROOT))
from src.log_based.evaluation import table17
from src.utils import minerful_language as checker
checker.JAVA_FOLDER = Path('/opt/homebrew/opt/openjdk@21/bin')

inventory = json.loads(Path('archived/inventory.json').read_text())

def normalized(t, a, b=None):
    name = t.replace(' ', '')
    if name == 'NotRespondedExistence':
        name = 'NotCoExistence'
    return (name, a) if b is None else (name, a, b)

def expand(rows):
    return {normalized(*atom) for row in rows for atom in table17.decompose(*row)}

# Independently encode the grouped statements, not their row mapping.
triage = ['ER Registration', 'ER Triage', 'ER Sepsis Triage']
infusions = ['IV Liquid', 'IV Antibiotics']
labs = ['CRP', 'Leucocytes', 'LacticAcid']
admissions = ['Admission NC', 'Admission IC']
releases = ['Release A', 'Release B', 'Release C', 'Release D', 'Release E']
after_discharge = ['Admission IC', 'Admission NC', 'CRP', 'ER Sepsis Triage', 'IV Antibiotics', 'IV Liquid', 'LacticAcid', 'Leucocytes']
groups = {
    'S01': [('Init', 'ER Registration', None)],
    'S02': [('AtMostOne', a, None) for a in triage],
    'S03': [('Succession', 'ER Registration', 'ER Triage')],
    'S04': [('Succession', 'ER Triage', 'ER Sepsis Triage')],
    'S05': [('Precedence', 'ER Registration', a) for a in labs],
    'S06': [('Precedence', 'ER Sepsis Triage', a) for a in infusions],
    'S07': [('CoExistence', *infusions)] + [('AtMostOne', a, None) for a in infusions],
    'S08': [('Precedence', 'ER Sepsis Triage', a) for a in admissions],
    'S09': [('NotSuccession', a, b) for a in admissions for b in infusions],
    'S10': [('AtMostOne', a, None) for a in releases] + [('NotCoExistence', a, b) for a in releases for b in releases if a != b],
    'S11': [('NotSuccession', a, b) for a in releases for b in after_discharge],
    'S12': [('Precedence', 'ER Sepsis Triage', 'Return ER'), ('AtMostOne', 'Return ER', None)],
    'S13': [('NotSuccession', 'Return ER', b) for b in after_discharge + releases],
}
encoded = [row for group in groups.values() for row in group]
assert Counter(encoded) == Counter(table17.RAW)
mapping = json.loads((OUT / 'rule_sentence_mapping.json').read_text())
assert len(mapping) == 100 and {r['row'] for r in mapping} == set(range(1, 101))
for row in mapping:
    rule = (row['template'], row['activation'], row['target'])
    assert rule == table17.RAW[row['row'] - 1]
    assert any(rule in groups[s] for s in row['sentence_ids'])
reference = sorted(expand(table17.RAW))
assert reference == sorted(expand(encoded))
alphabet = sorted({arg for rule in reference for arg in rule[1:]})
units = inventory['gradable_units']
comparisons = []
for u in units:
    c = u['constraint']
    candidate = normalized(c['template'], c['activation'], c.get('target'))
    comparisons.append((alphabet, reference, [candidate]))
checks = checker.compare_languages(comparisons)
results = []
for u, check in zip(units, checks):
    results.append({'unit_id': u['unit_id'], 'candidate': u['constraint'], 'frozen_reference_action': u['reference_action'], 'frozen_reference_recommendations': u['reference_recommendations'], 'candidate_entailed_by_full_reference': check['full']['sound'], 'reference_satisfiable': check['full']['satisfiable'], 'counterexample_characters': check['full']['case_model_allows_gold_forbids']})
assert all(x['reference_satisfiable'] for x in results)
report = {'source_sha256': hashlib.sha256((ROOT / 'src/log_based/evaluation/table17.py').read_bytes()).hexdigest(), 'source_rows': len(table17.RAW), 'mapped_rows': len(mapping), 'sentence_groups': len(groups), 'grouped_statement_encoding_exactly_matches_source_multiset': True, 'normalized_atom_count': len(reference), 'alphabet': alphabet, 'checker': 'MINERful regex and dk.brics exact language inclusion, full finite-trace language', 'limits': 'Formal checks validate the manually encoded meaning of the text, not an automatic proof of English equivalence. English fidelity also needs reading.', 'decisions': results}
(OUT / 'semantic_verification.json').write_text(json.dumps(report, indent=2))
print(json.dumps({'mapped_rows':len(mapping), 'entailed_by_reference':Counter(str(x['candidate_entailed_by_full_reference']) for x in results), 'entailed_frozen_relax':[x['unit_id'] for x in results if x['candidate_entailed_by_full_reference'] and x['frozen_reference_action']=='relax']}, indent=2))
