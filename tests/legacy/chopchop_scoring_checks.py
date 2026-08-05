#!/usr/bin/env python2.7
"""Python-2 acceptance checks for the patched vendored scoring runtime."""

from __future__ import print_function

import imp
import json
import os
import sys
import unittest
from StringIO import StringIO


os.environ["MPLBACKEND"] = "Agg"
CHOPCHOP_HOME = os.environ.get("CHOPCHOP_HOME", "/opt/chopchop")
sys.path.insert(0, CHOPCHOP_HOME)
sys.path[0] = CHOPCHOP_HOME
engine = imp.load_source(
    "chopchop_runtime", os.path.join(CHOPCHOP_HOME, "chopchop.runtime.py")
)


class Candidate(object):
    def __init__(self, window, guide_length, scorer):
        downstream_length = 34 - 4 - (4 + guide_length)
        self.name = "candidate"
        self.downstream5prim = window[:4]
        self.strandedGuideSeq = window[4:4 + 4 + guide_length]
        self.downstream3prim = window[-downstream_length:] if downstream_length else ""
        self.PAM = "NGG"
        self.CoefficientsScore = {"DOENCH_2016": 0} if scorer == "doench" else None
        self.scoringUnavailableReason = {} if scorer == "doench" else None
        self.score = 100


