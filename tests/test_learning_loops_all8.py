"""Comprehensive verification tests for all 8 distinct learning loops."""

from datetime import date
from decimal import Decimal
import pytest

from src.hybrid_rag import HybridRAG
from src.learning_loops import (
    BayesianLikelihoodUpdater,
    NegativeReinforcementEngine,
    BatchCoTrainingConsensus,
    MultiIterationInvariantCritic,
    PIDConfidenceCalibrator,
    ReconciliationDiscrepancyMiner,
    DriftCheckpointRetrainer,
    CrossTenantArchetypeTransfer,
    LearningLoops,
)
from src.models import (
    ClassificationProposal,
    ClassificationTier,
    PaymentMode,
    RawTransaction,
    ResolutionStatus,
)
from src.money import Money
from src.reconciliation_engine import MatchStatus, ReconciliationReport


def test_loop1_bayesian_likelihood_updater():
    updater = BayesianLikelihoodUpdater(eta=0.02)
    assert updater.get_vendor_confidence("AWS") == 0.90

    # Auto resolution pushes prior towards 0.99
    c1 = updater.record_success("AWS", category="Software & SaaS")
    assert c1 > 0.90

    # Human override applies Bayesian penalty step
    c2 = updater.record_penalty("AWS")
    assert c2 < c1


def test_loop2_negative_reinforcement_rule_demotion():
    engine = NegativeReinforcementEngine(demotion_rate=0.25, min_threshold=0.50)
    rule = "HeuristicVendorAWS"
    assert engine.is_rule_active(rule) is True

    # Overriding rule reduces weight
    r1 = engine.record_override(rule)
    assert r1["weight"] == 0.75

    r2 = engine.record_override(rule)
    assert r2["weight"] == 0.5625

    r3 = engine.record_override(rule)
    assert r3["weight"] < 0.50
    assert r3["is_demoted"] is True
    assert engine.is_rule_active(rule) is False


def test_loop3_batch_co_training_consensus():
    loop3 = BatchCoTrainingConsensus()
    txns = [
        RawTransaction(date=date(2026, 8, 1), particulars="TXN 1", debit=Money("1000.00")),
        RawTransaction(date=date(2026, 8, 2), particulars="TXN 2", debit=Money("2000.00")),
    ]
    proposals = [
        ClassificationProposal(
            transaction_id="TXN_1",
            category="Software & SaaS",
            account_code="6110",
            tier=ClassificationTier.TIER3_HEURISTIC,
            evidence_score=0.95,
            risk_delta=0.0,
            final_score=0.95,
            status=ResolutionStatus.AUTO_RESOLVED,
        ),
        ClassificationProposal(
            transaction_id="TXN_2",
            category="Miscellaneous",
            account_code="6990",
            tier=ClassificationTier.TIER3_HEURISTIC,
            evidence_score=0.60,
            risk_delta=0.2,
            final_score=0.40,
            status=ResolutionStatus.EXCEPTION_QUEUE,
        ),
    ]
    res = loop3.evaluate_batch(txns, proposals)
    assert res["total_checked"] == 1
    assert res["consensus_rate"] == 1.0


def test_loop4_multi_iteration_invariant_critic():
    critic = MultiIterationInvariantCritic(k_passes=3)
    txn = RawTransaction(date=date(2026, 8, 1), particulars="AWS CLOUD", debit=Money("5000.00"))

    # Consensus passes
    ratio, ok, notes = critic.critique(txn, "Software & SaaS", "Software & SaaS", "Software & SaaS")
    assert ratio == 1.0
    assert ok is True

    # Disagreement passes
    ratio2, ok2, notes2 = critic.critique(txn, "Software & SaaS", "Office Rent", "Miscellaneous")
    assert ratio2 < 0.5
    assert ok2 is False


def test_loop5_pid_confidence_calibration():
    pid = PIDConfidenceCalibrator(base_threshold=0.85, window_size=5, kp=0.10)
    assert pid.current_threshold == 0.85

    # 100% accuracy -> threshold stays around base or slightly lowers
    pid.record_decision(True)
    assert pid.get_rolling_accuracy() == 1.0

    # Successive failures -> PID tightens gate (increases threshold)
    for _ in range(4):
        t = pid.record_decision(False)
    assert pid.get_rolling_accuracy() < 0.50
    assert pid.current_threshold > 0.85


def test_loop6_reconciliation_discrepancy_mining():
    rag = HybridRAG()
    miner = ReconciliationDiscrepancyMiner(rag=rag)
    reports = [
        ReconciliationReport(
            status=MatchStatus.PRICE_VARIANCE,
            bank_amount=Money("50000.00"),
            invoice_amount=Money("45000.00"),
            gstr2b_tax=None,
            variance=Money("5000.00"),
            notes="Price variance between invoice and bank",
            bank_txn_id="TXN_PRICE_VAR",
        )
    ]
    mined = miner.mine_reconciliation(reports)
    assert len(mined) == 1
    assert mined[0]["status"] == MatchStatus.PRICE_VARIANCE.value


def test_loop7_drift_checkpoint_retraining():
    retrainer = DriftCheckpointRetrainer(trigger_count=5)
    vendor = "UNSTABLE_VENDOR"

    for i in range(4):
        drift, count = retrainer.record_override(vendor)
        assert drift is False
        assert count == i + 1

    # 5th override triggers drift checkpoint retraining
    drift, count = retrainer.record_override(vendor)
    assert drift is True
    assert count == 5
    assert len(retrainer.drift_events) == 1


def test_loop8_cross_tenant_archetype_transfer():
    transfer = CrossTenantArchetypeTransfer()
    cat = "Software & SaaS"
    mode = "CORPORATE_CARD"
    amt = Money("15000.00")

    # Initial archetype prior
    p0 = transfer.get_archetype_prior(cat, mode, amt)
    assert p0 >= 0.80

    # Successful pattern reinforces archetype
    transfer.record_archetype(cat, mode, amt, success=True)
    p1 = transfer.get_archetype_prior(cat, mode, amt)
    assert p1 >= p0
