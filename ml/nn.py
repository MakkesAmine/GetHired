"""A neural network with one hidden layer, written with NumPy only.

    inputs -> weighted sum -> ReLU -> weighted sum -> softmax -> one probability per class

The loss is the cross-entropy. The gradients come from backpropagation: the chain rule applied
from the output back to the input.
"""

from __future__ import annotations

import numpy as np


def _log_softmax(logits: np.ndarray) -> np.ndarray:
    shifted = logits - logits.max(axis=1, keepdims=True)  # avoids overflow in exp
    return shifted - np.log(np.exp(shifted).sum(axis=1, keepdims=True))


class NumpyMLP:
    def __init__(self, n_inputs: int, n_hidden: int, n_classes: int, seed: int = 0):
        rng = np.random.default_rng(seed)
        # He initialisation: keeps the signal at a similar size through a ReLU layer.
        self.weights = {
            "W1": rng.normal(0, np.sqrt(2 / n_inputs), (n_inputs, n_hidden)),
            "b1": np.zeros(n_hidden),
            "W2": rng.normal(0, np.sqrt(2 / n_hidden), (n_hidden, n_classes)),
            "b2": np.zeros(n_classes),
        }

    def _forward(self, inputs: np.ndarray):
        weighted = inputs @ self.weights["W1"] + self.weights["b1"]
        hidden = np.maximum(weighted, 0)  # ReLU
        logits = hidden @ self.weights["W2"] + self.weights["b2"]
        return weighted, hidden, logits

    def predict_proba(self, inputs: np.ndarray) -> np.ndarray:
        return np.exp(_log_softmax(self._forward(inputs)[2]))

    def loss(self, inputs: np.ndarray, labels: np.ndarray) -> float:
        log_probabilities = _log_softmax(self._forward(inputs)[2])
        return float(-log_probabilities[np.arange(len(labels)), labels].mean())

    def gradients(self, inputs: np.ndarray, labels: np.ndarray) -> dict[str, np.ndarray]:
        """Backpropagation: how the loss changes when each weight changes."""
        weighted, hidden, logits = self._forward(inputs)
        # Output: the derivative of the cross-entropy is (probabilities - truth).
        d_logits = np.exp(_log_softmax(logits))
        d_logits[np.arange(len(labels)), labels] -= 1
        d_logits /= len(labels)
        # Hidden layer: pass the error back through W2, then through the slope of ReLU (1 or 0).
        d_weighted = (d_logits @ self.weights["W2"].T) * (weighted > 0)
        return {
            "W1": inputs.T @ d_weighted,
            "b1": d_weighted.sum(axis=0),
            "W2": hidden.T @ d_logits,
            "b2": d_logits.sum(axis=0),
        }

    def step(self, gradients: dict[str, np.ndarray], learning_rate: float) -> None:
        """Gradient descent: move every weight a little against its gradient."""
        for name, gradient in gradients.items():
            self.weights[name] -= learning_rate * gradient
