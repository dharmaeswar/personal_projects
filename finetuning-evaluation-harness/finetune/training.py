"""Training loop: base training, then fine-tuning with checkpoint selection."""

import os

from .model import LogisticModel


def train(model, X, y, X_val=None, y_val=None, lr=0.1, epochs=100, l2=1e-3,
          patience=None, checkpoint_dir=None):
    """Full-batch gradient descent. Returns (model, history).

    history is a list of {"epoch", "train_loss", "val_loss"} dicts.
    With patience set, stops when val loss has not improved for that many
    epochs and restores the best checkpoint seen.
    """
    history = []
    best_val = None
    best_state = None
    stale = 0
    for epoch in range(1, epochs + 1):
        model.gradient_step(X, y, lr=lr, l2=l2)
        train_loss = model.loss(X, y, l2=l2)
        val_loss = model.loss(X_val, y_val, l2=l2) if X_val is not None else None
        history.append({"epoch": epoch, "train_loss": train_loss, "val_loss": val_loss})
        if checkpoint_dir:
            model.save_checkpoint(os.path.join(checkpoint_dir, f"epoch-{epoch:03d}.json"))
        if val_loss is not None:
            if best_val is None or val_loss < best_val - 1e-6:
                best_val = val_loss
                best_state = model.to_dict()
                stale = 0
            else:
                stale += 1
                if patience is not None and stale >= patience:
                    break
    if best_state is not None:
        restored = LogisticModel.from_dict(best_state)
        model.weights = restored.weights
        model.bias = restored.bias
    return model, history


def train_base(X, y, X_val, y_val, seed=0, lr=0.3, epochs=150):
    """Train the base model on short-horizon (base-task) data."""
    model = LogisticModel(X.shape[1], seed=seed)
    return train(model, X, y, X_val=X_val, y_val=y_val, lr=lr, epochs=epochs,
                 patience=20)


def finetune(base_model, X, y, X_val, y_val, lr=0.15, epochs=300,
             checkpoint_dir=None):
    """Fine-tune a copy of the base model on long-horizon (target-task) data.

    Lower learning rate than base training, early stopping on val loss, best
    checkpoint restored. The base model itself is never modified.
    """
    model = LogisticModel.from_dict(base_model.to_dict())
    return train(model, X, y, X_val=X_val, y_val=y_val, lr=lr, epochs=epochs,
                 patience=20, checkpoint_dir=checkpoint_dir)
