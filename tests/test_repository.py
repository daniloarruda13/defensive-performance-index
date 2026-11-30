"""Check scientific sample integrity and the public repository's entry points."""
import csv
import importlib.util
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / 'data_analysis/outputs/index_exploratory/defensive_performance_index_three_sources_pls_sem_extended_23'


def read(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


class RepositoryTests(unittest.TestCase):
    def test_only_the_23_candidate_analysis_is_distributed(self):
        analyses = ROOT / 'data_analysis/analyses/index_exploratory'
        self.assertEqual([p.name for p in analyses.glob('*.Rmd')],
                         ['Index_Exploratory_Analysis_three_sources_pls_sem_extended_23.Rmd'])
        flow = read(RESULTS / 'pls_sem_variable_selection_flow.csv')
        self.assertEqual(set(flow[0]), {'variable', 'processing', 'units', 'label',
                                       'domain', 'collinearity_status', 'loading_status',
                                       'selected_for_pls'})

    def test_player_eligibility_and_sample(self):
        rows = read(ROOT / 'data_analysis/data/input/All_player_data_with_TSA_three_sources_reconciled.csv')
        self.assertEqual(len(rows), 3253)
        self.assertEqual(len({r['match_id'] for r in rows}), 272)
        self.assertEqual(len({r['team_match_id'] for r in rows}), 544)
        self.assertTrue(all(r['role'] == 'starter' and r['position'] in {'DF', 'MF', 'FW'}
                            and 90 <= float(r['minutes_played']) <= float(r['match_duration_minutes'])
                            for r in rows))

    def test_match_pairs_and_tournament_counts(self):
        rows = read(RESULTS / 'pls_sem_dpi_scores_by_team_match.csv')
        matches = {}
        levels = {}
        for r in rows:
            matches.setdefault(r['tournament_match_id'], set()).add(r['team_unit'])
            levels[r['level']] = levels.get(r['level'], 0) + 1
        self.assertEqual(len(matches), 272)
        self.assertTrue(all(len(teams) == 2 for teams in matches.values()))
        self.assertEqual(levels, {'U17': 208, 'FWC 2022': 128, 'FWC 2026': 208})

    def test_primary_candidates_and_outcomes(self):
        candidates = read(RESULTS / 'candidate_manifest.csv')
        self.assertEqual(len(candidates), 23)
        names = {r['variable'] for r in candidates}
        self.assertFalse(names & {'forced_turnovers', 'ball_recovery_time', 'possession_regains'})
        self.assertTrue({'interceptions', 'blocks', 'clearances', 'team_pushing_on',
                         'team_pushing_on_into_pressing'} <= names)
        indicators = read(RESULTS / 'pls_sem_indicator_map.csv')
        self.assertEqual(len(indicators), 14)
        self.assertEqual(len({r['latent_component'] for r in indicators}), 6)
        self.assertNotIn('interceptions', {r['original_variable'] for r in indicators})

    def test_scientific_settings(self):
        settings = {r['setting']: r['value'] for r in read(RESULTS / 'mixed_model_estimation_settings.csv')}
        self.assertEqual(settings['random_effects'], '(1 | team_unit) + (1 | tournament_match_id)')
        audit = read(RESULTS / 'pls_sem_bootstrap_fit_audit.csv')
        self.assertTrue(all(int(r['requested_successful_resamples']) == 5000 for r in audit))
        lock = json.loads((ROOT / 'renv.lock').read_text())
        self.assertEqual(lock['R']['Version'], '4.3.1')
        self.assertEqual(lock['Packages']['lmerTest']['Version'], '3.2-1')

    def test_recorded_checksums(self):
        spec = importlib.util.spec_from_file_location('verify_files', ROOT / 'scripts/verify_files.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertEqual(list(module.failures()), [])


if __name__ == '__main__':
    unittest.main()
