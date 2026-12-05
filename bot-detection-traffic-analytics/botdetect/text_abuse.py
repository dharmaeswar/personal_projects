"""Text-message abuse classification (added Dec 5, 2026, for the Zoom
Machine Learning Engineer, Trust & Safety role).

The same Trust & Safety question as the bot pipeline, aimed at the text
people actually send in meetings and chat: which messages are legitimate
discussion, and which are spam, harassment, or phishing? A communications
platform protects users from abuse and harm in the message stream itself,
so the detector works on message text, not just account behaviour.

Features are transparent token counts, not a black box: capitalisation,
links, repeated characters, urgency words, insult words, mentions, and
length/diversity signals. The from-scratch logistic classifier from
``classifier.py`` is trained on those features, the operating threshold
is calibrated by maximising F1 on the training split, and the same
``evaluation`` module reports precision/recall/F1, ROC-AUC, false-positive
rate and per-segment recall — a win on spam must not hide a failure on
harassment.

All messages are synthetic (fixed seed) and built from short templates,
so every estimate can be checked. Nothing here is a real Zoom message,
a real user, or a real deployment. The insult word list is deliberately
mild (idiot, loser, stupid, hate, shut up, dumb, ugly); it stands in for
the shape of abusive language, not its full range.
"""

import math
import random
import re

from botdetect import classifier, evaluation

SEGMENTS = ("legit", "spam", "harassment", "phishing")
ABUSE_SEGMENTS = {"spam", "harassment", "phishing"}
DEFAULT_SEED = 20261205

URGENCY_TOKENS = {
    "free", "winner", "urgent", "verify", "click", "prize", "claim",
    "limited", "offer", "congratulations", "act", "now",
}
INSULT_TOKENS = {
    "idiot", "loser", "stupid", "hate", "shut", "dumb", "ugly",
    "nobody", "worthless", "pathetic",
}

LEGIT_TEMPLATES = [
    "Thanks everyone, sharing the slides after the call",
    "Can we move the review to Thursday morning instead",
    "The draft looks good, I left two comments on page three",
    "Lets sync tomorrow about the launch timeline and owners",
    "Recording is on, please mute if you are not speaking",
    "I will send the notes and action items by end of day",
    "Great point, lets take the budget question offline after",
    "Could you share the link to the doc from last week",
    "Happy to present the results at the team meeting Friday",
    "The demo went well, thanks for all the helpful feedback",
]

SPAM_TEMPLATES = [
    "FREE prize winner click here now claim your offer http://promo-win.example",
    "Limited offer act now free gift click http://deal-today.example congratulations",
    "You are a winner claim your free prize now http://claim-now.example",
    "URGENT free offer ends today click http://big-deal.example to claim",
    "Congratulations winner free prize waiting click now http://win-big.example",
]

HARASSMENT_TEMPLATES = [
    "You are such an idiot nobody likes you shut up loser",
    "Stupid dumb ugly pathetic nobody wants you here shut up",
    "I hate you loser you are worthless idiot shut up now",
    "Nobody likes you stupid idiot go away loser hate you",
    "You pathetic loser shut up dumb idiot nobody cares",
]

PHISHING_TEMPLATES = [
    "URGENT verify your account now click http://zoom-login-verify.example",
    "Your account will be locked verify now http://secure-signin.example",
    "Click here to verify your password urgent http://account-check.example",
    "Action required verify your login now http://zoom-security.example",
    "Your meeting invite needs verification click http://join-verify.example",
]

TEMPLATES = {
    "legit": LEGIT_TEMPLATES,
    "spam": SPAM_TEMPLATES,
    "harassment": HARASSMENT_TEMPLATES,
    "phishing": PHISHING_TEMPLATES,
}

FEATURE_NAMES = (
    "caps_share",
    "link_count",
    "exclamation_count",
    "repeated_char_runs",
    "log_word_count",
    "unique_word_ratio",
    "digit_share",
    "mention_count",
    "urgency_token_count",
    "insult_token_count",
)


def _tokenize(text):
    return re.findall(r"[a-z0-9]+", text.lower())


def extract_features(text):
    """Transparent numeric features for one message. Returns a list of floats."""
    if not text:
        return [0.0] * len(FEATURE_NAMES)
    tokens = _tokenize(text)
    words = text.split()
    alpha = [c for c in text if c.isalpha()]
    caps_share = sum(1 for c in alpha if c.isupper()) / len(alpha) if alpha else 0.0
    link_count = float(text.lower().count("http"))
    exclamation_count = float(text.count("!"))
    repeated_char_runs = float(len(re.findall(r"(.)\1\1+", text)))
    log_word_count = math.log1p(len(words))
    unique_word_ratio = len(set(tokens)) / len(tokens) if tokens else 0.0
    digit_share = sum(1 for c in text if c.isdigit()) / len(text) if text else 0.0
    mention_count = float(text.count("@"))
    urgency_token_count = float(sum(1 for t in tokens if t in URGENCY_TOKENS))
    insult_token_count = float(sum(1 for t in tokens if t in INSULT_TOKENS))
    return [
        caps_share,
        link_count,
        exclamation_count,
        repeated_char_runs,
        log_word_count,
        unique_word_ratio,
        digit_share,
        mention_count,
        urgency_token_count,
        insult_token_count,
    ]


def generate_messages(n=800, seed=DEFAULT_SEED):
    """Seeded synthetic meeting/chat messages. Returns a list of dicts."""
    rng = random.Random(seed)
    messages = []
    for i in range(n):
        roll = rng.random()
        if roll < 0.55:
            segment = "legit"
        elif roll < 0.70:
            segment = "spam"
        elif roll < 0.85:
            segment = "harassment"
        else:
            segment = "phishing"
        text = rng.choice(TEMPLATES[segment])
        if segment == "legit" and rng.random() < 0.3:
            text = text + " @" + rng.choice(["ana", "ben", "priya", "sam"])
        messages.append(
            {"message_id": "msg-%04d" % i, "text": text, "segment": segment}
        )
    return messages


def train_and_evaluate(messages, seed=DEFAULT_SEED):
    """Train/test split, fit, F1-calibrate the threshold, evaluate.

    Returns a report dict with the operating threshold, train F1 at that
    threshold, and test precision/recall/F1, ROC-AUC, false-positive rate
    and per-segment metrics.
    """
    rng = random.Random(seed)
    rows = list(messages)
    rng.shuffle(rows)
    split = int(0.6 * len(rows))
    train, test = rows[:split], rows[split:]

    def _xy(group):
        x = [extract_features(m["text"]) for m in group]
        y = [1 if m["segment"] in ABUSE_SEGMENTS else 0 for m in group]
        return x, y

    train_x, train_y = _xy(train)
    test_x, test_y = _xy(test)
    model = classifier.LogisticClassifier().fit(train_x, train_y)
    train_probas = model.predict_proba(train_x)
    threshold, train_f1 = classifier.calibrate_threshold(train_probas, train_y)
    test_probas = model.predict_proba(test_x)
    segments = [m["segment"] for m in test]
    result = evaluation.evaluate(test_probas, test_y, segments, threshold)
    result["threshold"] = round(threshold, 3)
    result["train_f1"] = round(train_f1, 3)
    result["train_size"] = len(train)
    result["test_size"] = len(test)
    result["feature_names"] = list(FEATURE_NAMES)
    return result


def run(n=800, seed=DEFAULT_SEED):
    """Generate messages, train, and evaluate. Returns the report dict."""
    return train_and_evaluate(generate_messages(n=n, seed=seed), seed=seed)
