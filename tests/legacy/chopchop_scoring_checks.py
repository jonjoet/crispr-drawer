#!/usr/bin/env python2.7
"""Python-2 acceptance checks for the patched vendored scoring runtime."""

from __future__ import print_function

import imp
import os
import sys
import unittest


CHOPCHOP_HOME = os.environ.get("CHOPCHOP_HOME", "/opt/chopchop")
sys.path.insert(0, CHOPCHOP_HOME)
sys.path[0] = CHOPCHOP_HOME
engine = imp.load_source(
    "chopchop_runtime", os.path.join(CHOPCHOP_HOME, "chopchop.runtime.py")
)


class Candidate(object):
    def __init__(self, window, guide_length, scorer):
        downstream_length = 34 - 4 - (4 + guide_length)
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

    def test_doench_fixed_window_and_boundary(self):
        window = "ACCTATCGATGCTGATGCTAGATAAGGTTG"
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
            eligible.CoefficientsScore["DOENCH_2016"], 51.809852718626, places=8
        )
        self.assertIsNone(boundary.CoefficientsScore["DOENCH_2016"])
        self.assertIn("three downstream", boundary.scoringUnavailableReason["DOENCH_2016"])

    def test_missing_selected_model_is_fatal_to_helper(self):
        candidate = Candidate("GTTATTTGAGCAATGCCACTTAATAAACATGTAA", 21, "kim")
        with self.assertRaises(IOError):
            engine.score_kim_2018([candidate], "/missing-model-root")


if __name__ == "__main__":
    unittest.main()
