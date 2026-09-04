"""
Phase 3 - the anomaly-detection layer.

This package is deliberately kept separate from `features/`. Feature
generation and anomaly detection are two different responsibilities, and the
detector must never reach back into feature fitting: it consumes the finished
feature matrix and nothing else.

The one rule that governs this whole package:

    Scenario labels are an EVALUATION ORACLE, never a model input.

`dataset.load_model_input` returns features only. `dataset.load_eval_labels`
returns labels only. They are separate functions on purpose, so that no
training path can accidentally pull the answers in.
"""