class ScoringChecks(unittest.TestCase):
    def test_iupac_language_subset_gate(self):
        for pam in ("TTTM", "TTTV", "TTTA", "TTTG", "TTTN"):
            self.assertTrue(engine.pam_is_iupac_subset(pam, "TTTN"))
        for pam in ("ATTN", "NTTN", "TTTNN", "NGG"):
            self.assertFalse(engine.pam_is_iupac_subset(pam, "TTTN"))

    def test_kim_reference_local_layout_and_boundary(self):
        authors_window = "TGACTTTGAATGGAGTCGTGAGCGCAAGAACGCT"
        local_window = "GTTATTTGAGCAATGCCACTTAATAAACATGTAA"
        authors = Candidate(authors_window, 23, "kim")
        local_21 = Candidate(local_window, 21, "kim")
        boundary = Candidate(local_window, 21, "kim")
        boundary.downstream3prim = boundary.downstream3prim[:-1]

        self.assertEqual(engine.kim_2018_window(authors)[0], authors_window)
        self.assertEqual(engine.kim_2018_window(local_21)[0], local_window)
        engine.score_kim_2018([authors, local_21, boundary], CHOPCHOP_HOME)

        self.assertAlmostEqual(authors.CoefficientsScore, 55.699310302734, places=8)
        # Local model/runtime baseline only; the deployed 21-base value is still user-gated.
        self.assertAlmostEqual(local_21.CoefficientsScore, 53.469837188721, places=8)
        self.assertIsNone(boundary.CoefficientsScore)
        self.assertIn("5 downstream context bases", boundary.scoringUnavailableReason)
        self.assertEqual(engine.format_efficiency(0), "0.00")
        self.assertEqual(engine.format_efficiency(None), "NA")

    def test_operator_deployed_21_base_integer_fixture(self):
        fixture_path = os.path.join(
            os.path.dirname(__file__), "..", "fixtures", "kim", "deployed_fakegene.json"
        )
        with open(fixture_path) as handle:
            fixture = json.load(handle)
        expected = fixture["compatible_candidate"]
        candidate = Candidate(expected["model_window"], 21, "kim")

        engine.score_kim_2018([candidate], CHOPCHOP_HOME)

        self.assertEqual(engine.kim_2018_window(candidate)[0], expected["model_window"])
        self.assertAlmostEqual(
            candidate.CoefficientsScore, expected["pinned_raw_score"], places=8
        )
        self.assertEqual(
            "%.0f" % candidate.CoefficientsScore, expected["deployed_integer_score"]
        )

    def test_kim_ambiguous_candidate_does_not_abandon_batch(self):
        clean_window = "GTTATTTGAGCAATGCCACTTAATAAACATGTAA"
        ambiguous_window = "NTTATTTGAGCAATGCCACTTAATAAACATGTAA"
        clean = Candidate(clean_window, 21, "kim")
        ambiguous = Candidate(ambiguous_window, 21, "kim")

        engine.score_kim_2018([ambiguous, clean], CHOPCHOP_HOME)

        self.assertIsNone(ambiguous.CoefficientsScore)
        self.assertIn("non-concrete base 'N'", ambiguous.scoringUnavailableReason)
        self.assertAlmostEqual(clean.CoefficientsScore, 53.469837188721, places=8)
        captured = StringIO()
        original_stderr = sys.stderr
        try:
            sys.stderr = captured
            engine.report_scoring_unavailable([ambiguous, clean], "KIM_2018")
        finally:
            sys.stderr = original_stderr
        self.assertIn("KIM_2018 unavailable", captured.getvalue())
        self.assertIn("non-concrete base 'N'", captured.getvalue())

    def test_doench_composite_adjustment_is_selected_scorer_only(self):
        window = "ACCTATCGATGCTGATGCTAGATAAGGTTG"
        selected = Candidate("NNNN" + window, 20, "doench")
        selected.downstream5prim = window[:4]
        selected.strandedGuideSeq = window[4:-3]
        selected.downstream3prim = window[-3:]
        all_methods = Candidate("NNNN" + window, 20, "doench")
        all_methods.downstream5prim = window[:4]
        all_methods.strandedGuideSeq = window[4:-3]
        all_methods.downstream3prim = window[-3:]

        engine.score_doench_2016([selected], CHOPCHOP_HOME, adjust_composite=True)
        engine.score_doench_2016([all_methods], CHOPCHOP_HOME, adjust_composite=False)

        self.assertLess(selected.score, 100)
        self.assertEqual(all_methods.score, 100)

    def test_doench_rejects_systematically_incompatible_pam_length(self):
        self.assertEqual(
            engine.doench_2016_configuration_error(engine.CRISPR, "NGGN", False),
            "requires a three-base PAM",
        )
        self.assertIsNone(
            engine.doench_2016_configuration_error(engine.CRISPR, "NGG", False)
        )

    def test_doench_matches_independent_ruleset2_nopos_and_isolates_boundary(self):
        import numpy
        import azimuth.model_comparison as azimuth_reference

        window = "ACCTATCGATGCTGATGCTAGATAAGGTTG"
        model_path = os.path.join(
            CHOPCHOP_HOME, "models", "Doench_2016_18.01_model_nopos.pickle"
        )
        reference_score = float(
            azimuth_reference.predict(
                numpy.array([window]), None, None, model_file=model_path
            )[0]
        ) * 100
        self.assertAlmostEqual(reference_score, 51.809852718626, places=8)

        eligible = Candidate("NNNN" + window, 20, "doench")
        eligible.downstream5prim = window[:4]
        eligible.strandedGuideSeq = window[4:-3]
        eligible.downstream3prim = window[-3:]
        boundary = Candidate("NNNN" + window, 20, "doench")
        boundary.downstream5prim = window[:4]
        boundary.strandedGuideSeq = window[4:-3]
        boundary.downstream3prim = window[-2:]

        engine.score_doench_2016([eligible, boundary], CHOPCHOP_HOME)
        self.assertAlmostEqual(
            eligible.CoefficientsScore["DOENCH_2016"], reference_score, places=8
        )
        self.assertIsNone(boundary.CoefficientsScore["DOENCH_2016"])
        self.assertIn("three downstream", boundary.scoringUnavailableReason["DOENCH_2016"])

    def test_missing_selected_model_is_fatal_to_helper(self):
        candidate = Candidate("GTTATTTGAGCAATGCCACTTAATAAACATGTAA", 21, "kim")
        with self.assertRaises(IOError):
            engine.score_kim_2018([candidate], "/missing-model-root")


if __name__ == "__main__":
    unittest.main()
