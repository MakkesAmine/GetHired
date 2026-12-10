"""A one-hidden-layer network written by hand, checked against PyTorch."""

import numpy as np
import pytest
import torch

from ml.nn import NumpyMLP


def data(n=32, n_inputs=5, n_classes=3, seed=0):
    rng = np.random.default_rng(seed)
    return rng.normal(size=(n, n_inputs)), rng.integers(0, n_classes, size=n)


def test_probabilities_sum_to_one():
    inputs, _ = data()
    probabilities = NumpyMLP(5, 8, 3).predict_proba(inputs)
    assert probabilities.shape == (32, 3)
    assert np.allclose(probabilities.sum(axis=1), 1)


def test_loss_and_gradients_match_pytorch():
    inputs, labels = data()
    model = NumpyMLP(5, 8, 3, seed=1)
    weights = {
        name: torch.tensor(value, requires_grad=True) for name, value in model.weights.items()
    }
    hidden = torch.relu(torch.tensor(inputs) @ weights["W1"] + weights["b1"])
    logits = hidden @ weights["W2"] + weights["b2"]
    loss = torch.nn.functional.cross_entropy(logits, torch.tensor(labels))
    loss.backward()

    assert model.loss(inputs, labels) == pytest.approx(loss.item(), abs=1e-9)
    gradients = model.gradients(inputs, labels)
    for name, weight in weights.items():
        assert np.abs(gradients[name] - weight.grad.numpy()).max() < 1e-5, name


def test_training_lowers_the_loss():
    inputs, labels = data()
    model = NumpyMLP(5, 16, 3)
    before = model.loss(inputs, labels)
    for _ in range(50):
        model.step(model.gradients(inputs, labels), learning_rate=0.5)
    assert model.loss(inputs, labels) < before
