"""Tests for UCIe LTSSM state machine model."""

import pytest

from ucie_checker.ltssm import (
    LEGAL_TRANSITIONS,
    LTSSMState,
    UCIeLTSSM,
)


class TestLTSSMInit:
    def test_initial_state_is_reset(self):
        ltssm = UCIeLTSSM()
        assert ltssm.state == LTSSMState.RESET

    def test_initial_time_is_zero(self):
        ltssm = UCIeLTSSM()
        assert ltssm.time_us == 0.0

    def test_initial_history_is_empty(self):
        ltssm = UCIeLTSSM()
        assert ltssm.history == []


class TestLTSSMTransitions:
    def test_legal_transition_succeeds(self):
        ltssm = UCIeLTSSM()
        t = ltssm.advance(LTSSMState.SBINIT, "test", 100.0)
        assert ltssm.state == LTSSMState.SBINIT
        assert t.from_state == LTSSMState.RESET
        assert t.to_state == LTSSMState.SBINIT

    def test_time_accumulates(self):
        ltssm = UCIeLTSSM()
        ltssm.advance(LTSSMState.SBINIT, "step 1", 100.0)
        ltssm.advance(LTSSMState.SBINIT_PARAM, "step 2", 200.0)
        assert ltssm.time_us == 300.0

    def test_history_records_all_transitions(self):
        ltssm = UCIeLTSSM()
        ltssm.advance(LTSSMState.SBINIT, "a", 100.0)
        ltssm.advance(LTSSMState.SBINIT_PARAM, "b", 200.0)
        assert len(ltssm.history) == 2

    def test_observer_called_on_transition(self):
        ltssm = UCIeLTSSM()
        observed = []
        ltssm.add_observer(lambda t: observed.append(t))
        ltssm.advance(LTSSMState.SBINIT, "test", 100.0)
        assert len(observed) == 1
        assert observed[0].to_state == LTSSMState.SBINIT

    def test_is_legal_transition(self):
        ltssm = UCIeLTSSM()
        assert ltssm.is_legal_transition(LTSSMState.SBINIT)
        assert not ltssm.is_legal_transition(LTSSMState.ACTIVE)

    def test_get_legal_next_states(self):
        ltssm = UCIeLTSSM()
        legal = ltssm.get_legal_next_states()
        assert LTSSMState.SBINIT in legal
        assert LTSSMState.DISABLED in legal
        assert LTSSMState.ACTIVE not in legal


class TestHappyPath:
    def test_train_reaches_active(self):
        ltssm = UCIeLTSSM()
        ltssm.train()
        assert ltssm.state == LTSSMState.ACTIVE

    def test_train_produces_transitions(self):
        ltssm = UCIeLTSSM()
        transitions = ltssm.train()
        assert len(transitions) == 14  # RESET->SBINIT through to ACTIVE

    def test_all_training_transitions_are_legal(self):
        ltssm = UCIeLTSSM()
        transitions = ltssm.train()
        for t in transitions:
            legal = LEGAL_TRANSITIONS.get(t.from_state, {})
            assert t.to_state in legal, (
                f"Illegal: {t.from_state.name} -> {t.to_state.name}"
            )


class TestReset:
    def test_reset_clears_state(self):
        ltssm = UCIeLTSSM()
        ltssm.train()
        ltssm.reset()
        assert ltssm.state == LTSSMState.RESET
        assert ltssm.time_us == 0.0
        assert ltssm.history == []
